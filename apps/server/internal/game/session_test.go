package game

import (
	"encoding/json"
	"os"
	"strings"
	"testing"
	"time"
)

func fixture(t *testing.T) *Puzzle {
	t.Helper()
	data, err := os.ReadFile("../../../../datasets/fixtures/puzzle-v1.json")
	if err != nil {
		t.Fatal(err)
	}
	p, err := DecodePuzzle(data)
	if err != nil {
		t.Fatal(err)
	}
	return p
}

func TestPublicAndWin(t *testing.T) {
	p := fixture(t)
	var s State
	v := Public("id", "2026-12-13", p, s)
	raw, _ := json.Marshal(v)
	if strings.Contains(string(raw), "Город") || strings.Contains(string(raw), "городе") ||
		strings.Contains(string(raw), "answerIndex") || strings.Contains(string(raw), "source") {
		t.Fatalf("spoiler in public view: %s", raw)
	}
	if v.Tokens[2].Display != "█████е" {
		t.Fatal(v.Tokens[2])
	}
	now := time.Now()
	a := Action{RequestID: "request-1", Kind: "guess", Guess: " ГОРОД "}
	if changed, err := Apply(p, &s, a, now); err != nil || !changed || !s.Won {
		t.Fatalf("win: %v %v", changed, err)
	}
	if changed, err := Apply(p, &s, a, now); err != nil || changed {
		t.Fatal("idempotency failed")
	}
	if _, err := Apply(p, &s, Action{RequestID: "request-1", Kind: "guess", Guess: "other"}, now); err != ErrConflict {
		t.Fatal("request ID conflict not detected")
	}
	v = Public("id", "2026-12-13", p, s)
	if v.Source == nil || v.GuessCount != 1 || v.RevealedCount != 2 || !v.Won {
		t.Fatal(v)
	}
}

func TestHintsAndDuplicateGuesses(t *testing.T) {
	p := fixture(t)
	p.HintEligibleTokenIDs = []int{2}
	var s State
	now := time.Now()
	for _, id := range []string{"request-1", "request-2"} {
		if _, err := Apply(p, &s, Action{RequestID: id, Kind: "guess", Guess: "wrong"}, now); err != nil {
			t.Fatal(err)
		}
	}
	if g, _ := s.Counts(); g != 1 {
		t.Fatal("duplicate counted")
	}
	if _, err := Apply(p, &s, Action{RequestID: "request-3", Kind: "hint"}, now); err != nil {
		t.Fatal(err)
	}
	if s.Won || len(s.Revealed) != 1 || s.Revealed[0] != 2 {
		t.Fatal("hint revealed title or multiple tokens")
	}
	if _, err := Apply(p, &s, Action{RequestID: "request-4", Kind: "hint"}, now); err != ErrNoHint {
		t.Fatal(err)
	}
}

func TestInvalidPuzzle(t *testing.T) {
	p := fixture(t)
	p.AnswerIndex["город"] = []int{999}
	if p.Validate() == nil {
		t.Fatal("invalid index accepted")
	}
}
