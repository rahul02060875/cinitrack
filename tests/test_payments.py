import hashlib
import hmac
import json
import threading
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from http.server import ThreadingHTTPServer

import pytest

import config
from conftest import begin, move_show, pay
from database import execute, one, query
from services import analytics, auth, booking, gateways, payments, webhook_server
from services.errors import AccessDenied, AppError


def expire_locks():
    execute("UPDATE seat_reservations SET expires_at=1")


def test_successful_payment_confirms_everything_together(world, alice):
    order = begin(alice, world, ["E5", "E6"])
    pay(alice, order)
    detail = booking.get_detail(order["detail_id"], alice["user_id"])
    assert detail["status"] == "confirmed" and detail["payment_status"] == "captured" and detail["ticket_code"]
    assert analytics.booking_records() == [{"booking_id": detail["booking_id"], "customer_name": "Alice Rao",
                                            "movie_name": "Test Film", "show_date": world["day"], "ticket_count": 2}]
    assert query("SELECT * FROM seat_reservations") == []


def test_forged_signature_is_rejected(world, alice):
    order = begin(alice, world, ["E5"])
    payment_id, _ = gateways.SimulatorGateway().pay(order["order_id"], order["amount"], "upi", True)
    for bad in ("", "0" * 64, "é"):
        with pytest.raises(AppError, match="could not be verified"):
            payments.verify_and_confirm(order["order_id"], payment_id, bad, alice["user_id"])
    assert analytics.booking_records() == []


def test_amount_and_order_must_match(world, alice, bob):
    order = begin(alice, world, ["E5"])
    payment_id, signature = gateways.SimulatorGateway().pay(order["order_id"], 100, "upi", True)
    with pytest.raises(AppError, match="does not match"):
        payments.verify_and_confirm(order["order_id"], payment_id, signature, alice["user_id"])
    with pytest.raises(AppError, match="not found"):                               # someone else's order
        payments.verify_and_confirm(order["order_id"], payment_id, signature, bob["user_id"])
    assert analytics.booking_records() == []


def test_failed_payment_then_retry_on_the_same_order(world, alice):
    order = begin(alice, world, ["E5"])
    with pytest.raises(AppError, match="failed"):
        pay(alice, order, succeed=False)
    assert one("SELECT status FROM payments")["status"] == "failed" and analytics.booking_records() == []
    again = begin(alice, world, ["E5"])
    assert again["order_id"] == order["order_id"]
    pay(alice, again)
    assert len(analytics.booking_records()) == 1


def test_cancelled_checkout_keeps_the_seats(world, alice):
    order = begin(alice, world, ["E5"])
    payments.record_attempt(order["order_id"], alice["user_id"], "cancelled", "Closed by customer")
    assert one("SELECT status FROM payments")["status"] == "cancelled"
    assert booking.lock_state(world["show"], alice["user_id"])["seat_ids"]


def test_duplicate_callbacks_confirm_once(world, alice):
    order = begin(alice, world, ["E5"])
    payment_id, signature = gateways.SimulatorGateway().pay(order["order_id"], order["amount"], "upi", True)
    with ThreadPoolExecutor(8) as pool:
        done = list(pool.map(lambda _: payments.verify_and_confirm(
            order["order_id"], payment_id, signature, alice["user_id"]), range(8)))
    assert set(done) == {order["detail_id"]}
    assert len(analytics.booking_records()) == 1 and query("SELECT * FROM refunds") == []


def test_second_payment_for_one_booking_is_refunded(world, alice):
    order = begin(alice, world, ["E5"])
    pay(alice, order)
    pay(alice, order)
    refund = one("SELECT * FROM refunds")
    assert (refund["amount"], refund["status"], refund["reason"]) == (order["amount"], "processed", "Duplicate payment")
    assert booking.get_detail(order["detail_id"])["status"] == "confirmed"
    assert len(analytics.booking_records()) == 1


def test_late_payment_confirms_if_seats_are_still_free(world, alice):
    order = begin(alice, world, ["E5"])
    expire_locks()
    pay(alice, order)
    assert booking.get_detail(order["detail_id"])["status"] == "confirmed"


@pytest.mark.parametrize("bob_pays", [True, False])
def test_late_payment_is_refunded_if_seats_are_taken(world, alice, bob, bob_pays):
    order = begin(alice, world, ["E5", "E6"])
    expire_locks()
    theirs = begin(bob, world, ["E6"])
    if bob_pays:
        pay(bob, theirs)
    pay(alice, order)
    detail = booking.get_detail(order["detail_id"])
    assert detail["status"] == "refunded_unfulfilled" and detail["refund_amount"] == order["amount"]
    assert len(analytics.booking_records()) == int(bob_pays)


