"""Films, theatres, screens and shows: customer reads and admin writes."""
import json
import re
import sqlite3
from datetime import date, datetime, timedelta

import config
from database import marks, now, one, query, transaction
from services import audit, auth, layout, ratelimit
from services.errors import AppError


def _split(text):
    return [part.strip() for part in (text or "").split(",") if part.strip()]


def today():
    return datetime.now(config.TIMEZONE).date()


def _open_after():
    """Shows starting after this instant can still be booked."""
    return now() + config.BOOKING_CLOSES_MINUTES * 60


# --- customer reads --------------------------------------------------------
def with_art(movie):
    """Crop hints for trailer stills: {"b": backdrop, "p": poster}."""
    if movie.get("art") is not None:
        movie["art"] = json.loads(movie["art"] or "{}")
    return movie


def _shape(movie):
    movie["genres"], movie["cast"] = _split(movie["genres"]), _split(movie.pop("cast_names"))
    with_art(movie)
    return movie


def list_movies(city=None):
    """Active films with real counts of open shows and tickets sold recently."""
    rows = query("""
        SELECT m.*,
          (SELECT COUNT(*) FROM shows s JOIN screens sc USING (screen_id) JOIN theatres t USING (theatre_id)
           WHERE s.movie_id = m.movie_id AND s.status='scheduled' AND s.starts_at > :open
             AND t.is_active = 1 AND (:city IS NULL OR t.city = :city)) AS show_count,
          (SELECT COUNT(*) FROM booking_seats b JOIN booking_details d USING (detail_id)
             JOIN shows s ON s.show_id = b.show_id
           WHERE s.movie_id = m.movie_id AND b.status='confirmed' AND d.confirmed_at > :week) AS sold_week,
          EXISTS (SELECT 1 FROM booking_details d JOIN shows s USING (show_id) WHERE s.movie_id = m.movie_id AND d.is_demo=1
                    AND d.status='confirmed' AND d.confirmed_at > :week) AS sold_samples
        FROM movies m WHERE m.is_active = 1 ORDER BY m.is_featured DESC, m.title""",
                 {"open": _open_after(), "city": city, "week": now() - 7 * 86400})
    this_day = today().isoformat()
    for movie in rows:
        _shape(movie)
        movie["bookable"] = movie["show_count"] > 0
        movie["upcoming"] = bool(movie["release_date"] and movie["release_date"] > this_day)
    return rows


def get_movie(movie_id):
    movie = one("SELECT * FROM movies WHERE movie_id=? AND is_active=1", (movie_id,))
    if not movie:
        raise AppError("This film is not available.")
    return _shape(movie)


def similar_movies(movie, city, limit=4):
    """Films sharing a genre or language, best match first."""
    def score(other):
        return 2 * len(set(other["genres"]) & set(movie["genres"])) + (other["language"] == movie["language"])
    others = [m for m in list_movies(city) if m["movie_id"] != movie["movie_id"] and score(m)]
    return sorted(others, key=score, reverse=True)[:limit]


def _show_rows(where, params):
    rows = query(f"""
        SELECT s.show_id, s.movie_id, s.show_date, s.show_time, s.starts_at, s.language, s.format,
               m.title, m.title_local, m.poster, m.art, t.theatre_id, t.locality, sc.name AS screen_name,
               (SELECT COUNT(*) FROM seats x WHERE x.screen_id=s.screen_id AND x.is_active=1) AS capacity,
               (SELECT COUNT(*) FROM booking_seats b WHERE b.show_id=s.show_id AND b.status='confirmed')
             + (SELECT COUNT(*) FROM seat_reservations r WHERE r.show_id=s.show_id
                  AND r.expires_at > ?) AS taken
        FROM shows s JOIN movies m USING (movie_id) JOIN screens sc USING (screen_id)
        JOIN theatres t USING (theatre_id)
        WHERE s.status='scheduled' AND s.starts_at > ? AND t.is_active=1 AND m.is_active=1 AND {where}
        ORDER BY s.starts_at""", (now(), _open_after(), *params))
    ids = [r["show_id"] for r in rows]
    prices = {}
    for start in range(0, len(ids), 500):
        chunk = ids[start:start + 500]
        for p in query(f"SELECT * FROM show_prices WHERE show_id IN ({marks(chunk)}) ORDER BY price", chunk):
            prices.setdefault(p["show_id"], {})[p["category"]] = p["price"]
    for row in rows:
        with_art(row)
        row["prices"] = prices.get(row["show_id"], {})
        row["available"] = max(0, row["capacity"] - row.pop("taken"))
    return rows


