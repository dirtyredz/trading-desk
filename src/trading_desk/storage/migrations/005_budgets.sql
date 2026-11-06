-- Phase 1 provider-independent budgets. Buckets are the session day and the month of each
-- reservation; usage is summed from these rows inside one immediate transaction.
CREATE TABLE budget_reservations (
 operation_id TEXT PRIMARY KEY,
 kind TEXT NOT NULL,
 day TEXT NOT NULL,
 month TEXT NOT NULL,
 reserved_cost TEXT NOT NULL,
 status TEXT NOT NULL CHECK (status IN ('reserved', 'dispatched', 'settled', 'released')),
 actual_cost TEXT,
 created_at TEXT NOT NULL,
 updated_at TEXT NOT NULL
);
CREATE INDEX budget_reservations_day ON budget_reservations(day);
CREATE INDEX budget_reservations_month ON budget_reservations(month);
CREATE TABLE budget_attempts (
 attempt_id TEXT PRIMARY KEY,
 operation_id TEXT NOT NULL REFERENCES budget_reservations(operation_id),
 day TEXT NOT NULL,
 at TEXT NOT NULL
);
CREATE INDEX budget_attempts_day ON budget_attempts(day);
CREATE TABLE budget_overspend (
 operation_id TEXT PRIMARY KEY REFERENCES budget_reservations(operation_id),
 day TEXT NOT NULL,
 month TEXT NOT NULL,
 reserved_cost TEXT NOT NULL,
 actual_cost TEXT NOT NULL,
 at TEXT NOT NULL
);
