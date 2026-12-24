"""Seat availability, five-minute locks and order pricing."""
import secrets

import config
from database import marks, now, one, query, transaction
from services import catalogue, layout, recommend
from services.errors import AppError

SHOW_SQL = """
SELECT s.*, m.title, m.title_local, m.poster, m.backdrop, m.art, m.trailer_key, m.accent, m.runtime,
       sc.name AS screen_name, sc.row_count, sc.seats_per_row,
       t.theatre_id, t.name AS theatre_name, t.address, t.locality, t.city,
       t.cancel_cutoff_hours, t.refund_percent, t.is_sample
FROM shows s JOIN movies m USING (movie_id) JOIN screens sc USING (screen_id)
JOIN theatres t USING (theatre_id) """


def get_show(show_id):
    show = one(SHOW_SQL + "WHERE s.show_id=?", (show_id,))
    if not show:
        raise AppError("This show no longer exists.")
    return catalogue.with_art(show)


def is_open(show):
    return (show["status"] == "scheduled"
            and show["starts_at"] - config.BOOKING_CLOSES_MINUTES * 60 > now())


def _require_open(show):
    if not is_open(show):
        raise AppError("Booking for this show has closed.")


# --- availability ----------------------------------------------------------
def seat_map(show_id, user_id=None):
    """Live status of every seat, straight from the database."""
    rows = query("""
        SELECT s.seat_id AS id, s.row_index AS row, s.number, s.label, s.category, p.price,
               CASE WHEN s.is_active = 0 OR p.price IS NULL THEN 'unavailable'
                    WHEN bs.seat_id IS NOT NULL THEN 'booked'
                    WHEN r.user_id = :user THEN 'selected'
                    WHEN r.user_id IS NOT NULL THEN 'locked'
                    ELSE 'available' END AS status
        FROM shows sh
        JOIN seats s ON s.screen_id = sh.screen_id
        LEFT JOIN show_prices p ON p.show_id = sh.show_id AND p.category = s.category
        LEFT JOIN booking_seats bs ON bs.show_id = sh.show_id AND bs.seat_id = s.seat_id
                                  AND bs.status = 'confirmed'
        LEFT JOIN seat_reservations r ON r.show_id = sh.show_id AND r.seat_id = s.seat_id
                                     AND r.expires_at > :now
        WHERE sh.show_id = :show ORDER BY s.row_index, s.number""",
                 {"show": show_id, "user": user_id, "now": now()})
    return rows


def lock_state(show_id, user_id):
    """The user's active locks and when they run out."""
    rows = query("SELECT seat_id, expires_at FROM seat_reservations "
                 "WHERE show_id=? AND user_id=? AND expires_at>?", (show_id, user_id, now()))
    return {"seat_ids": [r["seat_id"] for r in rows],
            "expires_at": min((r["expires_at"] for r in rows), default=None)}


# --- locking ---------------------------------------------------------------
def set_locks(show_id, user_id, seat_ids):
    """Make the user's locks for this show equal `seat_ids`, atomically.

    Returns the labels of seats someone else already holds. Adding seats never
    extends the original five minutes, so a seat cannot be held forever.
    """
    try:
        wanted = {int(s) for s in seat_ids}
    except (TypeError, ValueError):
        raise AppError("Invalid seat selection.") from None
    if len(wanted) > config.MAX_SEATS_PER_BOOKING:
        raise AppError(f"You can book up to {config.MAX_SEATS_PER_BOOKING} seats at a time.")
    show = get_show(show_id)
    _require_open(show)
    refused = []
    with transaction() as db:
        current = now()
        db.execute("DELETE FROM seat_reservations WHERE expires_at <= ?", (current,))
        mine = {r["seat_id"]: r["expires_at"] for r in db.execute(
            "SELECT seat_id, expires_at FROM seat_reservations WHERE show_id=? AND user_id=?",
            (show_id, user_id))}
        for seat_id in mine.keys() - wanted:
            db.execute("DELETE FROM seat_reservations WHERE show_id=? AND seat_id=? AND user_id=?",
                       (show_id, seat_id, user_id))
        expires = min(mine.values(), default=current + config.SEAT_LOCK_SECONDS)
        for seat_id in sorted(wanted - mine.keys()):
            # The WHERE clauses reject inactive, foreign and already booked seats;
            # the primary key rejects seats locked by someone else.
            added = db.execute("""
                INSERT INTO seat_reservations (show_id, seat_id, user_id, expires_at)
                SELECT ?, s.seat_id, ?, ? FROM seats s
                JOIN show_prices p ON p.show_id = ? AND p.category = s.category
                WHERE s.seat_id = ? AND s.screen_id = ? AND s.is_active = 1
                  AND NOT EXISTS (SELECT 1 FROM booking_seats b WHERE b.show_id = ?
                                  AND b.seat_id = s.seat_id AND b.status = 'confirmed')
                ON CONFLICT DO NOTHING""",
                (show_id, user_id, expires, show_id, seat_id, show["screen_id"], show_id)).rowcount
            if not added:
                row = db.execute("SELECT label FROM seats WHERE seat_id=?", (seat_id,)).fetchone()
                refused.append(row["label"] if row else str(seat_id))
    return refused


