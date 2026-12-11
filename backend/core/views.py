import hmac
import logging
from collections import Counter
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import F, Max, Q, Sum
from django.db.models.functions import Coalesce
from django.utils import timezone
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ParseError, PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.views import TokenObtainPairView

from . import gamification
from .models import MpesaTransaction, Outlet, Product, Quest, RewardClaim, ShelfAudit, User
from .permissions import IsManager
from .serializers import (
    AuditCreateSerializer, AuditSerializer, LoginSerializer, MpesaTransactionSerializer, OutletSerializer,
    PhoneSerializer, ProductSerializer, QuestCreateSerializer, QuestSerializer, RewardClaimSerializer,
    TopUpSerializer, UserSerializer,
)
from .services import ai, alerts, audits, mpesa, rewards

logger = logging.getLogger(__name__)

STK_FAILURES = {
    1: (MpesaTransaction.Status.FAILED, "Insufficient M-Pesa balance. No funds were deducted."),
    1032: (MpesaTransaction.Status.CANCELLED, "M-Pesa request was cancelled. No funds were deducted."),
    1037: (
        MpesaTransaction.Status.FAILED,
        "STK prompt timed out or phone unreachable. No funds were deducted — tap Top Up to retry.",
    ),
    2001: (MpesaTransaction.Status.FAILED, "M-Pesa PIN was incorrect. No funds were deducted."),
}


def _require_authenticated_user(user):
    if not isinstance(user, User):
        raise PermissionDenied("Authentication is required.")
    return user


# ------------------------------------------------------------------ public / auth
class HealthView(APIView):
    permission_classes = [AllowAny]

    def get(self, _request):
        return Response(
            {
                "status": "ok",
                "ai_mode": "claude" if settings.AI_ENABLED and settings.ANTHROPIC_API_KEY else "fallback",
                "mpesa_mode": "sandbox" if settings.MPESA_MODE == "sandbox" else "simulate",
            }
        )


class LoginView(TokenObtainPairView):
    serializer_class = LoginSerializer


class MeView(APIView):
    def get(self, request):
        return Response(UserSerializer(request.user).data)

    def patch(self, request):
        serializer = PhoneSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        request.user.phone = serializer.validated_data["phone"]
        request.user.save(update_fields=["phone"])
        return Response(UserSerializer(request.user).data)


# ------------------------------------------------------------------ catalog
class OutletViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Outlet.objects.all()
    serializer_class = OutletSerializer


class ProductViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Product.objects.all()
    serializer_class = ProductSerializer


# ------------------------------------------------------------------ quests
class QuestViewSet(mixins.ListModelMixin, mixins.CreateModelMixin, viewsets.GenericViewSet):
    def get_permissions(self):
        return [IsManager()] if self.action == "create" else super().get_permissions()

    def get_serializer_class(self):
        return QuestCreateSerializer if self.action == "create" else QuestSerializer

    def get_queryset(self):
        user, params = _require_authenticated_user(self.request.user), self.request.query_params
        qs = Quest.objects.select_related("outlet", "assigned_to")
        status_filter = params.get("status")
        if user.role == User.Role.REP:
            qs = qs.filter(assigned_to=user)
            if not status_filter:
                qs = qs.filter(Q(status=Quest.Status.OPEN) | Q(completed_at__date=timezone.localdate()))
        elif params.get("rep"):
            qs = qs.filter(assigned_to_id=params["rep"])
        if status_filter:
            qs = qs.filter(status=status_filter.upper())
        return qs.order_by("-status", "due_date", "id")[:200]

    def create(self, request, *_args, **_kwargs):
        serializer = QuestCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(QuestSerializer(serializer.save()).data, status=201)


# ------------------------------------------------------------------ audits
class AuditViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    serializer_class = AuditSerializer

    def get_queryset(self):
        user = _require_authenticated_user(self.request.user)
        qs = ShelfAudit.objects.select_related("outlet", "rep", "quest").prefetch_related("items__product")
        if user.role == User.Role.REP:
            qs = qs.filter(rep=user)
        if self.request.query_params.get("outlet"):
            qs = qs.filter(outlet_id=self.request.query_params["outlet"])
        qs = qs.order_by("-created_at", "-id")
        return qs[:100] if self.action == "list" else qs

    def create(self, request, *_args, **_kwargs):
        user = _require_authenticated_user(request.user)
        if user.role != User.Role.REP:
            raise PermissionDenied("Only field reps submit audits.")
        serializer = AuditCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        audit, reward = audits.submit_audit(
            rep=user,
            outlet=data.get("outlet"),
            quest_id=data["quest"].pk if data.get("quest") else None,
            photo=data["photo"],
            notes=data.get("notes", ""),
            items=data.get("items", []),
        )
        ai.run_analysis(audit)
        user.refresh_from_db()
        return Response(
            {
                "audit": AuditSerializer(audit, context={"request": request}).data,
                "reward": reward,
                "user": UserSerializer(user).data,
            },
            status=201,
        )

    @action(detail=True, methods=["post"])
    def analyze(self, _request, pk=None):
        audit = self.get_object()
        ai.run_analysis(audit)
        return Response(self.get_serializer(audit).data)


