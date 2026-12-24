"""Registration, login, sessions, profiles and role checks."""
import hashlib
import re
import secrets
import smtplib
import sqlite3
from email.message import EmailMessage

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

import config
from database import now, one, query, transaction
from services import audit, ratelimit
from services.errors import AccessDenied, AppError

_hasher = PasswordHasher()                 # Argon2id with library defaults
_DUMMY_HASH = _hasher.hash("not-a-real-password")
_USER_SQL = ("SELECT u.user_id, u.full_name, u.email, u.mobile, u.is_active, r.name AS role "
             "FROM users u JOIN user_roles r USING (role_id) ")
ADMIN_ROLES = ("theatre_admin", "super_admin")
ROLE_NAMES = {"customer": "Customer", "theatre_admin": "Theatre Owner", "super_admin": "Super Admin"}


# --- validation ------------------------------------------------------------
def _clean_name(value):
    name = " ".join(str(value or "").split())
    if not 2 <= len(name) <= 80 or re.search(r"[<>{}]", name):
        raise AppError("Enter your full name (2 to 80 characters).")
    return name


def _clean_email(value):
    email = str(value or "").strip().lower()
    if len(email) > 254 or not re.fullmatch(r"[^@\s<>\"']+@[^@\s<>\"']+\.[a-z]{2,}", email):
        raise AppError("Enter a valid email address.")
    return email


def _clean_mobile(value):
    digits = re.sub(r"[\s-]", "", str(value or ""))
    match = re.fullmatch(r"(?:\+?91|0)?([6-9]\d{9})", digits)
    if not match:
        raise AppError("Enter a valid 10-digit Indian mobile number.")
    return match.group(1)


def _clean_password(value):
    password = str(value or "")
    if len(password) < config.MIN_PASSWORD_LENGTH:
        raise AppError(f"Use a password of at least {config.MIN_PASSWORD_LENGTH} characters.")
    if len(password) > 128:
        raise AppError("Use a password of at most 128 characters.")
    return password


def _verify(password_hash, password):
    try:
        return _hasher.verify(password_hash, str(password or ""))
    except (VerificationError, InvalidHashError):
        return False


# --- accounts --------------------------------------------------------------
def register(full_name, email, mobile, password, role="customer"):
    values = (_clean_name(full_name), _clean_email(email), _clean_mobile(mobile),
              _hasher.hash(_clean_password(password)), now(), role)
    try:
        with transaction() as db:
            user_id = db.execute(
                "INSERT INTO users (full_name,email,mobile,password_hash,created_at,role_id) "
                "SELECT ?,?,?,?,?,role_id FROM user_roles WHERE name=?", values).lastrowid
    except sqlite3.IntegrityError:
        raise AppError("An account with this email already exists. Log in instead.") from None
    return get_user(user_id)


def login(email, password, as_owner=False):
    """Check a password. `as_owner` is the Theatre Owner tab of the login page."""
    email = str(email or "").strip().lower()
    key = f"login:{email[:254]}"
    ratelimit.check(key, limit=5, window_seconds=900)
    row = one("SELECT user_id, password_hash, is_active FROM users WHERE email=?", (email,))
    # Verify against a dummy hash for unknown emails so timing reveals nothing.
    valid = _verify(row["password_hash"] if row else _DUMMY_HASH, password)
    if not (row and valid and row["is_active"]):
        raise AppError("Email or password is incorrect.")
    ratelimit.clear(key)
    user = get_user(row["user_id"])
    if as_owner and user["role"] not in ADMIN_ROLES:
        raise AppError("This is a customer account. Use the Customer tab to log in.")
    return user


def get_user(user_id):
    return one(_USER_SQL + "WHERE u.user_id=?", (user_id,))


def update_profile(user, full_name, mobile):
    with transaction() as db:
        db.execute("UPDATE users SET full_name=?, mobile=? WHERE user_id=?",
                   (_clean_name(full_name), _clean_mobile(mobile), user["user_id"]))
    return get_user(user["user_id"])


def change_password(user, current, new):
    ratelimit.check(f"password:{user['user_id']}", limit=5, window_seconds=900)
    row = one("SELECT password_hash FROM users WHERE user_id=?", (user["user_id"],))
    if not _verify(row["password_hash"], current):
        raise AppError("Your current password is incorrect.")
    _set_password(user["user_id"], new)


def _set_password(user_id, password):
    hashed = _hasher.hash(_clean_password(password))
    with transaction() as db:
        db.execute("UPDATE users SET password_hash=? WHERE user_id=?", (hashed, user_id))
        db.execute("DELETE FROM user_sessions WHERE user_id=?", (user_id,))   # sign out everywhere
        db.execute("DELETE FROM password_resets WHERE user_id=?", (user_id,))


# --- browser sessions ------------------------------------------------------
def _hash_token(token):
    return hashlib.sha256(str(token).encode()).hexdigest()


def start_session(user):
    token = secrets.token_urlsafe(32)
    with transaction() as db:
        db.execute("DELETE FROM user_sessions WHERE expires_at < ?", (now(),))
        db.execute("INSERT INTO user_sessions VALUES (?,?,?)",
                   (_hash_token(token), user["user_id"], now() + config.SESSION_HOURS * 3600))
    return token


