"""Starting data: real films, and labelled sample theatres with sample showtimes.

Film facts were checked in December 2026. The theatres and their programmes are
invented for demonstration (theatres.is_sample=1); real ones are registered in
the Theatre Owner console. Pictures are stills from each film's official
trailer, loaded from YouTube and cropped as described in `art`.
"""
import json
import random
import sqlite3
from datetime import timedelta

import config
from database import now, one, query, transaction
from services import auth, catalogue


def _still(video, name="maxresdefault", top=0, bottom=0, x=.5):
    """A trailer still: how much to cut off the top and bottom, and where the subject is."""
    return f"https://i.ytimg.com/vi/{video}/{name}.jpg", {"top": top, "bottom": bottom, "x": x}


# "runtime": None means the length is not announced yet.
MOVIES = [
    dict(title="Avengers: Doomsday", language="English", genres="Action,Sci-Fi", runtime=150, release_date="2026-12-18",
         featured=1, accent="#5fbf7a", trailer="Wb8Tq_HD4E8",
         cast="Robert Downey Jr.,Chris Evans,Chris Hemsworth,Pedro Pascal,Paul Rudd,Anthony Mackie,Florence Pugh,Vanessa Kirby",
         backdrop=_still("Wb8Tq_HD4E8", bottom=.27), poster=_still("Wb8Tq_HD4E8", bottom=.27),
         overview="Doctor Doom forces the Avengers, the Fantastic Four and the X-Men to stand together, or lose every world they call home."),
    dict(title="King", local="किंग", language="Hindi", genres="Action,Thriller", runtime=197, release_date="2026-12-24",
         featured=1, accent="#d8483a", trailer="8mU6h4AriWU",
         cast="Shah Rukh Khan,Deepika Padukone,Abhishek Bachchan,Suhana Khan,Anil Kapoor,Jackie Shroff,Rani Mukerji",
         backdrop=_still("Uu2QK9Z9X5E", "maxres3", .13, .13, .54), poster=_still("Uu2QK9Z9X5E", "maxres3", .13, .13, .55),
         overview="Shah Rukh Khan leads Siddharth Anand's action thriller, with Deepika Padukone, Abhishek Bachchan and Suhana Khan in her first cinema release."),
    dict(title="The Devil", local="ಡೆವಿಲ್", language="Kannada", genres="Action,Thriller", runtime=169, release_date="2025-12-11",
         featured=1, accent="#e0683c", trailer="p3rOLWgkXPo",
         cast="Darshan,Rachana Rai,Mahesh Manjrekar,Achyuth Kumar,Sharmiela Mandre",
         backdrop=_still("sOtgIWCCwAA", "maxres2", .13, .15, .57), poster=_still("TLxvZTmo7E4", "maxres2", .13, .13, .43),
         overview="Darshan plays both the hero and the man he has to stop in a political action thriller about power and the face it wears."),
    dict(title="Dune: Part Three", language="English", genres="Sci-Fi,Adventure", runtime=150, release_date="2026-12-18",
         featured=1, accent="#d9a066", trailer="rGNc8RRggzo",
         cast="Timothée Chalamet,Zendaya,Jason Momoa,Florence Pugh,Rebecca Ferguson,Anya Taylor-Joy,Robert Pattinson,Javier Bardem",
         backdrop=_still("rGNc8RRggzo", "maxres1", .10, .10), poster=_still("rGNc8RRggzo", "maxresdefault", .10, .10, .60),
         overview="Paul Atreides rules as Emperor and has to face what his holy war has cost. The last film of Denis Villeneuve's trilogy."),
    dict(title="Kaatera", local="ಕಾಟೇರ", language="Kannada", genres="Action,Drama", runtime=183, release_date="2023-12-29",
         featured=1, accent="#c98a3b", trailer="L1KYlnMRtqc",
         cast="Darshan,Aradhana Ram,Jagapathi Babu,Kumar Govind",
         backdrop=_still("qEWHbDJqafs", "maxres3", x=.73), poster=_still("qEWHbDJqafs", "maxres3", x=.73),
         overview="In a 1970s Karnataka village, one man stands up for the people who work its land. Inspired by a real incident."),
    dict(title="Ramayana", local="रामायण", language="Hindi", genres="Fantasy,Drama", runtime=195, release_date="2026-11-05",
         featured=1, accent="#e2b04a", trailer="llLHwxkZ02k",
         cast="Ranbir Kapoor,Yash,Sai Pallavi,Ravi Dubey",
         backdrop=_still("YleIZgpTF6w", "maxres2", .04, .04, .54), poster=_still("YleIZgpTF6w", "maxres2", .04, .04, .54),
         look=dict(actor="Yash", role="Ravana", video="h8zcnJuQDsM", hero=_still("h8zcnJuQDsM", "maxres1", .035, .035, .54),
                   wide=("img/ravana.jpg", {"x": .515}),
                   text="Ten heads, one throne, and no fear of any god. Watch the Ravana Tandav, then see the king of Lanka on the big screen."),
         overview="Prince Rama's life, from his childhood in Ayodhya to the start of a fourteen-year exile. The first of two films."),
    dict(title="Roberrt", local="ರಾಬರ್ಟ್", language="Kannada", genres="Action,Drama", runtime=166, release_date="2021-03-11",
         accent="#cf5b3a", trailer="IBPdSqV2gjs", cast="Darshan,Jagapathi Babu,Vinod Prabhakar,Asha Bhat,Ravi Kishan",
         backdrop=_still("IBPdSqV2gjs", "maxres1", .13, .13), poster=_still("IBPdSqV2gjs", "maxresdefault", x=.803),
         overview="A quiet cook is raising a small boy in Lucknow. Then a violent past comes looking for him by another name."),
    dict(title="Kranti", local="ಕ್ರಾಂತಿ", language="Kannada", genres="Action,Drama", runtime=163, release_date="2023-01-26",
         accent="#c94f4f", trailer="IypndIAmCAw", cast="Darshan,Rachita Ram,V. Ravichandran,Tarun Arora",
         backdrop=_still("blKVK71sAl8", "maxres2", .13, .13, .42), poster=_still("blKVK71sAl8", "maxresdefault", x=.72),
         overview="A successful businessman comes home to find his old government school under threat, and decides to fight for it."),
    dict(title="Yajamana", local="ಯಜಮಾನ", language="Kannada", genres="Action,Drama", runtime=164, release_date="2019-03-01",
         accent="#d9a441", trailer="A65l7LrbAQg", cast="Darshan,Rashmika Mandanna,Tanya Hope,Dhananjay",
         backdrop=_still("A65l7LrbAQg", "maxres1", .12, .13), poster=_still("_q_s2069sQ0", "maxresdefault", 0, .30),
         overview="When a corporate giant sets out to swallow a village's oil trade, one villager rallies the local makers against it."),
    dict(title="Kantara: Chapter 1", local="ಕಾಂತಾರ", language="Kannada", genres="Action,Fantasy", runtime=169, release_date="2025-10-02",
         accent="#d1742f", trailer="TMQUFhWm8C0", cast="Rishab Shetty,Jayaram,Rukmini Vasanth,Gulshan Devaiah",
         backdrop=_still("TMQUFhWm8C0", "maxres3", .13, .13, .40), poster=_still("TMQUFhWm8C0", "maxres2", .13, .13, .55),
         overview="Long before the first film, on the coast of old Karnataka, the legend and the quarrel over the forest begin."),
    dict(title="Love & War", local="लव एंड वॉर", language="Hindi", genres="Romance,Drama", runtime=None, release_date="2027-01-21",
         accent="#c46a5a", trailer="YbtQQ98BG1c", cast="Ranbir Kapoor,Alia Bhatt,Vicky Kaushal",
         backdrop=_still("YbtQQ98BG1c", "maxresdefault", .10, .32), poster=_still("YbtQQ98BG1c", "maxres1", .10, .10, .48),
         overview="Two air force pilots are friends, until they fall in love with the same woman. Directed by Sanjay Leela Bhansali."),
    dict(title="Varanasi", local="వారణాసి", language="Telugu", genres="Action,Adventure", runtime=None, release_date="2027-04-07",
         accent="#e08a3c", trailer="GFCvD76qwPA", cast="Mahesh Babu,Priyanka Chopra,Prithviraj Sukumaran",
         backdrop=_still("GFCvD76qwPA", "maxres2"), poster=_still("GFCvD76qwPA", "maxres3", x=.53),
         overview="S. S. Rajamouli sends Mahesh Babu on an adventure across continents and across time."),
]

