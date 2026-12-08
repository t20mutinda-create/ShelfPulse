import base64
import os
from datetime import datetime
import requests


def get_daraja_access_token():
    consumer_key = os.getenv("DARAJA_CONSUMER_KEY", "").strip()
    consumer_secret = os.getenv("DARAJA_CONSUMER_SECRET", "").strip()
    if not consumer_key or not consumer_secret:
        return None

    auth_url = "https://sandbox.safaricom.co.ke/oauth/v1/generate?grant_type=client_credentials"
    resp = requests.get(auth_url, auth=(consumer_key, consumer_secret), timeout=10)
    if resp.ok:
        return resp.json().get("access_token")
    return None


def initiate_stk_push(phone_number: str, amount_kes: int, account_ref: str = "ShelfPulse"):
    token = get_daraja_access_token()
    shortcode = os.getenv("DARAJA_SHORTCODE", "174379").strip()
    passkey = os.getenv("DARAJA_PASSKEY", "").strip()
    callback_url = os.getenv("DARAJA_CALLBACK_URL", "https://example.com/api/mpesa/callback/").strip()

    if not token or not passkey:
        return {
            "simulated": True,
            "MerchantRequestID": "SIM-MR-90210",
            "CheckoutRequestID": "SIM-CR-88412",
            "ResponseDescription": "Simulated STK Push sent (configure DARAJA_* env vars for live sandbox).",
        }

    timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
    password = base64.b64encode(f"{shortcode}{passkey}{timestamp}".encode()).decode()

    payload = {
        "BusinessShortCode": shortcode,
        "Password": password,
        "Timestamp": timestamp,
        "TransactionType": "CustomerPayBillOnline",
        "Amount": int(amount_kes),
        "PartyA": phone_number,
        "PartyB": shortcode,
        "PhoneNumber": phone_number,
        "CallBackURL": callback_url,
        "AccountReference": account_ref[:12],
        "TransactionDesc": "ShelfPulse Top-Up",
    }

    resp = requests.post(
        "https://sandbox.safaricom.co.ke/mpesa/stkpush/v1/processrequest",
        json=payload,
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        timeout=12,
    )
    data = resp.json() if resp.content else {}
    data["simulated"] = False
    return data