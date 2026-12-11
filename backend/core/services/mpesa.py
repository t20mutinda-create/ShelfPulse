from django.db import transaction
from django.db.models import Sum

from core.daraja import initiate_stk_push
from core.models import MpesaTransaction


def totals():
    topups = (
        MpesaTransaction.objects.filter(kind=MpesaTransaction.Kind.TOPUP, status=MpesaTransaction.Status.SUCCESS)
        .aggregate(total=Sum("amount"))["total"]
        or 0
    )
    payouts = (
        MpesaTransaction.objects.filter(kind=MpesaTransaction.Kind.PAYOUT, status=MpesaTransaction.Status.SUCCESS)
        .aggregate(total=Sum("amount"))["total"]
        or 0
    )
    return {"topups": topups, "payouts": payouts, "balance": topups - payouts}


def pool_balance():
    return totals()["balance"]


@transaction.atomic
def initiate_topup(*, user, phone, amount):
    result = initiate_stk_push(phone_number=phone, amount_kes=amount, account_ref="ShelfPulse")
    simulated = bool(result.get("simulated"))
    return MpesaTransaction.objects.create(
        kind=MpesaTransaction.Kind.TOPUP,
        status=MpesaTransaction.Status.SUCCESS if simulated else MpesaTransaction.Status.PENDING,
        phone=phone,
        amount=amount,
        reference="SHELFPULSE",
        initiated_by=user,
        merchant_request_id=result.get("MerchantRequestID", ""),
        checkout_request_id=result.get("CheckoutRequestID", ""),
        result_code=0 if simulated else None,
        result_desc=result.get("ResponseDescription", ""),
        simulated=simulated,
    )
