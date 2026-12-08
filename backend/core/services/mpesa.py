from django.db import transaction
from django.db.models import Sum

from core.daraja import initiate_stk_push
from core.models import MpesaTransaction


def totals():
    topups = (
        MpesaTransaction.objects.filter(kind=MpesaTransaction.Kind.TOPUP, status=MpesaTransaction.Status.SUCCESS)
        .aggregate(total=Sum("amount"))["total"]
        or 0
    )
    payouts = (
        MpesaTransaction.objects.filter(kind=MpesaTransaction.Kind.PAYOUT, status=MpesaTransaction.Status.SUCCESS)
        .aggregate(total=Sum("amount"))["total"]
        or 0
    )
    return {"topups": topups, "payouts": payouts, "balance": topups - payouts}


def pool_balance():
    return totals()["balance"]


@transaction.atomic
def initiate_topup(*, user, phone, amount):
    result = initiate_stk_push(phone_number=phone, amount_kes=amount, account_ref="ShelfPulse")
    simulated = bool(result.get("simulated"))
    return MpesaTransaction.objects.create(
        kind=MpesaTransaction.Kind.TOPUP,
        status=MpesaTransaction.Status.SUCCESS if simulated else MpesaTransaction.Status.PENDING,
        phone=phone,
        amount=amount,
        reference="SHELFPULSE",
        initiated_by=user,
        merchant_request_id=result.get("MerchantRequestID", ""),
        checkout_request_id=result.get("CheckoutRequestID", ""),
        result_code=0 if simulated else None,
        result_desc=result.get("ResponseDescription", ""),
        simulated=simulated,
    )


@transaction.atomic
def handle_stk_callback(payload):
    callback = payload.get("Body", {}).get("stkCallback", {})
    checkout_id = callback.get("CheckoutRequestID")
    if not checkout_id:
        return None

    tx = MpesaTransaction.objects.select_for_update().filter(checkout_request_id=checkout_id).first()
    if tx is None or tx.status != MpesaTransaction.Status.PENDING:
        return tx

    result_code = callback.get("ResultCode")
    tx.result_code = result_code
    tx.result_desc = callback.get("ResultDesc", "")
    tx.status = MpesaTransaction.Status.SUCCESS if result_code == 0 else MpesaTransaction.Status.FAILED

    metadata = callback.get("CallbackMetadata", {}).get("Item", [])
    receipt = next((item.get("Value") for item in metadata if item.get("Name") == "MpesaReceiptNumber"), "")
    if receipt:
        tx.mpesa_receipt = str(receipt)
    tx.save(update_fields=["result_code", "result_desc", "status", "mpesa_receipt"])
    return tx
