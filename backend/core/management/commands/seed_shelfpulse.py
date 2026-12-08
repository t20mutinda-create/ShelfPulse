"""Wipe and reseed demo data (DEV ONLY). Run again any time to reset the demo.

    python manage.py seed_demo
"""
import random
from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from core.models import AuditItem, MpesaTransaction, Outlet, Product, Quest, RewardClaim, ShelfAudit, User
from core.services import ai

PASSWORD = "demo1234"
DARAJA_TEST_PHONE = "254708374149"

OUTLETS = [
    ("Neema Supermarket", "Kilimani", "SUPERMARKET", -1.2897, 36.7867),
    ("Tumaini Wholesalers", "Eastleigh", "WHOLESALER", -1.2753, 36.8498),
    ("Baraka Mini-Mart", "Westlands", "MINIMART", -1.2676, 36.8108),
    ("Jirani Kiosk", "Githurai 45", "KIOSK", -1.1990, 36.9110),
    ("Pendo Supermarket", "South B", "SUPERMARKET", -1.3101, 36.8346),
    ("Safari Cash & Carry", "Embakasi", "WHOLESALER", -1.3032, 36.8957),
    ("Umoja Mini-Mart", "Kasarani", "MINIMART", -1.2217, 36.8984),
    ("Zawadi Supermarket", "CBD", "SUPERMARKET", -1.2833, 36.8219),
    ("Msingi Wholesalers", "Ruaka", "WHOLESALER", -1.2064, 36.7700),
    ("Kuza Kiosk", "Kikuyu", "KIOSK", -1.2467, 36.6631),
    ("Harambee Mart", "Rongai", "MINIMART", -1.3963, 36.7589),
    ("Tunza Supermarket", "Karen", "SUPERMARKET", -1.3187, 36.7073),
]

PRODUCTS = [
    ("UNO-OIL-1L", "Uno Cooking Oil 1L", "Uno", "Cooking oil 1L", False, 310),
    ("UNO-FLR-2K", "Uno Maize Flour 2kg", "Uno", "Maize flour 2kg", False, 185),
    ("UNO-TEA-250", "Uno Tea Leaves 250g", "Uno", "Tea 250g", False, 120),
    ("UNO-BIS-200", "Uno Biscuits 200g", "Uno", "Biscuits 200g", False, 65),
    ("JKN-OIL-1L", "Jikoni Cooking Oil 1L", "Jikoni", "Cooking oil 1L", True, 305),
    ("UGB-FLR-2K", "Ugali Bora Maize Flour 2kg", "Ugali Bora", "Maize flour 2kg", True, 183),
    ("CHM-TEA-250", "Chai Mzuri Tea 250g", "Chai Mzuri", "Tea 250g", True, 118),
    ("CRC-BIS-200", "Crunchy Co Biscuits 200g", "Crunchy Co", "Biscuits 200g", True, 64),
]

# username, first, last, consecutive-day streak ending yesterday, extra older audit days
REPS = [
    ("rep1", "Wanjiru", "Kamau", 4, [6, 7, 8]),
    ("rep2", "Brian", "Otieno", 6, [8, 9, 10, 11]),
    ("rep3", "Amina", "Hassan", 0, [4, 5, 6]),
    ("rep4", "Peter", "Mwangi", 2, [5, 6]),
]
TODAY_QUESTS = {"rep1": [0, 1, 2, 3, 4], "rep2": [5, 6, 7, 8], "rep3": [9, 10, 11], "rep4": [1, 3, 5]}

NOTES = [
    "",
    "Shelf looks tidy, good facings.",
    "Competitor promo end-cap near the till.",
    "Our oil is on the bottom shelf, hard to see.",
    "Customers asking for tea, shelf almost empty.",
    "Dusty stock at the back, rotate.",
]
FACINGS = [0, 1, 2, 3, 4, 5, 6, 8]
FACING_WEIGHTS = [1, 1, 2, 3, 4, 4, 3, 2]


