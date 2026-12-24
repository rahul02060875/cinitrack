-- CineTrack 3D schema. Money is stored in integer paise, instants in UTC epoch
-- seconds, and calendar dates as ISO text (YYYY-MM-DD) in Indian time.

-- 1. MANDATORY ASSESSMENT TABLE: exactly these five columns, never altered.
CREATE TABLE bookings (
    booking_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_name TEXT NOT NULL,
    movie_name    TEXT NOT NULL,
    show_date     DATE NOT NULL,
    ticket_count  INTEGER NOT NULL
);
CREATE INDEX idx_bookings_movie ON bookings(movie_name);

-- 2. Accounts and access control
CREATE TABLE user_roles (
    role_id INTEGER PRIMARY KEY,
    name    TEXT NOT NULL UNIQUE
);
INSERT INTO user_roles VALUES (1,'customer'),(2,'theatre_admin'),(3,'super_admin');

CREATE TABLE users (
    user_id       INTEGER PRIMARY KEY AUTOINCREMENT,
    role_id       INTEGER NOT NULL DEFAULT 1 REFERENCES user_roles(role_id),
    full_name     TEXT NOT NULL,
    email         TEXT NOT NULL UNIQUE COLLATE NOCASE,
    mobile        TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    is_active     INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0,1)),
    created_at    INTEGER NOT NULL
);

CREATE TABLE user_sessions (          -- only a hash of the browser token is kept
    token_hash TEXT PRIMARY KEY,
    user_id    INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    expires_at INTEGER NOT NULL
);

CREATE TABLE password_resets (
    user_id    INTEGER PRIMARY KEY REFERENCES users(user_id) ON DELETE CASCADE,
    code_hash  TEXT NOT NULL,
    expires_at INTEGER NOT NULL
);

CREATE TABLE rate_events (
    rate_key   TEXT NOT NULL,
    created_at INTEGER NOT NULL
);
CREATE INDEX idx_rate_events ON rate_events(rate_key, created_at);

-- 3. Theatres, screens and physical seats
CREATE TABLE theatres (
    theatre_id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name                TEXT NOT NULL,
    address             TEXT NOT NULL,
    locality            TEXT NOT NULL,
    city                TEXT NOT NULL,
    latitude            REAL NOT NULL CHECK (latitude BETWEEN -90 AND 90),
    longitude           REAL NOT NULL CHECK (longitude BETWEEN -180 AND 180),
    amenities           TEXT NOT NULL DEFAULT '',      -- comma separated
    cancel_cutoff_hours INTEGER NOT NULL DEFAULT 4 CHECK (cancel_cutoff_hours >= 0),
    refund_percent      INTEGER NOT NULL DEFAULT 80 CHECK (refund_percent BETWEEN 0 AND 100),
    is_sample           INTEGER NOT NULL DEFAULT 0 CHECK (is_sample IN (0,1)),
    is_active           INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0,1)),
    UNIQUE (name, city)
);
CREATE INDEX idx_theatres_city ON theatres(city);

CREATE TABLE theatre_admins (
    user_id    INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    theatre_id INTEGER NOT NULL REFERENCES theatres(theatre_id) ON DELETE CASCADE,
    PRIMARY KEY (user_id, theatre_id)
);

CREATE TABLE screens (
    screen_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    theatre_id    INTEGER NOT NULL REFERENCES theatres(theatre_id),
    name          TEXT NOT NULL,
    row_count     INTEGER NOT NULL CHECK (row_count BETWEEN 3 AND 20),
    seats_per_row INTEGER NOT NULL CHECK (seats_per_row BETWEEN 4 AND 24),
    UNIQUE (theatre_id, name)
);

