CREATE TABLE censorly_daily_revisions (
  language TEXT NOT NULL CHECK(language IN ('ru','en')),
  publish_date TEXT NOT NULL,
  puzzle_id TEXT NOT NULL REFERENCES censorly_puzzles(id),
  PRIMARY KEY(language,publish_date)
) STRICT;