def resume_session(token):
    """The user for a browser token, or None. Role is re-read on every call."""
    if not token:
        return None
    return one(_USER_SQL + "JOIN user_sessions s USING (user_id) "
               "WHERE s.token_hash=? AND s.expires_at>? AND u.is_active=1",
               (_hash_token(token), now()))


def end_session(token):
    if token:
        with transaction() as db:
            db.execute("DELETE FROM user_sessions WHERE token_hash=?", (_hash_token(token),))


# --- password reset by email -----------------------------------------------
def email_enabled():
    return bool(config.SMTP_HOST and config.SMTP_FROM)


def request_password_reset(email):
    """Email a six-digit code. Never reveals whether the account exists."""
    if not email_enabled():
        raise AppError("Password reset by email is not configured on this server.")
    email = _clean_email(email)
    ratelimit.check(f"reset:{email}", limit=3, window_seconds=3600)
    row = one("SELECT user_id FROM users WHERE email=? AND is_active=1", (email,))
    if not row:
        return
    code = f"{secrets.randbelow(10**6):06d}"
    with transaction() as db:
        db.execute("INSERT OR REPLACE INTO password_resets VALUES (?,?,?)",
                   (row["user_id"], _hasher.hash(code), now() + 900))
    message = EmailMessage()
    message["Subject"] = "Your CineTrack 3D reset code"
    message["From"], message["To"] = config.SMTP_FROM, email
    message.set_content(f"Your password reset code is {code}. It expires in 15 minutes.\n"
                        "If you did not ask for it, ignore this email.")
    try:
        with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=15) as server:
            server.starttls()
            if config.SMTP_USER:
                server.login(config.SMTP_USER, config.SMTP_PASSWORD)
            server.send_message(message)
    except (OSError, smtplib.SMTPException):
        raise AppError("The reset email could not be sent. Try again later.") from None


def reset_password(email, code, new_password):
    email = _clean_email(email)
    ratelimit.check(f"resetcode:{email}", limit=5, window_seconds=900)
    row = one("SELECT u.user_id, p.code_hash FROM users u JOIN password_resets p USING (user_id) "
              "WHERE u.email=? AND p.expires_at>?", (email, now()))
    if not row or not _verify(row["code_hash"], str(code).strip()):
        raise AppError("That code is incorrect or has expired.")
    _set_password(row["user_id"], new_password)


# --- authorisation ---------------------------------------------------------
def require_admin(user):
    """Re-read the role from the database: never trust the caller's copy."""
    fresh = get_user(user["user_id"]) if user else None
    if not fresh or not fresh["is_active"] or fresh["role"] not in ADMIN_ROLES:
        raise AccessDenied("Administrator access is required.")
    return fresh


def require_super_admin(user):
    fresh = require_admin(user)
    if fresh["role"] != "super_admin":
        raise AccessDenied("Super Admin access is required.")
    return fresh


def managed_theatre_ids(user):
    """Theatres this administrator may manage."""
    fresh = require_admin(user)
    if fresh["role"] == "super_admin":
        return [r["theatre_id"] for r in query("SELECT theatre_id FROM theatres")]
    return [r["theatre_id"] for r in
            query("SELECT theatre_id FROM theatre_admins WHERE user_id=?", (fresh["user_id"],))]


def require_theatre(user, theatre_id):
    if theatre_id not in managed_theatre_ids(user):
        raise AccessDenied("You do not manage this theatre.")
    return user


def list_admins(actor):
    require_super_admin(actor)
    return query(
        "SELECT u.user_id, u.full_name, u.email, r.name AS role, u.is_active, "
        "COALESCE(GROUP_CONCAT(t.name, ', '), '') AS theatres "
        "FROM users u JOIN user_roles r USING (role_id) "
        "LEFT JOIN theatre_admins ta USING (user_id) LEFT JOIN theatres t USING (theatre_id) "
        "WHERE r.name <> 'customer' GROUP BY u.user_id ORDER BY u.full_name")


def set_theatre_admin(actor, email, theatre_ids):
    """Make an existing account the Theatre Owner of exactly these theatres."""
    actor = require_super_admin(actor)
    row = one(_USER_SQL + "WHERE u.email=?", (_clean_email(email),))
    if not row:
        raise AppError("No account uses that email. Ask them to register first.")
    if row["role"] == "super_admin":
        raise AppError("Super Admins already manage every theatre.")
    with transaction() as db:
        role = "theatre_admin" if theatre_ids else "customer"
        db.execute("UPDATE users SET role_id=(SELECT role_id FROM user_roles WHERE name=?) "
                   "WHERE user_id=?", (role, row["user_id"]))
        db.execute("DELETE FROM theatre_admins WHERE user_id=?", (row["user_id"],))
        db.executemany("INSERT INTO theatre_admins VALUES (?,?)",
                       [(row["user_id"], t) for t in theatre_ids])
        audit.record(db, actor, "set_role", "user", row["user_id"], f"{role} {sorted(theatre_ids)}")
