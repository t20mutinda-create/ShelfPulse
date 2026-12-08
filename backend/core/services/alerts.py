"""Rule-based alerts derived from the LATEST audit with items for each outlet (structured counts, no AI needed)."""
from decimal import Decimal

from django.db.models import OuterRef, Subquery

from core.models import AuditItem, ShelfAudit

LOW_STOCK_FACINGS = 2
UNDERCUT_THRESHOLD = Decimal("0.05")
HIGH_UNDERCUT = Decimal("0.15")
COVERAGE_DAYS = 7
SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}


def _alert(type_, severity, product, detail):
    return {"type": type_, "severity": severity, "product": product.name, "category": product.category, "detail": detail}


def alerts_for_items(items: list[AuditItem]) -> list[dict]:
    out = []
    ours_by_category: dict[str, AuditItem] = {
        item.product.category: item for item in items if not item.product.is_competitor
    }

    for item in items:
        product = item.product
        if product.is_competitor:
            continue
        if item.out_of_stock or item.facings == 0:
            out.append(_alert("OUT_OF_STOCK", "high", product, f"{product.name} is out of stock"))
        elif item.facings <= LOW_STOCK_FACINGS:
            plural = "" if item.facings == 1 else "s"
            out.append(_alert("LOW_STOCK", "medium", product, f"{product.name} is down to {item.facings} facing{plural}"))

    for item in items:
        product = item.product
        mine: AuditItem | None = ours_by_category.get(product.category)
        if not product.is_competitor:
            continue
        if mine is None:
            continue
        competitor_price = item.price_observed
        our_price = mine.price_observed
        if competitor_price is None or our_price is None or our_price <= 0:
            continue
        gap = (our_price - competitor_price) / our_price
        if gap >= UNDERCUT_THRESHOLD:
            severity = "high" if gap >= HIGH_UNDERCUT else "medium"
            detail = (
                f"{product.name} is {round(gap * 100)}% cheaper than {mine.product.name} "
                f"({competitor_price:.0f} vs {our_price:.0f} KES)"
            )
            out.append(_alert("PRICE_UNDERCUT", severity, product, detail))
    return out


def alerts_for_audit(audit):
    return alerts_for_items(list(audit.items.select_related("product").all()))


def latest_audits():
    """One audit per outlet (the newest with recorded items). Single query via correlated subquery."""
    newest = (
        ShelfAudit.objects.filter(outlet_id=OuterRef("outlet_id"), items__isnull=False)
        .order_by("-created_at", "-id")
        .values("id")[:1]
    )
    return (
        ShelfAudit.objects.filter(id=Subquery(newest))
        .select_related("outlet", "rep")
        .prefetch_related("items__product")
    )


def open_alerts():
    rows = []
    for audit in latest_audits():
        for alert in alerts_for_audit(audit):
            rows.append(
                {
                    **alert,
                    "outlet_id": audit.outlet_id,
                    "outlet": audit.outlet.name,
                    "audit_id": audit.id,
                    "rep": audit.rep.display_name,
                    "created_at": audit.created_at,
                }
            )
    rows.sort(key=lambda r: (SEVERITY_ORDER[r["severity"]], -r["created_at"].timestamp()))
    return rows