def recommend_seats(show_id, user_id, size, budget=None, category=None, accessible=False):
    """Pick the best seats and lock them for the user."""
    size = int(size)
    if not 1 <= size <= config.MAX_SEATS_PER_BOOKING:
        raise AppError(f"Choose between 1 and {config.MAX_SEATS_PER_BOOKING} seats.")
    show = get_show(show_id)
    geometry = layout.room(show["row_count"], show["seats_per_row"])
    seats, note = recommend.best_seats(seat_map(show_id, user_id), geometry, size,
                                       budget, category, accessible)
    if not seats:
        raise AppError(note)
    if set_locks(show_id, user_id, [s["id"] for s in seats]):
        raise AppError("Someone just took one of those seats. Try again.")
    return note


def has_samples(show_id):
    """True when some booked seats of this show are sample sales, so that the page can say so."""
    return bool(one("SELECT 1 FROM booking_details WHERE show_id=? AND is_demo=1 AND status='confirmed' LIMIT 1", (show_id,)))


# --- pricing ---------------------------------------------------------------
def _percent(amount, rate):
    return (amount * rate + 50) // 100       # rounds half up, integers only


def list_offers(city=None, theatre_id=None):
    """Offers for every theatre, plus those of the theatres in `city` or of one theatre."""
    return query("""SELECT o.code, o.title, o.description, o.percent, o.max_discount, o.min_tickets, t.name AS theatre, o.is_demo
                    FROM offers o LEFT JOIN theatres t USING (theatre_id)
                    WHERE o.is_active=1 AND (o.theatre_id IS NULL OR (t.is_active=1 AND (t.city=? OR t.theatre_id=?)))
                    ORDER BY o.theatre_id IS NULL, o.percent DESC, o.code""", (city, theatre_id))


def list_food():
    return query("SELECT * FROM food_items WHERE is_active=1 ORDER BY category, price")


