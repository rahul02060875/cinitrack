"""Sample sales for the sample theatres, so that an owner can see every graph with something in it.

Nothing here is ever loaded by itself: an owner presses a button, sees the sales marked as samples, and can take
them all out again. Every row carries is_demo = 1 and every customer name ends in "(sample)".

Customers see the same data: sample seats are booked seats in the 3D hall, they count in "seats left" and "Trending
this week" (labelled there), and the sample offers work at checkout. Forecasts and price suggestions leave them out."""
import random
from datetime import datetime, time, timedelta

import config
from database import marks, now, one, query, transaction
from services import audit, auth, catalogue, gateways, layout
from services.errors import AppError

DAYS = 21                                   # how far back the sample sales go
AHEAD = 6                                   # days after today with some seats already sold
FIRST = ("Aarav Ananya Arjun Bhavana Chethan Deepa Divya Farhan Gauri Harish Ishita Joseph Kavya Kiran Lakshmi Manoj Meera Nikhil "
         "Pooja Pranav Priya Rakesh Ritika Sana Sandeep Shruti Suresh Tara Varun Vidya").split()
LAST = ("Acharya Babu Bhat Desai Fernandes Gowda Hegde Iyer Joshi Kamath Khan Kulkarni Kumar Mathew Menon Murthy Naik Nair Patil "
        "Pillai Prasad Rai Rao Reddy Sen Shah Sheikh Shetty Yadav").split()
PEOPLE = 520                                                            # different sample customers
GROUPS = ((1, 2), (2, 9), (3, 4), (4, 4), (5, 1), (6, 1))              # (people, how often)
FULL = (.09, .17, .28, .38)                 # typical share sold, first to last show of a day
BOOK_HOURS = (9, 10, 11, 12, 12, 13, 14, 15, 16, 17, 18, 18, 19, 19, 20, 20, 21, 21, 22, 23)
MARK = " (sample)"
OFFERS = ((20, 15000, 1, "Hello, {}"), (25, 30000, 3, "Bring your people to {}"), (15, 20000, 2, "Two for {}"))     # percent, at most, tickets, headline


def _theatres(actor, theatre_ids):
    """The sample theatres among `theatre_ids` that this person runs."""
    actor = auth.require_admin(actor)
    ids = sorted(set(theatre_ids) & set(auth.managed_theatre_ids(actor)))
    return actor, query(f"SELECT * FROM theatres WHERE is_sample=1 AND theatre_id IN ({marks(ids)})", ids) if ids else []


def count(theatre_ids):
    """How many sample bookings these theatres hold now."""
    ids = tuple(theatre_ids)
    return one(f"SELECT COUNT(*) AS n FROM booking_sales WHERE is_demo=1 AND theatre_id IN ({marks(ids)})", ids)["n"] if ids else 0


def _people(db):
    ids, names = [], random.Random(5).sample([f"{a} {b}" for a in FIRST for b in LAST], PEOPLE)
    for i, name in enumerate(names, 1):
        email = f"sample{i}@cinetrack.invalid"                          # .invalid can never receive mail
        row = db.execute("SELECT user_id FROM users WHERE email=?", (email,)).fetchone()
        # No password hash that anything could match, and the account is switched off.
        ids.append((row["user_id"] if row else db.execute(
            "INSERT INTO users (full_name,email,mobile,password_hash,is_active,created_at) VALUES (?,?,?,'!',0,?)",
            (name + MARK, email, f"9100000{i:03d}", now())).lastrowid, name + MARK))
    return ids


def _past_shows(db, screen, day, films, rng):
    """That day's shows on this screen: the real ones if there were any, otherwise a sample programme."""
    found = [dict(r) for r in db.execute("SELECT s.*, m.title FROM shows s JOIN movies m USING (movie_id) WHERE screen_id=? "
                                         "AND show_date=? AND status='scheduled' ORDER BY starts_at", (screen["screen_id"], day))]
    if found:
        return found
    from services import seed
    out = [f for f in films if (f["release_date"] or "") <= day]
    for start, film in zip(seed.TIMES, seed._programme(rng, out, screen["city"])):
        base = 14000 + 3000 * (start >= "17:00")
        show_id = catalogue.insert_show(db, film["movie_id"], screen["screen_id"], film["runtime"], day, start, film["language"], "2D",
                                        {"Silver": base, "Gold": base + 6000, "Premium": base + 16000, "Accessible": base})
        db.execute("UPDATE shows SET is_demo=1 WHERE show_id=?", (show_id,))
        found.append({**dict(db.execute("SELECT * FROM shows WHERE show_id=?", (show_id,)).fetchone()), "title": film["title"]})
    return found