def _theatre(row):
    row["amenities"] = _split(row["amenities"])
    return row


def movie_shows(movie_id, city):
    """Open shows of a film in a city, grouped by date then theatre."""
    shows = _show_rows("s.movie_id=? AND t.city=?", (movie_id, city))
    theatres = {t["theatre_id"]: _theatre(t) for t in
                query("SELECT * FROM theatres WHERE city=? AND is_active=1", (city,))}
    days = {}
    for show in shows:
        days.setdefault(show["show_date"], {}).setdefault(show["theatre_id"], []).append(show)
    return [{"date": day, "theatres": [{**theatres[t], "shows": rows} for t, rows in groups.items()]}
            for day, groups in days.items()]


def next_shows(city, limit=4):
    """{movie_id: the next few open shows in a city}."""
    found = {}
    for show in _show_rows("t.city=?", (city,)):
        mine = found.setdefault(show["movie_id"], [])
        if len(mine) < limit:
            mine.append({k: show[k] for k in ("show_id", "show_date", "show_time", "locality", "format", "available")})
    return found


def theatres_with_shows(city):
    theatres = [_theatre(t) for t in
                query("SELECT * FROM theatres WHERE city=? AND is_active=1", (city,))]
    by_theatre = {}
    for show in _show_rows("t.city=?", (city,)):
        by_theatre.setdefault(show["theatre_id"], []).append(show)
    for theatre in theatres:
        shows = by_theatre.get(theatre["theatre_id"], [])
        prices = [p for s in shows for p in s["prices"].values()]
        theatre["min_price"], theatre["max_price"] = min(prices, default=None), max(prices, default=None)
        theatre["languages"] = sorted({s["language"] for s in shows})
        theatre["formats"] = sorted({s["format"] for s in shows})
        next_day = shows[0]["show_date"] if shows else None
        theatre["next_date"] = next_day
        films = {}
        for show in shows:
            if show["show_date"] == next_day:
                film = films.setdefault(show["movie_id"], {
                    "movie_id": show["movie_id"], "title": show["title"], "poster": show["poster"], "art": show["art"],
                    "shows": []})
                film["shows"].append(show)
        theatre["films"] = list(films.values())
    return theatres


def favourites(user_id):
    rows = query("SELECT kind, target_id FROM favourites WHERE user_id=?", (user_id,))
    return {kind: [r["target_id"] for r in rows if r["kind"] == kind] for kind in ("movie", "theatre")}


def toggle_favourite(user_id, kind, target_id):
    table, key = {"movie": ("movies", "movie_id"), "theatre": ("theatres", "theatre_id")}.get(kind, (None, None))
    if not table or not one(f"SELECT 1 FROM {table} WHERE {key}=?", (target_id,)):
        raise AppError("Nothing to save.")
    with transaction() as db:
        if not db.execute("DELETE FROM favourites WHERE user_id=? AND kind=? AND target_id=?",
                          (user_id, kind, target_id)).rowcount:
            db.execute("INSERT INTO favourites VALUES (?,?,?,?)", (user_id, kind, target_id, now()))


def favourite_items(user_id):
    return {
        "movies": [with_art(m) for m in query(
            "SELECT m.movie_id, m.title, m.title_local, m.poster, m.art, m.language FROM favourites f "
            "JOIN movies m ON m.movie_id=f.target_id WHERE f.user_id=? AND f.kind='movie'", (user_id,))],
        "theatres": query("SELECT t.theatre_id, t.name, t.locality, t.city FROM favourites f "
                          "JOIN theatres t ON t.theatre_id=f.target_id WHERE f.user_id=? AND f.kind='theatre'",
                          (user_id,))}