# name, address, locality, city, latitude, longitude, amenities, screens (name, rows, seats per row)
THEATRES = [
    ("CineTrack Indiranagar", "100 Feet Road, Indiranagar, Bengaluru 560038", "Indiranagar", "Bengaluru",
     12.9719, 77.6412, "Parking,Dolby Atmos,Recliners,Food Court,Wheelchair Access", [("Aurora", 10, 12), ("Nebula", 8, 10)]),
    ("CineTrack Jayanagar", "11th Main, 4th Block, Jayanagar, Bengaluru 560011", "Jayanagar", "Bengaluru",
     12.9293, 77.5824, "Parking,Food Court,Wheelchair Access", [("Screen 1", 10, 12)]),
    ("CineTrack Whitefield", "ITPL Main Road, Whitefield, Bengaluru 560066", "Whitefield", "Bengaluru",
     12.9863, 77.7366, "Parking,Dolby Atmos,EV Charging,Wheelchair Access", [("Grand", 12, 16)]),
    ("CineTrack Mysuru", "Devaraj Urs Road, Mysuru 570001", "Devaraja Mohalla", "Mysuru",
     12.3090, 76.6500, "Parking,Food Court", [("Screen 1", 10, 12)]),
    ("CineTrack Banjara Hills", "Road No. 1, Banjara Hills, Hyderabad 500034", "Banjara Hills", "Hyderabad",
     17.4156, 78.4347, "Parking,Dolby Atmos,Recliners,Wheelchair Access", [("Screen 1", 10, 12)]),
    ("CineTrack T. Nagar", "Usman Road, T. Nagar, Chennai 600017", "T. Nagar", "Chennai",
     13.0418, 80.2341, "Parking,Food Court,Wheelchair Access", [("Screen 1", 10, 12)]),
    ("CineTrack Andheri", "Link Road, Andheri West, Mumbai 400053", "Andheri West", "Mumbai",
     19.1364, 72.8296, "Parking,Dolby Atmos,Recliners,Food Court", [("Screen 1", 10, 12)]),
    ("CineTrack Kothrud", "Karve Road, Kothrud, Pune 411038", "Kothrud", "Pune",
     18.5074, 73.8077, "Parking,Wheelchair Access", [("Screen 1", 10, 12)]),
    ("CineTrack Connaught Place", "Inner Circle, Connaught Place, New Delhi 110001", "Connaught Place", "Delhi",
     28.6315, 77.2167, "Food Court,Dolby Atmos,Wheelchair Access", [("Screen 1", 10, 12)]),
]