CREATE TABLE seats (
    seat_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    screen_id INTEGER NOT NULL REFERENCES screens(screen_id) ON DELETE CASCADE,
    row_index INTEGER NOT NULL,       -- 0 is the row nearest the screen
    number    INTEGER NOT NULL,       -- 1 is the leftmost seat facing the screen
    label     TEXT NOT NULL,
    category  TEXT NOT NULL CHECK (category IN ('Silver','Gold','Premium','Accessible')),
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0,1)),
    UNIQUE (screen_id, row_index, number),
    UNIQUE (screen_id, label)
);

-- 4. Films and shows
CREATE TABLE movies (
    movie_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    tmdb_id      INTEGER UNIQUE,
    title        TEXT NOT NULL,
    overview     TEXT NOT NULL DEFAULT '',
    genres       TEXT NOT NULL DEFAULT '',             -- comma separated
    language     TEXT NOT NULL,
    runtime      INTEGER NOT NULL CHECK (runtime BETWEEN 1 AND 600),
    release_date DATE,
    cast_names   TEXT NOT NULL DEFAULT '',             -- comma separated
    poster       TEXT NOT NULL DEFAULT '',
    backdrop     TEXT NOT NULL DEFAULT '',
    trailer_key  TEXT NOT NULL DEFAULT '',             -- YouTube video id
    tmdb_rating  REAL,
    accent       TEXT NOT NULL DEFAULT '#8b5cf6',
    is_featured  INTEGER NOT NULL DEFAULT 0 CHECK (is_featured IN (0,1)),
    is_sample    INTEGER NOT NULL DEFAULT 0 CHECK (is_sample IN (0,1)),
    is_active    INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0,1))
);

CREATE TABLE shows (
    show_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    movie_id  INTEGER NOT NULL REFERENCES movies(movie_id),
    screen_id INTEGER NOT NULL REFERENCES screens(screen_id),
    show_date DATE NOT NULL,
    show_time TEXT NOT NULL,
    starts_at INTEGER NOT NULL,
    ends_at   INTEGER NOT NULL,       -- includes the cleaning turnaround
    language  TEXT NOT NULL,
    format    TEXT NOT NULL,
    status    TEXT NOT NULL DEFAULT 'scheduled' CHECK (status IN ('scheduled','cancelled')),
    CHECK (ends_at > starts_at)
);
CREATE INDEX idx_shows_movie ON shows(movie_id, starts_at);
CREATE INDEX idx_shows_screen ON shows(screen_id, starts_at);

-- Overlap protection lives in the database, so no code path can bypass it.
CREATE TRIGGER trg_show_overlap_insert BEFORE INSERT ON shows
WHEN NEW.status = 'scheduled' AND EXISTS (
    SELECT 1 FROM shows s WHERE s.screen_id = NEW.screen_id AND s.status = 'scheduled'
    AND s.starts_at < NEW.ends_at AND s.ends_at > NEW.starts_at)
BEGIN SELECT RAISE(ABORT, 'show overlaps another show on this screen'); END;

CREATE TRIGGER trg_show_overlap_update BEFORE UPDATE ON shows
WHEN NEW.status = 'scheduled' AND EXISTS (
    SELECT 1 FROM shows s WHERE s.screen_id = NEW.screen_id AND s.status = 'scheduled'
    AND s.show_id <> NEW.show_id
    AND s.starts_at < NEW.ends_at AND s.ends_at > NEW.starts_at)
BEGIN SELECT RAISE(ABORT, 'show overlaps another show on this screen'); END;

CREATE TABLE show_prices (
    show_id  INTEGER NOT NULL REFERENCES shows(show_id) ON DELETE CASCADE,
    category TEXT NOT NULL CHECK (category IN ('Silver','Gold','Premium','Accessible')),
    price    INTEGER NOT NULL CHECK (price > 0),
    PRIMARY KEY (show_id, category)
);

CREATE TABLE price_suggestions (
    suggestion_id INTEGER PRIMARY KEY AUTOINCREMENT,
    show_id       INTEGER NOT NULL REFERENCES shows(show_id) ON DELETE CASCADE,
    percent       INTEGER NOT NULL,
    reason        TEXT NOT NULL,
    status        TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','approved','rejected')),
    created_at    INTEGER NOT NULL,
    decided_by    INTEGER REFERENCES users(user_id),
    decided_at    INTEGER
);
CREATE UNIQUE INDEX idx_one_pending_suggestion ON price_suggestions(show_id) WHERE status = 'pending';

