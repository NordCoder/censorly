package game

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"os"
	"reflect"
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

func TestGroupedArtifactParity(t *testing.T) {
	old := fixture(t)
	raw, err := os.ReadFile("../../../../datasets/fixtures/puzzle-v2-grouped.json")
	if err != nil {
		t.Fatal(err)
	}
	p, err := DecodePuzzle(raw)
	if err != nil {
		t.Fatal(err)
	}
	if !reflect.DeepEqual(old, p) {
		t.Fatal("grouped artifact changed puzzle semantics")
	}
	var a, b State
	now := time.Now()
	for _, action := range []Action{
		{RequestID: "request-1", Kind: "guess", Guess: "constructor"},
		{RequestID: "request-2", Kind: "guess", Guess: "город"},
	} {
		ca, ea := Apply(old, &a, action, now)
		cb, eb := Apply(p, &b, action, now)
		if ca != cb || ea != eb || !reflect.DeepEqual(a, b) {
			t.Fatal("grouped gameplay differs")
		}
	}
	if !reflect.DeepEqual(Public("id", "2026-12-13", old, a), Public("id", "2026-12-13", p, b)) {
		t.Fatal("public view differs")
	}
	var doc map[string]any
	if err := json.Unmarshal(raw, &doc); err != nil {
		t.Fatal(err)
	}
	groups := doc["answerGroups"].([]any)
	doc["answerGroups"] = append(groups, groups[0])
	broken, _ := json.Marshal(doc)
	if _, err := DecodePuzzle(broken); err == nil {
		t.Fatal("duplicate grouped answer accepted")
	}
	doc["answerGroups"] = groups
	doc["answerIndex"] = nil
	broken, _ = json.Marshal(doc)
	if _, err := DecodePuzzle(broken); err == nil {
		t.Fatal("mixed representations accepted")
	}
	delete(doc, "answerIndex")
	doc["answerGroups"] = []map[string]any{{"surfaces": []string{"город"}, "tokenIds": []int{999}}}
	broken, _ = json.Marshal(doc)
	if _, err := DecodePuzzle(broken); err == nil {
		t.Fatal("invalid grouped token ID accepted")
	}
	if _, err := expandAnswerGroups(json.RawMessage(`[{"surfaces":["город"],"tokenIds":[null]}]`)); err == nil {
		t.Fatal("null grouped token ID accepted")
	}
}

func TestGroupedLogicalPostingLimit(t *testing.T) {
	keys := make([]string, 1001)
	ids := make([]int, 1000)
	raw, _ := json.Marshal([]map[string]any{{"surfaces": keys, "tokenIds": ids}})
	if _, err := expandAnswerGroups(raw); err == nil {
		t.Fatal("grouped logical limit not enforced")
	}
}


func TestSharedArtifactBoundary(t *testing.T) {
	raw, err := os.ReadFile("../../../../contracts/invalid-artifacts.json")
	if err != nil {
		t.Fatal(err)
	}
	var cases []struct {
		Name              string         `json:"name"`
		Artifact          map[string]any `json:"artifact"`
		ComputeSourceHash bool           `json:"computeSourceHash"`
	}
	if err := json.Unmarshal(raw, &cases); err != nil {
		t.Fatal(err)
	}
	for _, tc := range cases {
		t.Run(tc.Name, func(t *testing.T) {
			p := tc.Artifact
			if tc.ComputeSourceHash {
				var text strings.Builder
				for _, token := range p["tokens"].([]any) {
					item := token.(map[string]any)
					text.WriteString(item["text"].(string))
					text.WriteString(item["whitespaceAfter"].(string))
				}
				sum := sha256.Sum256([]byte(text.String()))
				p["compilation"].(map[string]any)["sourceTextSha256"] = hex.EncodeToString(sum[:])
			}
			data, _ := json.Marshal(p)
			if _, err := DecodePuzzle(data); err == nil {
				t.Fatal("invalid expanded artifact accepted")
			}
			var groups []map[string]any
			for key, ids := range p["answerIndex"].(map[string]any) {
				groups = append(groups, map[string]any{"surfaces": []string{key}, "tokenIds": ids})
			}
			delete(p, "answerIndex")
			p["schemaVersion"] = 2
			p["answerGroups"] = groups
			data, _ = json.Marshal(p)
			if _, err := DecodePuzzle(data); err == nil {
				t.Fatal("invalid grouped artifact accepted")
			}
		})
	}
}