FOOD = [
    ("Classic Salted Popcorn", "Popcorn", "Large tub, freshly popped", 22000, "img/food/salted-popcorn.webp"),
    ("Caramel Popcorn", "Popcorn", "Large tub, slow-cooked caramel", 28000, "img/food/caramel-popcorn.webp"),
    ("Cola", "Drinks", "500 ml, chilled", 12000, "img/food/cola.webp"),
    ("Fresh Lime Soda", "Drinks", "Sweet, salted or both", 14000, "img/food/lime-soda.webp"),
    ("Loaded Nachos", "Nachos", "Cheese, salsa and jalapenos", 24000, "img/food/nachos.webp"),
    ("Paneer Tikka Roll", "Snacks", "Grilled, with mint chutney", 19000, "img/food/paneer-roll.webp"),
    ("Samosa Pair", "Snacks", "Two, with tamarind chutney", 11000, "img/food/samosa.webp"),
    ("Duo Combo", "Combos", "Large popcorn and two colas", 42000, "img/food/duo-combo.webp"),
]

OFFERS = [
    ("CINE10", "10% off any booking", "Save 10% on tickets, up to ₹150.", 10, 15000, 1),
    ("SQUAD15", "Bring the squad", "15% off tickets when you book four or more, up to ₹400.", 15, 40000, 4),
]

TIMES = ("09:45", "13:30", "17:15", "21:00")        # far enough apart for the longest film
SHOW_DAYS = 7
KANNADA_CITIES = ("Bengaluru", "Mysuru")
PLANNED_RUNTIME = 150                               # used only until a film's length is announced


def seed_reference():
    """Food menu and offers: real, editable records used by every order."""
    with transaction() as db:
        db.executemany("INSERT OR IGNORE INTO food_items (name,category,description,price,image) VALUES (?,?,?,?,?)", FOOD)
        db.executemany("UPDATE food_items SET image=? WHERE name=? AND image=''", [(f[4], f[0]) for f in FOOD])
        db.executemany("INSERT OR IGNORE INTO offers (code,title,description,percent,max_discount,min_tickets) "
                       "VALUES (?,?,?,?,?,?)", OFFERS)


def seed_films():
    """Add the real films that are not in the catalogue yet. Admin edits are kept."""
    with transaction() as db:
        for f in MOVIES:
            if db.execute("SELECT 1 FROM movies WHERE title=? OR trailer_key=?", (f["title"], f["trailer"])).fetchone():
                continue
            (backdrop, b_crop), (poster, p_crop) = f["backdrop"], f["poster"]
            art = {"b": b_crop, "p": p_crop}
            if "look" in f:                 # one character shown on the home page
                look = dict(f["look"])
                for key in ("hero", "wide"):
                    url, crop = look[key]
                    look[key] = {"url": url, **crop}
                art["look"] = look
            db.execute("INSERT INTO movies (title,title_local,overview,genres,language,runtime,runtime_confirmed,release_date,"
                       "cast_names,poster,backdrop,art,trailer_key,accent,is_featured) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (f["title"], f.get("local", ""), f["overview"], f["genres"], f["language"],
                        f["runtime"] or PLANNED_RUNTIME, int(bool(f["runtime"])), f["release_date"], f["cast"], poster, backdrop,
                        json.dumps(art), f["trailer"], f["accent"], f.get("featured", 0)))


