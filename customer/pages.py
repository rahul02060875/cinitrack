"""Build the data each customer page needs. Read-only."""
import base64
import io

import config
from services import auth, booking, catalogue, layout, location, tickets, tmdb
from services.errors import AppError

LOGIN_REQUIRED = {"food", "checkout", "confirmation", "account"}


def build(page, params, state):
    """Return the data dict for a page. `state` is the customer's session state."""
    return _BUILDERS[page](params, state)


def _favourites(state, kind):
    return catalogue.favourites(state.user["user_id"])[kind] if state.user else []


def _tmdb(kind):
    """TMDB lists are an extra: the page still works if TMDB is down."""
    try:
        return tmdb.discover(kind, catalogue.today().isoformat()) if tmdb.enabled() else []
    except AppError:
        return []


def _without_catalogue(films):
    known = {m["tmdb_id"] for m in catalogue.list_movies() if m["tmdb_id"]}
    return [f for f in films if f["tmdb_id"] not in known]


def _row_views(rows=10, per_row=12, number=7):
    """What a middle seat of each row sees, for the hall that was filmed for the home page (frontend/img/rows)."""
    room = layout.room(rows, per_row)
    views = []
    for r in range(rows):
        x, floor, z = layout.seat_position(r, number, per_row)
        angles = layout.viewing_angles(r, number, room)
        views.append({"label": chr(65 + r), "x": x, "z": z, "eye": floor + room["eye_height"], "distance": angles["distance"],
                      "vertical": angles["vertical"], "score": layout.view_score(r, number, room)})
    return {"room": room, "rows": views}


def _home(params, state):
    films = catalogue.list_movies(state.city)
    now_showing = [m for m in films if m["bookable"]]
    trending_tmdb = _tmdb("trending")
    sold = sorted((m for m in films if m["sold_week"]), key=lambda m: -m["sold_week"])
    if sold:
        trending = {"title": "Trending this week", "films": [
            {**m, "note": f"{m['sold_week']:,} tickets booked" + (", with sample sales" if m["sold_samples"] else "")} for m in sold[:6]]}
    elif trending_tmdb:
        trending = {"title": "Trending on TMDB", "films": [
            {**m, "note": m["language"]} for m in trending_tmdb[:6]]}
    else:       # no bookings yet: say what the ranking really is
        busiest = sorted(now_showing, key=lambda m: -m["show_count"])[:6]
        trending = {"title": f"Most screened in {state.city}", "films": [
            {**m, "note": f"{m['show_count']} shows this week"} for m in busiest]}
    everything = catalogue.list_movies()
    theatres = location.find_theatres(state.city, state.location)
    next_show = next((f["shows"][0]["show_id"] for t in theatres for f in t["films"]), None)
    # The hero opens on what people booked most this week, then follows the catalogue.
    featured = sorted((m for m in now_showing if m["is_featured"] and m["backdrop"]),
                      key=lambda m: (-m["sold_week"], m["movie_id"])) or now_showing[:4]
    season = [m for m in films if config.SPOTLIGHT in m["cast"]]
    return {
        "featured": featured[:6], "now": now_showing, "trending": trending, "shows": catalogue.next_shows(state.city),
        "season": {"star": config.SPOTLIGHT, "films": sorted(season, key=lambda m: m["release_date"] or "", reverse=True)},
        "upcoming": (sorted((m for m in films if m["upcoming"]), key=lambda m: m["release_date"])
                     + _without_catalogue(_tmdb("upcoming")))[:6],
        "languages": [{"name": lang, "count": sum(m["language"] == lang for m in everything)}
                      for lang in config.LANGUAGES],
        "theatres": [{k: t[k] for k in ("theatre_id", "name", "locality", "distance_km", "formats", "min_price", "is_sample")}
                     for t in theatres[:6]],
        "near": "you" if state.location else "the centre",
        "offers": booking.list_offers(city=state.city), "next_show": next_show, "rows": _row_views(), "favourites": _favourites(state, "movie")}


def _movies(params, state):
    groups = []
    if params.get("q") and tmdb.enabled():
        try:
            groups = [{"title": "More from TMDB", "films": _without_catalogue(tmdb.search(params["q"]))}]
        except AppError:
            pass
    elif tmdb.enabled():
        groups = [{"title": "In Indian cinemas now", "films": _without_catalogue(_tmdb("now"))},
                  {"title": "Upcoming releases", "films": _without_catalogue(_tmdb("upcoming"))}]
    return {"films": catalogue.list_movies(state.city), "tmdb": groups, "favourites": _favourites(state, "movie")}


