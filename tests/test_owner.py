"""Theatre owners: login, the five record features for their own theatre, and box office."""
import json

import pytest

import config
from conftest import PASSWORD, PRICES, begin, make_theatre, pay
from database import execute, one, query
from services import analytics, auth, booking, catalogue, payments, seed, tmdb
from services.errors import AccessDenied, AppError


@pytest.fixture
def owner(boss, bob, world):
    auth.set_theatre_admin(boss, "bob@example.com", [world["theatre"]])
    return auth.get_user(bob["user_id"])


def test_role_login(owner, alice):
    assert auth.login("bob@example.com", PASSWORD, as_owner=True)["role"] == "theatre_admin"
    with pytest.raises(AppError, match="customer account"):
        auth.login("alice@example.com", PASSWORD, as_owner=True)
    with pytest.raises(AppError, match="incorrect"):            # a wrong password never reveals the role
        auth.login("alice@example.com", "wrong-password", as_owner=True)
    assert auth.login("bob@example.com", PASSWORD)["user_id"] == owner["user_id"]     # owners can also book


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
    assert paid == 2 * PRICES["Silver"] - detail["discount"] and detail["discount"] > 0
    assert analytics.customer_count([world["theatre"]]) == 2 and analytics.box_office([]) == []


def test_box_office_leaves_out_cancelled_bookings(owner, alice, world):
    order = begin(alice, world, ["A1"])
    pay(alice, order)
    booking.request_cancellation(order["detail_id"], alice["user_id"])
    assert analytics.box_office([world["theatre"]])[0]["tickets"] == 1
    payments.decide_cancellation(owner, order["detail_id"], True)
    assert analytics.box_office([world["theatre"]]) == [] and analytics.customer_count([world["theatre"]]) == 0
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
    owner = auth.login("owner@cinetrack.local", PASSWORD, as_owner=True)
    assert [t["name"] for t in catalogue.managed_theatres(owner)] == ["CineTrack Indiranagar"]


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
