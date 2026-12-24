# Project report: CineTrack 3D

## Abstract

CineTrack 3D is a cinema booking and theatre management platform built with Python, Streamlit and SQLite. Its main idea is that a seat plan says little about how a seat feels. Customers explore a 3D auditorium, sit in any seat and see the screen from there before they pay. Every seat's colour is its live status in the database.

## 1. Requirement analysis

**Users**

| Role | Needs |
|---|---|
| Customer | Find films and theatres, choose seats, pay, get a ticket, cancel |
| Theatre owner | Watch bookings arrive, see collection and customers per film, add and view booking records, manage shows, prices, offers, seats, cancellations and entry for their own theatres |
| Super Admin | Everything, plus theatres, films, staff access and the booking register |

**Mandatory features:** add records, view records, total tickets, most booked movie, movie-wise ticket count, and box-office collection per movie.

**Rules that shaped the design**

- A seat can be sold only once per show.
- A booking exists only after the server verifies a payment.
- Amounts are calculated on the server.
- Sample data is labelled. Analytics never invent numbers.
- Films from TMDB cannot be booked without a real show.

## 2. Database design

The mandatory `bookings` table is unchanged, and related tables extend it. Important rules are enforced in the database itself: triggers reject overlapping shows, and a partial unique index rejects double booking. See [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md).

## 3. Application

Logic is in `services/`, separate from both interfaces. The customer portal is one component that receives data and returns events. The admin console uses normal Streamlit widgets. See [ARCHITECTURE.md](ARCHITECTURE.md).

| Module | Responsibility |
|---|---|
| `auth` | Accounts, sessions, roles |
| `catalogue`, `location`, `tmdb` | Films, theatres, shows, distance, film details |
| `layout`, `recommend` | Hall geometry, view scores, best seats |
| `tools/hall` | The 3D hall, built and lit in Blender |
| `booking` | Availability, holds, pricing, orders |
| `gateways`, `payments` | Razorpay, verification, confirmation, refunds, webhooks |
| `tickets` | QR, PDF, check-in |
| `analytics`, `models/forecast` | Live dashboard, reports, price suggestions, forecasting |
| `sample` | Marked sample sales that can be loaded and removed |

## 4. Testing

Backend tests cover each rule, including races between threads. Browser tests run the real app in Chrome and click seats on the WebGL canvas. Results are in [TESTING_REPORT.md](TESTING_REPORT.md).

## 5. Limitations

- SQLite allows one writer at a time. Use one application server.
- Razorpay and TMDB code is tested with stand-in responses. It still needs a run with real test keys.
- The session cookie is set by JavaScript, so it cannot be `HttpOnly`. Escaping all output reduces the risk.
- PDF tickets use built-in fonts that cover Latin letters only.
- The GST rates and convenience fee in `config.py` are settings to confirm, not tax advice.
- Portal data is loaded for a whole page at once. Large catalogues would need paging.

## 6. Future work

PostgreSQL, SMS or WhatsApp tickets, seat maps imported from theatre plans, and loyalty points.

## 7. Deployment

1. Use one Linux server or container with a persistent disk for `database/`.
2. Put Nginx or Caddy in front with HTTPS. Send `/webhooks/razorpay` to port 8600 and everything else to Streamlit, with WebSockets allowed.
3. Run the app and the webhook server as two services.
4. Provide secrets as environment variables, including a fixed `APP_SECRET`. Changing it invalidates issued tickets.
5. Set `DEMO_DATA=false` and `ENABLE_PAYMENT_SIMULATOR=false`.
6. Schedule `python manage.py backup` and copy the files elsewhere.

Streamlit Community Cloud suits a demonstration only. Its disk is temporary, so bookings are lost on restart, and it cannot run the webhook server.

## Conclusion

The project meets the five mandatory requirements and adds a complete booking workflow around them. The 3D hall is not decoration: each seat is a database row that can be viewed, held, bought, cancelled and checked in.
