CREATE TABLE IF NOT EXISTS candidates (
 player_id TEXT NOT NULL,
 secondary_id TEXT NOT NULL,
 photo TEXT NOT NULL,
 received_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
 PRIMARY KEY (player_id, secondary_id, photo)
);