def seed_theatres():
    """Sample theatres and screens. Runs once; later calls add nothing."""
    with transaction() as db:
        if db.execute("SELECT 1 FROM theatres WHERE is_sample=1").fetchone():
            return
        for name, address, locality, city, lat, lon, amenities, screens in THEATRES:
            theatre_id = db.execute(
                "INSERT INTO theatres (name,address,locality,city,latitude,longitude,amenities,is_sample) "
                "VALUES (?,?,?,?,?,?,?,1)", (name, address, locality, city, lat, lon, amenities)).lastrowid
            for screen_name, rows, per_row in screens:
                catalogue.insert_screen(db, theatre_id, screen_name, rows, per_row)


def _programme(pick, films, city):
    """Four different films for one screen and day: new releases and local-language films come up more often."""
    recent = (catalogue.today() - timedelta(days=60)).isoformat()

    def weight(film):
        local = 3 if film["language"] == "Kannada" and city in KANNADA_CITIES else 1
        return local * (4 if film["release_date"] >= recent else 1)
    pool, chosen = list(films), []
    while pool and len(chosen) < len(TIMES):
        film = pick.choices(pool, [weight(f) for f in pool])[0]
        pool.remove(film)
        chosen.append(film)
    return chosen


def extend_sample_shows():
    """Keep the next seven days of sample theatres scheduled. Safe to repeat."""
    titles = [f["title"] for f in MOVIES]
    films = [m for m in query("SELECT * FROM movies WHERE is_active=1 AND runtime_confirmed=1 AND release_date<=? "
                              "ORDER BY movie_id", (catalogue.today().isoformat(),)) if m["title"] in titles]
    screens = query("SELECT sc.*, t.amenities, t.city FROM screens sc JOIN theatres t USING (theatre_id) "
                    "WHERE t.is_sample=1 AND t.is_active=1")
    with transaction() as db:
        for day in catalogue.next_days(SHOW_DAYS):
            for screen in screens:
                if db.execute("SELECT 1 FROM shows WHERE screen_id=? AND show_date=?",
                              (screen["screen_id"], day)).fetchone():
                    continue
                pick = random.Random(f"{day}-{screen['screen_id']}")
                for time, movie in zip(TIMES, _programme(pick, films, screen["city"])):
                    formats = ["2D"]
                    if "Dolby Atmos" in screen["amenities"]:
                        formats.append("Premium 2D")
                    if movie["title"].startswith("Avengers"):
                        formats.append("3D")
                    fmt = pick.choice(formats)
                    base = 14000 + 3000 * (time >= "17:00") + 4000 * (fmt != "2D")
                    try:
                        catalogue.insert_show(db, movie["movie_id"], screen["screen_id"], movie["runtime"], day, time,
                                              movie["language"], fmt,
                                              {"Silver": base, "Gold": base + 6000, "Premium": base + 16000,
                                               "Accessible": base})
                    except sqlite3.IntegrityError:
                        continue            # an owner's show already uses this slot


def ensure_demo_accounts():
    """One customer and one theatre owner from .env, for trying both sides of the app."""
    people = (("Demo Customer", config.DEMO_CUSTOMER_EMAIL, "9000000010", config.DEMO_CUSTOMER_PASSWORD, "customer"),
              ("Demo Owner", config.DEMO_OWNER_EMAIL, "9000000011", config.DEMO_OWNER_PASSWORD, "theatre_admin"))
    for name, email, mobile, password, role in people:
        if not email or not password or "change-me" in password or one("SELECT 1 FROM users WHERE email=?", (email,)):
            continue
        user = auth.register(name, email, mobile, password, role)
        if role == "theatre_admin":
            with transaction() as db:
                db.execute("INSERT INTO theatre_admins SELECT ?, theatre_id FROM theatres WHERE is_sample=1", (user["user_id"],))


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
    from services import tmdb
    migrate()
    seed_reference()
    ensure_super_admin()
    if config.DEMO_DATA:
        seed_films()
        tmdb.dress_catalogue()
        seed_theatres()
        ensure_demo_accounts()
        extend_sample_shows()
