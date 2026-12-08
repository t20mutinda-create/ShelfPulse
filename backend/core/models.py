from django.contrib.auth.models import AbstractUser
from django.db import models
from datetime import timedelta

from django.utils import timezone


class User(AbstractUser):
    class Role:
        REP = "REP"
        MANAGER = "MANAGER"

    ROLE_CHOICES = [(Role.REP, "Field representative"), (Role.MANAGER, "HQ manager")]

    role = models.CharField(max_length=16, choices=ROLE_CHOICES, default=Role.REP)
    phone = models.CharField(max_length=20, blank=True)
    company_name = models.CharField(max_length=120, blank=True, default="")
    xp = models.PositiveIntegerField(default=0)
    streak_days = models.PositiveIntegerField(default=0)
    last_audit_date = models.DateField(null=True, blank=True)

    @property
    def display_name(self):
        return self.get_full_name() or self.username

    @property
    def current_streak(self):
        if self.last_audit_date not in (timezone.localdate(), timezone.localdate() - timedelta(days=1)):
            return 0
        return self.streak_days


class Outlet(models.Model):
    name = models.CharField(max_length=140)
    area = models.CharField(max_length=100)
    channel = models.CharField(max_length=50)
    stock_health = models.CharField(max_length=20, default="HEALTHY")
    latitude = models.FloatField(null=True, blank=True)
    longitude = models.FloatField(null=True, blank=True)

    def __str__(self):
        return self.name


class Product(models.Model):
    sku = models.CharField(max_length=40, unique=True)
    name = models.CharField(max_length=140)
    brand = models.CharField(max_length=100)
    category = models.CharField(max_length=100)
    is_competitor = models.BooleanField(default=False)
    rrp = models.DecimalField(max_digits=10, decimal_places=2)

    def __str__(self):
        return self.name


class Quest(models.Model):
    class Status:
        OPEN = "OPEN"
        COMPLETED = "COMPLETED"

    STATUS_CHOICES = [(Status.OPEN, "Open"), (Status.COMPLETED, "Completed")]

    outlet = models.ForeignKey(Outlet, on_delete=models.CASCADE, related_name="quests")
    assigned_to = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True, related_name="quests"
    )
    title = models.CharField(max_length=160)
    xp_reward = models.PositiveIntegerField(default=50)
    reward_kes = models.PositiveIntegerField(default=20)
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=Status.OPEN)
    due_date = models.DateField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.title


class ShelfAudit(models.Model):
    outlet = models.ForeignKey(Outlet, on_delete=models.CASCADE, related_name="audits", null=True, blank=True)
    rep = models.ForeignKey(User, on_delete=models.CASCADE, related_name="audits", null=True, blank=True)
    quest = models.ForeignKey(Quest, on_delete=models.SET_NULL, null=True, blank=True, related_name="audits")
    photo = models.FileField(upload_to="audit_photos/", blank=True)
    notes = models.TextField(blank=True)
    xp_awarded = models.PositiveIntegerField(default=0)
    ai_insights = models.JSONField(default=dict, blank=True)
    ai_source = models.CharField(max_length=20, blank=True)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)

    def __str__(self):
        return f"Audit #{self.pk} - {self.outlet}"


class AuditItem(models.Model):
    audit = models.ForeignKey(ShelfAudit, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="audit_items")
    facings = models.PositiveIntegerField(default=0)
    out_of_stock = models.BooleanField(default=False)
    price_observed = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)

    def __str__(self):
        return f"{self.product} ({self.facings} facings)"


class MpesaTransaction(models.Model):
    class Kind:
        TOPUP = "TOPUP"
        PAYOUT = "PAYOUT"

    class Status:
        PENDING = "PENDING"
        SUCCESS = "SUCCESS"
        FAILED = "FAILED"
        CANCELLED = "CANCELLED"

    KIND_CHOICES = [(Kind.TOPUP, "Pool top-up"), (Kind.PAYOUT, "Reward payout")]
    STATUS_CHOICES = [
        (Status.PENDING, "Pending"),
        (Status.SUCCESS, "Successful"),
        (Status.FAILED, "Failed"),
        (Status.CANCELLED, "Cancelled"),
    ]

    kind = models.CharField(max_length=16, choices=KIND_CHOICES, default=Kind.TOPUP)
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=Status.PENDING)
    phone = models.CharField(max_length=20, blank=True)
    amount = models.PositiveIntegerField(default=0)
    reference = models.CharField(max_length=120, blank=True)
    initiated_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True, related_name="mpesa_transactions"
    )
    merchant_request_id = models.CharField(max_length=120, blank=True)
    checkout_request_id = models.CharField(max_length=120, blank=True)
    mpesa_receipt = models.CharField(max_length=40, blank=True)
    result_code = models.IntegerField(null=True, blank=True)
    result_desc = models.TextField(blank=True)
    simulated = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    def __str__(self):
        return f"{self.kind} {self.amount} KES ({self.status})"


class RewardClaim(models.Model):
    class Status:
        PENDING = "PENDING"
        PAID = "PAID"

    STATUS_CHOICES = [(Status.PENDING, "Pending"), (Status.PAID, "Paid")]

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="reward_claims")
    audit = models.ForeignKey(
        ShelfAudit, on_delete=models.SET_NULL, null=True, blank=True, related_name="reward_claims"
    )
    amount_kes = models.PositiveIntegerField()
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=Status.PENDING)
    mpesa_tx = models.ForeignKey(
        MpesaTransaction, on_delete=models.SET_NULL, null=True, blank=True, related_name="reward_claims"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    paid_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"Reward claim #{self.pk} - {self.amount_kes} KES"
