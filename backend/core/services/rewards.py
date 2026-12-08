from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from core.models import MpesaTransaction, RewardClaim, User
from .mpesa import pool_balance


@transaction.atomic
def claim_reward(*, user: User, claim_id: int) -> RewardClaim:
    claim: RewardClaim = RewardClaim.objects.select_for_update().get(pk=claim_id, user=user)
    if claim.status != RewardClaim.Status.PENDING:
        raise ValidationError("This reward has already been claimed.")
    if pool_balance() < claim.amount_kes:
        raise ValidationError("The reward pool does not currently have enough funds.")
    if not user.phone:
        raise ValidationError({"phone": "Add a phone number to your profile before claiming a reward."})

    tx = MpesaTransaction.objects.create(
        kind=MpesaTransaction.Kind.PAYOUT,
        status=MpesaTransaction.Status.SUCCESS,
        phone=user.phone,
        amount=claim.amount_kes,
        reference=f"REWARD-{claim.pk}",
        initiated_by=user,
        result_code=0,
        result_desc="Simulated reward payout",
        simulated=True,
    )
    claim.status = RewardClaim.Status.PAID
    claim.mpesa_tx = tx
    claim.paid_at = timezone.now()
    claim.save(update_fields=["status", "mpesa_tx", "paid_at"])
    return claim