-- 5. Seat locks: the UNIQUE constraint lets one customer hold a seat at a time
CREATE TABLE seat_reservations (
    show_id    INTEGER NOT NULL REFERENCES shows(show_id) ON DELETE CASCADE,
    seat_id    INTEGER NOT NULL REFERENCES seats(seat_id),
    user_id    INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    expires_at INTEGER NOT NULL,
    PRIMARY KEY (show_id, seat_id)
);
CREATE INDEX idx_reservations_expiry ON seat_reservations(expires_at);

-- 6. Orders. booking_id is filled in only after a payment is verified.
CREATE TABLE offers (
    code          TEXT PRIMARY KEY,
    title         TEXT NOT NULL,
    description   TEXT NOT NULL,
    percent       INTEGER NOT NULL CHECK (percent BETWEEN 1 AND 100),
    max_discount  INTEGER NOT NULL CHECK (max_discount > 0),
    min_tickets   INTEGER NOT NULL DEFAULT 1,
    is_active     INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0,1))
);

CREATE TABLE booking_details (
    detail_id       INTEGER PRIMARY KEY AUTOINCREMENT,
    booking_id      INTEGER UNIQUE REFERENCES bookings(booking_id),
    reference       TEXT NOT NULL UNIQUE,
    user_id         INTEGER NOT NULL REFERENCES users(user_id),
    show_id         INTEGER NOT NULL REFERENCES shows(show_id),
    status          TEXT NOT NULL DEFAULT 'pending' CHECK (status IN
                    ('pending','confirmed','cancellation_requested','cancelled','expired','refunded_unfulfilled')),
    ticket_subtotal INTEGER NOT NULL CHECK (ticket_subtotal >= 0),
    food_subtotal   INTEGER NOT NULL DEFAULT 0 CHECK (food_subtotal >= 0),
    convenience_fee INTEGER NOT NULL DEFAULT 0 CHECK (convenience_fee >= 0),
    tax             INTEGER NOT NULL DEFAULT 0 CHECK (tax >= 0),
    discount        INTEGER NOT NULL DEFAULT 0 CHECK (discount >= 0),
    total           INTEGER NOT NULL CHECK (total > 0),
    offer_code      TEXT REFERENCES offers(code),
    cancel_reason   TEXT NOT NULL DEFAULT '',
    created_at      INTEGER NOT NULL,
    confirmed_at    INTEGER,
    cancelled_at    INTEGER,
    CHECK (total = ticket_subtotal + food_subtotal + convenience_fee + tax - discount),
    CHECK (status NOT IN ('confirmed','cancellation_requested','cancelled') OR booking_id IS NOT NULL)
);
CREATE INDEX idx_details_user ON booking_details(user_id, created_at);
CREATE INDEX idx_details_show ON booking_details(show_id, status);

CREATE TABLE booking_seats (
    detail_id INTEGER NOT NULL REFERENCES booking_details(detail_id) ON DELETE CASCADE,
    show_id   INTEGER NOT NULL REFERENCES shows(show_id),
    seat_id   INTEGER NOT NULL REFERENCES seats(seat_id),
    price     INTEGER NOT NULL CHECK (price > 0),
    status    TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','confirmed','released')),
    PRIMARY KEY (detail_id, seat_id)
);
-- The final guarantee against double booking.
CREATE UNIQUE INDEX idx_one_confirmed_seat ON booking_seats(show_id, seat_id) WHERE status = 'confirmed';

CREATE TABLE food_items (
    item_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL UNIQUE,
    category    TEXT NOT NULL CHECK (category IN ('Popcorn','Drinks','Nachos','Snacks','Combos')),
    description TEXT NOT NULL DEFAULT '',
    price       INTEGER NOT NULL CHECK (price > 0),
    is_active   INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0,1))
);

