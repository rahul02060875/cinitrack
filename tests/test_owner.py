"""Theatre owners: login, the five record features for their own theatre, and box office."""
import json
from datetime import timedelta

import pytest

import config
from conftest import PASSWORD, PRICES, begin, make_theatre, pay
from database import execute, now, one, query
from models import forecast
from services import analytics, auth, booking, catalogue, payments, sample, seed, tmdb
from services.errors import AccessDenied, AppError


@pytest.fixture
def owner(boss, bob, world):
    auth.set_theatre_admin(boss, "bob@example.com", [world["theatre"]])
    return auth.get_user(bob["user_id"])


def test_one_login_for_customers_and_owners(owner, alice):
    assert auth.login("bob@example.com", PASSWORD)["role"] == "theatre_admin"
    assert auth.login("alice@example.com", PASSWORD)["role"] == "customer"
    with pytest.raises(AppError, match="incorrect"):
        auth.login("bob@example.com", "wrong-password")
    with pytest.raises(AccessDenied):                           # the login is shared, the console is not
        auth.require_admin(auth.login("alice@example.com", PASSWORD))


HALL = {"name": "Navrang Talkies", "locality": "Rajajinagar", "city": "Bengaluru", "address": "Dr Rajkumar Road", "rows": "8", "per_row": "10"}


def test_a_customer_can_open_a_theatre(alice, bob, world):
    theatre_id = catalogue.open_theatre(alice, HALL)
    alice = auth.get_user(alice["user_id"])
    assert alice["role"] == "theatre_admin" and auth.managed_theatre_ids(alice) == [theatre_id]
    screen = catalogue.screens_of(theatre_id)[0]
    assert (screen["row_count"], screen["seats_per_row"]) == (8, 10)
    with pytest.raises(AccessDenied):                           # and nobody else's theatre
        auth.require_theatre(alice, world["theatre"])
    assert catalogue.add_show(alice, world["movie"], screen["screen_id"], world["day"], "18:00", "Kannada", "2D", PRICES)
    for bad in ({**HALL, "name": ""}, {**HALL, "city": "Atlantis"}, {**HALL, "rows": "900"}):
        with pytest.raises(AppError):
            catalogue.open_theatre(bob, bad)
    assert auth.get_user(bob["user_id"])["role"] == "customer"      # a refused form changes nothing


def test_schedule_a_run_of_shows(owner, alice, world):
    first = catalogue.today()
    days = [(first + timedelta(days=n)).isoformat() for n in (1, 2, 3)]
    made, missed = catalogue.add_run(owner, world["movie"], world["screen"], days, ["10:00", "18:00"], "Kannada", "2D", PRICES)
    assert made == 5 and len(missed) == 1                       # the show of `world` already uses one of the slots
    assert len(catalogue.admin_shows([world["theatre"]])) == 6
    with pytest.raises(AccessDenied):
        catalogue.add_run(alice, world["movie"], world["screen"], days, ["22:00"], "Kannada", "2D", PRICES)


def test_an_offer_works_only_in_its_theatre(boss, owner, alice, world):
    code = catalogue.add_offer(owner, world["theatre"], "bob25", "Bob's treat", 25, 5000, 2)
    offer = next(o for o in booking.list_offers(city="Bengaluru") if o["code"] == code)
    assert offer["description"] == "25% off tickets at Test Hall when you book 2 or more, up to ₹50."
    assert code not in [o["code"] for o in booking.list_offers(city="Chennai")]
    pay(alice, begin(alice, world, ["A1", "A2"], offer="BOB25"))
    used = next(o for o in catalogue.managed_offers(owner, [world["theatre"]]) if o["code"] == code)
    assert (used["uses"], used["given"]) == (1, 5000)           # 25% of 200 rupees, at most 50

    other = make_theatre(boss, "Rival Hall")
    catalogue.add_offer(boss, other, "RIVAL50", "Rival treat", 50, 5000, 1)
    booking.set_locks(world["show"], alice["user_id"], [world["seats"]["B1"]])
    with pytest.raises(AppError, match="only for Rival Hall"):
        booking.quote(world["show"], alice["user_id"], None, "RIVAL50")
    for theatre in (other, None):                               # not for a rival, nor for the whole chain
        with pytest.raises(AccessDenied):
            catalogue.add_offer(owner, theatre, "SNEAKY10", "Sneaky", 10, 5000, 1)
    with pytest.raises(AccessDenied):
        catalogue.set_offer_active(owner, "RIVAL50", False)
    with pytest.raises(AppError, match="already used"):
        catalogue.add_offer(owner, world["theatre"], "BOB25", "Again", 10, 5000, 1)
    catalogue.set_offer_active(owner, code, False)
    assert code not in [o["code"] for o in booking.list_offers(city="Bengaluru")]


