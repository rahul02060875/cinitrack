import pytest

import config
from conftest import PASSWORD, make_theatre
from database import execute, one, query
from services import auth, catalogue, payments
from services.errors import AccessDenied, AppError


def test_register_login_and_password_is_hashed(alice):
    assert auth.login("ALICE@example.com", PASSWORD)["user_id"] == alice["user_id"]
    stored = one("SELECT password_hash FROM users WHERE user_id=?", (alice["user_id"],))["password_hash"]
    assert stored.startswith("$argon2id$") and PASSWORD not in stored
    assert alice["role"] == "customer"


@pytest.mark.parametrize("name,email,mobile,password", [
    ("A", "a@example.com", "9000000009", PASSWORD), ("Alice Rao", "not-an-email", "9000000009", PASSWORD),
    ("Alice Rao", "a@example.com", "12345", PASSWORD), ("Alice Rao", "a@example.com", "9000000009", "short77"),
    ("<script>x</script>", "a@example.com", "9000000009", PASSWORD)])
def test_registration_is_validated_on_the_server(name, email, mobile, password):
    with pytest.raises(AppError):
        auth.register(name, email, mobile, password)
    assert query("SELECT * FROM users") == []


def test_duplicate_email_rejected(alice):
    with pytest.raises(AppError, match="already exists"):
        auth.register("Other", "Alice@Example.com", "9000000009", PASSWORD)


def test_login_rate_limit(alice):
    for _ in range(5):
        with pytest.raises(AppError, match="incorrect"):
            auth.login("alice@example.com", "wrong-password")
    with pytest.raises(AppError, match="Too many"):
        auth.login("alice@example.com", PASSWORD)


def test_sql_injection_does_not_log_in(alice):
    with pytest.raises(AppError):
        auth.login("' OR 1=1 --", "' OR 1=1 --")


def test_sessions_store_only_a_hash_and_end(alice):
    token = auth.start_session(alice)
    assert auth.resume_session(token)["user_id"] == alice["user_id"]
    assert token not in str(query("SELECT * FROM user_sessions"))
    auth.end_session(token)
    assert auth.resume_session(token) is None


def test_expired_session_and_password_change_sign_out(alice):
    token = auth.start_session(alice)
    execute("UPDATE user_sessions SET expires_at=1")
    assert auth.resume_session(token) is None
    token = auth.start_session(alice)
    auth.change_password(alice, PASSWORD, "another-pass-1")
    assert auth.resume_session(token) is None
    auth.login("alice@example.com", "another-pass-1")


def test_customer_cannot_use_admin_functions(alice, world):
    forged = {**alice, "role": "super_admin"}           # a lying caller changes nothing
    for user in (alice, forged, None):
        for attempt in (lambda: catalogue.save_movie(user, {"title": "X", "language": "Hindi", "runtime": 90}),
                        lambda: catalogue.add_screen(user, world["theatre"], "Rogue"),
                        lambda: payments.cancel_show(user, world["show"]),
                        lambda: catalogue.set_prices(user, world["show"], {"Gold": 1}),
                        lambda: catalogue.add_booking_record(user, "A", "B", "2026-01-01", 1),
                        lambda: auth.list_admins(user)):
            with pytest.raises(AccessDenied):
                attempt()


def test_theatre_admin_is_limited_to_assigned_theatres(boss, alice, world):
    other = make_theatre(boss, "Other Hall")
    auth.set_theatre_admin(boss, "alice@example.com", [world["theatre"]])
    assert auth.managed_theatre_ids(alice) == [world["theatre"]]
    catalogue.add_screen(alice, world["theatre"], "Screen 2")
    with pytest.raises(AccessDenied):
        catalogue.add_screen(alice, other, "Rogue")
    with pytest.raises(AccessDenied):                   # not somebody else's theatre; a new one of their own is fine
        catalogue.save_theatre(alice, {"name": "New"}, other)
    own = make_theatre(alice, "Second Hall")
    assert auth.managed_theatre_ids(alice) == sorted([world["theatre"], own])
    with pytest.raises(AccessDenied):                   # films are shared by every theatre
        catalogue.save_movie(alice, {"title": "Renamed"}, world["movie"])
    auth.set_theatre_admin(boss, "alice@example.com", [])
    with pytest.raises(AccessDenied):
        auth.managed_theatre_ids(alice)


def test_password_reset_by_email(alice, monkeypatch):
    with pytest.raises(AppError, match="not configured"):
        auth.request_password_reset("alice@example.com")
    sent = []

    class FakeSMTP:
        def __init__(self, *a, **k): pass
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def starttls(self): pass
        def login(self, *a): pass
        def send_message(self, message): sent.append(message.get_content())

    monkeypatch.setattr(config, "SMTP_HOST", "smtp.test")
    monkeypatch.setattr(config, "SMTP_FROM", "no-reply@test.example")
    monkeypatch.setattr(auth.smtplib, "SMTP", FakeSMTP)
    auth.request_password_reset("nobody@example.com")
    assert sent == []
    auth.request_password_reset("alice@example.com")
    code = sent[0].split("code is ")[1][:6]
    with pytest.raises(AppError):
        auth.reset_password("alice@example.com", "000000" if code != "000000" else "111111", "brand-new-pass")
    auth.reset_password("alice@example.com", code, "brand-new-pass")
    auth.login("alice@example.com", "brand-new-pass")
    with pytest.raises(AppError):
        auth.reset_password("alice@example.com", code, "brand-new-pass2")      # single use
