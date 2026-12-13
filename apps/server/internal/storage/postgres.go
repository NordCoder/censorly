package storage

import (
	"context"
	"crypto/rand"
	"crypto/sha256"
	"database/sql"
	_ "embed"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"time"

	"github.com/NordCoder/censorly/apps/server/internal/game"
	_ "github.com/lib/pq"
)

//go:embed migrations/001.sql
var migration string

type Store struct {
	DB    *sql.DB
	cache *puzzleCache
}

type Entry struct {
	Language string `json:"language"`
	Date     string `json:"date"`
}

type Stats struct {
	Started int `json:"started"`
	Won     int `json:"won"`
	Guesses int `json:"guesses"`
	Hints   int `json:"hints"`
}

func Open(ctx context.Context, dsn string) (*Store, error) {
	db, err := sql.Open("postgres", dsn)
	if err != nil {
		return nil, err
	}
	db.SetMaxOpenConns(16)
	db.SetMaxIdleConns(4)
	db.SetConnMaxLifetime(30 * time.Minute)
	if err := db.PingContext(ctx); err != nil {
		db.Close()
		return nil, err
	}
	s := &Store{DB: db, cache: newPuzzleCache()}
	if err := s.Migrate(ctx); err != nil {
		db.Close()
		return nil, err
	}
	return s, nil
}

func (s *Store) Migrate(ctx context.Context) error {
	tx, err := s.DB.BeginTx(ctx, nil)
	if err != nil {
		return err
	}
	defer tx.Rollback()
	if _, err = tx.ExecContext(ctx, "SELECT pg_advisory_xact_lock(672081)"); err != nil {
		return err
	}
	if _, err = tx.ExecContext(ctx, "CREATE TABLE IF NOT EXISTS schema_migrations (version integer PRIMARY KEY)"); err != nil {
		return err
	}
	var version int
	if err = tx.QueryRowContext(ctx, "SELECT coalesce(max(version),0) FROM schema_migrations").Scan(&version); err != nil {
		return err
	}
	if version > 1 {
		return errors.New("database schema is newer than server")
	}
	if version == 0 {
		if _, err = tx.ExecContext(ctx, migration); err != nil {
			return err
		}
		if _, err = tx.ExecContext(ctx, "INSERT INTO schema_migrations(version) VALUES (1)"); err != nil {
			return err
		}
	}
	return tx.Commit()
}

func RandomID() (string, error) {
	var b [32]byte
	if _, err := rand.Read(b[:]); err != nil {
		return "", err
	}
	return hex.EncodeToString(b[:]), nil
}

func OwnerHash(token string) string {
	sum := sha256.Sum256([]byte(token))
	return hex.EncodeToString(sum[:])
}

func DateOK(date string) bool {
	t, err := time.Parse("2006-01-02", date)
	return err == nil && t.Year() >= 1900 && t.Year() <= 9999 && t.Format("2006-01-02") == date
}

func (s *Store) Import(ctx context.Context, date string, data []byte) error {
	if !DateOK(date) {
		return game.ErrInvalid
	}
	p, err := game.DecodePuzzle(data)
	if err != nil {
		return err
	}
	sum := sha256.Sum256(data)
	hash := hex.EncodeToString(sum[:])
	_, err = s.DB.ExecContext(ctx, `INSERT INTO puzzles(language,publish_date,sha256,artifact)
		VALUES($1,$2,$3,$4::jsonb) ON CONFLICT(language,publish_date) DO NOTHING`,
		p.Language, date, hash, string(data))
	if err != nil {
		return err
	}
	var existing string
	if err = s.DB.QueryRowContext(ctx, "SELECT sha256 FROM puzzles WHERE language=$1 AND publish_date=$2", p.Language, date).Scan(&existing); err != nil {
		return err
	}
	if existing != hash {
		return game.ErrConflict
	}
	return nil
}

func (s *Store) Archive(ctx context.Context, language, today string) ([]Entry, error) {
	rows, err := s.DB.QueryContext(ctx, `SELECT language,to_char(publish_date,'YYYY-MM-DD')
		FROM puzzles WHERE language=$1 AND publish_date<=$2 ORDER BY publish_date DESC LIMIT 366`, language, today)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	result := []Entry{}
	for rows.Next() {
		var e Entry
		if err = rows.Scan(&e.Language, &e.Date); err != nil {
			return nil, err
		}
		result = append(result, e)
	}
	return result, rows.Err()
}