class Command(BaseCommand):
    help = "Wipe and reseed demo data (dev only)."

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("seed_demo is dev-only (it wipes data and creates a superuser with a known password).")
        rng = random.Random(7)
        self.wipe()

        hq = User.objects.create_superuser(
            "hq", "hq@shelfpulse.test", PASSWORD, first_name="Grace", last_name="Njoroge",
            role=User.Role.MANAGER, phone=DARAJA_TEST_PHONE,
        )
        outlets: list[Outlet] = [
            Outlet.objects.create(name=n, area=a, channel=c, latitude=lat, longitude=lng) for n, a, c, lat, lng in OUTLETS
        ]
        products = [
            Product.objects.create(sku=s, name=n, brand=b, category=cat, is_competitor=comp, rrp=rrp)
            for s, n, b, cat, comp, rrp in PRODUCTS
        ]

        reps = {}
        for idx, (username, first, last, streak, extra_days) in enumerate(REPS):
            rep = User.objects.create_user(
                username, password=PASSWORD, first_name=first, last_name=last, role=User.Role.REP, phone=DARAJA_TEST_PHONE
            )
            days = list(range(1, streak + 1)) + extra_days
            for n, day in enumerate(sorted(days)):
                self.make_audit(rng, rep, outlets[(idx * 3 + n) % 9], day, products)
            User.objects.filter(pk=rep.pk).update(
                xp=50 * len(days),
                streak_days=streak,
                last_audit_date=timezone.localdate() - timedelta(days=min(days)),
            )
            reps[username] = rep

        for username, outlet_idx in TODAY_QUESTS.items():
            for n, i in enumerate(outlet_idx):
                priority = n == 0
                Quest.objects.create(
                    outlet=outlets[i],
                    assigned_to=reps[username],
                    title=f"{'PRIORITY: ' if priority else ''}Audit {outlets[i].name}",
                    xp_reward=80 if priority else 50,
                    reward_kes=50 if priority else rng.choice([20, 30]),
                )

        self.seed_money(hq, reps)
        self.stdout.write(self.style.SUCCESS("Demo data ready."))
        self.stdout.write(f"  Manager : hq / {PASSWORD}   (also a Django admin superuser)")
        self.stdout.write(f"  Reps    : rep1..rep4 / {PASSWORD}   (rep1 is the demo rep: next audit = level-up)")

    @staticmethod
    def wipe():
        RewardClaim.objects.all().delete()
        MpesaTransaction.objects.all().delete()
        ShelfAudit.objects.all().delete()
        Quest.objects.all().delete()
        Outlet.objects.all().delete()
        Product.objects.all().delete()
        User.objects.filter(username__in=["hq"] + [r[0] for r in REPS]).delete()

    @staticmethod
    def make_audit(rng, rep, outlet, days_ago, products):
        when = timezone.localtime().replace(hour=rng.randint(8, 16), minute=rng.randint(0, 59), second=0, microsecond=0)
        audit = ShelfAudit.objects.create(
            outlet=outlet, rep=rep, notes=rng.choice(NOTES), xp_awarded=50, created_at=when - timedelta(days=days_ago)
        )
        rows = []
        for p in products:
            facings = rng.choices(FACINGS, weights=FACING_WEIGHTS)[0]
            if p.is_competitor:
                facings = max(facings, 2)
                factor = rng.choice([0.88, 0.97, 1.0, 1.0, 1.03])
            else:
                factor = rng.choice([1.0, 1.0, 1.02])
            rows.append(
                AuditItem(
                    audit=audit, product=p, facings=facings, out_of_stock=facings == 0,
                    price_observed=round(float(p.rrp) * factor),
                )
            )
        AuditItem.objects.bulk_create(rows)
        audit.ai_insights = {**ai.fallback_insights(audit), "source": "fallback"}
        audit.ai_source = "fallback"
        audit.save(update_fields=["ai_insights", "ai_source"])

    @staticmethod
    def seed_money(hq, reps):
        MpesaTransaction.objects.create(
            kind="TOPUP", status="SUCCESS", phone=hq.phone, amount=2000, reference="SHELFPULSE", initiated_by=hq,
            mpesa_receipt="SIMSEED001", result_code=0, result_desc="Seeded demo top-up", simulated=True,
        )
        MpesaTransaction.objects.create(
            kind="TOPUP", status="CANCELLED", phone=hq.phone, amount=500, reference="SHELFPULSE", initiated_by=hq,
            result_code=1032, result_desc="Request cancelled by user", simulated=True,
        )
        paid_tx = MpesaTransaction.objects.create(
            kind="PAYOUT", status="SUCCESS", phone=DARAJA_TEST_PHONE, amount=50, reference="REWARD-SEED",
            mpesa_receipt="SIMSEED002", result_code=0, result_desc="Simulated B2C payout (demo)", simulated=True,
        )
        RewardClaim.objects.create(user=reps["rep2"], amount_kes=50, status="PAID", mpesa_tx=paid_tx, paid_at=timezone.now())
        RewardClaim.objects.create(user=reps["rep1"], amount_kes=30)