def test_expired_reservation_cannot_open_a_payment(world, alice):
    booking.set_locks(world["show"], alice["user_id"], [world["seats"]["E5"]])
    detail_id = booking.create_order(world["show"], alice["user_id"])
    expire_locks()
    with pytest.raises(AppError, match="expired"):
        payments.start_payment(detail_id, alice)


def test_concurrent_buyers_never_share_a_seat(world, alice, bob):
    first = begin(alice, world, ["E5"])
    expire_locks()
    second = begin(bob, world, ["E5"])
    expire_locks()                                        # both hold a payable order, neither holds a lock
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(lambda pair: pay(*pair), [(alice, first), (bob, second)]))
    assert one("SELECT COUNT(*) n FROM booking_seats WHERE status='confirmed'")["n"] == 1
    assert len(analytics.booking_records()) == 1 and len(query("SELECT * FROM refunds")) == 1


def test_reconcile_recovers_a_lost_callback(world, alice):
    order = begin(alice, world, ["E5"])
    assert payments.reconcile(order["order_id"], alice["user_id"]) is None
    gateways.SimulatorGateway().pay(order["order_id"], order["amount"], "upi", True)       # browser closed here
    assert payments.reconcile(order["order_id"], alice["user_id"]) == order["detail_id"]
    assert len(analytics.booking_records()) == 1


# --- cancellation ----------------------------------------------------------
def test_cancellation_and_refund(world, alice, bob, boss):
    order = begin(alice, world, ["E5"])                  # 20000 ticket + 2500 fee + 3600 + 450 tax
    pay(alice, order)
    with pytest.raises(AppError, match="not found"):
        booking.request_cancellation(order["detail_id"], bob["user_id"])
    booking.request_cancellation(order["detail_id"], alice["user_id"], "Plans changed")
    with pytest.raises(AccessDenied):
        payments.decide_cancellation(alice, order["detail_id"], True)
    payments.decide_cancellation(boss, order["detail_id"], True)
    detail = booking.get_detail(order["detail_id"])
    assert (detail["status"], detail["refund_status"]) == ("cancelled", "processed")
    assert detail["refund_amount"] == 23600 * 80 // 100
    assert booking.set_locks(world["show"], bob["user_id"], [world["seats"]["E5"]]) == []   # seat is free again
    with pytest.raises(AppError, match="already handled"):
        payments.decide_cancellation(boss, order["detail_id"], True)
    assert one("SELECT COUNT(*) n FROM audit_logs WHERE action='approve_cancellation'")["n"] == 1


def test_cancellation_can_be_declined_or_too_late(world, alice, boss):
    order = begin(alice, world, ["E5"])
    pay(alice, order)
    booking.request_cancellation(order["detail_id"], alice["user_id"])
    payments.decide_cancellation(boss, order["detail_id"], False)
    assert booking.get_detail(order["detail_id"])["status"] == "confirmed"
    move_show(world, 3 * 3600)                           # inside the 4-hour cutoff
    with pytest.raises(AppError, match="no longer"):
        booking.request_cancellation(order["detail_id"], alice["user_id"])


def test_cancelled_show_refunds_in_full(world, alice, boss):
    order = begin(alice, world, ["E5"])
    pay(alice, order)
    assert payments.cancel_show(boss, world["show"]) == 1
    assert booking.get_detail(order["detail_id"])["refund_amount"] == order["amount"]


def test_failed_refund_is_visible_and_can_be_retried(world, alice, boss, monkeypatch):
    order = begin(alice, world, ["E5"])
    pay(alice, order)

    def broken(*a): raise AppError("down")
    with monkeypatch.context() as m:
        m.setattr(gateways.SimulatorGateway, "refund", broken)
        payments.cancel_show(boss, world["show"])
    refund = one("SELECT * FROM refunds")
    assert refund["status"] == "failed"
    payments.retry_refund(boss, refund["refund_id"])
    assert one("SELECT status FROM refunds")["status"] == "processed"