func (s *Store) Start(ctx context.Context, owner, language, date, today string) (game.View, error) {
	if !game.LanguageOK(language) || !DateOK(date) || date > today {
		return game.View{}, game.ErrNotFound
	}
	id, err := RandomID()
	if err != nil {
		return game.View{}, err
	}
	_, err = s.DB.ExecContext(ctx, `INSERT INTO game_sessions(id,owner_hash,puzzle_id)
		SELECT $1,$2,id FROM puzzles WHERE language=$3 AND publish_date=$4
		ON CONFLICT(owner_hash,puzzle_id) DO NOTHING`, id, owner, language, date)
	if err != nil {
		return game.View{}, err
	}
	err = s.DB.QueryRowContext(ctx, `SELECT s.id FROM game_sessions s JOIN puzzles p ON p.id=s.puzzle_id
		WHERE s.owner_hash=$1 AND p.language=$2 AND p.publish_date=$3`, owner, language, date).Scan(&id)
	if errors.Is(err, sql.ErrNoRows) {
		return game.View{}, game.ErrNotFound
	}
	if err != nil {
		return game.View{}, err
	}
	return s.Get(ctx, owner, id)
}

type queryer interface {
	QueryRowContext(context.Context, string, ...any) *sql.Row
}

func (s *Store) scan(ctx context.Context, q queryer, row *sql.Row) (*game.Puzzle, game.State, string, error) {
	var puzzleID int64
	var raw []byte
	var date string
	var state game.State
	if err := row.Scan(&puzzleID, &raw, &date); err != nil {
		if errors.Is(err, sql.ErrNoRows) {
			err = game.ErrNotFound
		}
		return nil, state, "", err
	}
	p := s.cache.get(puzzleID)
	if p == nil {
		var artifact []byte
		if err := q.QueryRowContext(ctx, "SELECT artifact FROM puzzles WHERE id=$1", puzzleID).Scan(&artifact); err != nil {
			return nil, state, "", err
		}
		var err error
		p, err = game.DecodePuzzle(artifact)
		if err != nil {
			return nil, state, "", fmt.Errorf("stored artifact invalid: %w", err)
		}
		s.cache.put(puzzleID, p, len(artifact))
	}
	if err := json.Unmarshal(raw, &state); err != nil {
		return nil, state, "", err
	}
	return p, state, date, nil
}

const readSession = `SELECT p.id,s.state,to_char(p.publish_date,'YYYY-MM-DD')
	FROM game_sessions s JOIN puzzles p ON p.id=s.puzzle_id WHERE s.owner_hash=$1 AND s.id=$2`

func (s *Store) Get(ctx context.Context, owner, id string) (game.View, error) {
	p, state, date, err := s.scan(ctx, s.DB, s.DB.QueryRowContext(ctx, readSession, owner, id))
	if err != nil {
		return game.View{}, err
	}
	return game.Public(id, date, p, state), nil
}

func (s *Store) Act(ctx context.Context, owner, id string, action game.Action, now time.Time) (game.View, error) {
	tx, err := s.DB.BeginTx(ctx, nil)
	if err != nil {
		return game.View{}, err
	}
	defer tx.Rollback()
	p, state, date, err := s.scan(ctx, tx, tx.QueryRowContext(ctx, readSession+" FOR UPDATE OF s", owner, id))
	if err != nil {
		return game.View{}, err
	}
	changed, err := game.Apply(p, &state, action, now)
	if err != nil {
		return game.View{}, err
	}
	if changed {
		data, err := json.Marshal(state)
		if err != nil {
			return game.View{}, err
		}
		if _, err = tx.ExecContext(ctx, "UPDATE game_sessions SET state=$1::jsonb,updated_at=now() WHERE id=$2", string(data), id); err != nil {
			return game.View{}, err
		}
	}
	if err = tx.Commit(); err != nil {
		return game.View{}, err
	}
	return game.Public(id, date, p, state), nil
}

func (s *Store) Statistics(ctx context.Context, owner string) (Stats, error) {
	rows, err := s.DB.QueryContext(ctx, "SELECT state FROM game_sessions WHERE owner_hash=$1", owner)
	if err != nil {
		return Stats{}, err
	}
	defer rows.Close()
	var stats Stats
	for rows.Next() {
		var raw []byte
		var state game.State
		if err = rows.Scan(&raw); err != nil {
			return Stats{}, err
		}
		if err = json.Unmarshal(raw, &state); err != nil {
			return Stats{}, err
		}
		stats.Started++
		if state.Won {
			stats.Won++
		}
		g, h := state.Counts()
		stats.Guesses += g
		stats.Hints += h
	}
	return stats, rows.Err()
}
