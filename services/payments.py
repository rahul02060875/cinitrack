"""Payment verification, booking confirmation and refunds.

The browser is never trusted. A booking is confirmed only after:
  1. the HMAC signature is valid,
  2. the payment is fetched from the gateway server-to-server,
  3. order id, amount, currency and 'captured' status all match our record,
  4. one atomic transaction claims the seats.
"""
import hashlib
import hmac
import json
import logging

import config
from database import now, one, query, transaction
from services import audit, auth, booking, gateways, ratelimit, tickets
from services.errors import AppError

log = logging.getLogger("cinetrack.payments")


# --- checkout --------------------------------------------------------------
def start_payment(detail_id, user):
    """Create (or reuse) the gateway order for a pending booking."""
    detail = booking.get_detail(detail_id, user["user_id"])
    if detail["status"] != "pending":
        raise AppError("This order is no longer awaiting payment.")
    if not booking.lock_state(detail["show_id"], user["user_id"])["seat_ids"]:
        raise AppError("Your seat reservation has expired. Choose your seats again.")
    gateway = gateways.current()
    row = one("SELECT order_id FROM payments WHERE detail_id=? AND provider=? "
              "ORDER BY payment_row_id DESC", (detail_id, gateway.provider))
    if row:
        order_id = row["order_id"]
    else:
        ratelimit.check(f"pay:{user['user_id']}", limit=20, window_seconds=600)
        order_id = gateway.create_order(detail["total"], detail["reference"])
        with transaction() as db:
            db.execute("INSERT INTO payments (detail_id,provider,order_id,amount,created_at,updated_at)"
                       " VALUES (?,?,?,?,?,?)",
                       (detail_id, gateway.provider, order_id, detail["total"], now(), now()))
    return {"detail_id": detail_id, "order_id": order_id, "amount": detail["total"],
            "key_id": gateway.key_id, "provider": gateway.provider,
            "reference": detail["reference"]}


def _own_payment(order_id, user_id=None):
    row = one("SELECT p.*, d.user_id FROM payments p JOIN booking_details d USING (detail_id) "
              "WHERE p.order_id=?", (str(order_id),))
    if not row or (user_id is not None and row["user_id"] != user_id):
        raise AppError("Payment order not found.")
    return row


def record_attempt(order_id, user_id, status, reason=""):
    """Note a failed or cancelled attempt. The order stays open for a retry."""
    row = _own_payment(order_id, user_id)
    if status not in ("failed", "cancelled"):
        raise AppError("Invalid payment status.")
    with transaction() as db:
        db.execute("UPDATE payments SET status=?, failure_reason=?, updated_at=? "
                   "WHERE payment_row_id=? AND status<>'captured'",
                   (status, str(reason)[:200], now(), row["payment_row_id"]))


def verify_and_confirm(order_id, payment_id, signature, user_id):
    """Handle the checkout callback. Returns the detail_id."""
    row = _own_payment(order_id, user_id)
    if not gateways.for_provider(row["provider"]).signature_ok(order_id, payment_id, signature):
        log.warning("Rejected payment signature for order row %s", row["payment_row_id"])
        raise AppError("The payment could not be verified, so the booking was not confirmed.")
    return settle(order_id, payment_id)


def settle(order_id, payment_id):
    """Check the payment with the gateway, then confirm. Safe to call repeatedly."""
    row = _own_payment(order_id)
    payment = gateways.for_provider(row["provider"]).fetch_payment(payment_id)
    if (payment["order_id"] != order_id or int(payment["amount"]) != row["amount"]
            or payment.get("currency") != "INR"):
        log.warning("Payment mismatch for order row %s", row["payment_row_id"])
        raise AppError("The payment does not match this order, so the booking was not confirmed.")
    if payment["status"] == "failed":
        record_attempt(order_id, None, "failed", payment.get("error_description") or "Declined")
        raise AppError("The payment failed. No booking was made; you can try again.")
    if payment["status"] not in ("captured", "refunded"):
        raise AppError("The payment is still processing. Check again in a moment.")
    detail_id, refund_id = _finalise(row["payment_row_id"], payment_id, payment.get("method") or "")
    if refund_id:
        process_refund(refund_id)
    return detail_id


