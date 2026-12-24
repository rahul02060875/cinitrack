"""Payment gateways.

RazorpayGateway talks to Razorpay through its official SDK.
SimulatorGateway is a local, clearly labelled stand-in for development without
API keys. It moves no money, but signs its payments the same way so that both
gateways go through exactly the same verification code in payments.py.
"""
import hashlib
import hmac
import secrets

import requests
import razorpay

import config
from database import execute, one, query
from services.errors import AppError

_TIMEOUT = 15


def _hmac(secret: bytes, message: bytes):
    return hmac.new(secret, message, hashlib.sha256).hexdigest()


class RazorpayGateway:
    def __init__(self):
        self.key_id = config.RAZORPAY_KEY_ID
        self.provider = "razorpay_live" if self.key_id.startswith("rzp_live_") else "razorpay_test"
        self.client = razorpay.Client(auth=(self.key_id, config.RAZORPAY_KEY_SECRET))

    def _call(self, method, *args, **kwargs):
        try:
            return method(*args, timeout=_TIMEOUT, **kwargs)
        except (requests.RequestException, razorpay.errors.BadRequestError,
                razorpay.errors.GatewayError, razorpay.errors.ServerError) as error:
            raise AppError("The payment provider could not complete the request. "
                           "Try again in a moment.") from error

    def create_order(self, amount, receipt):
        order = self._call(self.client.order.create, data={
            "amount": amount, "currency": "INR", "receipt": receipt, "payment_capture": 1})
        return order["id"]

    def signature_ok(self, order_id, payment_id, signature):
        expected = _hmac(config.RAZORPAY_KEY_SECRET.encode(), f"{order_id}|{payment_id}".encode())
        return hmac.compare_digest(expected.encode(), str(signature).encode())

    def fetch_payment(self, payment_id):
        payment = self._call(self.client.payment.fetch, payment_id)
        if payment["status"] == "authorized":
            payment = self._call(self.client.payment.capture, payment_id, payment["amount"],
                                 {"currency": "INR"})
        return payment

    def order_payments(self, order_id):
        return self._call(self.client.order.payments, order_id)["items"]

    def refund(self, payment_id, amount, refund_id):
        # If an earlier attempt timed out after reaching Razorpay, reuse its refund.
        for old in self._call(self.client.payment.fetch_multiple_refund, payment_id)["items"]:
            if (old.get("notes") or {}).get("cinetrack_refund") == str(refund_id):
                return old["id"], old["status"]
        made = self._call(self.client.payment.refund, payment_id,
                          {"amount": amount, "notes": {"cinetrack_refund": str(refund_id)}})
        return made["id"], made["status"]


class SimulatorGateway:
    provider = "simulator"
    key_id = ""

    def _secret(self):
        return _hmac(config.app_secret(), b"payment-simulator").encode()

    def create_order(self, amount, receipt):
        return f"order_SIM{secrets.token_hex(8)}"

    def signature_ok(self, order_id, payment_id, signature):
        expected = _hmac(self._secret(), f"{order_id}|{payment_id}".encode())
        return hmac.compare_digest(expected.encode(), str(signature).encode())

    def fetch_payment(self, payment_id):
        row = one("SELECT * FROM simulator_payments WHERE payment_id=?", (payment_id,))
        if not row:
            raise AppError("Payment not found.")
        return {"id": payment_id, "currency": "INR", **row}

    def order_payments(self, order_id):
        return [{"id": r["payment_id"], **r} for r in
                query("SELECT * FROM simulator_payments WHERE order_id=?", (order_id,))]

    def refund(self, payment_id, amount, refund_id):
        return f"rfnd_SIM{refund_id}", "processed"

    def pay(self, order_id, amount, method, succeed):
        """What the hosted checkout would do: attempt a payment and sign it."""
        payment_id = f"pay_SIM{secrets.token_hex(8)}"
        execute("INSERT INTO simulator_payments VALUES (?,?,?,?,?)",
                (payment_id, order_id, amount, method, "captured" if succeed else "failed"))
        return payment_id, _hmac(self._secret(), f"{order_id}|{payment_id}".encode())


def mode():
    """'razorpay_test', 'razorpay_live', 'simulator' or 'unconfigured'."""
    if config.RAZORPAY_KEY_ID and config.RAZORPAY_KEY_SECRET:
        if config.RAZORPAY_KEY_ID.startswith("rzp_live_"):
            return "razorpay_live" if config.ALLOW_LIVE_PAYMENTS else "unconfigured"
        return "razorpay_test"
    return "simulator" if config.ENABLE_PAYMENT_SIMULATOR else "unconfigured"


def current():
    active = mode()
    if active == "unconfigured":
        raise AppError("Payments are not configured on this server yet. "
                       "An administrator needs to add Razorpay Test Mode keys.")
    return SimulatorGateway() if active == "simulator" else RazorpayGateway()


def for_provider(provider):
    """The gateway that took an existing payment."""
    return SimulatorGateway() if provider == "simulator" else RazorpayGateway()
