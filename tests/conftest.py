"""Every test gets its own temporary database and the local payment simulator."""
import shutil
import sys
from datetime import timedelta
from pathlib import Path

import pytest
from argon2 import PasswordHasher

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import config  # noqa: E402
import database  # noqa: E402
from services import auth, booking, catalogue, gateways, payments, seed  # noqa: E402

PASSWORD = "correct-horse-9"
PRICES = {"Silver": 10000, "Gold": 20000, "Premium": 35000, "Accessible": 10000}


@pytest.fixture(scope="session")
def empty_database(tmp_path_factory):
    """Run the real migrations once; each test starts from a copy."""
    path, original = tmp_path_factory.mktemp("template") / "theatre.db", config.DATABASE_PATH
    config.DATABASE_PATH = path
    database.migrate()
    seed.seed_reference()
    config.DATABASE_PATH = original
    return path


@pytest.fixture(autouse=True)
def fresh_database(tmp_path, monkeypatch, empty_database):
    shutil.copy(empty_database, tmp_path / "theatre.db")
    monkeypatch.setattr(config, "DATABASE_PATH", tmp_path / "theatre.db")
    # Still Argon2id, but cheap: the tests create hundreds of accounts.
    monkeypatch.setattr(auth, "_hasher", PasswordHasher(time_cost=1, memory_cost=1024, parallelism=1))
    monkeypatch.setenv("APP_SECRET", "test-secret")
    for name in ("RAZORPAY_KEY_ID", "RAZORPAY_KEY_SECRET", "TMDB_ACCESS_TOKEN", "SMTP_HOST"):
        monkeypatch.setattr(config, name, "")
    monkeypatch.setattr(config, "ENABLE_PAYMENT_SIMULATOR", True)
    monkeypatch.setattr(config, "RAZORPAY_WEBHOOK_SECRET", "hook-secret")


@pytest.fixture
def boss():
    return auth.register("Boss Admin", "boss@example.com", "9000000001", PASSWORD, "super_admin")


@pytest.fixture
def alice():
    return auth.register("Alice Rao", "alice@example.com", "9000000002", PASSWORD)


@pytest.fixture
def bob():
    return auth.register("Bob Iyer", "bob@example.com", "9000000003", PASSWORD)


def make_theatre(boss, name="Test Hall", city="Bengaluru", lat=12.97, lon=77.60, **extra):
    return catalogue.save_theatre(boss, {"name": name, "address": "1 Main Road", "locality": "Centre", "city": city,
                                         "latitude": lat, "longitude": lon, "amenities": ["Parking"], **extra})


@pytest.fixture
def world(boss):
    """One theatre, one 120-seat screen, one film and one show in two days."""
    theatre_id = make_theatre(boss)
    screen_id = catalogue.add_screen(boss, theatre_id, "Screen 1")
    movie_id = catalogue.save_movie(boss, {"title": "Test Film", "language": "Kannada", "runtime": 120,
                                           "genres": "Drama"})
    day = (catalogue.today() + timedelta(days=2)).isoformat()
    show_id = catalogue.add_show(boss, movie_id, screen_id, day, "18:00", "Kannada", "2D", PRICES)
    seats = {s["label"]: s["id"] for s in booking.seat_map(show_id)}
    return {"theatre": theatre_id, "screen": screen_id, "movie": movie_id, "show": show_id, "day": day, "seats": seats}


def begin(user, world, labels, food=None, offer=None):
    """Lock seats and open a payment. Returns the payment details."""
    refused = booking.set_locks(world["show"], user["user_id"], [world["seats"][x] for x in labels])
    assert refused == []
    detail_id = booking.create_order(world["show"], user["user_id"], food, offer)
    return payments.start_payment(detail_id, user)


def pay(user, order, succeed=True):
    """Complete a payment through the simulator and the real verification code."""
    payment_id, signature = gateways.SimulatorGateway().pay(order["order_id"], order["amount"], "upi", succeed)
    payments.verify_and_confirm(order["order_id"], payment_id, signature, user["user_id"])
    return payment_id, signature


def move_show(world, starts_in):
    """Shift the show so that it starts `starts_in` seconds from now."""
    start = database.now() + starts_in
    database.execute("UPDATE shows SET starts_at=?, ends_at=? WHERE show_id=?", (start, start + 8400, world["show"]))