def test_a_booking_reaches_the_dashboard(owner, alice, world):
    mine = [world["theatre"]]
    before = analytics.pulse(mine)
    booking.set_locks(world["show"], alice["user_id"], [world["seats"]["C3"], world["seats"]["C4"]])
    assert analytics.choosing_now(mine) == {"people": 1, "seats": 2}
    pay(alice, begin(alice, world, ["C3", "C4"]))
    assert analytics.pulse(mine) != before
    newest = analytics.latest_sales(mine, 1)[0]
    assert (newest["customer_name"], newest["ticket_count"], newest["seat_labels"]) == ("Alice Rao", 2, "C3, C4")
    door = {s["label"]: s["customer"] for s in analytics.door_list(owner, world["show"]) if s["reference"]}
    assert door == {"C3": "Alice Rao", "C4": "Alice Rao"}
    with pytest.raises(AccessDenied):
        analytics.door_list(alice, world["show"])


def test_owner_records_stay_in_their_theatre(boss, owner, alice, world):
    other = make_theatre(boss, "Rival Hall")
    catalogue.add_booking_record(owner, "Ravi", "Film A", "2026-02-01", 3, world["theatre"])
    catalogue.add_booking_record(owner, "Sita", "Film B", "2026-02-01", 2, world["theatre"])
    catalogue.add_booking_record(boss, "Elsewhere", "Film B", "2026-02-01", 9, other)
    for theatre in (other, None):
        with pytest.raises(AppError):
            catalogue.add_booking_record(owner, "Ravi", "Film A", "2026-02-01", 1, theatre)
    with pytest.raises(AccessDenied):
        catalogue.add_booking_record(alice, "Ravi", "Film A", "2026-02-01", 1, world["theatre"])
    mine = auth.managed_theatre_ids(owner)
    assert [r["customer_name"] for r in analytics.booking_records(mine)] == ["Sita", "Ravi"]
    assert set(analytics.booking_records(mine)[0]) == {"booking_id", "customer_name", "movie_name", "show_date", "ticket_count"}
    assert analytics.total_tickets_sold(mine) == 5
    assert analytics.most_booked_movie(mine) == {"movie_name": "Film A", "tickets": 3}
    assert analytics.movie_ticket_counts(mine) == [{"movie_name": "Film A", "tickets": 3}, {"movie_name": "Film B", "tickets": 2}]
    # The whole mandatory table still counts everything.
    assert analytics.total_tickets_sold() == 14 and analytics.most_booked_movie()["movie_name"] == "Film B"


def test_box_office_adds_online_and_counter_sales(owner, alice, world):
    order = begin(alice, world, ["A1", "A2"], offer="CINE10")
    pay(alice, order)
    detail = booking.get_detail(order["detail_id"])
    paid = detail["ticket_subtotal"] - detail["discount"]
    execute("UPDATE theatres SET counter_price=15000 WHERE theatre_id=?", (world["theatre"],))
    catalogue.add_booking_record(owner, "Ravi", "Test Film", world["day"], 3, world["theatre"])
    catalogue.add_booking_record(owner, " ravi ", "Test Film", world["day"], 1, world["theatre"])       # same customer
    execute("UPDATE theatres SET counter_price=99900 WHERE theatre_id=?", (world["theatre"],))          # later price change
    assert analytics.box_office([world["theatre"]]) == [
        {"movie_name": "Test Film", "customers": 2, "tickets": 6, "online": paid, "counter": 60000, "collection": paid + 60000}]
    assert analytics.box_office([world["theatre"]], since=now() + 60) == []      # nothing was sold after this moment
    assert paid == 2 * PRICES["Silver"] - detail["discount"] and detail["discount"] > 0 and analytics.box_office([]) == []


