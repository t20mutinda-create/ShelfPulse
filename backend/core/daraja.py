import base64
import os
from datetime import datetime
import requests


def get_daraja_access_token():
    consumer_key = os.getenv("MPESA_CONSUMER_KEY", "").strip()
    consumer_secret = os.getenv("MPESA_CONSUMER_SECRET", "").strip()
    if not consumer_key or not consumer_secret:
        raise RuntimeError("MPESA consumer key and secret are required in sandbox mode.")

    auth_url = "https://sandbox.safaricom.co.ke/oauth/v1/generate?grant_type=client_credentials"
    resp = requests.get(auth_url, auth=(consumer_key, consumer_secret), timeout=10)
    resp.raise_for_status()
    access_token = resp.json().get("access_token")
    if not access_token:
        raise RuntimeError("Daraja did not return an access token.")
    return access_token


def initiate_stk_push(phone_number: str, amount_kes: int, account_ref: str = "ShelfPulse"):
    mode = os.getenv("MPESA_MODE", "simulate").strip().lower()
    if mode != "sandbox":
        return {
            "simulated": True,
            "MerchantRequestID": "SIM-MR-90210",
            "CheckoutRequestID": "SIM-CR-88412",
            "ResponseDescription": "Simulated STK Push (MPESA_MODE is not sandbox).",
        }

    token = get_daraja_access_token()
    shortcode = os.getenv("MPESA_SHORTCODE", "174379").strip()
    passkey = os.getenv("MPESA_PASSKEY", "").strip()
    callback_base_url = os.getenv("MPESA_CALLBACK_BASE_URL", "").strip().rstrip("/")
    callback_token = os.getenv("MPESA_CALLBACK_TOKEN", "").strip()
    if not passkey or not callback_base_url or not callback_token:
        raise RuntimeError("MPESA passkey, callback base URL, and callback token are required in sandbox mode.")
    callback_url = f"{callback_base_url}/api/mpesa/callback/{callback_token}/"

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