def reconcile(order_id, user_id):
    """Ask the gateway about an order whose callback never arrived."""
    row = _own_payment(order_id, user_id)
    ratelimit.check(f"reconcile:{user_id}", limit=20, window_seconds=600)
    for payment in gateways.for_provider(row["provider"]).order_payments(order_id):
        if payment["status"] in ("captured", "authorized"):
            return settle(order_id, payment["id"])
    return None


def _finalise(payment_row_id, payment_id, method):
    """Atomically turn a verified payment into a booking, or schedule a refund."""
    with transaction() as db:
        current = now()
        pay = db.execute("SELECT * FROM payments WHERE payment_row_id=?", (payment_row_id,)).fetchone()
        detail = db.execute("SELECT * FROM booking_details WHERE detail_id=?",
                            (pay["detail_id"],)).fetchone()
        detail_id = detail["detail_id"]
        if pay["payment_id"] == payment_id:            # duplicate callback or webhook
            return detail_id, None
        if pay["payment_id"]:                          # second payment on one order
            return detail_id, _add_refund(db, detail_id, payment_id, pay["amount"], "Duplicate payment")
        db.execute("UPDATE payments SET status='captured', payment_id=?, method=?, failure_reason='', "
                   "updated_at=? WHERE payment_row_id=?", (payment_id, method, current, payment_row_id))
        if detail["status"] not in ("pending", "expired"):   # already paid through another order
            return detail_id, _add_refund(db, detail_id, payment_id, pay["amount"], "Duplicate payment")

        # The lock may have run out while the customer was paying. That is fine
        # as long as nobody else holds the seats and the show can still be seen.
        show = db.execute("SELECT * FROM shows WHERE show_id=?", (detail["show_id"],)).fetchone()
        clash = db.execute("""
            SELECT 1 FROM booking_seats mine WHERE mine.detail_id = ? AND (
                EXISTS (SELECT 1 FROM booking_seats o WHERE o.show_id = mine.show_id
                        AND o.seat_id = mine.seat_id AND o.status = 'confirmed')
                OR EXISTS (SELECT 1 FROM seat_reservations r WHERE r.show_id = mine.show_id
                        AND r.seat_id = mine.seat_id AND r.user_id <> ? AND r.expires_at > ?))""",
            (detail_id, detail["user_id"], current)).fetchone()
        if clash or show["status"] != "scheduled" or show["starts_at"] <= current:
            db.execute("UPDATE booking_details SET status='refunded_unfulfilled' WHERE detail_id=?",
                       (detail_id,))
            db.execute("UPDATE booking_seats SET status='released' WHERE detail_id=?", (detail_id,))
            return detail_id, _add_refund(db, detail_id, payment_id, pay["amount"],
                                          "Seats were no longer available when the payment arrived")

        booking_id = db.execute("""
            INSERT INTO bookings (customer_name, movie_name, show_date, ticket_count)
            SELECT u.full_name, m.title, s.show_date,
                   (SELECT COUNT(*) FROM booking_seats WHERE detail_id = d.detail_id)
            FROM booking_details d JOIN users u USING (user_id)
            JOIN shows s USING (show_id) JOIN movies m USING (movie_id)
            WHERE d.detail_id = ?""", (detail_id,)).lastrowid
        # The partial unique index would abort everything here on a double booking.
        db.execute("UPDATE booking_seats SET status='confirmed' WHERE detail_id=?", (detail_id,))
        db.execute("UPDATE booking_details SET status='confirmed', booking_id=?, confirmed_at=? "
                   "WHERE detail_id=?", (booking_id, current, detail_id))
        db.execute("DELETE FROM seat_reservations WHERE show_id=? AND user_id=? AND seat_id IN "
                   "(SELECT seat_id FROM booking_seats WHERE detail_id=?)",
                   (detail["show_id"], detail["user_id"], detail_id))
        db.execute("INSERT INTO tickets (detail_id, code, issued_at) VALUES (?,?,?)",
                   (detail_id, tickets.make_code(detail["reference"]), current))
    return detail_id, None


