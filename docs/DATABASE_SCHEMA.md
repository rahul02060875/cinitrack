# Database schema

SQLite file: `database/theatre.db`. Definition: the files in `database/migrations/`. To change the schema, add the next number, such as `005_name.sql`. `manage.py init` applies each file once and records it in `schema_migrations`.

Amounts are integer paise. Instants are UTC epoch seconds. Dates are ISO text in Indian time.

## Mandatory table

```sql
CREATE TABLE bookings (
    booking_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_name TEXT NOT NULL,
    movie_name    TEXT NOT NULL,
    show_date     DATE NOT NULL,
    ticket_count  INTEGER NOT NULL
);
```

It has exactly the five required columns. Extra details live in `booking_details`, which points to it. A cancelled booking keeps its `bookings` row, because that table records sales. The theatre analytics exclude cancellations.

### Counter sales and collection

A theatre owner's own booking records are counter sales. `counter_sales` stores which theatre sold each one and the ticket price at that moment, so `bookings` keeps its five columns:

```sql
CREATE TABLE counter_sales (
    booking_id   INTEGER PRIMARY KEY REFERENCES bookings(booking_id) ON DELETE CASCADE,
    theatre_id   INTEGER NOT NULL REFERENCES theatres(theatre_id),
    ticket_price INTEGER NOT NULL CHECK (ticket_price > 0),
    is_demo      INTEGER NOT NULL DEFAULT 0,
    sold_at      INTEGER NOT NULL DEFAULT 0
);
```

The view `booking_sales` joins online and counter sales. Box-office collection is a sum over it:

| Source | Collection |
|---|---|
| Online | Ticket subtotal minus discount. Food, fees and tax are not included |
| Counter | Ticket count × the theatre's counter price |
| Cancelled | Not counted |

Customers are counted once per film. Online customers are matched by account, and counter customers by name, so two people with the same name count as one.

### Sample sales

`is_demo` is 1 on the rows that **Load sample sales** creates in `booking_details`, `counter_sales`, `shows` and `offers`. **Remove sample sales** deletes exactly those rows and the `bookings` rows that belong to them. An offer that a real customer used is kept for their receipt and switched off.

## ER diagram

```mermaid
erDiagram
  user_roles ||--o{ users : has
  users ||--o{ theatre_admins : manages
  theatres ||--o{ theatre_admins : "managed by"
  theatres ||--o{ screens : contains
  screens ||--o{ seats : contains
  screens ||--o{ shows : hosts
  movies ||--o{ shows : "shown in"
  shows ||--o{ show_prices : priced
  shows ||--o{ price_suggestions : suggests
  shows ||--o{ seat_reservations : holds
  seats ||--o{ seat_reservations : "held as"
  users ||--o{ seat_reservations : makes
  users ||--o{ booking_details : places
  shows ||--o{ booking_details : for
  offers ||--o{ booking_details : discounts
  theatres |o--o{ offers : "makes, or none for all"
  bookings ||--o| booking_details : "detailed by"
  bookings ||--o| counter_sales : "sold at counter"
  theatres ||--o{ counter_sales : sells
  booking_details ||--|{ booking_seats : includes
  seats ||--o{ booking_seats : "sold as"
  booking_details ||--o{ booking_food : includes
  food_items ||--o{ booking_food : "ordered as"
  booking_details ||--o{ payments : "paid by"
  booking_details ||--o{ refunds : refunded
  booking_details ||--o| tickets : issues
  users ||--o{ favourites : saves
  users ||--o{ audit_logs : causes
  bookings {
    int booking_id PK
    text customer_name
    text movie_name
    date show_date
    int ticket_count
  }
  booking_details {
    int detail_id PK
    int booking_id FK
    text reference UK
    text status
    int total
  }
  booking_seats {
    int detail_id PK
    int seat_id PK
    int show_id FK
    text status
  }
  payments {
    int payment_row_id PK
    text order_id UK
    text payment_id UK
    int amount
    text status
  }
  shows {
    int show_id PK
    int movie_id FK
    int screen_id FK
    int starts_at
    int ends_at
  }
```

## Tables

| Table | Purpose | Key constraints |
|---|---|---|
| `users`, `user_roles` | Accounts and the three roles | Email unique, ignoring case |
| `user_sessions`, `password_resets` | Logins and reset codes | Only hashes are stored |
| `rate_events` | Recent sensitive attempts | |
| `theatres`, `theatre_admins` | Venues and who manages them | Coordinates in range. Name unique in a city |
| `screens`, `seats` | Halls and physical seats | Row, number and label unique in a screen |
| `counter_sales` | Theatre and price of each counter record | One per booking. Price above zero |
| `movies` | Film catalogue, with titles in their own script | `tmdb_id` unique |
| `shows`, `show_prices` | Schedule and price per category | Triggers reject overlapping shows. Price above zero |
| `price_suggestions` | Pricing ideas awaiting a decision | One pending suggestion per show |
| `seat_reservations` | Five-minute holds | Primary key `(show_id, seat_id)` |
| `offers` | Discounts, for one theatre or for all (`theatre_id` empty) | Code is the primary key. Range checks |
| `food_items` | Menu with pictures | Price above zero |
| `booking_details` | The order and its price breakdown | Total must equal its parts. A confirmed order must have a `booking_id` |
| `booking_seats`, `booking_food` | Order lines, with the price paid | One confirmed sale per seat and show |
| `payments` | Gateway orders and results | Order id and payment id unique |
| `refunds` | Refund tracking | One refund per payment |
| `webhook_events` | Processed webhook ids | Event id is the primary key |
| `tickets` | QR code and check-in time | One per order. Code unique |
| `favourites`, `audit_logs`, `api_cache` | Saved items, admin history, TMDB cache | |
| `simulator_payments` | Development simulator only | |

## Order status

```mermaid
stateDiagram-v2
  [*] --> pending
  pending --> confirmed: payment verified
  pending --> expired: replaced by a changed order
  expired --> confirmed: late payment, seats free
  pending --> refunded_unfulfilled: paid, seats taken
  expired --> refunded_unfulfilled: paid, seats taken
  confirmed --> cancellation_requested: customer asks
  cancellation_requested --> confirmed: declined
  cancellation_requested --> cancelled: approved
  confirmed --> cancelled: show cancelled
```

## Concurrency

WAL mode lets people read while someone writes. Each connection turns on foreign keys and waits up to 15 seconds for a lock. SQLite allows one writer at a time, which suits a single server. For several servers, move to PostgreSQL.
