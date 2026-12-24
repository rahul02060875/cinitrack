"""Labelled demonstration data. Everything here is fictional and marked is_sample=1."""
import random
import sqlite3
from datetime import timedelta

import config
from database import now, one, query, transaction
from services import auth, catalogue

# slug, title, language, genres, runtime, release offset in days, accent, featured, cast, overview
MOVIES = [
    ("neon-monsoon", "Neon Monsoon", "Kannada", "Sci-Fi,Thriller", 142, -12, "#a855f7", 1,
     "Aarav Hegde,Nila Rao,Vikram Shenoy",
     "In a Bengaluru where the rain never stops, a courier discovers that the storm is being broadcast, and that someone is listening through it."),
    ("the-last-lighthouse", "The Last Lighthouse", "English", "Thriller,Mystery", 118, -20, "#38bdf8", 1,
     "Mara Ellison,Tom Averill",
     "A keeper keeps one lamp burning on an abandoned coast. One night, a ship that sank forty years ago signals back."),
    ("ember-throne", "Ember Throne", "Telugu", "Action,Fantasy", 168, -6, "#f97316", 1,
     "Rudra Varma,Ishani Reddy,Kiran Dev",
     "When a mountain fortress wakes with fire beneath it, an exiled smith must forge a crown nobody can wear."),
    ("orbit-of-us", "Orbit of Us", "English", "Sci-Fi,Romance", 126, -9, "#818cf8", 1,
     "Lena Okafor,Jonah Pryce",
     "Two engineers on opposite sides of a ringed planet share eleven minutes of radio contact each day."),
    ("paper-moons", "Paper Moons Over Mumbai", "Hindi", "Drama,Romance", 134, -15, "#fbbf24", 0,
     "Kabir Anand,Tara Mistry",
     "A kite maker and a night-train announcer rebuild a rooftop cinema, one borrowed reel at a time."),
    ("kaveri-express", "Kaveri Express", "Tamil", "Adventure,Action", 151, -4, "#ef4444", 0,
     "Surya Prakash,Meena Selvan",
     "A mountain train loses its brakes with a wedding party on board and a very reluctant driver at the front."),
    ("spice-cartographer", "The Spice Cartographer", "Malayalam", "Adventure,Drama", 139, -18, "#10b981", 0,
     "Anoop Nair,Diya Thomas",
     "A mapmaker hired to chart the backwaters finds an island that appears only on forgeries of his own maps."),
    ("midnight-mask", "The Midnight Mask", "Kannada", "Horror,Mystery", 129, 24, "#e11d48", 0,
     "Shreya Gowda,Manoj Bhat",
     "A travelling folk troupe inherits a mask that performs on nights when no one is wearing it."),
    ("chalk-and-thunder", "Chalk & Thunder", "Hindi", "Sports,Drama", 145, 38, "#22d3ee", 0,
     "Veer Malhotra,Zoya Khan",
     "A maths teacher coaches the worst relay team in the state using nothing but geometry."),
    ("glass-tigers", "Glass Tigers", "Tamil", "Crime,Thriller", 137, 52, "#84cc16", 0,
     "Arjun Mani,Leela Raman",
     "Three glassblowers plan to replace a museum's jewel collection, and discover someone already has."),
]