def test_box_office_leaves_out_cancelled_bookings(owner, alice, world):
    order = begin(alice, world, ["A1"])
    pay(alice, order)
    booking.request_cancellation(order["detail_id"], alice["user_id"])
    assert analytics.box_office([world["theatre"]])[0]["tickets"] == 1
    payments.decide_cancellation(owner, order["detail_id"], True)
    assert analytics.box_office([world["theatre"]]) == []
    assert analytics.total_tickets_sold([world["theatre"]]) == 1       # the record itself is kept


# --- starting data ----------------------------------------------------------
@pytest.fixture
def seeded(monkeypatch):
    for name, value in (("DEMO_DATA", True), ("DEMO_CUSTOMER_EMAIL", "guest@cinetrack.local"), ("DEMO_CUSTOMER_PASSWORD", PASSWORD),
                        ("DEMO_OWNER_EMAIL", "owner@cinetrack.local"), ("DEMO_OWNER_PASSWORD", PASSWORD), ("SUPERADMIN_EMAIL", "")):
        monkeypatch.setattr(config, name, value)
    seed.initialise()


def test_seed_is_repeatable_and_keeps_edits(seeded):
    before = [one(f"SELECT COUNT(*) AS n FROM {t}")["n"] for t in ("movies", "theatres", "shows", "users", "theatre_admins")]
    execute("UPDATE movies SET overview='Edited', is_active=0 WHERE title='Kranti'")
    seed.initialise()
    assert before == [one(f"SELECT COUNT(*) AS n FROM {t}")["n"] for t in ("movies", "theatres", "shows", "users", "theatre_admins")]
    assert one("SELECT overview, is_active FROM movies WHERE title='Kranti'") == {"overview": "Edited", "is_active": 0}


def test_seeded_programme(seeded):
    shown = {r["title"] for r in query("SELECT DISTINCT title FROM shows JOIN movies USING (movie_id)")}
    assert {"Avengers: Doomsday", "King", "The Devil"} <= shown
    assert not shown & {"Love & War", "Varanasi"}                       # not released, so not on sale
    per_day = query("SELECT COUNT(*) AS n FROM shows GROUP BY screen_id, show_date")
    assert {r["n"] for r in per_day} == {len(seed.TIMES)}                 # even the longest film fits every slot
    assert len([m for m in catalogue.list_movies() if config.SPOTLIGHT in m["cast"]]) >= 5
    look = json.loads(one("SELECT art FROM movies WHERE title='Ramayana'")["art"])["look"]
    assert (look["actor"], look["role"]) == ("Yash", "Ravana") and (config.FRONTEND_DIR / look["wide"]["url"]).is_file()


def test_demo_accounts(seeded):
    assert auth.login("guest@cinetrack.local", PASSWORD)["role"] == "customer"
    owner = auth.login("owner@cinetrack.local", PASSWORD)
    # The demo owner runs every sample theatre, so a booking at any of them reaches their dashboard.
    assert len(catalogue.managed_theatres(owner)) == one("SELECT COUNT(*) AS n FROM theatres WHERE is_sample=1")["n"] > 1
    menu = query("SELECT image FROM food_items")
    assert menu and all((config.FRONTEND_DIR / item["image"]).is_file() for item in menu)