# --- admin: films ----------------------------------------------------------
def save_movie(actor, values, movie_id=None):
    """Create or update a film. `values` holds column names and new values."""
    actor = auth.require_super_admin(actor)      # films are shared by every theatre
    allowed = {"tmdb_id", "title", "overview", "genres", "language", "runtime", "release_date", "cast_names",
               "poster", "backdrop", "trailer_key", "tmdb_rating", "is_featured", "is_active", "accent",
               "title_local", "art", "runtime_confirmed"}
    values = {k: v for k, v in values.items() if k in allowed}
    if "title" in values and not str(values["title"]).strip():
        raise AppError("Enter a film title.")
    if "language" in values and values["language"] not in config.LANGUAGES:
        raise AppError("Choose one of the supported languages.")
    if "runtime" in values and not 1 <= int(values["runtime"] or 0) <= 600:
        raise AppError("Runtime must be between 1 and 600 minutes.")
    if values.get("trailer_key") and not re.fullmatch(r"[\w-]{11}", values["trailer_key"]):
        raise AppError("The trailer must be an 11-character YouTube video id.")
    try:
        with transaction() as db:
            if movie_id:
                sets = ", ".join(f"{k}=?" for k in values)
                db.execute(f"UPDATE movies SET {sets} WHERE movie_id=?", (*values.values(), movie_id))
            else:
                movie_id = db.execute(f"INSERT INTO movies ({', '.join(values)}) VALUES ({marks(values)})",
                                      tuple(values.values())).lastrowid
            audit.record(db, actor, "save", "movie", movie_id, str(values.get("title", ""))[:100])
    except sqlite3.IntegrityError:
        raise AppError("This film is already in the catalogue.") from None
    return movie_id


# --- admin: theatres and screens -------------------------------------------
def save_theatre(actor, values, theatre_id=None):
    """Register a theatre, or change one that you manage. An owner's new theatre is theirs to run."""
    actor = auth.require_admin(actor)
    if theatre_id is not None:
        actor = auth.require_theatre(actor, theatre_id)
    elif actor["role"] != "super_admin":
        ratelimit.check(f"theatre:{actor['user_id']}", limit=5, window_seconds=86400)
    for field in ("name", "address", "locality"):
        if not str(values.get(field, "")).strip():
            raise AppError(f"Enter the theatre {field}.")
    if values["city"] not in config.CITIES:
        raise AppError("Choose a supported city.")
    if haversine_from_city(values) > 100:
        raise AppError(f"Those coordinates are more than 100 km from {values['city']}. Check them.")
    row = (values["name"].strip(), values["address"].strip(), values["locality"].strip(), values["city"],
           float(values["latitude"]), float(values["longitude"]), ",".join(values.get("amenities", [])),
           int(values.get("cancel_cutoff_hours", 4)), int(values.get("refund_percent", 80)),
           int(values.get("counter_price", 20000)))
    try:
        with transaction() as db:
            if theatre_id:
                db.execute("UPDATE theatres SET name=?,address=?,locality=?,city=?,latitude=?,longitude=?,"
                           "amenities=?,cancel_cutoff_hours=?,refund_percent=?,counter_price=? WHERE theatre_id=?",
                           (*row, theatre_id))
            else:
                theatre_id = db.execute(
                    "INSERT INTO theatres (name,address,locality,city,latitude,longitude,amenities,"
                    "cancel_cutoff_hours,refund_percent,counter_price) VALUES (?,?,?,?,?,?,?,?,?,?)", row).lastrowid
                if actor["role"] != "super_admin":
                    db.execute("INSERT INTO theatre_admins VALUES (?,?)", (actor["user_id"], theatre_id))
            audit.record(db, actor, "save", "theatre", theatre_id, row[0])
    except sqlite3.IntegrityError:
        raise AppError("A theatre with this name already exists in that city, or a value is out of range.") from None
    return theatre_id


