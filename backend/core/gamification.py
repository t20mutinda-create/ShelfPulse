"""XP, levels and streaks. Pure functions + one DB-writing `award` that must run inside a transaction."""
import math
from datetime import timedelta

from django.utils import timezone

from .models import User

FREE_AUDIT_XP = 20      # audit without a quest
MULTIPLIER_STEP = 0.1   # +10% XP per consecutive day...
MAX_MULTIPLIER = 1.5    # ...capped at 1.5x


def level_for_xp(xp):
    """Level n starts at 100*(n-1)^2 XP: L2=100, L3=400, L4=900, L5=1600."""
    return int(math.sqrt(max(xp, 0) / 100)) + 1


def xp_floor(level):
    return 100 * (level - 1) ** 2


def progress(xp):
    level = level_for_xp(xp)
    floor, ceil = xp_floor(level), xp_floor(level + 1)
    into, span = xp - floor, ceil - floor
    return {
        "level": level,
        "xp": xp,
        "xp_into_level": into,
        "xp_for_next": span,
        "level_pct": round(100 * into / span) if span else 0,
    }


def streak_multiplier(streak_days):
    return round(min(1 + MULTIPLIER_STEP * max(streak_days - 1, 0), MAX_MULTIPLIER), 2)


def next_multiplier(user):
    """Multiplier the rep's next audit would earn (shown in the UI as 'x1.4')."""
    today = timezone.localdate()
    if user.last_audit_date == today:
        streak = user.streak_days
    elif user.last_audit_date == today - timedelta(days=1):
        streak = user.streak_days + 1
    else:
        streak = 1
    return streak_multiplier(streak)


def award(user_id, base_xp):
    """Lock the rep row, roll the streak, add XP. Call inside transaction.atomic."""
    user = User.objects.select_for_update().get(pk=user_id)
    today = timezone.localdate()
    if user.last_audit_date == today:
        pass  # second audit today: streak unchanged, multiplier still applies
    elif user.last_audit_date == today - timedelta(days=1):
        user.streak_days += 1
    else:
        user.streak_days = 1
    user.last_audit_date = today

    multiplier = streak_multiplier(user.streak_days)
    xp_awarded = round(base_xp * multiplier)
    level_before = level_for_xp(user.xp)
    user.xp += xp_awarded
    user.save(update_fields=["xp", "streak_days", "last_audit_date"])
    level_after = level_for_xp(user.xp)
    return {
        "base_xp": base_xp,
        "xp_awarded": xp_awarded,
        "multiplier": multiplier,
        "streak_days": user.streak_days,
        "level_before": level_before,
        "level_after": level_after,
        "leveled_up": level_after > level_before,
    }