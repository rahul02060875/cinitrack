"""Every dashboard number, computed from the database when it is requested."""
import pandas as pd

import config
from database import connect, marks, now, one, query, transaction
from services import audit, auth
from services.errors import AppError


# --- the mandatory assessment features -------------------------------------
def booking_records():
    """Feature 2: view all records."""
    return query("SELECT booking_id, customer_name, movie_name, show_date, ticket_count "
                 "FROM bookings ORDER BY booking_id DESC")


def total_tickets_sold():
    """Feature 3."""
    return one("SELECT COALESCE(SUM(ticket_count), 0) AS total FROM bookings")["total"]


def movie_ticket_counts():
    """Feature 5."""
    return query("SELECT movie_name, SUM(ticket_count) AS tickets FROM bookings "
                 "GROUP BY movie_name ORDER BY tickets DESC, movie_name")


def most_booked_movie():
    """Feature 4: by ticket count, not by number of bookings."""
    counts = movie_ticket_counts()
    return counts[0] if counts else None


# --- theatre analytics -----------------------------------------------------
def _frame(sql, params):
    db = connect()
    try:
        cursor = db.execute(sql, params)
        return pd.DataFrame([tuple(r) for r in cursor], columns=[c[0] for c in cursor.description])
    finally:
        db.close()


def orders(theatre_ids):
    """One row per paid order. Net revenue is captured money minus refunds."""
    frame = _frame(f"""
        SELECT d.detail_id, d.reference, d.status, d.confirmed_at, d.total, m.title AS movie,
               t.name AS theatre, s.show_id, s.show_date, s.show_time,
               (SELECT COUNT(*) FROM booking_seats b WHERE b.detail_id=d.detail_id) AS tickets,
               (SELECT COALESCE(SUM(amount),0) FROM payments p
                 WHERE p.detail_id=d.detail_id AND p.status='captured') AS paid,
               (SELECT COALESCE(SUM(r.amount),0) FROM refunds r JOIN payments p ON p.payment_id=r.payment_id
                 WHERE r.detail_id=d.detail_id AND r.status<>'failed') AS refunded,
               (SELECT provider FROM payments p WHERE p.detail_id=d.detail_id AND p.status='captured'
                 LIMIT 1) AS provider
        FROM booking_details d JOIN shows s USING (show_id) JOIN movies m USING (movie_id)
        JOIN screens sc USING (screen_id) JOIN theatres t USING (theatre_id)
        WHERE d.booking_id IS NOT NULL AND t.theatre_id IN ({marks(theatre_ids)})""", list(theatre_ids))
    frame["revenue"] = (frame["paid"] - frame["refunded"]) / 100
    local = pd.to_datetime(frame["confirmed_at"], unit="s", utc=True).dt.tz_convert(str(config.TIMEZONE))
    frame["date"], frame["hour"] = local.dt.date, local.dt.hour
    frame["month"] = local.dt.strftime("%Y-%m")
    return frame


def occupancy(theatre_ids):
    """Seats sold against capacity for every scheduled show."""
    frame = _frame(f"""
        SELECT s.show_id, s.show_date, s.show_time, s.starts_at, m.title AS movie, t.name AS theatre,
               sc.name AS screen, s.format, s.language,
               (SELECT COUNT(*) FROM seats x WHERE x.screen_id=s.screen_id AND x.is_active=1) AS capacity,
               (SELECT COUNT(*) FROM booking_seats b WHERE b.show_id=s.show_id AND b.status='confirmed') AS sold,
               (SELECT price FROM show_prices p WHERE p.show_id=s.show_id AND p.category='Gold') AS price
        FROM shows s JOIN movies m USING (movie_id) JOIN screens sc USING (screen_id)
        JOIN theatres t USING (theatre_id)
        WHERE s.status='scheduled' AND t.theatre_id IN ({marks(theatre_ids)})""", list(theatre_ids))
    frame["occupancy"] = (100 * frame["sold"] / frame["capacity"].where(frame["capacity"] > 0)).fillna(0)
    return frame


def category_performance(theatre_ids):
    return _frame(f"""
        SELECT s.category, COUNT(*) AS tickets, SUM(b.price)/100.0 AS ticket_value
        FROM booking_seats b JOIN seats s USING (seat_id) JOIN screens sc USING (screen_id)
        WHERE b.status='confirmed' AND sc.theatre_id IN ({marks(theatre_ids)})
        GROUP BY s.category ORDER BY tickets DESC""", list(theatre_ids))