def quote(show_id, user_id, food=None, offer_code=None):
    """Price the user's locked seats. Every figure comes from the database."""
    locks = lock_state(show_id, user_id)
    if not locks["seat_ids"]:
        raise AppError("Your seat reservation has expired. Choose your seats again.")
    seats = query(f"""SELECT s.seat_id, s.label, s.category, p.price FROM seats s
                      JOIN show_prices p ON p.show_id=? AND p.category=s.category
                      WHERE s.seat_id IN ({marks(locks['seat_ids'])})
                      ORDER BY s.row_index, s.number""", (show_id, *locks["seat_ids"]))
    menu = {item["item_id"]: item for item in list_food()}
    lines = []
    for item_id, quantity in (food or {}).items():
        try:
            item, quantity = menu[int(item_id)], int(quantity)
        except (KeyError, TypeError, ValueError):
            raise AppError("One of the food items is no longer available.") from None
        if not 0 <= quantity <= 20:
            raise AppError("Choose at most 20 of each food item.")
        if quantity:
            lines.append({"item_id": item["item_id"], "name": item["name"],
                          "quantity": quantity, "price": item["price"]})

    tickets = sum(s["price"] for s in seats)
    snacks = sum(f["price"] * f["quantity"] for f in lines)
    fee = config.CONVENIENCE_FEE_PER_TICKET * len(seats)

    discount, offer = 0, None
    if offer_code:
        offer = one("SELECT * FROM offers WHERE code=? AND is_active=1",
                    (str(offer_code).strip().upper(),))
        if not offer:
            raise AppError("That offer code is not valid.")
        if offer["theatre_id"] and offer["theatre_id"] != get_show(show_id)["theatre_id"]:
            raise AppError(f"{offer['code']} is only for {one('SELECT name FROM theatres WHERE theatre_id=?', (offer['theatre_id'],))['name']}.")
        if len(seats) < offer["min_tickets"]:
            raise AppError(f"{offer['code']} needs at least {offer['min_tickets']} tickets.")
        discount = min(_percent(tickets, offer["percent"]), offer["max_discount"])

    # Tax is charged on ticket prices after the discount, shared pro rata.
    tax, left = 0, discount
    for i, seat in enumerate(seats):
        share = left if i == len(seats) - 1 else discount * seat["price"] // tickets
        left -= share
        rate = (config.TICKET_TAX_LOW if seat["price"] <= config.TICKET_TAX_THRESHOLD
                else config.TICKET_TAX_HIGH)
        tax += _percent(seat["price"] - share, rate)
    tax += _percent(snacks, config.FOOD_TAX) + _percent(fee, config.FEE_TAX)

    return {"seats": seats, "food": lines, "ticket_subtotal": tickets, "food_subtotal": snacks,
            "convenience_fee": fee, "tax": tax, "discount": discount,
            "offer_code": offer["code"] if offer else None,
            "total": tickets + snacks + fee + tax - discount, "expires_at": locks["expires_at"]}