# ------------------------------------------------------------------ rewards + leaderboard
class RewardViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    serializer_class = RewardClaimSerializer

    def get_queryset(self):
        user = _require_authenticated_user(self.request.user)
        qs = RewardClaim.objects.select_related("user", "audit__quest", "audit__outlet", "mpesa_tx")
        if user.role == User.Role.REP:
            qs = qs.filter(user=user)
        return qs.order_by("-created_at", "-id")[:100]

    @action(detail=True, methods=["post"])
    def claim(self, request, pk=None):
        user = _require_authenticated_user(request.user)
        if user.role != User.Role.REP:
            raise PermissionDenied("Only field reps claim rewards.")
        claim = rewards.claim_reward(user=user, claim_id=pk)
        return Response({"claim": RewardClaimSerializer(claim).data, "pool_balance": mpesa.pool_balance()})


class LeaderboardView(APIView):
    def get(self, request):
        period = "all" if request.query_params.get("period") == "all" else "week"
        reps = User.objects.filter(role=User.Role.REP, is_active=True)
        if period == "week":
            since = timezone.now() - timedelta(days=7)
            reps = reps.annotate(score=Coalesce(Sum("audits__xp_awarded", filter=Q(audits__created_at__gte=since)), 0))
        else:
            reps = reps.annotate(score=F("xp"))
        reps = reps.order_by("-score", "username")[:20]
        rows = [
            {
                "rank": n,
                "id": u.id,
                "name": u.display_name,
                "level": gamification.level_for_xp(u.xp),
                "score": u.score,
                "xp": u.xp,
                "streak_days": u.current_streak,
                "is_me": u.id == request.user.id,
            }
            for n, u in enumerate(reps, start=1)
        ]
        return Response({"period": period, "results": rows})


# ------------------------------------------------------------------ HQ
class HQSummaryView(APIView):
    permission_classes = [IsManager]

    def get(self, _request):
        week = timezone.now() - timedelta(days=alerts.COVERAGE_DAYS)
        recent = ShelfAudit.objects.filter(created_at__gte=week)
        outlets_total = Outlet.objects.count()
        covered = recent.values("outlet_id").distinct().count()
        open_alerts = alerts.open_alerts()
        money = mpesa.totals()
        return Response(
            {
                "outlets_total": outlets_total,
                "outlets_covered": covered,
                "coverage_pct": round(100 * covered / outlets_total) if outlets_total else 0,
                "audits_today": ShelfAudit.objects.filter(created_at__date=timezone.localdate()).count(),
                "active_reps": recent.values("rep_id").distinct().count(),
                "open_quests": Quest.objects.filter(status=Quest.Status.OPEN).count(),
                "alerts_total": len(open_alerts),
                "alerts_high": sum(1 for a in open_alerts if a["severity"] == "high"),
                "pool_balance": money["balance"],
                "total_topped_up": money["topups"],
                "total_paid_out": money["payouts"],
                "pending_claims": RewardClaim.objects.filter(status=RewardClaim.Status.PENDING).count(),
            }
        )


class HQAlertsView(APIView):
    permission_classes = [IsManager]

    def get(self, _request):
        return Response(alerts.open_alerts())


class HQCoverageView(APIView):
    permission_classes = [IsManager]

    def get(self, _request):
        alert_counts = Counter(a["outlet_id"] for a in alerts.open_alerts())
        now = timezone.now()
        rows = []
        outlets = (
            Outlet.objects.annotate(last_audit_at=Max("audits__created_at"))
            .order_by("name")
            .values("id", "name", "area", "channel", "latitude", "longitude", "last_audit_at")
        )
        for outlet in outlets:
            last_audit_at = outlet["last_audit_at"]
            if last_audit_at is None:
                status, days = "NEVER", None
            else:
                days = (now - last_audit_at).days
                status = "COVERED" if days < alerts.COVERAGE_DAYS else "STALE"
            rows.append(
                {
                    "id": outlet["id"],
                    "name": outlet["name"],
                    "area": outlet["area"],
                    "channel": outlet["channel"],
                    "latitude": outlet["latitude"],
                    "longitude": outlet["longitude"],
                    "last_audit_at": last_audit_at,
                    "days_since_audit": days,
                    "status": status,
                    "open_alerts": alert_counts.get(outlet["id"], 0),
                }
            )
        return Response(rows)