def _block(free, scores, size, rng):
    """The best free run of neighbouring seats, as a group would choose, with some taste of its own."""
    best, choice = -1e9, None
    for row, numbers in free.items():
        numbers = sorted(numbers)
        for i in range(len(numbers) - size + 1):
            if numbers[i + size - 1] - numbers[i] == size - 1:
                worth = sum(scores[row, n] for n in numbers[i:i + size]) / size + rng.gauss(0, 7)
                if worth > best:
                    best, choice = worth, (row, numbers[i:i + size])
    return choice


def _offers(db, halls):
    """A sample offer at every other theatre. Returns {theatre_id: offer}."""
    for i, t in enumerate(halls[::2]):
        percent, most, least, title = OFFERS[i % len(OFFERS)]
        words = ["".join(c for c in w if c.isalnum()) for w in t["locality"].upper().split()]
        code = (words[0] if len(words[0]) > 3 else "".join(words))[:12] + str(percent)
        db.execute("INSERT OR IGNORE INTO offers (code,title,description,percent,max_discount,min_tickets,theatre_id,is_demo) VALUES (?,?,?,?,?,?,?,1)",
                   (code, title.format(t["locality"]), catalogue.offer_text(percent, most, least, t["name"]), percent, most, least, t["theatre_id"]))
        db.execute("UPDATE offers SET is_active=1 WHERE code=? AND is_demo=1", (code,))       # kept from last time, because a real customer used it
    return {r["theatre_id"]: dict(r) for r in db.execute("SELECT * FROM offers WHERE is_demo=1 AND is_active=1")}


