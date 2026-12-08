"""AI shelf analysis. Claude vision when a key is set; deterministic rules otherwise (or on ANY failure).

Rule: the audit submission must never fail or hang because of AI, so every error path ends in fallback_insights().
"""
import base64
import json
import logging
import mimetypes
import re

import requests
from django.conf import settings

from . import alerts

log = logging.getLogger(__name__)

API_URL = "https://api.anthropic.com/v1/messages"
ALLOWED_MEDIA = {"image/jpeg", "image/png", "image/webp", "image/gif"}
SEVERITIES = {"low", "medium", "high"}
ISSUE_TYPES = {"OUT_OF_STOCK", "LOW_STOCK", "PRICE_UNDERCUT", "VISIBILITY", "PLANOGRAM", "COMPETITOR_ACTIVITY"}

SYSTEM_PROMPT = (
    "You are a retail-execution analyst for an FMCG manufacturer in Kenya. You review a shelf photo plus the "
    "field rep's notes and counts. Reply with ONE JSON object and nothing else (no markdown fences). Schema: "
    '{"summary": "max 2 sentences", '
    '"shelf_share_pct": integer 0-100 = our brand\'s share of shelf facings visible in the photo, or null, '
    '"stock_health": "GOOD" | "LOW" | "CRITICAL", '
    '"issues": [{"type": "OUT_OF_STOCK|LOW_STOCK|PRICE_UNDERCUT|VISIBILITY|PLANOGRAM|COMPETITOR_ACTIVITY", '
    '"severity": "low|medium|high", "detail": "one sentence"}], '
    '"recommended_actions": ["short imperative sentence"], "confidence": number 0-1}. '
    "Only report what you can see or what the rep stated. Do not invent products."
)

NOTE_RULES = [
    (("empty", "finished", "out of stock", "stock out", "stockout", "no stock"), "OUT_OF_STOCK", "high",
     "Rep notes report empty or sold-out shelf space"),
    (("competitor", "promo", "discount", "offer"), "COMPETITOR_ACTIVITY", "medium",
     "Competitor promotion or pricing activity noted by the rep"),
    (("hidden", "back shelf", "bottom shelf", "behind", "blocked"), "VISIBILITY", "medium",
     "Our products are poorly positioned or hard to see"),
    (("dusty", "damaged", "expired", "expiry", "dented"), "PLANOGRAM", "low",
     "Product condition issue (dusty, damaged or near expiry)"),
]

ACTIONS = {
    "OUT_OF_STOCK": "Raise an urgent replenishment order for this outlet",
    "LOW_STOCK": "Add this outlet to the next delivery round",
    "PRICE_UNDERCUT": "Review shelf price against the competitor or run a counter-promotion",
    "VISIBILITY": "Move our SKUs to eye-level, front-facing shelf space",
    "PLANOGRAM": "Rotate stock and remove damaged or dusty units",
    "COMPETITOR_ACTIVITY": "Brief the account manager on the competitor promotion",
}


def fallback_insights(audit):
    items = list(audit.items.select_related("product").all())
    ours = sum(i.facings for i in items if not i.product.is_competitor)
    total = sum(i.facings for i in items)
    share = round(100 * ours / total) if total else None

    issues = [{"type": a["type"], "severity": a["severity"], "detail": a["detail"]} for a in alerts.alerts_for_items(items)]
    notes = (audit.notes or "").lower()
    for words, type_, severity, detail in NOTE_RULES:
        if any(w in notes for w in words):
            issues.append({"type": type_, "severity": severity, "detail": detail})

    severities = {i["severity"] for i in issues}
    health = "CRITICAL" if "high" in severities else "LOW" if "medium" in severities else "GOOD"

    outlet = audit.outlet.name
    summary = f"{outlet}: {len(issues)} issue(s) flagged." if issues else f"{outlet}: shelf looks healthy."
    if share is not None:
        summary += f" Our brand holds {share}% of counted facings."

    actions = []
    for issue in issues:
        action = ACTIONS.get(issue["type"])
        if action and action not in actions:
            actions.append(action)

    return {
        "summary": summary,
        "shelf_share_pct": share,
        "stock_health": health,
        "issues": issues[:8],
        "recommended_actions": actions[:5],
        "confidence": 0.55,
    }