def test_sample_sales_reach_customers_and_leave_again(seeded):
    guest, owner = auth.login("guest@cinetrack.local", PASSWORD), auth.login("owner@cinetrack.local", PASSWORD)
    show = one("SELECT show_id FROM shows WHERE show_date=? ORDER BY show_id", (catalogue.next_days(2)[1],))["show_id"]
    hall = one("SELECT theatre_id FROM shows JOIN screens USING (screen_id) WHERE show_id=?", (show,))["theatre_id"]
    seat = [s for s in booking.seat_map(show) if s["label"] == "F6"][0]
    booking.set_locks(show, guest["user_id"], [seat["id"]])
    pay(guest, payments.start_payment(booking.create_order(show, guest["user_id"]), guest))
    tables = ("bookings", "booking_details", "booking_seats", "payments", "counter_sales", "users", "shows", "offers")
    before = [one(f"SELECT COUNT(*) AS n FROM {t}")["n"] for t in tables]
    learned = forecast.forecast([hall])

    with pytest.raises(AccessDenied):
        sample.load(guest, [hall])
    made = sample.load(owner, [hall])
    assert made > 100 and sample.count([hall]) == made
    with pytest.raises(AppError, match="already loaded"):
        sample.load(owner, [hall])
    # Customers see sample seats as booked, fewer seats left, a labelled trend and a working offer.
    assert sum(s["status"] == "booked" for s in booking.seat_map(show)) > 1 and booking.has_samples(show)
    assert any(m["sold_week"] and m["sold_samples"] for m in catalogue.list_movies())
    offer = next(o for o in booking.list_offers(theatre_id=hall) if o["is_demo"])
    assert offer["theatre"] in offer["description"]
    assert one("SELECT COUNT(*) AS n FROM booking_details WHERE total<>ticket_subtotal+food_subtotal+convenience_fee+tax-discount")["n"] == 0
    assert all(r["customer_name"].endswith("(sample)") for r in query("SELECT customer_name FROM booking_sales WHERE is_demo=1"))
    # A forecast never learns from them.
    assert forecast.forecast([hall])["message"] == learned["message"]

    assert sample.remove(owner, [hall]) == made
    assert [one(f"SELECT COUNT(*) AS n FROM {t}")["n"] for t in tables] == before
    assert query("PRAGMA foreign_key_check") == [] and not booking.has_samples(show)

    # An offer that a real customer used stays on their receipt, switched off until the samples come back.
    sample.load(owner, [hall])
    seat = next(s for s in booking.seat_map(show) if s["status"] == "available" and s["price"])
    code = next(o["code"] for o in booking.list_offers(theatre_id=hall) if o["is_demo"])
    execute("UPDATE offers SET min_tickets=1 WHERE code=?", (code,))
    booking.set_locks(show, guest["user_id"], [seat["id"]])
    pay(guest, payments.start_payment(booking.create_order(show, guest["user_id"], None, code), guest))
    sample.remove(owner, [hall])
    assert one("SELECT is_active FROM offers WHERE code=?", (code,)) == {"is_active": 0}
    sample.load(owner, [hall])
    assert code in [o["code"] for o in booking.list_offers(theatre_id=hall)]


def test_tmdb_gives_seeded_films_their_official_poster(seeded, monkeypatch):
    def reply(url, params, timeout, headers):
        class Reply:
            def raise_for_status(self): pass
            def json(self):
                if "genre" in url:
                    return {"genres": []}
                hits = [{"id": 7, "title": "King", "original_language": "en", "release_date": "2026-01-01", "poster_path": "/no.jpg"},
                        {"id": 8, "title": "King", "original_language": "hi", "release_date": "2026-12-24", "poster_path": "/yes.jpg",
                         "vote_average": 8.1}]
                return {"results": hits if params["query"] == "King" else []}
        return Reply()
    assert tmdb.dress_catalogue() == 0                                  # no token: nothing happens
    monkeypatch.setattr(config, "TMDB_ACCESS_TOKEN", "token")
    monkeypatch.setattr(tmdb.requests, "get", reply)
    assert tmdb.dress_catalogue() == 1 and tmdb.dress_catalogue() == 0
    king = one("SELECT tmdb_id, poster, backdrop, tmdb_rating FROM movies WHERE title='King'")
    assert king["tmdb_id"] == 8 and king["poster"].endswith("/yes.jpg") and "ytimg" in king["backdrop"]
