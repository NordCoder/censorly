CREATE TABLE censorly_puzzles (
  id TEXT PRIMARY KEY NOT NULL,
  language TEXT NOT NULL CHECK(language IN ('ru','en')),
  publish_date TEXT NOT NULL,
  sha256 TEXT NOT NULL CHECK(length(sha256)=64),
  chunk_count INTEGER NOT NULL CHECK(chunk_count BETWEEN 1 AND 32),
  created_at TEXT NOT NULL,
  UNIQUE(language,publish_date)
) STRICT;
--> statement-breakpoint
CREATE TABLE censorly_puzzle_chunks (
  puzzle_id TEXT NOT NULL REFERENCES censorly_puzzles(id),
  position INTEGER NOT NULL CHECK(position BETWEEN 0 AND 31),
  content TEXT NOT NULL,
  PRIMARY KEY(puzzle_id,position)
) STRICT;
--> statement-breakpoint
CREATE TABLE censorly_sessions (
  id TEXT PRIMARY KEY NOT NULL,
  owner_hash TEXT NOT NULL CHECK(length(owner_hash)=64),
  puzzle_id TEXT NOT NULL REFERENCES censorly_puzzles(id),
  revision INTEGER NOT NULL DEFAULT 0 CHECK(revision>=0),
  state TEXT NOT NULL,
  guesses INTEGER NOT NULL DEFAULT 0,
  hints INTEGER NOT NULL DEFAULT 0,
  won INTEGER NOT NULL DEFAULT 0 CHECK(won IN (0,1)),
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  UNIQUE(owner_hash,puzzle_id)
) STRICT;
--> statement-breakpoint
CREATE INDEX censorly_sessions_owner ON censorly_sessions(owner_hash);
