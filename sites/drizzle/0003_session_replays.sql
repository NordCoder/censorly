-- Immutable lineage. A predecessor remains readable, but new actions
-- must not mutate it after its state has been replayed into the successor.
CREATE TABLE censorly_session_replays (
  previous_session_id TEXT PRIMARY KEY NOT NULL REFERENCES censorly_sessions(id),
  next_session_id TEXT NOT NULL UNIQUE REFERENCES censorly_sessions(id),
  created_at TEXT NOT NULL,
  CHECK(previous_session_id<>next_session_id)
) STRICT;