CREATE TABLE booking_food (
    detail_id INTEGER NOT NULL REFERENCES booking_details(detail_id) ON DELETE CASCADE,
    item_id   INTEGER NOT NULL REFERENCES food_items(item_id),
    quantity  INTEGER NOT NULL CHECK (quantity BETWEEN 1 AND 20),
    price     INTEGER NOT NULL CHECK (price > 0),
    PRIMARY KEY (detail_id, item_id)
);

-- 7. Payments, refunds and tickets
CREATE TABLE payments (
    payment_row_id INTEGER PRIMARY KEY AUTOINCREMENT,
    detail_id      INTEGER NOT NULL REFERENCES booking_details(detail_id),
    provider       TEXT NOT NULL CHECK (provider IN ('razorpay_test','razorpay_live','simulator')),
    order_id       TEXT NOT NULL UNIQUE,
    payment_id     TEXT UNIQUE,
    amount         INTEGER NOT NULL CHECK (amount > 0),
    method         TEXT NOT NULL DEFAULT '',
    status         TEXT NOT NULL DEFAULT 'created' CHECK (status IN ('created','failed','cancelled','captured')),
    failure_reason TEXT NOT NULL DEFAULT '',
    created_at     INTEGER NOT NULL,
    updated_at     INTEGER NOT NULL
);
CREATE INDEX idx_payments_detail ON payments(detail_id);
CREATE INDEX idx_payments_status ON payments(status, updated_at);

CREATE TABLE refunds (
    refund_id         INTEGER PRIMARY KEY AUTOINCREMENT,
    detail_id         INTEGER NOT NULL REFERENCES booking_details(detail_id),
    payment_id        TEXT NOT NULL,
    amount            INTEGER NOT NULL CHECK (amount > 0),
    reason            TEXT NOT NULL,
    status            TEXT NOT NULL DEFAULT 'requested' CHECK (status IN ('requested','initiated','processed','failed')),
    gateway_refund_id TEXT UNIQUE,
    created_at        INTEGER NOT NULL,
    updated_at        INTEGER NOT NULL,
    UNIQUE (payment_id)               -- one refund per payment
);

CREATE TABLE webhook_events (
    event_id    TEXT PRIMARY KEY,
    event_type  TEXT NOT NULL,
    received_at INTEGER NOT NULL
);

CREATE TABLE simulator_payments (     -- development simulator only
    payment_id TEXT PRIMARY KEY,
    order_id   TEXT NOT NULL,
    amount     INTEGER NOT NULL,
    method     TEXT NOT NULL,
    status     TEXT NOT NULL
);

CREATE TABLE tickets (
    ticket_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    detail_id     INTEGER NOT NULL UNIQUE REFERENCES booking_details(detail_id),
    code          TEXT NOT NULL UNIQUE,
    issued_at     INTEGER NOT NULL,
    checked_in_at INTEGER,
    checked_in_by INTEGER REFERENCES users(user_id)
);

-- 8. Customer extras, API cache and audit trail
CREATE TABLE favourites (
    user_id    INTEGER NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    kind       TEXT NOT NULL CHECK (kind IN ('movie','theatre')),
    target_id  INTEGER NOT NULL,
    created_at INTEGER NOT NULL,
    PRIMARY KEY (user_id, kind, target_id)
);

CREATE TABLE api_cache (
    cache_key  TEXT PRIMARY KEY,
    body       TEXT NOT NULL,
    expires_at INTEGER NOT NULL
);

CREATE TABLE audit_logs (
    log_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER REFERENCES users(user_id),
    action     TEXT NOT NULL,
    entity     TEXT NOT NULL,
    entity_id  TEXT NOT NULL DEFAULT '',
    detail     TEXT NOT NULL DEFAULT '',
    created_at INTEGER NOT NULL
);
CREATE INDEX idx_audit_time ON audit_logs(created_at);