def _sell(db, show, screen, seats, scores, share, people, food, offer, rng):
    """Fill `share` of one show with sample bookings."""
    taken = {r["seat_id"] for r in db.execute("SELECT seat_id FROM booking_seats WHERE show_id=? AND status='confirmed' UNION "
                                              "SELECT seat_id FROM seat_reservations WHERE show_id=? AND expires_at>?",
                                              (show["show_id"], show["show_id"], now()))}
    prices = {r["category"]: r["price"] for r in db.execute("SELECT * FROM show_prices WHERE show_id=?", (show["show_id"],))}
    free, target = {}, round(len(seats) * share)
    for s in seats:
        if s["seat_id"] not in taken:
            free.setdefault(s["row_index"], set()).add(s["number"])
    at = {(s["row_index"], s["number"]): s for s in seats}
    while target > 0:
        size = rng.choices([g for g, _ in GROUPS], [w for _, w in GROUPS])[0]
        choice = _block(free, scores, size, rng)
        if not choice:
            break
        row, numbers = choice
        free[row] -= set(numbers)
        target -= size
        mine = [at[row, n] for n in numbers]
        user_id, name = rng.choice(people)
        lead, latest = rng.choice((0, 0, 0, 1, 1, 2, 3)), min(show["starts_at"] - 900, now() - 600)
        day = datetime.fromtimestamp(show["starts_at"], config.TIMEZONE).date() - timedelta(days=lead)
        when = datetime.combine(day, time(rng.choice(BOOK_HOURS), rng.randrange(60)), config.TIMEZONE)
        sold_at = int(when.timestamp()) if lead else show["starts_at"] - rng.randrange(1200, 18000)
        if sold_at > latest:                                            # not sold yet: it was bought during the last two days instead
            sold_at = latest - rng.randrange((2 + max(0, show["starts_at"] - now()) // 86400) * 86400)
        tickets = sum(prices[s["category"]] for s in mine)
        snack = {rng.choice(food)["item_id"]: rng.choice((1, 1, 2)) for _ in range(rng.choice((0, 0, 1, 1, 2)))}
        menu = {f["item_id"]: f["price"] for f in food}
        snacks, fee = sum(menu[i] * q for i, q in snack.items()), config.CONVENIENCE_FEE_PER_TICKET * size
        cut = min(tickets * offer["percent"] // 100, offer["max_discount"]) if offer and size >= offer["min_tickets"] and rng.random() < .14 else 0
        tax = (sum(s * (tickets - cut) // tickets * (config.TICKET_TAX_LOW if s <= config.TICKET_TAX_THRESHOLD else config.TICKET_TAX_HIGH) for s in
                   (prices[x["category"]] for x in mine)) + snacks * config.FOOD_TAX + fee * config.FEE_TAX) // 100
        gone = rng.random() < .03 and show["starts_at"] < now()
        booking_id = db.execute("INSERT INTO bookings (customer_name,movie_name,show_date,ticket_count) VALUES (?,?,?,?)",
                                (name, show["title"], show["show_date"], size)).lastrowid
        total = tickets + snacks + fee + tax - cut
        detail_id = db.execute(
            "INSERT INTO booking_details (booking_id,reference,user_id,show_id,status,ticket_subtotal,food_subtotal,convenience_fee,tax,"
            "total,created_at,confirmed_at,cancelled_at,discount,offer_code,is_demo) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1)",
            (booking_id, f"SAMPLE{booking_id}", user_id, show["show_id"], "cancelled" if gone else "confirmed", tickets, snacks, fee, tax,
             total, sold_at - 180, sold_at, sold_at + 1800 if gone else None, cut, offer["code"] if cut else None)).lastrowid
        db.executemany("INSERT INTO booking_seats VALUES (?,?,?,?,?)", [
            (detail_id, show["show_id"], s["seat_id"], prices[s["category"]], "released" if gone else "confirmed") for s in mine])
        db.executemany("INSERT INTO booking_food VALUES (?,?,?,?)", [(detail_id, i, q, menu[i]) for i, q in snack.items()])
        method = rng.choices(("upi", "card", "netbanking", "wallet"), (68, 20, 5, 7))[0]
        db.execute("INSERT INTO payments (detail_id,provider,order_id,payment_id,amount,method,status,created_at,updated_at) "
                   "VALUES (?,'simulator',?,?,?,?,'captured',?,?)",
                   (detail_id, f"order_sample_{detail_id}", f"pay_sample_{detail_id}", total, method, sold_at - 120, sold_at))
        if gone:
            db.execute("INSERT INTO refunds (detail_id,payment_id,amount,reason,status,created_at,updated_at) "
                       "VALUES (?,?,?,'Sample cancellation','processed',?,?)",
                       (detail_id, f"pay_sample_{detail_id}", (total - fee) * 80 // 100, sold_at + 1800, sold_at + 1800))
            free[row] |= set(numbers)


def load(actor, theatre_ids):
    """Three weeks of sample sales, plus some for every show on sale. Returns the number of bookings."""
    actor, halls = _theatres(actor, theatre_ids)
    if not halls:
        raise AppError("Sample sales are only for the sample theatres.")
    if gateways.mode() == "razorpay_live":
        raise AppError("Sample sales are switched off while real payments are on.")
    ids = [t["theatre_id"] for t in halls]
    if count(ids):
        raise AppError("Sample sales are already loaded.")
    films = query("SELECT * FROM movies WHERE is_active=1 AND runtime_confirmed=1 AND is_sample=0")
    food = query("SELECT * FROM food_items WHERE is_active=1")
    screens = query(f"SELECT sc.*, t.city, t.counter_price FROM screens sc JOIN theatres t USING (theatre_id) "
                    f"WHERE sc.theatre_id IN ({marks(ids)}) ORDER BY sc.screen_id", ids)
    today, made = catalogue.today(), 0
    with transaction() as db:
        people, offers = _people(db), _offers(db, halls)
        for screen in screens:
            rng = random.Random(f"sample-{screen['screen_id']}-{today}")
            room = layout.room(screen["row_count"], screen["seats_per_row"])
            seats = [dict(r) for r in db.execute("SELECT * FROM seats WHERE screen_id=? AND is_active=1 AND category<>'Accessible'",
                                                 (screen["screen_id"],))]
            scores = {(s["row_index"], s["number"]): layout.view_score(s["row_index"], s["number"], room) for s in seats}
            pull = rng.uniform(.75, 1.15)                               # some theatres are simply busier
            for back in range(-DAYS, AHEAD + 1):
                day = today + timedelta(days=back)
                weekend = 1.45 if day.weekday() >= 4 else 1
                growth = 1 + .25 * (back + DAYS) / DAYS
                shows = _past_shows(db, screen, day.isoformat(), films, rng)
                for i, show in enumerate(shows):
                    if show["starts_at"] > now() + 3600 or show["starts_at"] < now():
                        share = FULL[min(i, 3)] * weekend * growth * pull * rng.uniform(.55, 1.25) * (1 if back <= 0 else .6 / back ** .6)
                        _sell(db, show, screen, seats, scores, min(.94, share), people, food, offers.get(screen["theatre_id"]), rng)
                for _ in range(rng.choice((0, 1, 1, 2)) if back <= 0 and shows else 0):         # tickets sold at the counter
                    size, show = rng.choice((1, 2, 2, 3, 4)), rng.choice(shows)
                    sold_at = min(show["starts_at"] - rng.randrange(300, 5400), now() - rng.randrange(60, 7200))
                    booking_id = db.execute("INSERT INTO bookings (customer_name,movie_name,show_date,ticket_count) VALUES (?,?,?,?)",
                                            (rng.choice(people)[1], show["title"], show["show_date"], size)).lastrowid
                    db.execute("INSERT INTO counter_sales (booking_id,theatre_id,ticket_price,is_demo,sold_at) VALUES (?,?,?,1,?)",
                               (booking_id, screen["theatre_id"], screen["counter_price"], sold_at))
        made = db.execute(f"SELECT COUNT(*) FROM booking_sales WHERE is_demo=1 AND theatre_id IN ({marks(ids)})", ids).fetchone()[0]
        audit.record(db, actor, "load_samples", "theatre", ",".join(map(str, ids)), f"{made} bookings")
    return made


def remove(actor, theatre_ids):
    """Take every sample booking and sample show out again. Real bookings are never touched."""
    actor, halls = _theatres(actor, theatre_ids)
    ids = [t["theatre_id"] for t in halls]
    if not ids:
        raise AppError("Sample sales are only in the sample theatres.")
    with transaction() as db:
        db.execute("CREATE TEMP TABLE gone AS SELECT d.detail_id, d.booking_id FROM booking_details d JOIN shows s USING (show_id) "
                   f"JOIN screens sc USING (screen_id) WHERE d.is_demo=1 AND sc.theatre_id IN ({marks(ids)})", ids)
        db.execute("CREATE TEMP TABLE counter AS SELECT booking_id FROM counter_sales "
                   f"WHERE is_demo=1 AND theatre_id IN ({marks(ids)})", ids)
        for table in ("refunds", "payments", "booking_seats", "booking_food", "booking_details"):
            db.execute(f"DELETE FROM {table} WHERE detail_id IN (SELECT detail_id FROM gone)")
        db.execute("DELETE FROM counter_sales WHERE booking_id IN (SELECT booking_id FROM counter)")
        removed = db.execute("DELETE FROM bookings WHERE booking_id IN (SELECT booking_id FROM gone UNION SELECT booking_id FROM counter)").rowcount
        db.execute("DELETE FROM shows WHERE is_demo=1 AND NOT EXISTS (SELECT 1 FROM booking_details d WHERE d.show_id=shows.show_id) "
                   f"AND screen_id IN (SELECT screen_id FROM screens WHERE theatre_id IN ({marks(ids)}))", ids)
        # A sample offer that a real customer used stays on their receipt, but is switched off.
        db.execute(f"DELETE FROM offers WHERE is_demo=1 AND theatre_id IN ({marks(ids)}) "
                   "AND NOT EXISTS (SELECT 1 FROM booking_details d WHERE d.offer_code=offers.code)", ids)
        db.execute(f"UPDATE offers SET is_active=0 WHERE is_demo=1 AND theatre_id IN ({marks(ids)})", ids)
        db.execute("DELETE FROM users WHERE email LIKE 'sample%@cinetrack.invalid' "
                   "AND NOT EXISTS (SELECT 1 FROM booking_details d WHERE d.user_id=users.user_id)")
        db.execute("DROP TABLE gone")
        db.execute("DROP TABLE counter")
        audit.record(db, actor, "remove_samples", "theatre", ",".join(map(str, ids)), f"{removed} bookings")
    return removed