# name, address, locality, city, latitude, longitude, amenities, screens (name, rows, seats per row)
THEATRES = [
    ("CineTrack Sample: Indiranagar", "100 Feet Road, Indiranagar, Bengaluru 560038", "Indiranagar", "Bengaluru",
     12.9719, 77.6412, "Parking,Dolby Atmos,Recliners,Food Court,Wheelchair Access", [("Aurora", 10, 12), ("Nebula", 8, 10)]),
    ("CineTrack Sample: Jayanagar", "11th Main, 4th Block, Jayanagar, Bengaluru 560011", "Jayanagar", "Bengaluru",
     12.9293, 77.5824, "Parking,Food Court,Wheelchair Access", [("Screen 1", 10, 12)]),
    ("CineTrack Sample: Whitefield", "ITPL Main Road, Whitefield, Bengaluru 560066", "Whitefield", "Bengaluru",
     12.9863, 77.7366, "Parking,Dolby Atmos,EV Charging,Wheelchair Access", [("Grand", 12, 16)]),
    ("CineTrack Sample: Mysuru", "Devaraj Urs Road, Mysuru 570001", "Devaraja Mohalla", "Mysuru",
     12.3090, 76.6500, "Parking,Food Court", [("Screen 1", 10, 12)]),
    ("CineTrack Sample: Banjara Hills", "Road No. 1, Banjara Hills, Hyderabad 500034", "Banjara Hills", "Hyderabad",
     17.4156, 78.4347, "Parking,Dolby Atmos,Recliners,Wheelchair Access", [("Screen 1", 10, 12)]),
    ("CineTrack Sample: T. Nagar", "Usman Road, T. Nagar, Chennai 600017", "T. Nagar", "Chennai",
     13.0418, 80.2341, "Parking,Food Court,Wheelchair Access", [("Screen 1", 10, 12)]),
    ("CineTrack Sample: Andheri", "Link Road, Andheri West, Mumbai 400053", "Andheri West", "Mumbai",
     19.1364, 72.8296, "Parking,Dolby Atmos,Recliners,Food Court", [("Screen 1", 10, 12)]),
    ("CineTrack Sample: Kothrud", "Karve Road, Kothrud, Pune 411038", "Kothrud", "Pune",
     18.5074, 73.8077, "Parking,Wheelchair Access", [("Screen 1", 10, 12)]),
    ("CineTrack Sample: Connaught Place", "Inner Circle, Connaught Place, New Delhi 110001", "Connaught Place", "Delhi",
     28.6315, 77.2167, "Food Court,Dolby Atmos,Wheelchair Access", [("Screen 1", 10, 12)]),
]

FOOD = [
    ("Classic Salted Popcorn", "Popcorn", "Large tub, freshly popped", 22000),
    ("Caramel Popcorn", "Popcorn", "Large tub, slow-cooked caramel", 28000),
    ("Cola", "Drinks", "500 ml, chilled", 12000),
    ("Fresh Lime Soda", "Drinks", "Sweet, salted or both", 14000),
    ("Loaded Nachos", "Nachos", "Cheese, salsa and jalapenos", 24000),
    ("Paneer Tikka Roll", "Snacks", "Grilled, with mint chutney", 19000),
    ("Samosa Pair", "Snacks", "Two, with tamarind chutney", 11000),
    ("Duo Combo", "Combos", "Large popcorn and two colas", 42000),
]

OFFERS = [
    ("CINE10", "10% off any booking", "Save 10% on tickets, up to Rs 150.", 10, 15000, 1),
    ("SQUAD15", "Bring the squad", "15% off tickets when you book four or more, up to Rs 400.", 15, 40000, 4),
]

TIMES = ("10:15", "13:45", "17:30", "21:15")
SHOW_DAYS = 7


def seed_reference():
    """Food menu and offers: real, editable records used by every order."""
    with transaction() as db:
        db.executemany("INSERT OR IGNORE INTO food_items (name,category,description,price) VALUES (?,?,?,?)", FOOD)
        db.executemany("INSERT OR IGNORE INTO offers (code,title,description,percent,max_discount,min_tickets) "
                       "VALUES (?,?,?,?,?,?)", OFFERS)


def seed_demo():
    """Sample films, theatres and screens. Runs once; later calls add nothing."""
    with transaction() as db:
        if db.execute("SELECT 1 FROM theatres WHERE is_sample=1").fetchone():
            return
        for slug, title, language, genres, runtime, offset, accent, featured, cast, overview in MOVIES:
            db.execute("INSERT INTO movies (title,overview,genres,language,runtime,release_date,cast_names,poster,"
                       "backdrop,accent,is_featured,is_sample) VALUES (?,?,?,?,?,?,?,?,?,?,?,1)",
                       (title, overview, genres, language, runtime,
                        (catalogue.today() + timedelta(days=offset)).isoformat(), cast,
                        f"img/posters/{slug}.jpg", f"img/backdrops/{slug}.jpg", accent, featured))
        for name, address, locality, city, lat, lon, amenities, screens in THEATRES:
            theatre_id = db.execute(
                "INSERT INTO theatres (name,address,locality,city,latitude,longitude,amenities,is_sample) "
                "VALUES (?,?,?,?,?,?,?,1)", (name, address, locality, city, lat, lon, amenities)).lastrowid
            for screen_name, rows, per_row in screens:
                catalogue.insert_screen(db, theatre_id, screen_name, rows, per_row)