# --- refunds ---------------------------------------------------------------
def _add_refund(db, detail_id, payment_id, amount, reason):
    """Queue a refund. UNIQUE(payment_id) stops the same payment refunding twice."""
    cursor = db.execute(
        "INSERT INTO refunds (detail_id,payment_id,amount,reason,created_at,updated_at) "
        "VALUES (?,?,?,?,?,?) ON CONFLICT(payment_id) DO NOTHING",
        (detail_id, payment_id, amount, reason, now(), now()))
    return cursor.lastrowid if cursor.rowcount else None


def process_refund(refund_id):
    """Send a queued or failed refund to the gateway."""
    with transaction() as db:       # claim it, so two workers cannot both send it
        # A claim with no gateway id after two minutes means that worker crashed.
        claimed = db.execute("UPDATE refunds SET status='initiated', updated_at=? WHERE refund_id=? "
                             "AND (status IN ('requested','failed') OR (status='initiated' "
                             "AND gateway_refund_id IS NULL AND updated_at < ?))",
                             (now(), refund_id, now() - 120)).rowcount
        refund = db.execute("SELECT * FROM refunds WHERE refund_id=?", (refund_id,)).fetchone()
        # A duplicate payment has no row of its own, so fall back to the booking's provider.
        pay = db.execute("SELECT provider FROM payments WHERE detail_id=? "
                         "ORDER BY payment_id=? DESC LIMIT 1",
                         (refund["detail_id"], refund["payment_id"])).fetchone()
    if not claimed:
        return
    try:
        gateway_id, state = gateways.for_provider(pay["provider"]).refund(
            refund["payment_id"], refund["amount"], refund_id)
        status = {"processed": "processed", "failed": "failed"}.get(state, "initiated")
    except AppError:
        gateway_id, status = None, "failed"       # visible to admins, who can retry
        log.warning("Refund %s failed at the gateway", refund_id)
    with transaction() as db:
        db.execute("UPDATE refunds SET status=?, gateway_refund_id=COALESCE(?,gateway_refund_id), "
                   "updated_at=? WHERE refund_id=?", (status, gateway_id, now(), refund_id))


def _cancel_in(db, detail, amount, reason):
    db.execute("UPDATE booking_details SET status='cancelled', cancelled_at=? WHERE detail_id=?",
               (now(), detail["detail_id"]))
    db.execute("UPDATE booking_seats SET status='released' WHERE detail_id=?", (detail["detail_id"],))
    pay = db.execute("SELECT payment_id FROM payments WHERE detail_id=? AND status='captured' "
                     "ORDER BY payment_row_id LIMIT 1", (detail["detail_id"],)).fetchone()
    return _add_refund(db, detail["detail_id"], pay["payment_id"], amount, reason) if pay and amount else None


def decide_cancellation(actor, detail_id, approve):
    """Theatre staff approve or decline a customer's cancellation request."""
    detail = booking.get_detail(detail_id)
    actor = auth.require_admin(actor)
    auth.require_theatre(actor, detail["theatre_id"])
    refund_id = None
    with transaction() as db:
        state = db.execute("SELECT status FROM booking_details WHERE detail_id=?",
                           (detail_id,)).fetchone()["status"]
        if state != "cancellation_requested":
            raise AppError("This request was already handled.")
        if approve:
            refund_id = _cancel_in(db, detail, booking.refund_due(detail), "Customer cancellation")
        else:
            db.execute("UPDATE booking_details SET status='confirmed' WHERE detail_id=?", (detail_id,))
        audit.record(db, actor, "approve_cancellation" if approve else "decline_cancellation",
                     "booking", detail["reference"])
    if refund_id:
        process_refund(refund_id)


