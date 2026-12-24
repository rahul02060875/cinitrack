-- Real films, theatre owners and box-office collection.
-- The mandatory `bookings` table is not touched.

ALTER TABLE movies ADD COLUMN title_local TEXT NOT NULL DEFAULT '';           -- title in its own script
ALTER TABLE movies ADD COLUMN art TEXT NOT NULL DEFAULT '';                   -- JSON: how to crop the stills
ALTER TABLE movies ADD COLUMN runtime_confirmed INTEGER NOT NULL DEFAULT 1 CHECK (runtime_confirmed IN (0,1));
ALTER TABLE theatres ADD COLUMN counter_price INTEGER NOT NULL DEFAULT 20000 CHECK (counter_price > 0);   -- paise

-- Which theatre sold a counter ticket, and at what price. One row per counter
-- record in `bookings`, so that table keeps exactly its five columns.
CREATE TABLE counter_sales (
    booking_id   INTEGER PRIMARY KEY REFERENCES bookings(booking_id) ON DELETE CASCADE,
    theatre_id   INTEGER NOT NULL REFERENCES theatres(theatre_id),
    ticket_price INTEGER NOT NULL CHECK (ticket_price > 0)
);
CREATE INDEX idx_counter_theatre ON counter_sales(theatre_id);

-- Every booking record with its theatre and what the tickets earned.
CREATE VIEW booking_sales AS
SELECT b.booking_id, b.customer_name, b.movie_name, b.show_date, b.ticket_count, sc.theatre_id, 'online' AS source,
       d.ticket_subtotal - d.discount AS collection, d.status = 'cancelled' AS is_cancelled,
       'user-' || d.user_id AS customer_key
FROM bookings b JOIN booking_details d ON d.booking_id = b.booking_id
JOIN shows s ON s.show_id = d.show_id JOIN screens sc ON sc.screen_id = s.screen_id
UNION ALL
SELECT b.booking_id, b.customer_name, b.movie_name, b.show_date, b.ticket_count, c.theatre_id, 'counter',
       b.ticket_count * c.ticket_price, 0, 'name-' || lower(trim(b.customer_name))
FROM bookings b JOIN counter_sales c ON c.booking_id = b.booking_id;

-- Retire the fictional films. Anything that was ever booked is kept, only hidden.
DELETE FROM shows WHERE movie_id IN (SELECT movie_id FROM movies WHERE is_sample = 1)
    AND NOT EXISTS (SELECT 1 FROM booking_details d WHERE d.show_id = shows.show_id)
    AND NOT EXISTS (SELECT 1 FROM seat_reservations r WHERE r.show_id = shows.show_id);
DELETE FROM movies WHERE is_sample = 1 AND NOT EXISTS (SELECT 1 FROM shows s WHERE s.movie_id = movies.movie_id);
UPDATE movies SET is_active = 0, is_featured = 0 WHERE is_sample = 1;
DELETE FROM favourites WHERE kind = 'movie' AND target_id NOT IN (SELECT movie_id FROM movies);
UPDATE theatres SET name = replace(name, 'CineTrack Sample: ', 'CineTrack ') WHERE is_sample = 1;
