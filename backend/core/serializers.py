from rest_framework import serializers
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer

from . import gamification
from .models import (
    AuditItem,
    MpesaTransaction,
    Outlet,
    Product,
    Quest,
    RewardClaim,
    ShelfAudit,
    User,
)


class LoginSerializer(TokenObtainPairSerializer):
    def validate(self, attrs):
        data = super().validate(attrs)
        data["user"] = UserSerializer(self.user).data
        return data


class UserSerializer(serializers.ModelSerializer):
    display_name = serializers.CharField(read_only=True)
    level = serializers.SerializerMethodField()
    progress = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            "id", "username", "display_name", "role", "phone", "company_name", "xp", "streak_days", "level",
            "progress",
        ]
        read_only_fields = ["id", "role", "xp", "streak_days", "level", "progress"]

    @staticmethod
    def get_level(user):
        return gamification.level_for_xp(user.xp)

    @staticmethod
    def get_progress(user):
        return gamification.progress(user.xp)


class PhoneSerializer(serializers.Serializer):
    phone = serializers.CharField(max_length=20, allow_blank=False)


class OutletSerializer(serializers.ModelSerializer):
    class Meta:
        model = Outlet
        fields = "__all__"


class ProductSerializer(serializers.ModelSerializer):
    class Meta:
        model = Product
        fields = "__all__"


class QuestSerializer(serializers.ModelSerializer):
    outlet_name = serializers.CharField(source="outlet.name", read_only=True)
    rep_name = serializers.CharField(source="assigned_to.display_name", read_only=True, allow_null=True)

    class Meta:
        model = Quest
        fields = "__all__"
        read_only_fields = ["id", "status", "completed_at", "created_at"]


class QuestCreateSerializer(serializers.ModelSerializer):
    class Meta:
        model = Quest
        fields = ["id", "outlet", "assigned_to", "title", "xp_reward", "reward_kes", "due_date"]


class AuditItemInputSerializer(serializers.Serializer):
    product = serializers.PrimaryKeyRelatedField(queryset=Product.objects.all())
    facings = serializers.IntegerField(min_value=0)
    out_of_stock = serializers.BooleanField(required=False, default=False)
    price_observed = serializers.DecimalField(max_digits=10, decimal_places=2, required=False, allow_null=True)


class AuditCreateSerializer(serializers.Serializer):
    outlet = serializers.PrimaryKeyRelatedField(queryset=Outlet.objects.all(), required=False)
    quest = serializers.PrimaryKeyRelatedField(queryset=Quest.objects.all(), required=False, allow_null=True)
    photo = serializers.FileField()
    notes = serializers.CharField(required=False, allow_blank=True, default="")
    items = AuditItemInputSerializer(many=True, required=False, default=list)

    def validate(self, attrs):
        quest = attrs.get("quest")
        outlet = attrs.get("outlet")
        if quest and outlet and quest.outlet_id != outlet.id:
            raise serializers.ValidationError({"quest": "This quest belongs to a different outlet."})
        if quest and not outlet:
            attrs["outlet"] = quest.outlet
        if not attrs.get("outlet"):
            raise serializers.ValidationError({"outlet": "Provide an outlet or a quest."})
        return attrs


class AuditItemSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source="product.name", read_only=True)

    class Meta:
        model = AuditItem
        fields = ["id", "product", "product_name", "facings", "out_of_stock", "price_observed"]


class AuditSerializer(serializers.ModelSerializer):
    outlet_name = serializers.CharField(source="outlet.name", read_only=True)
    rep_name = serializers.CharField(source="rep.display_name", read_only=True)
    quest_title = serializers.CharField(source="quest.title", read_only=True, allow_null=True)
    items = AuditItemSerializer(many=True, read_only=True)
    ai_insights = serializers.JSONField(read_only=True)

    class Meta:
        model = ShelfAudit
        fields = [
            "id", "outlet", "outlet_name", "rep", "rep_name", "quest", "quest_title", "photo",
            "notes", "items", "xp_awarded", "ai_insights", "ai_source", "created_at",
        ]
        read_only_fields = ["id", "rep", "xp_awarded", "ai_insights", "ai_source", "created_at"]


class RewardClaimSerializer(serializers.ModelSerializer):
    class Meta:
        model = RewardClaim
        fields = "__all__"
        read_only_fields = ["id", "status", "mpesa_tx", "created_at", "paid_at"]


class MpesaTransactionSerializer(serializers.ModelSerializer):
    class Meta:
        model = MpesaTransaction
        fields = "__all__"
        read_only_fields = ["id", "result_code", "result_desc", "mpesa_receipt", "created_at"]


class TopUpSerializer(serializers.Serializer):
    phone = serializers.CharField(max_length=20, required=False, allow_blank=True)
    amount = serializers.IntegerField(min_value=1, max_value=150_000)
