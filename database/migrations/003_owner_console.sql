-- Food pictures, when each sale was made, and sample sales that can be removed again.
-- The mandatory `bookings` table is not touched.

ALTER TABLE food_items ADD COLUMN image TEXT NOT NULL DEFAULT '';              -- file in frontend/img/food

-- 1 marks rows made by "Load sample sales" (services/sample.py). Real bookings are always 0.
ALTER TABLE shows ADD COLUMN is_demo INTEGER NOT NULL DEFAULT 0 CHECK (is_demo IN (0,1));
ALTER TABLE booking_details ADD COLUMN is_demo INTEGER NOT NULL DEFAULT 0 CHECK (is_demo IN (0,1));

DROP VIEW booking_sales;
ALTER TABLE counter_sales ADD COLUMN is_demo INTEGER NOT NULL DEFAULT 0 CHECK (is_demo IN (0,1));
ALTER TABLE counter_sales ADD COLUMN sold_at INTEGER NOT NULL DEFAULT 0;
UPDATE counter_sales SET sold_at = COALESCE((SELECT MIN(created_at) FROM audit_logs WHERE action = 'create'
    AND entity = 'booking_record' AND entity_id = CAST(counter_sales.booking_id AS TEXT)), 0);

-- Every booking record with its theatre, when it was sold and what the tickets earned.
CREATE VIEW booking_sales AS
SELECT b.booking_id, b.customer_name, b.movie_name, b.show_date, b.ticket_count, sc.theatre_id, 'online' AS source,
       d.ticket_subtotal - d.discount AS collection, d.status = 'cancelled' AS is_cancelled,
       'user-' || d.user_id AS customer_key, d.confirmed_at AS sold_at, d.detail_id, d.is_demo
FROM bookings b JOIN booking_details d ON d.booking_id = b.booking_id
JOIN shows s ON s.show_id = d.show_id JOIN screens sc ON sc.screen_id = s.screen_id
UNION ALL
SELECT b.booking_id, b.customer_name, b.movie_name, b.show_date, b.ticket_count, c.theatre_id, 'counter',
       b.ticket_count * c.ticket_price, 0, 'name-' || lower(trim(b.customer_name)), c.sold_at, NULL, c.is_demo
FROM bookings b JOIN counter_sales c ON c.booking_id = b.booking_id;

-- The demo owner runs the whole sample chain, so a booking at any sample theatre reaches their dashboard.
INSERT OR IGNORE INTO theatre_admins (user_id, theatre_id)
SELECT u.user_id, t.theatre_id FROM users u JOIN user_roles r USING (role_id) JOIN theatres t ON t.is_sample = 1
WHERE r.name = 'theatre_admin' AND u.full_name = 'Demo Owner' AND u.mobile = '9000000011';