def create_order(show_id, user_id, food=None, offer_code=None):
    """Snapshot the quote as a pending order. Returns its detail_id.

    An identical pending order is reused, so a payment retry does not create
    a second order for the same seats.
    """
    show = get_show(show_id)
    _require_open(show)
    price = quote(show_id, user_id, food, offer_code)
    seat_ids = sorted(s["seat_id"] for s in price["seats"])
    with transaction() as db:
        # Recheck the locks now that we hold the write lock.
        held = {r["seat_id"] for r in db.execute(
            "SELECT seat_id FROM seat_reservations WHERE show_id=? AND user_id=? AND expires_at>?",
            (show_id, user_id, now()))}
        if held != set(seat_ids):
            raise AppError("Your seat reservation changed. Review your seats and try again.")
        for old in db.execute("SELECT * FROM booking_details WHERE user_id=? AND show_id=? "
                              "AND status='pending'", (user_id, show_id)).fetchall():
            old_seats = [r["seat_id"] for r in db.execute(
                "SELECT seat_id FROM booking_seats WHERE detail_id=? ORDER BY seat_id",
                (old["detail_id"],))]
            old_food = {(r["item_id"], r["quantity"]) for r in db.execute(
                "SELECT item_id, quantity FROM booking_food WHERE detail_id=?", (old["detail_id"],))}
            same = (old_seats == seat_ids and old["total"] == price["total"]
                    and old["offer_code"] == price["offer_code"]
                    and old_food == {(f["item_id"], f["quantity"]) for f in price["food"]})
            if same:
                return old["detail_id"]
            db.execute("UPDATE booking_details SET status='expired' WHERE detail_id=?",
                       (old["detail_id"],))
        detail_id = db.execute("""
            INSERT INTO booking_details (reference,user_id,show_id,ticket_subtotal,food_subtotal,
                convenience_fee,tax,discount,total,offer_code,created_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            ("CT" + "".join(secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(8)),
             user_id, show_id, price["ticket_subtotal"], price["food_subtotal"],
             price["convenience_fee"], price["tax"], price["discount"], price["total"],
             price["offer_code"], now())).lastrowid
        db.executemany("INSERT INTO booking_seats (detail_id,show_id,seat_id,price) VALUES (?,?,?,?)",
                       [(detail_id, show_id, s["seat_id"], s["price"]) for s in price["seats"]])
        db.executemany("INSERT INTO booking_food VALUES (?,?,?,?)",
                       [(detail_id, f["item_id"], f["quantity"], f["price"]) for f in price["food"]])
    return detail_id


# --- reading bookings ------------------------------------------------------
_DETAIL_SQL = """
SELECT d.*, u.full_name AS customer_name, u.email, s.show_date, s.show_time, s.starts_at,
       s.language, s.format, m.movie_id, m.title, m.title_local, m.poster, m.backdrop, m.art,
       sc.name AS screen_name, t.theatre_id, t.name AS theatre_name, t.address, t.city,
       t.cancel_cutoff_hours, t.refund_percent, t.is_sample,
       k.code AS ticket_code, k.checked_in_at,
       (SELECT GROUP_CONCAT(label, ', ') FROM (SELECT x.label FROM booking_seats b
            JOIN seats x USING (seat_id) WHERE b.detail_id = d.detail_id
            ORDER BY x.row_index, x.number)) AS seat_labels,
       (SELECT COUNT(*) FROM booking_seats b WHERE b.detail_id = d.detail_id) AS ticket_count,
       p.provider, p.payment_id, p.method, p.status AS payment_status,
       r.amount AS refund_amount, r.status AS refund_status, r.reason AS refund_reason
FROM booking_details d JOIN users u USING (user_id) JOIN shows s USING (show_id)
JOIN movies m USING (movie_id) JOIN screens sc USING (screen_id) JOIN theatres t USING (theatre_id)
LEFT JOIN tickets k USING (detail_id)
LEFT JOIN payments p ON p.payment_row_id = (SELECT payment_row_id FROM payments
     WHERE detail_id = d.detail_id ORDER BY status='captured' DESC, payment_row_id DESC LIMIT 1)
LEFT JOIN refunds r ON r.refund_id = (SELECT refund_id FROM refunds
     WHERE detail_id = d.detail_id ORDER BY refund_id LIMIT 1) """


def get_detail(detail_id, user_id=None):
    """One order. Pass user_id to enforce that it belongs to that customer."""
    row = one(_DETAIL_SQL + "WHERE d.detail_id=?", (detail_id,))
    if not row or (user_id is not None and row["user_id"] != user_id):
        raise AppError("Booking not found.")
    catalogue.with_art(row)
    row["food"] = query("SELECT f.name, b.quantity, b.price FROM booking_food b "
                        "JOIN food_items f USING (item_id) WHERE b.detail_id=?", (detail_id,))
    return row


def customer_bookings(user_id):
    return [catalogue.with_art(r) for r in query(
        _DETAIL_SQL + "WHERE d.user_id=? AND d.status NOT IN ('pending','expired') ORDER BY s.starts_at DESC", (user_id,))]


def theatre_bookings(theatre_ids, limit=2000):
    if not theatre_ids:
        return []
    return query(_DETAIL_SQL + f"WHERE t.theatre_id IN ({marks(theatre_ids)}) "
                 "AND d.status NOT IN ('pending','expired') ORDER BY d.detail_id DESC LIMIT ?",
                 (*theatre_ids, limit))


def can_cancel(detail):
    return (detail["status"] == "confirmed" and not detail["checked_in_at"]
            and detail["starts_at"] - detail["cancel_cutoff_hours"] * 3600 > now())


def refund_due(detail):
    """Policy refund: a share of everything except the convenience fee and its tax."""
    fee = detail["convenience_fee"]
    refundable = detail["total"] - fee - _percent(fee, config.FEE_TAX)
    return max(0, refundable * detail["refund_percent"] // 100)


def request_cancellation(detail_id, user_id, reason=""):
    detail = get_detail(detail_id, user_id)
    if not can_cancel(detail):
        raise AppError("This booking can no longer be cancelled.")
    with transaction() as db:
        db.execute("UPDATE booking_details SET status='cancellation_requested', cancel_reason=? "
                   "WHERE detail_id=? AND status='confirmed'",
                   (str(reason).strip()[:300], detail_id))
