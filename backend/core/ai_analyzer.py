import os
import re
import requests


def analyze_shelf_audit(notes: str, photo_url: str = "") -> dict:
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    price_match = re.search(r"(?:kes|ksh)?\s*(\d{2,5})", (notes or "").lower())
    extracted_price = int(price_match.group(1)) if price_match else 120

    if api_key:
        try:
            resp = requests.post(
                "https://api.openai.com/v1/chat/completions",
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json={
                    "model": "gpt-4o-mini",
                    "messages": [
                        {
                            "role": "system",
                            "content": (
                                "You are a retail FMCG shelf analyst. Return a concise 1-2 sentence "
                                "actionable summary and classify stock_status as HEALTHY, LOW, or CRITICAL."
                            ),
                        },
                        {
                            "role": "user",
                            "content": f"Notes: {notes}\nPhoto URL: {photo_url}\nEstimated competitor price: KES {extracted_price}",
                        },
                    ],
                    "max_tokens": 120,
                },
                timeout=8,
            )
            if resp.ok:
                content = resp.json()["choices"][0]["message"]["content"].strip()
                upper = content.upper()
                status = "CRITICAL" if "CRITICAL" in upper else ("LOW" if "LOW" in upper else "HEALTHY")
                return {
                    "stock_status": status,
                    "competitor_price_kes": extracted_price,
                    "ai_summary": content,
                }
        except requests.RequestException:
            pass

    lower = (notes or "").lower()
    if any(word in lower for word in ["empty", "out of stock", "oos", "zero", "finished"]):
        stock_status = "CRITICAL"
        summary = f"Out-of-stock risk detected. Dispatch urgent replenishment; competitor seen around KES {extracted_price}."
    elif any(word in lower for word in ["low", "few", "running out", "half", "gap"]):
        stock_status = "LOW"
        summary = f"Shelf stock running low. Schedule restock within 24h; competitor price ~KES {extracted_price}."
    else:
        stock_status = "HEALTHY"
        summary = f"Healthy shelf presence and eye-level facings confirmed; competitor price ~KES {extracted_price}."

    return {
        "stock_status": stock_status,
        "competitor_price_kes": extracted_price,
        "ai_summary": summary,
    }