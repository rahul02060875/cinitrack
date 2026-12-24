# CineTrack 3D

A cinema booking platform where you sit in your seat before you buy it. Customers walk through a 3D auditorium, pick real seats, pay and get a QR ticket. Theatre owners add booking records, schedule shows, check tickets and see what each film has collected.

Built with Python, Streamlit and SQLite. The customer portal is a bidirectional Streamlit component written in HTML, CSS and JavaScript with Three.js, GSAP and Leaflet. The auditorium was modelled and lit in Blender.

## Run it

Python 3.11 or newer. On Windows PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
Copy-Item .env.example .env          # then edit .env
.\.venv\Scripts\python manage.py init
.\.venv\Scripts\python -m streamlit run app.py
```

Open http://localhost:8501. On macOS or Linux use `.venv/bin/python`.

In `.env`, set `SUPERADMIN_EMAIL` and `SUPERADMIN_PASSWORD` before the first `init`. To complete a booking, either add Razorpay Test Mode keys or set `ENABLE_PAYMENT_SIMULATOR=true`. Details are in [docs/INSTALLATION.md](docs/INSTALLATION.md) and [docs/API_CONFIGURATION.md](docs/API_CONFIGURATION.md).

## Two kinds of user

The login page has a tab for each.

| User | Can do | Demo login |
|---|---|---|
| **Customer** | Find films, sit in seats in 3D, book, pay, get tickets, cancel | `DEMO_CUSTOMER_EMAIL` in `.env` |
| **Theatre owner** | Booking records, box-office collection, shows, prices, seats and entry for their own theatres | `DEMO_OWNER_EMAIL` in `.env` |

A third account, the Super Admin, sets up theatres and decides who owns them. Signing up always creates a customer.

## The assessment features

All of them read or write the mandatory `bookings` table. Log in as the theatre owner to see them.

| Feature | Where | Code |
|---|---|---|
| Add booking records | Bookings, Booking records | `catalogue.add_booking_record` |
| View booking records | Bookings, Booking records | `analytics.booking_records` |
| Total tickets sold | Dashboard | `analytics.total_tickets_sold` |
| Most booked movie, by tickets | Dashboard | `analytics.most_booked_movie` |
| Movie-wise ticket count | Dashboard | `analytics.movie_ticket_counts` |
| Box-office collection per movie, with customer count | Dashboard | `analytics.box_office` |

Every online booking adds its own row to `bookings` in the same transaction that confirms the seats.

## What is real and what is sample

| | |
|---|---|
| Seats, prices, showtimes, bookings, analytics | Always read from SQLite |
| Films | Real ones: Kannada, Hindi, English and Telugu. Pictures are stills from each film's official YouTube trailer |
| Theatres marked **Demo**, and their showtimes | Invented for testing, created when `DEMO_DATA=true`. They are not real cinemas or real schedules |
| Film details from TMDB | Real, only when a TMDB token is set. Never treated as local showtimes |
| Payments | Razorpay Test Mode, or a labelled local simulator. Live keys are refused unless you opt in |

## Project layout

```
app.py              entry point: start-up, session, portal or admin
config.py           settings and business rules
database.py         connections, transactions, migrations
manage.py           command-line tools
database/           SQL migrations (theatre.db is created here, not committed)
services/           business logic, no Streamlit: auth, booking, payments, tickets, tmdb, location, analytics
customer/           portal controller and page data
admin/              the six admin sections
components/         Python wrapper for the browser component
frontend/           HTML, CSS, JavaScript, Three.js auditorium, vendored libraries
models/             demand forecasting
tools/hall/         Blender scripts that build and light the 3D hall
tests/              backend and browser tests
docs/               guides, diagrams and reports
```

## Commands

| Command | Purpose |
|---|---|
| `python manage.py init` | Create or upgrade the database |
| `python manage.py create-admin` | Add a Super Admin |
| `python manage.py demo-bookings 40` | Simulated bookings for a demonstration |
| `python manage.py webhook` | Receive Razorpay webhooks on port 8600 |
| `python manage.py backup` | Consistent copy of the database |
| `python -m pytest` | Run the tests (`pip install -r requirements-dev.txt` first) |

## Documentation

[Installation](docs/INSTALLATION.md) · [API configuration](docs/API_CONFIGURATION.md) · [Architecture and data flow](docs/ARCHITECTURE.md) · [Database schema and ER diagram](docs/DATABASE_SCHEMA.md) · [Testing report](docs/TESTING_REPORT.md) · [Project report](docs/PROJECT_REPORT.md) · [Viva questions](docs/VIVA.md)

## Credits

This product uses the TMDB API but is not endorsed or certified by TMDB. Maps © OpenStreetMap contributors. Three.js (MIT), Leaflet (BSD-2-Clause), GSAP (standard no-charge licence), Anek fonts (SIL OFL). Fabric, carpet and wood photographs from [Poly Haven](https://polyhaven.com) and [ambientCG](https://ambientcg.com) (CC0).

Film titles, stills and trailers belong to their producers and are used here for a student project. Get permission, or use pictures from TMDB under its terms, before publishing the site. The same applies to `frontend/img/ravana.jpg`.