def open_theatre(user, values):
    """A signed-in customer registers the theatre they run and becomes its owner, with the same login.

    They get access to this one theatre and nothing else. It starts with one screen and no shows."""
    user = auth.get_user(user["user_id"])
    if user["role"] == "super_admin":
        raise AppError("Super Admins register theatres in the console.")
    city = values.get("city")
    if city not in config.CITIES:
        raise AppError("Choose a supported city.")
    try:
        rows, per_row = int(values.get("rows") or 10), int(values.get("per_row") or 12)
    except (TypeError, ValueError):
        raise AppError("Enter the rows and seats as whole numbers.") from None
    if not 3 <= rows <= 20 or not 4 <= per_row <= 24:
        raise AppError("A screen has 3 to 20 rows of 4 to 24 seats.")
    name, address, locality = (" ".join(str(values.get(k) or "").split()) for k in ("name", "address", "locality"))
    for label, text, longest in (("name", name, 120), ("area", locality, 80), ("address", address, 250)):
        if not 2 <= len(text) <= longest or re.search(r"[<>{}]", text):
            raise AppError(f"Enter the theatre {label} (2 to {longest} characters).")
    ratelimit.check(f"theatre:{user['user_id']}", limit=5, window_seconds=86400)
    try:
        with transaction() as db:
            theatre_id = db.execute(
                "INSERT INTO theatres (name,address,locality,city,latitude,longitude) VALUES (?,?,?,?,?,?)",
                (name, address, locality, city, *config.CITIES[city])).lastrowid
            insert_screen(db, theatre_id, "Screen 1", rows, per_row)
            db.execute("INSERT INTO theatre_admins VALUES (?,?)", (user["user_id"], theatre_id))
            db.execute("UPDATE users SET role_id=(SELECT role_id FROM user_roles WHERE name='theatre_admin') WHERE user_id=?",
                       (user["user_id"],))
            audit.record(db, user, "open", "theatre", theatre_id, name)
    except sqlite3.IntegrityError:
        raise AppError("A theatre with this name already exists in that city.") from None
    return theatre_id


def haversine_from_city(values):
    from services.location import haversine_km
    return haversine_km(*config.CITIES[values["city"]], float(values["latitude"]), float(values["longitude"]))


def set_theatre_active(actor, theatre_id, active):
    actor = auth.require_super_admin(actor)
    with transaction() as db:
        db.execute("UPDATE theatres SET is_active=? WHERE theatre_id=?", (int(active), theatre_id))
        audit.record(db, actor, "activate" if active else "deactivate", "theatre", theatre_id)


def managed_theatres(actor):
    ids = auth.managed_theatre_ids(actor)
    if not ids:
        return []
    return [_theatre(t) for t in
            query(f"SELECT * FROM theatres WHERE theatre_id IN ({marks(ids)}) ORDER BY city, name", ids)]


def screens_of(theatre_id):
    return query("SELECT sc.*, (SELECT COUNT(*) FROM seats s WHERE s.screen_id=sc.screen_id AND s.is_active=1)"
                 " AS capacity FROM screens sc WHERE theatre_id=? ORDER BY name", (theatre_id,))


def _screen_owner(actor, screen_id):
    screen = one("SELECT * FROM screens WHERE screen_id=?", (screen_id,))
    if not screen:
        raise AppError("Screen not found.")
    return auth.require_theatre(auth.require_admin(actor), screen["theatre_id"]), screen


def insert_screen(db, theatre_id, name, rows, per_row):
    screen_id = db.execute("INSERT INTO screens (theatre_id,name,row_count,seats_per_row) VALUES (?,?,?,?)",
                           (theatre_id, name, rows, per_row)).lastrowid
    db.executemany("INSERT INTO seats (screen_id,row_index,number,label,category) VALUES (?,?,?,?,?)",
                   [(screen_id, *seat) for seat in layout.build_seats(rows, per_row)])
    return screen_id


def add_screen(actor, theatre_id, name, rows=10, per_row=12):
    actor = auth.require_theatre(auth.require_admin(actor), theatre_id)
    if not str(name).strip():
        raise AppError("Enter a screen name.")
    try:
        with transaction() as db:
            screen_id = insert_screen(db, theatre_id, name.strip(), int(rows), int(per_row))
            audit.record(db, actor, "create", "screen", screen_id, f"{rows}x{per_row}")
    except sqlite3.IntegrityError:
        raise AppError("That screen name is already used, or the size is out of range.") from None
    return screen_id


