package game

import (
	"errors"
	"sort"
	"strings"
	"time"
	"unicode"
	"unicode/utf8"

	"github.com/NordCoder/censorly/apps/server/internal/normalization"
)

var (
	ErrInvalid   = errors.New("invalid request")
	ErrNotFound  = errors.New("not found")
	ErrConflict  = errors.New("conflict")
	ErrRateLimit = errors.New("rate limit")
	ErrFinished  = errors.New("game finished")
	ErrNoHint    = errors.New("no hint available")
)

const MaxHints = 3
const MaxActions = 1000

type Action struct {
	RequestID string `json:"requestId"`
	Kind      string `json:"kind"`
	Guess     string `json:"guess,omitempty"`
}

type Event struct {
	Action
	Outcome  string    `json:"outcome"`
	Revealed []int     `json:"revealed"`
	At       time.Time `json:"at"`
}

type State struct {
	Revealed []int     `json:"revealed"`
	Events   []Event   `json:"events"`
	Won      bool      `json:"won"`
	WonAt    time.Time `json:"wonAt"`
}

type PublicToken struct {
	ID              int    `json:"id"`
	Display         string `json:"display"`
	Revealed        bool   `json:"revealed"`
	WhitespaceAfter string `json:"whitespaceAfter"`
}

type View struct {
	ID            string        `json:"id"`
	Language      string        `json:"language"`
	Date          string        `json:"date"`
	Tokens        []PublicToken `json:"tokens"`
	TitleTokenIDs []int         `json:"titleTokenIds"`
	Sections      []Section     `json:"sections,omitempty"`
	History       []Event       `json:"history"`
	GuessCount    int           `json:"guessCount"`
	HintsUsed     int           `json:"hintsUsed"`
	HintsLimit    int           `json:"hintsLimit"`
	RevealedCount int           `json:"revealedCount"`
	HiddenCount   int           `json:"hiddenCount"`
	Won           bool          `json:"won"`
	Source        *Source       `json:"source,omitempty"`
}

func (s State) revealedSet() map[int]bool {
	set := make(map[int]bool, len(s.Revealed))
	for _, id := range s.Revealed {
		set[id] = true
	}
	return set
}

func (s State) Counts() (guesses, hints int) {
	for _, e := range s.Events {
		if e.Kind == "guess" && e.Outcome != "duplicate" {
			guesses++
		}
		if e.Kind == "hint" {
			hints++
		}
	}
	return
}

func NormalizeAction(a Action) (Action, error) {
	if len(a.RequestID) < 8 || len(a.RequestID) > 80 {
		return a, ErrInvalid
	}
	for _, c := range a.RequestID {
		if !(c >= 'a' && c <= 'z' || c >= 'A' && c <= 'Z' || c >= '0' && c <= '9' || c == '-' || c == '_') {
			return a, ErrInvalid
		}
	}
	switch a.Kind {
	case "guess":
		if !utf8.ValidString(a.Guess) || utf8.RuneCountInString(a.Guess) > 512 {
			return a, ErrInvalid
		}
		a.Guess = normalization.Normalize(a.Guess)
		if a.Guess == "" {
			return a, ErrInvalid
		}
		for _, c := range a.Guess {
			if unicode.IsControl(c) {
				return a, ErrInvalid
			}
		}
	case "hint":
		if a.Guess != "" {
			return a, ErrInvalid
		}
	default:
		return a, ErrInvalid
	}
	return a, nil
}

// Apply is deterministic for the supplied clock and state. Call under a session lock.
func Apply(p *Puzzle, s *State, a Action, now time.Time) (bool, error) {
	a, err := NormalizeAction(a)
	if err != nil {
		return false, err
	}
	for _, e := range s.Events {
		if e.RequestID == a.RequestID {
			if e.Action != a {
				return false, ErrConflict
			}
			return false, nil
		}
	}
	if s.Won {
		return false, ErrFinished
	}
	if len(s.Events) >= MaxActions {
		return false, ErrRateLimit
	}
	recent := 0
	for _, e := range s.Events {
		if e.At.After(now.Add(-time.Minute)) {
			recent++
		}
	}
	if recent >= 60 {
		return false, ErrRateLimit
	}
	set := s.revealedSet()
	e := Event{Action: a, Outcome: "miss", Revealed: []int{}, At: now.UTC()}
	if a.Kind == "guess" {
		for _, old := range s.Events {
			if old.Kind == "guess" && old.Guess == a.Guess {
				e.Outcome = "duplicate"
				break
			}
		}
		if e.Outcome != "duplicate" {
			for _, id := range p.AnswerIndex[a.Guess] {
				if !set[id] && !p.Tokens[id].InitiallyVisible {
					e.Revealed = append(e.Revealed, id)
					set[id] = true
				}
			}
			if len(e.Revealed) > 0 {
				e.Outcome = "hit"
			} else if len(p.AnswerIndex[a.Guess]) > 0 {
				e.Outcome = "known"
			}
		}
	} else {
		_, hints := s.Counts()
		if hints >= MaxHints {
			return false, ErrNoHint
		}
		for _, id := range p.HintEligibleTokenIDs {
			if !set[id] {
				e.Revealed = append(e.Revealed, id)
				set[id] = true
				break
			}
		}
		if len(e.Revealed) == 0 {
			return false, ErrNoHint
		}
		e.Outcome = "hint"
	}
	sort.Ints(e.Revealed)
	s.Revealed = make([]int, 0, len(set))
	for id := range set {
		s.Revealed = append(s.Revealed, id)
	}
	sort.Ints(s.Revealed)
	s.Events = append(s.Events, e)
	s.Won = true
	for _, id := range p.TitleTokenIDs {
		if !p.Tokens[id].InitiallyVisible && !set[id] {
			s.Won = false
			break
		}
	}
	if s.Won {
		s.WonAt = now.UTC()
	}
	return true, nil
}

func mask(t Token) string {
	runes := []rune(t.Text)
	visible := make([]bool, len(runes))
	for _, span := range t.VisibleRanges {
		for i := span.Start; i < span.End; i++ {
			visible[i] = true
		}
	}
	for i := range runes {
		if !visible[i] {
			runes[i] = '█'
		}
	}
	return string(runes)
}

// Public constructs a separate DTO. Never marshal Puzzle or State to a client.
func Public(id, date string, p *Puzzle, s State) View {
	v := View{ID: id, Date: date, Language: p.Language, TitleTokenIDs: p.TitleTokenIDs,
		Tokens: make([]PublicToken, 0, len(p.Tokens)), History: append([]Event{}, s.Events...),
		HintsLimit: MaxHints, Won: s.Won, Sections: p.Sections}
	v.GuessCount, v.HintsUsed = s.Counts()
	set := s.revealedSet()
	for _, t := range p.Tokens {
		known := t.InitiallyVisible || set[t.ID]
		if !t.InitiallyVisible {
			v.HiddenCount++
			if known {
				v.RevealedCount++
			}
		}
		display := t.Text
		if !known && !s.Won {
			display = mask(t)
		}
		v.Tokens = append(v.Tokens, PublicToken{t.ID, display, known || s.Won, t.WhitespaceAfter})
	}
	if s.Won {
		source := p.Source
		// Avoid rendering an arbitrary scheme as a clickable source.
		if !strings.HasPrefix(source.URL, "https://") {
			source.URL = ""
		}
		v.Source = &source
	}
	return v
}
