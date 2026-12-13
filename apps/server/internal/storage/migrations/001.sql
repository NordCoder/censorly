CREATE TABLE IF NOT EXISTS puzzles (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    language text NOT NULL CHECK (language IN ('ru','en')),
    publish_date date NOT NULL,
    sha256 text NOT NULL CHECK (length(sha256)=64),
    artifact jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE(language,publish_date)
);
CREATE TABLE IF NOT EXISTS game_sessions (
    id text PRIMARY KEY,
    owner_hash text NOT NULL CHECK (length(owner_hash)=64),
    puzzle_id bigint NOT NULL REFERENCES puzzles(id),
    state jsonb NOT NULL DEFAULT '{"revealed":[],"events":[],"won":false}',
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE(owner_hash,puzzle_id)
);
CREATE INDEX IF NOT EXISTS game_sessions_owner ON game_sessions(owner_hash);