def resize_screen(actor, screen_id, rows, per_row):
    """Rebuild the seats. Refused once any order refers to them."""
    actor, _ = _screen_owner(actor, screen_id)
    with transaction() as db:
        used = db.execute("SELECT 1 FROM shows s WHERE s.screen_id=? AND (EXISTS (SELECT 1 FROM booking_seats b "
                          "WHERE b.show_id=s.show_id) OR EXISTS (SELECT 1 FROM seat_reservations r "
                          "WHERE r.show_id=s.show_id))", (screen_id,)).fetchone()
        if used:
            raise AppError("This screen already has bookings, so its size is fixed. Add a new screen instead.")
        db.execute("DELETE FROM seats WHERE screen_id=?", (screen_id,))
        db.execute("UPDATE screens SET row_count=?, seats_per_row=? WHERE screen_id=?", (rows, per_row, screen_id))
        db.executemany("INSERT INTO seats (screen_id,row_index,number,label,category) VALUES (?,?,?,?,?)",
                       [(screen_id, *seat) for seat in layout.build_seats(rows, per_row)])
        audit.record(db, actor, "resize", "screen", screen_id, f"{rows}x{per_row}")


def screen_seats(screen_id):
    return query("SELECT * FROM seats WHERE screen_id=? ORDER BY row_index, number", (screen_id,))


def update_seats(actor, screen_id, labels, category=None, active=None):
    """Change the category or availability of some seats, e.g. ['C4', 'C5']."""
    actor, _ = _screen_owner(actor, screen_id)
    if category and category not in config.SEAT_CATEGORIES:
        raise AppError("Unknown seat category.")
    with transaction() as db:
        for label in labels:
            if category:
                db.execute("UPDATE seats SET category=? WHERE screen_id=? AND label=?", (category, screen_id, label))
            if active is not None:
                db.execute("UPDATE seats SET is_active=? WHERE screen_id=? AND label=?",
                           (int(active), screen_id, label))
        audit.record(db, actor, "update_seats", "screen", screen_id,
                     f"{len(labels)} seats category={category} active={active}")


# --- admin: shows ----------------------------------------------------------
def insert_show(db, movie_id, screen_id, runtime, show_date, show_time, language, fmt, prices):
    start = datetime.strptime(f"{show_date} {show_time}", "%Y-%m-%d %H:%M").replace(tzinfo=config.TIMEZONE)
    starts_at = int(start.timestamp())
    show_id = db.execute(
        "INSERT INTO shows (movie_id,screen_id,show_date,show_time,starts_at,ends_at,language,format) "
        "VALUES (?,?,?,?,?,?,?,?)",
        (movie_id, screen_id, show_date, show_time, starts_at,
         starts_at + (runtime + config.TURNAROUND_MINUTES) * 60, language, fmt)).lastrowid
    db.executemany("INSERT INTO show_prices VALUES (?,?,?)", [(show_id, c, p) for c, p in prices.items()])
    return show_id


def add_show(actor, movie_id, screen_id, show_date, show_time, language, fmt, prices):
    """Schedule a show. `prices` maps every seat category to paise."""
    actor, _ = _screen_owner(actor, screen_id)
    movie = one("SELECT runtime, is_active FROM movies WHERE movie_id=?", (movie_id,))
    if not movie or not movie["is_active"]:
        raise AppError("Choose an active film.")
    if language not in config.LANGUAGES or fmt not in config.SCREEN_FORMATS:
        raise AppError("Choose a supported language and format.")
    if set(prices) != set(config.SEAT_CATEGORIES) or any(int(p) <= 0 for p in prices.values()):
        raise AppError("Set a price above zero for every seat category.")
    try:
        start = datetime.strptime(f"{show_date} {show_time}", "%Y-%m-%d %H:%M").replace(tzinfo=config.TIMEZONE)
    except ValueError:
        raise AppError("Enter a valid date and time.") from None
    if start.timestamp() <= now():
        raise AppError("Choose a start time in the future.")
    try:
        with transaction() as db:
            show_id = insert_show(db, movie_id, screen_id, movie["runtime"], str(show_date), show_time,
                                  language, fmt, prices)
            audit.record(db, actor, "create", "show", show_id, f"{show_date} {show_time}")
    except sqlite3.IntegrityError as error:
        if "overlaps" in str(error):
            raise AppError("This overlaps another show on the same screen "
                           f"(films need {config.TURNAROUND_MINUTES} minutes between them).") from None
        raise
    return show_id


