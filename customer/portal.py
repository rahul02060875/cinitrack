"""Customer portal controller.

Each browser event reruns the script. run() then:
  1. handles the event once (its id is remembered),
  2. builds fresh data for the current page,
  3. hands everything to the component.
"""
import base64
import logging
import uuid

import streamlit as st

import config
from components import cinetrack_ui
from customer import pages
from database import now
from services import auth, booking, catalogue, gateways, location, payments, ratelimit, tickets, tmdb
from services.errors import AppError

log = logging.getLogger("cinetrack.portal")
SHAREABLE = {"home": None, "movies": None, "theatres": None, "movie": "id", "tmdb": "id", "seats": "show"}


def init_state():
    state = st.session_state
    if "page" in state:
        return state
    state.update(page="home", params={}, city="Bengaluru", location=None, handled=None, toast=None, command=None,
                 carts={}, payment=None, form_error="", reset_email="", after_login=None, token=None, user=None,
                 last_url=None)
    _open_link(state)
    return state


# --- addresses -------------------------------------------------------------
def _open_link(state):
    """Open the page named in the URL, e.g. ?page=movie&id=3."""
    query = st.query_params
    page = query.get("page", "home")
    state.last_url = query.to_dict()
    if page == "admin":                      # app.py lets only theatre owners and Super Admins in
        state.page, state.params = "admin", {}
        return
    if page not in SHAREABLE:
        page = "home"
    key = SHAREABLE[page]
    value = query.get(key, "") if key else ""
    if key and not value.isdigit():
        page, key = "home", None
    state.page, state.params = page, ({key: int(value)} if key else {})


def _write_link(state):
    """Show the page in the URL. Private pages (payment, tickets) use the plain
    address, so reloading never reopens a seat hall that is already booked."""
    key = SHAREABLE.get(state.page)
    url = {"page": state.page} if state.page in SHAREABLE and state.page != "home" else {}
    if key:
        url[key] = str(state.params[key])
    if url != st.query_params.to_dict():
        st.query_params.from_dict(url)
    state.last_url = url


# --- helpers used by the actions -------------------------------------------
def _toast(state, text, kind="info"):
    state.toast = {"id": uuid.uuid4().hex, "text": text, "kind": kind}


def _command(state, kind, **values):
    """Ask the browser to do something once (download, open checkout...)."""
    state.command = {"id": uuid.uuid4().hex, "kind": kind, **values}


def _goto(state, page, **params):
    state.page, state.params, state.form_error = page, params, ""


def _member(state):
    if not state.user:
        state.after_login = (state.page, state.params)
        _goto(state, "login")
        raise AppError("Log in to continue.")
    return state.user


# --- actions sent by the browser -------------------------------------------
def _nav(state, data):
    page, params = data.get("page"), data.get("params") or {}
    if page not in pages.PAGES or not isinstance(params, dict):
        return
    clean = {k: v for k, v in params.items() if isinstance(v, (str, int, list)) and len(str(v)) <= 300}
    for key in ("id", "show", "detail"):
        if key in clean:
            clean[key] = int(clean[key])
    if page in ACCESS_PAGES and state.page not in ACCESS_PAGES:
        state.after_login = (state.page, state.params)
    if page in pages.LOGIN_REQUIRED and not state.user:
        state.after_login = (page, clean)
        page, clean = "login", {}
    if page == "reset":
        state.reset_email = ""
    _goto(state, page, **clean)


def _start(state, user):
    state.user, state.token = user, auth.start_session(user)
    _command(state, "session", token=state.token, max_age=config.SESSION_HOURS * 3600)


def _signed_in(state, user):
    """One login for everyone. Owners land in their theatre, unless they were in the middle of a booking."""
    _start(state, user)
    page, params = state.after_login or ("home", {})
    state.after_login = None
    if user["role"] in auth.ADMIN_ROLES and page not in ("seats", *pages.LOGIN_REQUIRED):
        return _admin(state, {})
    _goto(state, page, **params)


def _login(state, data):
    _signed_in(state, auth.login(data.get("email"), data.get("password")))


def _register(state, data):
    ratelimit.check("register", limit=60, window_seconds=3600)
    _signed_in(state, auth.register(data.get("full_name"), data.get("email"), data.get("mobile"), data.get("password")))
    _toast(state, "Your account is ready.", "success")


