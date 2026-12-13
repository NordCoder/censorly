package storage

import (
	"context"
	"errors"
	"os"
	"sync"
	"testing"
	"time"

	"github.com/NordCoder/censorly/apps/server/internal/game"
)

func TestPostgresSessionFlow(t *testing.T) {
	dsn := os.Getenv("TEST_DATABASE_URL")
	if dsn == "" {
		t.Skip("PostgreSQL integration database not configured")
	}
	ctx := context.Background()
	db, err := Open(ctx, dsn)
	if err != nil {
		t.Fatal(err)
	}
	defer db.DB.Close()
	data, err := os.ReadFile("../../../../datasets/fixtures/puzzle-v1.json")
	if err != nil {
		t.Fatal(err)
	}
	date := "2026-12-13"
	if err = db.Import(ctx, date, data); err != nil {
		t.Fatal(err)
	}
	if err = db.Import(ctx, date, append(data, ' ')); !errors.Is(err, game.ErrConflict) {
		t.Fatal("immutable publication not enforced", err)
	}
	if err = db.Import(ctx, "2099-01-01", data); err != nil {
		t.Fatal(err)
	}
	entries, err := db.Archive(ctx, "ru", date)
	if err != nil || len(entries) != 1 {
		t.Fatalf("archive: %v %v", entries, err)
	}
	random, err := RandomID()
	if err != nil {
		t.Fatal(err)
	}
	owner := OwnerHash(random)
	view, err := db.Start(ctx, owner, "ru", date, date)
	if err != nil {
		t.Fatal(err)
	}
	same, err := db.Start(ctx, owner, "ru", date, date)
	if err != nil || same.ID != view.ID {
		t.Fatal("resume failed", err)
	}
	if _, err = db.Get(ctx, OwnerHash("other"), view.ID); !errors.Is(err, game.ErrNotFound) {
		t.Fatal("owner isolation failed", err)
	}
	if _, err = db.Start(ctx, owner, "ru", "2099-01-01", date); !errors.Is(err, game.ErrNotFound) {
		t.Fatal("future puzzle accessible")
	}
	var wg sync.WaitGroup
	for i := 0; i < 8; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			_, err := db.Act(ctx, owner, view.ID, game.Action{RequestID: "request-1", Kind: "guess", Guess: "город"}, time.Now())
			if err != nil {
				t.Error(err)
			}
		}()
	}
	wg.Wait()
	got, err := db.Get(ctx, owner, view.ID)
	if err != nil || !got.Won || got.GuessCount != 1 || len(got.History) != 1 {
		t.Fatalf("session: %v %v", got, err)
	}
	stats, err := db.Statistics(ctx, owner)
	if err != nil || stats.Won != 1 || stats.Guesses != 1 {
		t.Fatal(stats, err)
	}
}