def summary(theatre_ids):
    frame = orders(theatre_ids)
    attempts = one(f"""
        SELECT COUNT(*) AS finished, COALESCE(SUM(p.status='captured'),0) AS captured
        FROM payments p JOIN booking_details d USING (detail_id) JOIN shows s USING (show_id)
        JOIN screens sc USING (screen_id)
        WHERE p.status<>'created' AND sc.theatre_id IN ({marks(theatre_ids)})""", tuple(theatre_ids))
    cancelled = int((frame["status"] == "cancelled").sum())
    by_provider = frame.groupby("provider")["revenue"].sum().to_dict()
    active = frame[frame["status"] != "cancelled"]
    movies = active.groupby("movie")["tickets"].sum().sort_values(ascending=False)
    return {
        "bookings": len(frame), "tickets": int(active["tickets"].sum()),
        "revenue": float(frame["revenue"].sum()),
        "simulated_revenue": float(by_provider.get("simulator", 0)),
        "test_revenue": float(by_provider.get("razorpay_test", 0)),
        "top_movie": movies.index[0] if len(movies) else None,
        "cancellation_rate": 100 * cancelled / len(frame) if len(frame) else None,
        "payment_success_rate": (100 * attempts["captured"] / attempts["finished"]
                                 if attempts["finished"] else None)}


# --- dynamic pricing (suggest, then approve) --------------------------------
def _suggest(show):
    """Percent change and reason for one upcoming show, or None."""
    days_left = (show["starts_at"] - now()) / 86400
    weekend = pd.Timestamp(show["show_date"]).day_of_week >= 4      # Friday to Sunday
    full = show["occupancy"]
    if full >= 75:
        change, reason = 20, f"{full:.0f}% sold"
    elif full >= 50 and days_left > 1:
        change, reason = 10, f"{full:.0f}% sold with {days_left:.0f} days left"
    elif full < 15 and days_left < 1.5 and not weekend:
        change, reason = -15, f"Only {full:.0f}% sold and starting soon"
    else:
        return None
    if weekend and change > 0:
        change, reason = change + 5, reason + ", weekend demand"
    return change, reason


def generate_price_suggestions(actor):
    actor = auth.require_admin(actor)
    shows = occupancy(auth.managed_theatre_ids(actor))
    upcoming = shows[(shows["starts_at"] > now()) & (shows["starts_at"] < now() + 7 * 86400)]
    created = 0
    with transaction() as db:
        for show in upcoming.to_dict("records"):
            result = _suggest(show)
            # One decision per show: do not stack increases on a repriced show.
            if result and not db.execute("SELECT 1 FROM price_suggestions WHERE show_id=? AND status<>'rejected'",
                                         (show["show_id"],)).fetchone():
                db.execute("INSERT INTO price_suggestions (show_id,percent,reason,created_at) VALUES (?,?,?,?)",
                           (show["show_id"], *result, now()))
                created += 1
    return created


def pending_suggestions(theatre_ids):
    if not theatre_ids:
        return []
    return query(f"""SELECT p.*, m.title, t.name AS theatre, s.show_date, s.show_time
        FROM price_suggestions p JOIN shows s USING (show_id) JOIN movies m USING (movie_id)
        JOIN screens sc USING (screen_id) JOIN theatres t USING (theatre_id)
        WHERE p.status='pending' AND s.starts_at > ? AND t.theatre_id IN ({marks(theatre_ids)})
        ORDER BY s.starts_at""", (now(), *theatre_ids))


def decide_suggestion(actor, suggestion_id, approve):
    """Published prices change only here, after a person approves."""
    row = one("SELECT p.*, sc.theatre_id FROM price_suggestions p JOIN shows s USING (show_id) "
              "JOIN screens sc USING (screen_id) WHERE suggestion_id=?", (suggestion_id,))
    if not row:
        raise AppError("Suggestion not found.")
    actor = auth.require_theatre(auth.require_admin(actor), row["theatre_id"])
    with transaction() as db:
        changed = db.execute("UPDATE price_suggestions SET status=?, decided_by=?, decided_at=? "
                             "WHERE suggestion_id=? AND status='pending'",
                             ("approved" if approve else "rejected", actor["user_id"], now(),
                              suggestion_id)).rowcount
        if not changed:
            raise AppError("This suggestion was already decided.")
        if approve:
            for p in db.execute("SELECT * FROM show_prices WHERE show_id=?", (row["show_id"],)).fetchall():
                rupees = round(p["price"] * (100 + row["percent"]) / 10000)      # whole rupees
                db.execute("UPDATE show_prices SET price=? WHERE show_id=? AND category=?",
                           (max(1, rupees) * 100, row["show_id"], p["category"]))
        audit.record(db, actor, "approve_price" if approve else "reject_price", "show", row["show_id"],
                     f"{row['percent']:+d}%")