def admin_shows(theatre_ids, from_date=None):
    if not theatre_ids:
        return []
    return query(f"""
        SELECT s.show_id, s.show_date, s.show_time, m.title, t.name AS theatre, sc.name AS screen,
               s.language, s.format, s.status, s.starts_at, t.theatre_id,
               (SELECT COUNT(*) FROM booking_seats b WHERE b.show_id=s.show_id AND b.status='confirmed') AS sold,
               (SELECT COUNT(*) FROM seats x WHERE x.screen_id=s.screen_id AND x.is_active=1) AS capacity
        FROM shows s JOIN movies m USING (movie_id) JOIN screens sc USING (screen_id)
        JOIN theatres t USING (theatre_id)
        WHERE t.theatre_id IN ({marks(theatre_ids)}) AND s.show_date >= ? ORDER BY s.starts_at""",
                 (*theatre_ids, str(from_date or today())))


def add_run(actor, movie_id, screen_id, days, times, language, fmt, prices):
    """Schedule one film on several days and times. Slots that clash are left out and reported."""
    if not days or not times:
        raise AppError("Choose at least one day and one start time.")
    if len(days) * len(times) > 60:
        raise AppError("Schedule at most 60 shows at a time.")
    made, missed = 0, []
    for day in days:
        for start in sorted(times):
            try:
                add_show(actor, movie_id, screen_id, day, start, language, fmt, prices)
                made += 1
            except AppError as error:
                if not any(w in str(error) for w in ("overlaps", "future")):
                    raise
                missed.append(f"{day} {start}")
    if not made:
        raise AppError("None of these shows fit: every slot is in the past or overlaps another show on the same screen.")
    return made, missed


def set_prices(actor, show_id, prices):
    row = one("SELECT screen_id FROM shows WHERE show_id=?", (show_id,))
    if not row:
        raise AppError("Show not found.")
    actor, _ = _screen_owner(actor, row["screen_id"])
    if any(c not in config.SEAT_CATEGORIES or int(p) <= 0 for c, p in prices.items()):
        raise AppError("Prices must be above zero.")
    with transaction() as db:
        db.executemany("INSERT OR REPLACE INTO show_prices VALUES (?,?,?)",
                       [(show_id, c, int(p)) for c, p in prices.items()])
        audit.record(db, actor, "set_prices", "show", show_id, str(prices))


# --- mandatory assessment feature 1: add a booking record -------------------
# --- offers ------------------------------------------------------------------
def managed_offers(actor, theatre_ids):
    """The offers of these theatres and the ones for every theatre, with how often each was used there."""
    ids = marks(theatre_ids)
    return query(f"""
        SELECT o.*, t.name AS theatre, COUNT(sc.screen_id) AS uses, COALESCE(SUM(CASE WHEN sc.screen_id IS NOT NULL THEN d.discount END), 0) AS given
        FROM offers o LEFT JOIN theatres t USING (theatre_id)
        LEFT JOIN booking_details d ON d.offer_code=o.code AND d.status IN ('confirmed','cancellation_requested')
        LEFT JOIN shows s ON s.show_id=d.show_id LEFT JOIN screens sc ON sc.screen_id=s.screen_id AND sc.theatre_id IN ({ids})
        WHERE o.theatre_id IS NULL OR o.theatre_id IN ({ids}) GROUP BY o.code
        ORDER BY o.is_active DESC, o.theatre_id IS NULL, uses DESC, o.code""", (*theatre_ids, *theatre_ids))


