import io
from concurrent.futures import ThreadPoolExecutor

import pytest

from conftest import begin, make_theatre, pay
from database import execute, now, one
from models import forecast
from services import analytics, auth, booking, catalogue, tickets
from services.errors import AccessDenied, AppError


@pytest.fixture
def ticket(world, alice):
    order = begin(alice, world, ["E5", "E6"])
    pay(alice, order)
    return booking.get_detail(order["detail_id"])


def play_today(world):
    execute("UPDATE shows SET show_date=? WHERE show_id=?", (catalogue.today().isoformat(), world["show"]))


def test_qr_round_trip_and_pdf(ticket, boss):
    buffer = io.BytesIO()
    tickets.qr_image(ticket["ticket_code"]).save(buffer, "PNG")
    assert tickets.read_qr(buffer.getvalue()) == ticket["ticket_code"]
    assert tickets.read_qr(b"not an image") is None
    assert tickets.inspect(boss, ticket["ticket_code"])["reference"] == ticket["reference"]
    pdf = tickets.ticket_pdf(ticket)
    assert pdf.startswith(b"%PDF") and len(pdf) > 3000


def test_ticket_admits_once_even_with_two_scanners(ticket, boss, world):
    with pytest.raises(AppError, match="not today"):
        tickets.check_in(boss, ticket["ticket_code"])
    play_today(world)

    def scan(_):
        try:
            tickets.check_in(boss, ticket["ticket_code"])
            return "in"
        except AppError as error:
            return str(error)
    with ThreadPoolExecutor(6) as pool:
        results = list(pool.map(scan, range(6)))
    assert results.count("in") == 1 and sum("already used" in r for r in results) == 5


def test_forged_cancelled_and_foreign_tickets(ticket, boss, bob, alice, world):
    with pytest.raises(AppError, match="not a valid"):
        tickets.check_in(boss, ticket["reference"] + "." + "0" * 32)
    with pytest.raises(AccessDenied):
        tickets.check_in(alice, ticket["ticket_code"])
    auth.set_theatre_admin(boss, "bob@example.com", [make_theatre(boss, "Elsewhere")])
    with pytest.raises(AccessDenied):
        tickets.check_in(bob, ticket["ticket_code"])
    booking.request_cancellation(ticket["detail_id"], alice["user_id"])
    with pytest.raises(AppError, match="not active"):
        tickets.check_in(boss, ticket["ticket_code"])


# --- the five mandatory assessment features ----------------------------------
def test_mandatory_features(boss):
    assert analytics.total_tickets_sold() == 0 and analytics.most_booked_movie() is None
    for row in (("Asha", "Film A", 2), ("Ravi", "Film A", 1), ("Meera", "Film A", 1), ("John", "Film B", 9)):
        catalogue.add_booking_record(boss, row[0], row[1], "2026-02-01", row[2])
    assert len(analytics.booking_records()) == 4
    assert analytics.total_tickets_sold() == 13
    # Film A has more bookings, but Film B has more tickets.
    assert analytics.most_booked_movie() == {"movie_name": "Film B", "tickets": 9}
    assert analytics.movie_ticket_counts() == [{"movie_name": "Film B", "tickets": 9},
                                               {"movie_name": "Film A", "tickets": 4}]
    for bad in (("", "F", "2026-02-01", 1), ("A", "", "2026-02-01", 1), ("A", "F", "tomorrow", 1),
                ("A", "F", "2026-02-01", 0)):
        with pytest.raises(AppError):
            catalogue.add_booking_record(boss, *bad)


def test_summary_uses_real_payments(ticket, world):
    s = analytics.summary([world["theatre"]])
    assert (s["bookings"], s["tickets"], s["top_movie"]) == (1, 2, "Test Film")
    assert s["revenue"] == s["simulated_revenue"] == ticket["total"] / 100
    assert s["payment_success_rate"] == 100 and s["cancellation_rate"] == 0
    assert analytics.occupancy([world["theatre"]])["occupancy"].iloc[0] == pytest.approx(100 * 2 / 120)
    empty = analytics.summary([])
    assert empty["bookings"] == 0 and empty["cancellation_rate"] is None


def test_prices_change_only_after_approval(boss, world, alice):
    execute("UPDATE seats SET is_active=0 WHERE label NOT IN ('E5','E6')")         # two seats left, both sold
    pay(alice, begin(alice, world, ["E5", "E6"]))
    assert analytics.generate_price_suggestions(boss) == 1
    assert analytics.generate_price_suggestions(boss) == 0
    gold = lambda: one("SELECT price FROM show_prices WHERE category='Gold'")["price"]  # noqa: E731
    assert gold() == 20000
    pending = analytics.pending_suggestions([world["theatre"]])[0]
    with pytest.raises(AccessDenied):
        analytics.decide_suggestion(alice, pending["suggestion_id"], True)
    analytics.decide_suggestion(boss, pending["suggestion_id"], True)
    assert gold() == round(200 * (100 + pending["percent"]) / 100) * 100
    with pytest.raises(AppError, match="already decided"):
        analytics.decide_suggestion(boss, pending["suggestion_id"], True)


def test_forecast_refuses_without_history_and_learns_with_it(world, alice):
    result = forecast.forecast([world["theatre"]])
    assert not result["ready"] and "Not enough history" in result["message"]
    # Synthetic history, in the test database only: evening shows sell more.
    seat_ids = list(world["seats"].values())
    for day in range(1, 41):
        for hour, sold in ((11, 5), (20, 40)):
            start = now() - day * 86400 + (hour - 12) * 3600
            show = execute("INSERT INTO shows (movie_id,screen_id,show_date,show_time,starts_at,ends_at,language,format)"
                           " VALUES (?,?,date(?,'unixepoch'),?,?,?,'Kannada','2D')",
                           (world["movie"], world["screen"], start, f"{hour}:00", start, start + 7200))
            detail = execute("INSERT INTO booking_details (reference,user_id,show_id,ticket_subtotal,total,created_at) "
                             "VALUES (?,?,?,1,1,1)", (f"H{show}", alice["user_id"], show))
            execute("INSERT INTO booking_seats SELECT ?,?,seat_id,1,'confirmed' FROM seats WHERE seat_id<=? ",
                    (detail, show, seat_ids[sold - 1]))
    result = forecast.forecast([world["theatre"]])
    assert result["ready"] and result["error"] < result["baseline"] and len(result["shows"]) == 1


# --- the whole journey -------------------------------------------------------
def test_customer_journey(world, boss):
    user = auth.register("Journey Kumar", "journey@example.com", "9000000077", "password-77")
    user = auth.login("journey@example.com", "password-77")
    day = catalogue.movie_shows(world["movie"], "Bengaluru")[0]
    show = day["theatres"][0]["shows"][0]
    assert show["show_id"] == world["show"] and show["available"] == 120
    booking.recommend_seats(show["show_id"], user["user_id"], 2)
    food = booking.list_food()[0]["item_id"]
    order = begin(user, world, [s["label"] for s in booking.seat_map(world["show"], user["user_id"])
                                if s["status"] == "selected"], {food: 1}, "CINE10")
    pay(user, order)
    mine = booking.customer_bookings(user["user_id"])
    assert [b["status"] for b in mine] == ["confirmed"]
    assert tickets.ticket_pdf(booking.get_detail(mine[0]["detail_id"], user["user_id"]))
    play_today(world)
    assert tickets.check_in(boss, mine[0]["ticket_code"])["customer_name"] == "Journey Kumar"
    assert catalogue.movie_shows(world["movie"], "Bengaluru")[0]["theatres"][0]["shows"][0]["available"] == 118
