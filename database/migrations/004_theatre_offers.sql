-- An offer can belong to one theatre, whose owner manages it. NULL means every theatre, managed by a Super Admin.
ALTER TABLE offers ADD COLUMN theatre_id INTEGER REFERENCES theatres(theatre_id) ON DELETE CASCADE;
-- 1 marks offers made by "Load sample sales" (services/sample.py).
ALTER TABLE offers ADD COLUMN is_demo INTEGER NOT NULL DEFAULT 0 CHECK (is_demo IN (0,1));

UPDATE offers SET description = REPLACE(description, 'up to Rs ', 'up to ₹') WHERE code IN ('CINE10', 'SQUAD15');

CREATE INDEX idx_refunds_detail ON refunds(detail_id);          -- the dashboard looks refunds up for every order