def cancel_show(actor, show_id):
    """Cancel a show and refund every confirmed booking in full."""
    show = booking.get_show(show_id)
    actor = auth.require_admin(actor)
    auth.require_theatre(actor, show["theatre_id"])
    refund_ids = []
    with transaction() as db:
        if show["starts_at"] <= now():
            raise AppError("A show that has started cannot be cancelled.")
        db.execute("UPDATE shows SET status='cancelled' WHERE show_id=?", (show_id,))
        db.execute("DELETE FROM seat_reservations WHERE show_id=?", (show_id,))
        for detail in db.execute("SELECT * FROM booking_details WHERE show_id=? AND status IN "
                                 "('confirmed','cancellation_requested')", (show_id,)).fetchall():
            refund_ids.append(_cancel_in(db, detail, detail["total"], "Show cancelled by the theatre"))
        audit.record(db, actor, "cancel_show", "show", show_id, f"{len(refund_ids)} bookings refunded")
    for refund_id in filter(None, refund_ids):
        process_refund(refund_id)
    return len(refund_ids)


def retry_refund(actor, refund_id):
    row = one("SELECT detail_id, status FROM refunds WHERE refund_id=?", (refund_id,))
    if not row:
        raise AppError("Refund not found.")
    auth.require_theatre(auth.require_admin(actor), booking.get_detail(row["detail_id"])["theatre_id"])
    process_refund(refund_id)


def list_payments(theatre_ids):
    if not theatre_ids:
        return []
    marks = ",".join("?" * len(theatre_ids))
    return query(f"""SELECT p.*, d.reference, u.full_name AS customer_name, t.name AS theatre_name,
                            r.refund_id, r.amount AS refund_amount, r.status AS refund_status,
                            r.reason AS refund_reason
                     FROM payments p JOIN booking_details d USING (detail_id) JOIN users u USING (user_id)
                     JOIN shows s USING (show_id) JOIN screens sc USING (screen_id)
                     JOIN theatres t USING (theatre_id) LEFT JOIN refunds r ON r.payment_id = p.payment_id
                     WHERE t.theatre_id IN ({marks}) ORDER BY p.payment_row_id DESC LIMIT 2000""",
                 tuple(theatre_ids))


# --- webhooks --------------------------------------------------------------
def handle_webhook(body: bytes, signature: str, event_id: str):
    """Process a Razorpay webhook. Raises AppError if it is not authentic."""
    secret = config.RAZORPAY_WEBHOOK_SECRET.encode()
    expected = hmac.new(secret, body, hashlib.sha256).hexdigest()
    if not secret or not hmac.compare_digest(expected.encode(), str(signature or "").encode()):
        raise AppError("Invalid webhook signature.")
    event = json.loads(body)
    event_id = str(event_id or hashlib.sha256(body).hexdigest())
    if one("SELECT 1 FROM webhook_events WHERE event_id=?", (event_id,)):
        return "duplicate"
    kind, payload = event.get("event", ""), event.get("payload", {})
    if kind in ("payment.captured", "payment.failed"):
        payment = payload["payment"]["entity"]
        if one("SELECT 1 FROM payments WHERE order_id=?", (payment.get("order_id"),)):
            if kind == "payment.captured":
                settle(payment["order_id"], payment["id"])
            else:
                record_attempt(payment["order_id"], None, "failed",
                               payment.get("error_description") or "Declined")
    elif kind in ("refund.processed", "refund.failed"):
        refund = payload["refund"]["entity"]
        with transaction() as db:
            db.execute("UPDATE refunds SET status=?, updated_at=? WHERE gateway_refund_id=? "
                       "AND status<>'processed'", (kind.split(".")[1], now(), refund["id"]))
    # Recorded last: if anything above failed, Razorpay's retry is processed again.
    with transaction() as db:
        db.execute("INSERT OR IGNORE INTO webhook_events VALUES (?,?,?)", (event_id, kind, now()))
    return "processed"