def _open_theatre(state, data):
    """Register a theatre, with an account made on the spot or the one that is signed in already."""
    if not state.user:
        ratelimit.check("register", limit=60, window_seconds=3600)
        _start(state, auth.register(data.get("full_name"), data.get("email"), data.get("mobile"), data.get("password")))
    catalogue.open_theatre(state.user, data)
    state.user, state.after_login = auth.get_user(state.user["user_id"]), None
    state.admin_message = "Your theatre is open. Schedule your first films under Movies and Shows to put seats on sale."
    _admin(state, {})


def _logout(state, data):
    auth.end_session(state.token)
    state.user, state.token, state.payment, state.carts = None, None, None, {}
    _command(state, "session", token="", max_age=0)
    _goto(state, "home")


def _reset_request(state, data):
    auth.request_password_reset(data.get("email"))
    state.reset_email, state.form_error = str(data["email"]).strip().lower(), ""


def _reset_confirm(state, data):
    auth.reset_password(state.reset_email, data.get("code"), data.get("password"))
    state.reset_email = ""
    _goto(state, "login")
    _toast(state, "Password changed. Log in with the new one.", "success")


def _profile(state, data):
    state.user = auth.update_profile(_member(state), data.get("full_name"), data.get("mobile"))
    _toast(state, "Details saved.", "success")


def _password(state, data):
    user = _member(state)
    auth.change_password(user, data.get("current"), data.get("new"))
    state.token = auth.start_session(user)          # keep this browser signed in
    _command(state, "session", token=state.token, max_age=config.SESSION_HOURS * 3600)
    _toast(state, "Password changed.", "success")


def _city(state, data):
    if data.get("city") in config.CITIES:
        state.city, state.location = data["city"], None


def _locate(state, data):
    point = location.valid_point(data)
    if point:
        state.location, state.city = point, location.nearest_city(point)
        _toast(state, f"Showing theatres near you in {state.city}.")


def _favourite(state, data):
    catalogue.toggle_favourite(_member(state)["user_id"], data.get("kind"), int(data.get("id", 0)))


def _poll(state, data):
    """Nothing to change: the rerun itself refreshes seat availability."""


def _seats(state, data):
    refused = booking.set_locks(int(data["show_id"]), _member(state)["user_id"], data["seat_ids"])
    if refused:
        _toast(state, f"{', '.join(refused)} was just taken by someone else.", "error")


def _recommend(state, data):
    category = data.get("category")
    note = booking.recommend_seats(int(data["show_id"]), _member(state)["user_id"], data["size"], data.get("budget"),
                                   category, accessible=category == "Accessible")
    _toast(state, note + ".", "success")


def _food(state, data):
    show_id = int(data["show_id"])
    food = {str(int(k)): int(v) for k, v in dict(data.get("cart") or {}).items() if int(v) > 0}
    booking.quote(show_id, _member(state)["user_id"], food)          # validates items and quantities
    state.carts.setdefault(show_id, {"food": {}, "offer": None})["food"] = food
    state.payment = None
    _goto(state, "checkout", show=show_id)


def _offer(state, data):
    show_id = state.params["show"]
    cart = state.carts.setdefault(show_id, {"food": {}, "offer": None})
    code = str(data.get("code") or "").strip().upper() or None
    booking.quote(show_id, _member(state)["user_id"], cart["food"], code)
    cart["offer"], state.payment = code, None


def _pay(state, data):
    user, show_id = _member(state), state.params["show"]
    cart = state.carts.get(show_id, {"food": {}, "offer": None})
    detail_id = booking.create_order(show_id, user["user_id"], cart["food"], cart["offer"])
    state.payment = payments.start_payment(detail_id, user)
    _command(state, "pay", **state.payment)


def _finish(state, detail_id):
    state.payment = None
    state.carts.pop(state.params.get("show"), None)
    _goto(state, "confirmation", detail=detail_id)


def _pay_result(state, data):
    _finish(state, payments.verify_and_confirm(data["order_id"], data["payment_id"], data["signature"],
                                               _member(state)["user_id"]))


def _simulate(state, data):
    """Development only: create a simulated payment, then verify it as usual."""
    user = _member(state)
    if gateways.mode() != "simulator" or not state.payment or data.get("order_id") != state.payment["order_id"]:
        raise AppError("The payment simulator is not available.")
    method = data.get("method") if data.get("method") in ("upi", "card", "netbanking", "wallet") else "upi"
    payment_id, signature = gateways.SimulatorGateway().pay(
        state.payment["order_id"], state.payment["amount"], method, bool(data.get("succeed")))
    _finish(state, payments.verify_and_confirm(state.payment["order_id"], payment_id, signature, user["user_id"]))