def _movie(params, state):
    film = catalogue.get_movie(params["id"])
    return {"film": film, "days": catalogue.movie_shows(film["movie_id"], state.city),
            "similar": catalogue.similar_movies(film, state.city), "favourites": _favourites(state, "movie")}


def _tmdb_film(params, state):
    return {"film": tmdb.details(params["id"])}


def _theatres(params, state):
    price = params.get("max_price")
    found = location.find_theatres(
        state.city, state.location, str(params.get("search") or "")[:60],
        [a for a in params.get("amenities") or [] if isinstance(a, str)],
        int(price) if str(price or "").isdigit() else None, params.get("language") or None,
        params.get("sort") or "distance")
    return {"theatres": found, "centre": config.CITIES[state.city], "favourites": _favourites(state, "theatre")}


def _access(params, state):
    films = [{k: m[k] for k in ("title", "title_local", "language", "poster", "art", "accent")}
             for m in catalogue.list_movies() if m["poster"]]
    return {"films": films[:12], "error": state.form_error, "sent": state.reset_email}


def _seats(params, state):
    show = booking.get_show(params["show"])
    if not booking.is_open(show):
        raise AppError("Booking for this show has closed.")
    room = layout.room(show["row_count"], show["seats_per_row"])
    user_id = state.user["user_id"] if state.user else None
    seats = booking.seat_map(show["show_id"], user_id)
    for seat in seats:
        x, y, z = layout.seat_position(seat["row"], seat["number"], show["seats_per_row"])
        angles = layout.viewing_angles(seat["row"], seat["number"], room)
        seat.update(x=round(x, 3), y=round(y, 3), z=round(z, 3),
                    score=layout.view_score(seat["row"], seat["number"], room),
                    **{k: round(v, 1) for k, v in angles.items()})
    return {"show": show, "room": room, "seats": seats, "samples": booking.has_samples(show["show_id"]),
            "expires_at": booking.lock_state(show["show_id"], user_id)["expires_at"] if user_id else None}


def _cart(state, show_id):
    return state.carts.get(show_id, {"food": {}, "offer": None})


def _food(params, state):
    show = booking.get_show(params["show"])
    quote = booking.quote(show["show_id"], state.user["user_id"])      # also proves the locks are alive
    return {"show": show, "menu": booking.list_food(), "cart": _cart(state, show["show_id"])["food"],
            "expires_at": quote["expires_at"]}


def _checkout(params, state):
    show = booking.get_show(params["show"])
    cart = _cart(state, show["show_id"])
    try:
        quote = booking.quote(show["show_id"], state.user["user_id"], cart["food"], cart["offer"])
    except AppError:
        if not cart["offer"]:
            raise
        cart["offer"] = None            # the offer stopped applying; keep the seats
        quote = booking.quote(show["show_id"], state.user["user_id"], cart["food"])
    return {"show": show, "quote": quote, "offers": booking.list_offers(theatre_id=show["theatre_id"]),
            "payment": state.payment is not None}


def _confirmation(params, state):
    detail = booking.get_detail(params["detail"], state.user["user_id"])
    qr = ""
    if detail["ticket_code"]:
        buffer = io.BytesIO()
        tickets.qr_image(detail["ticket_code"]).save(buffer, "PNG")
        qr = "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode()
    return {"booking": detail, "qr": qr}


def _account(params, state):
    rows = booking.customer_bookings(state.user["user_id"])
    for row in rows:
        row["can_cancel"], row["refund_due"] = booking.can_cancel(row), booking.refund_due(row)
    active = [r for r in rows if r["status"] in ("confirmed", "cancellation_requested")]
    current = booking.now()
    return {"upcoming": [r for r in reversed(active) if r["starts_at"] > current],
            "previous": [r for r in active if r["starts_at"] <= current],
            "refunds": [r for r in rows if r["status"] in ("cancelled", "refunded_unfulfilled") or r["refund_status"]],
            "saved": catalogue.favourite_items(state.user["user_id"])}



_BUILDERS = {
    "home": _home, "movies": _movies, "movie": _movie, "tmdb": _tmdb_film, "theatres": _theatres,
    "login": _access, "register": _access, "partner": _access, "reset": _access, "seats": _seats, "food": _food,
    "checkout": _checkout, "confirmation": _confirmation, "account": _account}
PAGES = set(_BUILDERS)
