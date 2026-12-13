CREATE TABLE censorly_catalog (
  language TEXT NOT NULL CHECK(language IN ('ru','en')),
  number INTEGER NOT NULL CHECK(number>0),
  publish_date TEXT NOT NULL,
  PRIMARY KEY(language,number),
  UNIQUE(language,publish_date)
) STRICT;
--> statement-breakpoint
INSERT INTO censorly_catalog(language,number,publish_date)
SELECT language,row_number() OVER(PARTITION BY language ORDER BY publish_date),publish_date
FROM censorly_puzzles WHERE length(publish_date)=10;