# --- Razorpay adapter and webhooks (gateway replaced by a stub client) -------
def test_configuration_modes(monkeypatch):
    assert gateways.mode() == "simulator"
    monkeypatch.setattr(config, "ENABLE_PAYMENT_SIMULATOR", False)
    assert gateways.mode() == "unconfigured"
    with pytest.raises(AppError, match="not configured"):
        gateways.current()
    monkeypatch.setattr(config, "RAZORPAY_KEY_SECRET", "s")
    monkeypatch.setattr(config, "RAZORPAY_KEY_ID", "rzp_live_x")
    assert gateways.mode() == "unconfigured"             # live keys need an explicit opt-in
    monkeypatch.setattr(config, "RAZORPAY_KEY_ID", "rzp_test_x")
    assert gateways.mode() == "razorpay_test"


@pytest.fixture
def razorpay_stub(monkeypatch):
    """Replace the SDK's HTTP layer; everything above it is the real code."""
    import razorpay
    monkeypatch.setattr(config, "RAZORPAY_KEY_ID", "rzp_test_abc")
    monkeypatch.setattr(config, "RAZORPAY_KEY_SECRET", "key-secret")
    state = {"payments": {}, "refunds": []}

    def request(self, method, path, **options):
        assert options.get("timeout") == 15
        data = options.get("data")
        data = json.loads(data) if isinstance(data, str) else data
        path = path.split("/v1")[-1]
        if method == "post" and path == "/orders":
            assert data["currency"] == "INR" and isinstance(data["amount"], int)
            return {"id": f"order_{data['receipt']}"}
        if path.endswith("/capture"):
            state["payments"][path.split("/")[2]]["status"] = "captured"
            return state["payments"][path.split("/")[2]]
        if method == "post" and path.endswith("/refund"):
            state["refunds"].append({"id": "rfnd_1", "status": "pending", **data})
            return state["refunds"][-1]
        if path.endswith("/refunds"):
            return {"items": state["refunds"]}
        return state["payments"][path.split("/")[2]]

    monkeypatch.setattr(razorpay.Client, "request", request)
    return state


def rzp_payment(state, order, status="captured", payment_id="pay_1"):
    state["payments"][payment_id] = {"id": payment_id, "order_id": order["order_id"], "amount": order["amount"],
                                     "currency": "INR", "status": status, "method": "card"}
    text = f"{order['order_id']}|{payment_id}".encode()
    return payment_id, hmac.new(b"key-secret", text, hashlib.sha256).hexdigest()


def test_razorpay_flow_with_capture(world, alice, razorpay_stub):
    order = begin(alice, world, ["E5"])
    assert order["provider"] == "razorpay_test" and "secret" not in json.dumps(order)
    payment_id, signature = rzp_payment(razorpay_stub, order, "authorized")
    payments.verify_and_confirm(order["order_id"], payment_id, signature, alice["user_id"])
    detail = booking.get_detail(order["detail_id"])
    assert (detail["status"], detail["provider"], detail["method"]) == ("confirmed", "razorpay_test", "card")


def webhook(event, payload, event_id, secret=b"hook-secret"):
    body = json.dumps({"event": event, "payload": payload}).encode()
    return body, hmac.new(secret, body, hashlib.sha256).hexdigest(), event_id


def test_webhook_confirms_once_and_tracks_refunds(world, alice, boss, razorpay_stub):
    order = begin(alice, world, ["E5"])
    rzp_payment(razorpay_stub, order)
    event = webhook("payment.captured", {"payment": {"entity": razorpay_stub["payments"]["pay_1"]}}, "evt_1")
    assert payments.handle_webhook(*event) == "processed"
    assert payments.handle_webhook(*event) == "duplicate"
    assert len(analytics.booking_records()) == 1
    payments.cancel_show(boss, world["show"])
    assert one("SELECT status FROM refunds")["status"] == "initiated"
    payments.handle_webhook(*webhook("refund.processed", {"refund": {"entity": {"id": "rfnd_1"}}}, "evt_2"))
    assert one("SELECT status FROM refunds")["status"] == "processed"


def test_webhook_rejects_bad_signature_over_http(razorpay_stub):
    server = ThreadingHTTPServer(("127.0.0.1", 0), webhook_server.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}/webhooks/razorpay"

    def post(body, signature, event_id="e"):
        request = urllib.request.Request(url, body, {"X-Razorpay-Signature": signature,
                                                     "X-Razorpay-Event-Id": event_id})
        try:
            return urllib.request.urlopen(request, timeout=5).status
        except urllib.error.HTTPError as error:
            return error.code
    try:
        body, signature, _ = webhook("order.paid", {}, "e")
        assert post(body, "bad") == 400
        assert post(body, signature) == 200
        assert post(b"x" * (webhook_server.MAX_BODY + 1), signature) == 413
    finally:
        server.shutdown()
        server.server_close()
