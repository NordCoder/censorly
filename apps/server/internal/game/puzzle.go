package game

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"io"
	"strings"
	"unicode"
	"unicode/utf8"

	"github.com/NordCoder/censorly/apps/server/internal/normalization"
)

const MaxArtifactBytes = 32 << 20

type Span struct {
	Start int `json:"start"`
	End   int `json:"end"`
}

type Token struct {
	ID               int    `json:"id"`
	Text             string `json:"text"`
	Lemma            string `json:"lemma,omitempty"`
	POS              string `json:"pos"`
	InitiallyVisible bool   `json:"initiallyVisible"`
	VisibleRanges    []Span `json:"visibleRanges"`
	WhitespaceAfter  string `json:"whitespaceAfter"`
}

type Source struct {
	Provider   string `json:"provider"`
	Article    string `json:"article"`
	RevisionID int64  `json:"revisionId"`
	License    string `json:"license"`
	URL        string `json:"url,omitempty"`
}

type Section struct {
	StartTokenID int `json:"startTokenId"`
	EndTokenID   int `json:"endTokenId"`
	Level        int `json:"level"`
}

type Puzzle struct {
	SchemaVersion        int              `json:"schemaVersion"`
	EngineVersion        string           `json:"engineVersion"`
	Language             string           `json:"language"`
	Source               Source           `json:"source"`
	TitleTokenIDs        []int            `json:"titleTokenIds"`
	Tokens               []Token          `json:"tokens"`
	AnswerIndex          map[string][]int `json:"answerIndex"`
	HintEligibleTokenIDs []int            `json:"hintEligibleTokenIds"`
	Sections             []Section        `json:"sections,omitempty"`
	Compilation          json.RawMessage  `json:"compilation,omitempty"`
}

func LanguageOK(lang string) bool {
	return lang == "ru" || lang == "en"
}

func DecodePuzzle(data []byte) (*Puzzle, error) {
	if len(data) > MaxArtifactBytes || !utf8.Valid(data) {
		return nil, errors.New("invalid artifact size or encoding")
	}
	var p Puzzle
	dec := json.NewDecoder(bytes.NewReader(data))
	dec.DisallowUnknownFields()
	if err := dec.Decode(&p); err != nil {
		return nil, err
	}
	if dec.Decode(new(any)) != io.EOF {
		return nil, errors.New("trailing artifact data")
	}
	if err := p.Validate(); err != nil {
		return nil, err
	}
	return &p, nil
}

func (p *Puzzle) Validate() error {
	if p.SchemaVersion != 1 || p.EngineVersion == "" || !LanguageOK(p.Language) ||
		p.Source.Provider == "" || p.Source.Article == "" || p.Source.License == "" || p.Source.RevisionID < 1 {
		return errors.New("invalid puzzle metadata")
	}
	n := len(p.Tokens)
	if n < 2 || n > 10000 || len(p.TitleTokenIDs) == 0 || len(p.TitleTokenIDs) >= n ||
		len(p.AnswerIndex) == 0 || len(p.AnswerIndex) > 5000000 {
		return errors.New("invalid puzzle dimensions")
	}
	titleHidden := false
	bodyHidden := false
	var text strings.Builder
	for i, t := range p.Tokens {
		if t.ID != i || t.Text == "" || utf8.RuneCountInString(t.Text) > 512 || t.POS == "" {
			return errors.New("invalid token")
		}
		for _, c := range t.WhitespaceAfter {
			if !unicode.IsSpace(c) {
				return errors.New("invalid whitespace")
			}
		}
		for _, c := range t.Text {
			if unicode.IsControl(c) || unicode.IsSpace(c) {
				return errors.New("invalid token characters")
			}
		}
		last, visible := 0, 0
		for _, span := range t.VisibleRanges {
			if span.Start < last || span.End <= span.Start || span.End > utf8.RuneCountInString(t.Text) {
				return errors.New("invalid mask span")
			}
			last = span.End
			visible += span.End - span.Start
		}
		if !t.InitiallyVisible {
			if visible >= utf8.RuneCountInString(t.Text) {
				return errors.New("hidden token fully visible")
			}
			if i < len(p.TitleTokenIDs) {
				titleHidden = true
			} else {
				bodyHidden = true
			}
		}
		text.WriteString(t.Text)
		text.WriteString(t.WhitespaceAfter)
	}
	for i, id := range p.TitleTokenIDs {
		if id != i {
			return errors.New("title must be a contiguous prefix")
		}
	}
	previous := len(p.TitleTokenIDs)
	for _, section := range p.Sections {
		start, end := section.StartTokenID, section.EndTokenID
		if start < previous || start >= end || end >= n || section.Level < 2 || section.Level > 6 {
			return errors.New("invalid section range")
		}
		if !strings.Contains(p.Tokens[start-1].WhitespaceAfter, "\n\n") || !strings.Contains(p.Tokens[end-1].WhitespaceAfter, "\n\n") {
			return errors.New("invalid section boundary")
		}
		for _, t := range p.Tokens[start : end-1] {
			if strings.Contains(t.WhitespaceAfter, "\n") {
				return errors.New("multiline section heading")
			}
		}
		previous = end
	}
	if !titleHidden || !bodyHidden {
		return errors.New("missing hidden title or body")
	}
	hints := make(map[int]bool)
	for _, id := range p.HintEligibleTokenIDs {
		if id < len(p.TitleTokenIDs) || id >= n || hints[id] || p.Tokens[id].InitiallyVisible {
			return errors.New("invalid hint target")
		}
		hints[id] = true
	}
	exact := make(map[int]bool)
	total := 0
	for key, ids := range p.AnswerIndex {
		if key == "" || normalization.Normalize(key) != key || len(ids) == 0 || utf8.RuneCountInString(key) > 512 {
			return errors.New("invalid answer key")
		}
		seen := make(map[int]bool)
		for _, id := range ids {
			total++
			if total > 5000000 || id < 0 || id >= n || seen[id] || p.Tokens[id].InitiallyVisible {
				return errors.New("invalid answer posting")
			}
			seen[id] = true
			if key == normalization.Normalize(p.Tokens[id].Text) {
				exact[id] = true
			}
		}
	}
	for i, t := range p.Tokens {
		if !t.InitiallyVisible && !exact[i] {
			return errors.New("missing exact answer")
		}
	}
	if len(p.Compilation) > 0 {
		var meta struct {
			SourceTextSHA256 string `json:"sourceTextSha256"`
			PolicySHA256     string `json:"policySha256"`
		}
		if err := json.Unmarshal(p.Compilation, &meta); err != nil {
			return err
		}
		nTitle := len(p.TitleTokenIDs)
		var title strings.Builder
		for _, t := range p.Tokens[:nTitle] {
			title.WriteString(t.Text)
			title.WriteString(t.WhitespaceAfter)
		}
		if p.Tokens[nTitle-1].WhitespaceAfter != "\n\n" || title.String() != p.Source.Article+"\n\n" {
			return errors.New("source title mismatch")
		}
		sum := sha256.Sum256([]byte(text.String()))
		decoded, err := hex.DecodeString(meta.PolicySHA256)
		if meta.SourceTextSHA256 != hex.EncodeToString(sum[:]) || err != nil || len(decoded) != 32 {
			return errors.New("invalid compilation fingerprint")
		}
	}
	return nil
}