def _build_prompt(audit):
    lines = [f"Outlet: {audit.outlet.name} ({audit.outlet.area})"]
    for item in audit.items.select_related("product").all():
        p = item.product
        side = "COMPETITOR" if p.is_competitor else "OURS"
        stock = "OUT OF STOCK" if item.out_of_stock else f"{item.facings} facings"
        price = f", price {item.price_observed} KES" if item.price_observed is not None else ""
        lines.append(f"- [{side}] {p.name}: {stock}{price}")
    lines.append(f"Rep notes: {audit.notes or '(none)'}")
    return "\n".join(lines)


def _extract_json(text):
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.MULTILINE).strip()
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("no JSON object in model reply")
    return json.loads(text[start : end + 1])


def _normalize(raw):
    health = str(raw.get("stock_health", "")).upper()
    if health not in {"GOOD", "LOW", "CRITICAL"}:
        health = "LOW"
    issues = []
    for issue in (raw.get("issues") or [])[:8]:
        if isinstance(issue, dict) and issue.get("detail"):
            severity = str(issue.get("severity", "medium")).lower()
            type_ = str(issue.get("type", "VISIBILITY")).upper()
            issues.append(
                {
                    "type": type_ if type_ in ISSUE_TYPES else "VISIBILITY",
                    "severity": severity if severity in SEVERITIES else "medium",
                    "detail": str(issue["detail"])[:200],
                }
            )
    share = raw.get("shelf_share_pct")
    share = int(share) if isinstance(share, (int, float)) and 0 <= share <= 100 else None
    try:
        confidence = max(0.0, min(1.0, float(raw.get("confidence", 0.7))))
    except (TypeError, ValueError):
        confidence = 0.7
    actions = [str(a)[:160] for a in (raw.get("recommended_actions") or [])[:5]]
    return {
        "summary": str(raw.get("summary", ""))[:300],
        "shelf_share_pct": share,
        "stock_health": health,
        "issues": issues,
        "recommended_actions": actions,
        "confidence": confidence,
    }


def _call_claude(audit):
    if not audit.photo:
        raise ValueError("audit has no photo")
    media_type = mimetypes.guess_type(audit.photo.name)[0] or "image/jpeg"
    if media_type not in ALLOWED_MEDIA:
        raise ValueError(f"unsupported image type {media_type}")
    with audit.photo.open("rb") as fh:
        image_b64 = base64.b64encode(fh.read()).decode()

    response = requests.post(
        API_URL,
        headers={
            "x-api-key": settings.ANTHROPIC_API_KEY,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        },
        json={
            "model": settings.AI_MODEL,
            "max_tokens": 700,
            "system": SYSTEM_PROMPT,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "image", "source": {"type": "base64", "media_type": media_type, "data": image_b64}},
                        {"type": "text", "text": _build_prompt(audit)},
                    ],
                }
            ],
        },
        timeout=settings.AI_TIMEOUT_SECONDS,
    )
    response.raise_for_status()
    text = "".join(b.get("text", "") for b in response.json().get("content", []) if b.get("type") == "text")
    return _normalize(_extract_json(text))


def run_analysis(audit):
    """Analyse + persist. Never raises."""
    source = "fallback"
    insights = None
    if settings.AI_ENABLED and settings.ANTHROPIC_API_KEY:
        try:
            insights = _call_claude(audit)
            source = "claude"
        except Exception as exc:  # noqa: BLE001 - demo safety net, see module docstring
            log.warning("AI analysis failed for audit %s, using fallback: %s", audit.pk, exc)
    if insights is None:
        insights = fallback_insights(audit)
    insights["source"] = source
    audit.ai_insights = insights
    audit.ai_source = source
    audit.save(update_fields=["ai_insights", "ai_source"])
    return insights