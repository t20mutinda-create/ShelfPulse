from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from core import gamification
from core.models import AuditItem, Outlet, Quest, RewardClaim, ShelfAudit, User


@transaction.atomic
def submit_audit(
    *,
    rep: User,
    outlet: Outlet | None,
    quest_id: int | None,
    photo,
    notes: str,
    items: list[dict],
):
    quest: Quest | None = None
    if quest_id is not None:
        selected_quest: Quest = Quest.objects.select_for_update().get(pk=quest_id)
        if selected_quest.assigned_to_id not in (None, rep.id):
            raise ValidationError({"quest": "This quest is assigned to another representative."})
        if selected_quest.status != Quest.Status.OPEN:
            raise ValidationError({"quest": "This quest is already completed."})
        if outlet is None:
            outlet = selected_quest.outlet
        elif outlet.pk != selected_quest.outlet_id:
            raise ValidationError({"outlet": "The quest belongs to a different outlet."})
        quest = selected_quest

    audit = ShelfAudit.objects.create(
        outlet=outlet,
        rep=rep,
        quest=quest,
        photo=photo,
        notes=notes,
    )
    AuditItem.objects.bulk_create(
        [
            AuditItem(
                audit=audit,
                product=item["product"],
                facings=item["facings"],
                out_of_stock=item.get("out_of_stock", False),
                price_observed=item.get("price_observed"),
            )
            for item in items
        ]
    )

    base_xp = quest.xp_reward if quest else gamification.FREE_AUDIT_XP
    reward = gamification.award(rep.pk, base_xp)
    audit.xp_awarded = reward["xp_awarded"]
    audit.save(update_fields=["xp_awarded"])

    claim: RewardClaim | None = None
    if quest:
        quest.status = Quest.Status.COMPLETED
        quest.completed_at = timezone.now()
        quest.save(update_fields=["status", "completed_at"])
        if quest.reward_kes:
            claim = RewardClaim.objects.create(user=rep, audit=audit, amount_kes=quest.reward_kes)

    reward_payload = (
        {"id": claim.pk, "amount_kes": claim.amount_kes, "status": claim.status} if claim else None
    )
    return audit, reward_payload