def _pay_stopped(state, data):
    payments.record_attempt(data["order_id"], _member(state)["user_id"], data.get("status"), data.get("reason", ""))
    _toast(state, "The payment failed. You can try again." if data.get("status") == "failed"
           else "Payment cancelled. Your seats are still held until the timer ends.", "error")


def _reconcile(state, data):
    user = _member(state)
    detail_id = payments.reconcile(state.payment["order_id"], user["user_id"]) if state.payment else None
    if detail_id:
        _finish(state, detail_id)
    else:
        _toast(state, "No completed payment was found for this order.")


def _ticket(state, data):
    detail = booking.get_detail(int(data["detail_id"]), _member(state)["user_id"])
    if detail["status"] != "confirmed":
        raise AppError("Only active bookings have a ticket.")
    pdf = base64.b64encode(tickets.ticket_pdf(detail)).decode()
    _command(state, "download", data=pdf, mime="application/pdf", name=f"CineTrack-{detail['reference']}.pdf")


def _cancel(state, data):
    booking.request_cancellation(int(data["detail_id"]), _member(state)["user_id"], data.get("reason", ""))
    _toast(state, "Cancellation requested. The theatre will review it.", "success")


def _admin(state, data):
    auth.require_admin(state.user)
    state.page, state.params = "admin", {}


ACTIONS = {
    "nav": _nav, "login": _login, "register": _register, "open_theatre": _open_theatre, "logout": _logout, "reset_request": _reset_request,
    "reset_confirm": _reset_confirm, "profile": _profile, "password": _password, "city": _city, "locate": _locate,
    "favourite": _favourite, "poll": _poll, "seats": _seats, "recommend": _recommend, "food": _food, "offer": _offer,
    "pay": _pay, "pay_result": _pay_result, "simulate": _simulate, "pay_stopped": _pay_stopped,
    "reconcile": _reconcile, "ticket": _ticket, "cancel": _cancel, "admin": _admin}
FORM_ACTIONS = {"login", "register", "open_theatre", "reset_request", "reset_confirm"}
ACCESS_PAGES = ("login", "register", "partner", "reset")


def _handle(state, event):
    action, data = event.get("action"), event.get("payload")
    if action not in ACTIONS or not isinstance(data, dict):
        return
    try:
        ACTIONS[action](state, data)
    except AppError as error:
        if action in FORM_ACTIONS:
            state.form_error = str(error)
        else:
            _toast(state, str(error), "error")
    except (KeyError, TypeError, ValueError):
        log.warning("Ignored a malformed %s event", action)
        _toast(state, "That did not work. Please try again.", "error")


def _page_data(state):
    """Data for the current page, stepping back to a safe page if it is gone."""
    if state.page in pages.LOGIN_REQUIRED and not state.user:
        state.after_login = (state.page, state.params)
        _goto(state, "login")
    try:
        return pages.build(state.page, state.params, state)
    except AppError as error:
        _toast(state, str(error), "error")
        if state.page in ("food", "checkout"):
            _goto(state, "seats", show=state.params["show"])
            return _page_data(state)
    except (KeyError, TypeError, ValueError):
        pass
    _goto(state, "home")
    return pages.build("home", {}, state)


def run(state):
    # Browser back/forward changes the URL without an event from the component.
    if st.query_params.to_dict() != state.last_url:
        _open_link(state)
    data = _page_data(state)
    _write_link(state)
    user = state.user
    event = cinetrack_ui.render({
        "page": state.page, "params": state.params, "data": data, "ack": state.handled, "now": now(),
        "user": user and {**{k: user[k] for k in ("full_name", "email", "mobile")},
                          "role": user["role"], "role_name": auth.ROLE_NAMES[user["role"]]},
        "city": state.city, "cities": list(config.CITIES), "location": state.location,
        "toast": state.toast, "command": state.command,
        "config": {"languages": config.LANGUAGES, "payment_mode": gateways.mode(), "tmdb": tmdb.enabled(),
                   "max_seats": config.MAX_SEATS_PER_BOOKING, "email_reset": auth.email_enabled()}})
    if event and event.get("id") != state.handled:
        state.handled = event.get("id")
        _handle(state, event)
        st.rerun()
