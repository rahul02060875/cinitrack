import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest

import config
from conftest import begin, move_show, pay
from database import execute, one, query
from services import auth, booking, layout, recommend
from services.errors import AppError


def status(world, label, user=None):
    seats = booking.seat_map(world["show"], user and user["user_id"])
    return next(s["status"] for s in seats if s["label"] == label)


def ids(world, *labels):
    return [world["seats"][x] for x in labels]


def test_seat_status_depends_on_who_is_looking(world, alice, bob):
    assert status(world, "E5") == "available"
    booking.set_locks(world["show"], alice["user_id"], ids(world, "E5"))
    assert status(world, "E5", alice) == "selected" and status(world, "E5", bob) == "locked"
    assert booking.set_locks(world["show"], bob["user_id"], ids(world, "E5", "E6")) == ["E5"]
    assert booking.lock_state(world["show"], bob["user_id"])["seat_ids"] == ids(world, "E6")


def test_lock_expires_after_five_minutes(world, alice, bob, monkeypatch):
    start = booking.now()
    booking.set_locks(world["show"], alice["user_id"], ids(world, "E5"))
    assert booking.lock_state(world["show"], alice["user_id"])["expires_at"] - start in (300, 301)
    monkeypatch.setattr(booking, "now", lambda: start + 200)
    booking.set_locks(world["show"], alice["user_id"], ids(world, "E5", "E6"))      # adding does not extend
    assert booking.lock_state(world["show"], alice["user_id"])["expires_at"] - start in (300, 301)
    monkeypatch.setattr(booking, "now", lambda: start + 302)
    assert status(world, "E5", bob) == "available"
    with pytest.raises(AppError, match="expired"):
        booking.quote(world["show"], alice["user_id"])
    assert booking.set_locks(world["show"], bob["user_id"], ids(world, "E5")) == []


def test_invalid_selections_are_refused(world, alice):
    with pytest.raises(AppError, match="up to 10"):
        booking.set_locks(world["show"], alice["user_id"], list(world["seats"].values())[:11])
    with pytest.raises(AppError, match="Invalid"):
        booking.set_locks(world["show"], alice["user_id"], ["1; DROP TABLE seats"])
    assert booking.set_locks(world["show"], alice["user_id"], [999999]) == ["999999"]
    move_show(world, 60)
    with pytest.raises(AppError, match="closed"):
        booking.set_locks(world["show"], alice["user_id"], ids(world, "A5"))


def test_twenty_customers_race_for_one_seat(world):
    users = [auth.register(f"Racer {i}", f"r{i}@example.com", f"90000001{i:02d}", "password-1") for i in range(20)]
    with ThreadPoolExecutor(20) as pool:
        results = list(pool.map(lambda u: booking.set_locks(world["show"], u["user_id"], ids(world, "F6")), users))
    assert results.count([]) == 1 and results.count(["F6"]) == 19


def test_database_itself_blocks_a_double_booking(world, alice, bob):
    pay(alice, begin(alice, world, ["E5"]))
    assert booking.set_locks(world["show"], bob["user_id"], ids(world, "E5")) == ["E5"]
    detail = one("SELECT detail_id FROM booking_details")["detail_id"]
    execute("INSERT INTO booking_details (reference,user_id,show_id,ticket_subtotal,total,created_at) "
            "VALUES ('X',?,?,1,1,1)", (bob["user_id"], world["show"]))
    with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
        execute("INSERT INTO booking_seats VALUES (?,?,?,1,'confirmed')",
                (detail + 1, world["show"], world["seats"]["E5"]))


def test_quote_is_calculated_from_the_database(world, alice):
    booking.set_locks(world["show"], alice["user_id"], ids(world, "B5", "E5"))     # Rs 100 and Rs 200
    cola = one("SELECT item_id FROM food_items WHERE name='Cola'")["item_id"]
    q = booking.quote(world["show"], alice["user_id"], {cola: 2}, "cine10")
    assert (q["ticket_subtotal"], q["food_subtotal"], q["convenience_fee"], q["discount"]) == (30000, 24000, 5000, 3000)
    # 5% of 9000 + 18% of 18000 + 5% of 24000 + 18% of 5000
    assert q["tax"] == 450 + 3240 + 1200 + 900
    assert q["total"] == 30000 + 24000 + 5000 + 5790 - 3000
    for food, offer in (({cola: -1}, None), ({cola: 999}, None), ({12345: 1}, None), ({}, "NOPE"), ({}, "SQUAD15")):
        with pytest.raises(AppError):
            booking.quote(world["show"], alice["user_id"], food, offer)


def test_group_recommendation_is_adjacent_and_central(world, alice):
    booking.recommend_seats(world["show"], alice["user_id"], 4)
    chosen = [s for s in booking.seat_map(world["show"], alice["user_id"]) if s["status"] == "selected"]
    numbers = [s["number"] for s in chosen]
    assert len({s["row"] for s in chosen}) == 1 and numbers == list(range(numbers[0], numbers[0] + 4))
    assert abs(sum(numbers) / 4 - 6.5) <= 1                       # row centre is 6.5
    assert all(s["category"] != "Accessible" for s in chosen)


def test_recommendation_respects_budget_category_and_access(world):
    seats = booking.seat_map(world["show"])
    room = layout.room(10, 12)
    cheap, _ = recommend.best_seats(seats, room, 3, budget=30000)
    assert sum(s["price"] for s in cheap) <= 30000 and len(cheap) == 3
    premium, _ = recommend.best_seats(seats, room, 2, category="Premium")
    assert {s["category"] for s in premium} == {"Premium"}
    accessible, _ = recommend.best_seats(seats, room, 2, accessible=True)
    assert {s["category"] for s in accessible} == {"Accessible"}
    assert recommend.best_seats(seats, room, 2, budget=100)[0] == []


def test_large_group_splits_when_no_row_fits(world):
    seats = booking.seat_map(world["show"])
    chosen, note = recommend.best_seats(seats, layout.room(10, 12), 10)            # widest block is 8 seats
    assert len({s["id"] for s in chosen}) == 10 and "Split" in note


def test_view_scores_prefer_the_middle():
    room = layout.room(10, 12)
    assert layout.view_score(5, 6, room) > layout.view_score(5, 1, room)
    assert layout.view_score(5, 6, room) > layout.view_score(0, 6, room)
    assert layout.view_score(5, 6, room) == layout.view_score(5, 7, room)          # symmetrical


def test_maximum_seats_config():
    assert config.SEAT_LOCK_SECONDS == 300