def extend_sample_shows():
    """Keep the next seven days of sample theatres scheduled. Safe to repeat."""
    released = query("SELECT * FROM movies WHERE is_sample=1 AND is_active=1 AND release_date<=? ORDER BY movie_id",
                     (catalogue.today().isoformat(),))
    screens = query("SELECT sc.*, t.amenities FROM screens sc JOIN theatres t USING (theatre_id) "
                    "WHERE t.is_sample=1 AND t.is_active=1")
    if not released:
        return
    with transaction() as db:
        for day in catalogue.next_days(SHOW_DAYS):
            for screen in screens:
                if db.execute("SELECT 1 FROM shows WHERE screen_id=? AND show_date=?",
                              (screen["screen_id"], day)).fetchone():
                    continue
                pick = random.Random(f"{day}-{screen['screen_id']}")
                for time, movie in zip(TIMES, pick.sample(released, len(TIMES))):
                    fmt = pick.choice(("2D", "3D") if "Recliners" not in screen["amenities"]
                                      else ("2D", "3D", "Premium 2D"))
                    base = 14000 + 3000 * (time >= "17:00") + 4000 * (fmt != "2D")
                    try:
                        catalogue.insert_show(db, movie["movie_id"], screen["screen_id"], movie["runtime"], day, time,
                                              movie["language"], fmt,
                                              {"Silver": base, "Gold": base + 6000, "Premium": base + 16000,
                                               "Accessible": base})
                    except sqlite3.IntegrityError:
                        continue            # an admin's show already uses this slot


def ensure_super_admin():
    """Create the first administrator from .env, if there is none yet."""
    if one("SELECT 1 FROM users u JOIN user_roles r USING (role_id) WHERE r.name='super_admin'"):
        return False
    if not config.SUPERADMIN_EMAIL or not config.SUPERADMIN_PASSWORD or "change-me" in config.SUPERADMIN_PASSWORD:
        return False
    auth.register("Super Admin", config.SUPERADMIN_EMAIL, "9000000000", config.SUPERADMIN_PASSWORD, "super_admin")
    return True


def demo_bookings(count=40):
    """Optional: real bookings through the real pipeline, paid with the simulator.

    Bookings always use shows that exist, and are recorded as 'simulator'."""
    from services import booking, gateways, payments
    if gateways.mode() != "simulator":
        raise SystemExit("Demo bookings need ENABLE_PAYMENT_SIMULATOR=true and no Razorpay keys.")
    names = ["Demo Ananya", "Demo Rahul", "Demo Fatima", "Demo Joseph", "Demo Priya"]
    users = []
    for i in range(max(5, count // 8 + 1)):         # few enough each to respect the rate limits
        name = names[i % len(names)]
        email = f"demo{i + 1}@example.com"
        row = one("SELECT user_id FROM users WHERE email=?", (email,))
        users.append(auth.get_user(row["user_id"]) if row else
                     auth.register(name, email, f"98000000{i:02d}", f"demo-{random.SystemRandom().random()}"))
    shows = query("SELECT show_id FROM shows WHERE status='scheduled' AND starts_at > ?", (now() + 3600,))
    food = [f["item_id"] for f in booking.list_food()]
    made = 0
    for turn in range(count):
        user, show = users[turn % len(users)], random.choice(shows)["show_id"]
        size = random.choice((1, 2, 2, 2, 3, 4, 5))
        booking.recommend_seats(show, user["user_id"], size)
        detail_id = booking.create_order(show, user["user_id"],
                                         {random.choice(food): 1} if random.random() < .5 else {})
        order = payments.start_payment(detail_id, user)
        payment_id, signature = gateways.SimulatorGateway().pay(order["order_id"], order["amount"], "upi", True)
        payments.verify_and_confirm(order["order_id"], payment_id, signature, user["user_id"])
        made += 1
    return made


def initialise():
    """Everything the app needs at start-up."""
    from database import migrate
    migrate()
    seed_reference()
    ensure_super_admin()
    if config.DEMO_DATA:
        seed_demo()
        extend_sample_shows()
