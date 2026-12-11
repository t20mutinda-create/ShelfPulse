from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from core.models import MpesaTransaction, User
from core.services.mpesa import pool_balance


@override_settings(MPESA_CALLBACK_TOKEN="test-callback-token")
class MpesaCallbackTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="hq-callback-test",
            password="test-password",
            role=User.Role.MANAGER,
        )
        self.transaction = MpesaTransaction.objects.create(
            kind=MpesaTransaction.Kind.TOPUP,
            status=MpesaTransaction.Status.PENDING,
            phone="254700000000",
            amount=500,
            initiated_by=self.user,
            checkout_request_id="checkout-test-1037",
        )
        self.client = APIClient()

    def test_failure_callbacks_are_acknowledged_and_do_not_credit_pool(self):
        expected_statuses = {
            1037: MpesaTransaction.Status.FAILED,
            1032: MpesaTransaction.Status.CANCELLED,
            2001: MpesaTransaction.Status.FAILED,
            1: MpesaTransaction.Status.FAILED,
        }

        for result_code, expected_status in expected_statuses.items():
            with self.subTest(result_code=result_code):
                tx = MpesaTransaction.objects.create(
                    kind=MpesaTransaction.Kind.TOPUP,
                    status=MpesaTransaction.Status.PENDING,
                    amount=500,
                    checkout_request_id=f"checkout-{result_code}",
                )
                response = self.client.post(
                    "/api/mpesa/callback/test-callback-token/",
                    {
                        "Body": {
                            "stkCallback": {
                                "CheckoutRequestID": tx.checkout_request_id,
                                "ResultCode": result_code,
                                "ResultDesc": "Sandbox payment failed.",
                            }
                        }
                    },
                    format="json",
                )

                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json(), {"ResultCode": 0, "ResultDesc": "Accepted"})
                tx.refresh_from_db()
                self.assertEqual(tx.status, expected_status)
                self.assertEqual(tx.result_code, result_code)
                self.assertTrue(tx.result_desc)
                self.assertEqual(pool_balance(), 0)

    def test_success_callback_reads_receipt_metadata(self):
        response = self.client.post(
            "/api/mpesa/callback/test-callback-token/",
            {
                "Body": {
                    "stkCallback": {
                        "CheckoutRequestID": self.transaction.checkout_request_id,
                        "ResultCode": 0,
                        "ResultDesc": "The service request is processed successfully.",
                        "CallbackMetadata": {
                            "Item": [{"Name": "MpesaReceiptNumber", "Value": "TEST123"}]
                        },
                    }
                }
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.transaction.refresh_from_db()
        self.assertEqual(self.transaction.status, MpesaTransaction.Status.SUCCESS)
        self.assertEqual(self.transaction.mpesa_receipt, "TEST123")
        self.assertEqual(pool_balance(), 500)

        duplicate_response = self.client.post(
            "/api/mpesa/callback/test-callback-token/",
            {
                "Body": {
                    "stkCallback": {
                        "CheckoutRequestID": self.transaction.checkout_request_id,
                        "ResultCode": 0,
                        "ResultDesc": "Duplicate callback",
                        "CallbackMetadata": {
                            "Item": [{"Name": "MpesaReceiptNumber", "Value": "DUPLICATE"}]
                        },
                    }
                }
            },
            format="json",
        )
        self.assertEqual(duplicate_response.status_code, 200)
        self.transaction.refresh_from_db()
        self.assertEqual(self.transaction.mpesa_receipt, "TEST123")
        self.assertEqual(pool_balance(), 500)

    def test_malformed_callback_is_acknowledged(self):
        response = self.client.generic(
            "POST",
            "/api/mpesa/callback/test-callback-token/",
            data=b"{",
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"ResultCode": 0, "ResultDesc": "Accepted"})