class HQActivityView(APIView):
    """Recent field audits and payouts for the HQ live feed."""

    permission_classes = [IsManager]

    def get(self, request):
        recent_audits = (
            ShelfAudit.objects.select_related("outlet", "rep", "quest")
            .prefetch_related("items__product")
            .order_by("-created_at", "-id")[:15]
        )
        recent_txs = MpesaTransaction.objects.select_related("initiated_by").order_by("-created_at", "-id")[:15]
        return Response(
            {
                "audits": AuditSerializer(recent_audits, many=True, context={"request": request}).data,
                "transactions": MpesaTransactionSerializer(recent_txs, many=True).data,
            }
        )


class TransactionViewSet(viewsets.ReadOnlyModelViewSet):
    permission_classes = [IsManager]
    serializer_class = MpesaTransactionSerializer

    def get_queryset(self):
        qs = MpesaTransaction.objects.select_related("initiated_by")
        params = self.request.query_params
        if params.get("kind"):
            qs = qs.filter(kind=params["kind"].upper())
        if params.get("status"):
            qs = qs.filter(status=params["status"].upper())
        qs = qs.order_by("-created_at", "-id")
        return qs[:100] if self.action == "list" else qs


class TopUpView(APIView):
    permission_classes = [IsManager]

    def post(self, request):
        user = _require_authenticated_user(request.user)
        serializer = TopUpSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        phone = serializer.validated_data.get("phone") or user.phone
        if not phone:
            raise ValidationError({"phone": "Phone number is required."})
        tx = mpesa.initiate_topup(user=user, phone=phone, amount=serializer.validated_data["amount"])
        return Response(
            {"transaction": MpesaTransactionSerializer(tx).data, "pool_balance": mpesa.pool_balance()}, status=201
        )


class MpesaCallbackView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request, token):
        if not settings.MPESA_CALLBACK_TOKEN or not hmac.compare_digest(token, settings.MPESA_CALLBACK_TOKEN):
            return Response(status=403)
        try:
            payload = request.data
        except ParseError:
            logger.warning("Ignoring malformed M-Pesa callback payload.")
            return Response({"ResultCode": 0, "ResultDesc": "Accepted"})

        body = payload.get("Body") if isinstance(payload, dict) else None
        callback = body.get("stkCallback") if isinstance(body, dict) else None
        if not isinstance(callback, dict):
            logger.warning("Ignoring M-Pesa callback without an STK callback body.")
            return Response({"ResultCode": 0, "ResultDesc": "Accepted"})

        checkout_id = callback.get("CheckoutRequestID")
        try:
            result_code = int(callback["ResultCode"])
        except (KeyError, TypeError, ValueError):
            logger.warning("Ignoring M-Pesa callback with a missing or invalid result code.")
            return Response({"ResultCode": 0, "ResultDesc": "Accepted"})

        if not checkout_id:
            logger.warning("Ignoring M-Pesa callback without a checkout request ID.")
            return Response({"ResultCode": 0, "ResultDesc": "Accepted"})

        with transaction.atomic():
            tx = (
                MpesaTransaction.objects.select_for_update()
                .filter(checkout_request_id=checkout_id)
                .first()
            )
            if tx is None:
                logger.warning("Ignoring M-Pesa callback for an unknown checkout request.")
            elif tx.status == MpesaTransaction.Status.PENDING:
                update_fields = ["status", "result_code", "result_desc"]
                tx.result_code = result_code
                tx.result_desc = callback.get("ResultDesc", "")
                if result_code == 0:
                    metadata = callback.get("CallbackMetadata") or {}
                    items = metadata.get("Item") or []
                    receipt = next(
                        (
                            item.get("Value")
                            for item in items
                            if isinstance(item, dict) and item.get("Name") == "MpesaReceiptNumber"
                        ),
                        "",
                    )
                    tx.status = MpesaTransaction.Status.SUCCESS
                    if receipt:
                        tx.mpesa_receipt = str(receipt)
                        update_fields.append("mpesa_receipt")
                else:
                    tx.status, tx.result_desc = STK_FAILURES.get(
                        result_code,
                        (
                            MpesaTransaction.Status.FAILED,
                            callback.get("ResultDesc") or f"M-Pesa request failed ({result_code}).",
                        ),
                    )
                tx.save(update_fields=update_fields)
        return Response({"ResultCode": 0, "ResultDesc": "Accepted"})