def offer_text(percent, max_discount, min_tickets, place):
    """The sentence customers read. Written from the numbers, so it is always true."""
    group = f" when you book {min_tickets} or more" if min_tickets > 1 else ""
    return f"{percent}% off tickets at {place}{group}, up to ₹{max_discount // 100}."


def add_offer(actor, theatre_id, code, title, percent, max_discount, min_tickets):
    """Publish an offer. `max_discount` is in paise. Only a Super Admin can make one for every theatre (theatre_id None)."""
    actor = auth.require_theatre(actor, theatre_id) if theatre_id else auth.require_super_admin(actor)
    code, title = str(code).strip().upper(), " ".join(str(title).split())
    percent, max_discount, min_tickets = int(percent), int(max_discount), int(min_tickets)
    if not re.fullmatch(r"[A-Z0-9]{4,14}", code):
        raise AppError("A code has 4 to 14 letters and numbers, without spaces.")
    if not 3 <= len(title) <= 60:
        raise AppError("Give the offer a headline of 3 to 60 characters.")
    if not 1 <= percent <= 60 or not 1000 <= max_discount <= 200000 or not 1 <= min_tickets <= config.MAX_SEATS_PER_BOOKING:
        raise AppError("Check the discount, its limit and the number of tickets.")
    place = one("SELECT name FROM theatres WHERE theatre_id=?", (theatre_id,))["name"] if theatre_id else "every theatre"
    try:
        with transaction() as db:
            db.execute("INSERT INTO offers (code,title,description,percent,max_discount,min_tickets,theatre_id) VALUES (?,?,?,?,?,?,?)",
                       (code, title, offer_text(percent, max_discount, min_tickets, place), percent, max_discount, min_tickets, theatre_id))
            audit.record(db, actor, "create", "offer", code, place)
    except sqlite3.IntegrityError:
        raise AppError("That code is already used. Choose another one.") from None
    return code


def set_offer_active(actor, code, active):
    """Switch an offer on or off. Bookings that already used it keep their discount."""
    offer = one("SELECT * FROM offers WHERE code=?", (code,))
    if not offer:
        raise AppError("Offer not found.")
    actor = auth.require_theatre(actor, offer["theatre_id"]) if offer["theatre_id"] else auth.require_super_admin(actor)
    with transaction() as db:
        db.execute("UPDATE offers SET is_active=? WHERE code=?", (int(active), code))
        audit.record(db, actor, "activate" if active else "deactivate", "offer", code)


def add_booking_record(actor, customer_name, movie_name, show_date, ticket_count, theatre_id=None):
    """Insert a row straight into the mandatory `bookings` table (box office).

    A theatre owner records sales for a theatre they manage, valued at that
    theatre's counter price. Only a Super Admin may leave the theatre out."""
    actor = auth.require_admin(actor)
    if theatre_id is not None:
        actor = auth.require_theatre(actor, theatre_id)
    elif actor["role"] != "super_admin":
        raise AppError("Choose the theatre that sold the tickets.")
    customer_name, movie_name = str(customer_name).strip(), str(movie_name).strip()
    if not customer_name or not movie_name:
        raise AppError("Enter a customer name and a movie name.")
    if not isinstance(ticket_count, int) or not 1 <= ticket_count <= 500:
        raise AppError("Ticket count must be between 1 and 500.")
    try:
        show_date = date.fromisoformat(str(show_date)).isoformat()
    except ValueError:
        raise AppError("Enter a valid show date.") from None
    with transaction() as db:
        booking_id = db.execute(
            "INSERT INTO bookings (customer_name, movie_name, show_date, ticket_count) VALUES (?,?,?,?)",
            (customer_name, movie_name, show_date, ticket_count)).lastrowid
        if theatre_id is not None:
            db.execute("INSERT INTO counter_sales (booking_id,theatre_id,ticket_price,sold_at) "
                       "SELECT ?, theatre_id, counter_price, ? FROM theatres WHERE theatre_id=?", (booking_id, now(), theatre_id))
        audit.record(db, actor, "create", "booking_record", booking_id, f"theatre {theatre_id}")
    return booking_id


def next_days(count):
    return [(today() + timedelta(days=i)).isoformat() for i in range(count)]
