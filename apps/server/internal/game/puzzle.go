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

// Grouped artifacts are decoded to the same immutable internal v1 representation.
type answerGroup struct {
	Surfaces []string `json:"surfaces"`
	TokenIDs []*int   `json:"tokenIds"`
}

const maxGroupedPostings = 1000000

func expandAnswerGroups(raw json.RawMessage) (map[string][]int, error) {
	var groups []answerGroup
	dec := json.NewDecoder(bytes.NewReader(raw))
	dec.DisallowUnknownFields()
	if err := dec.Decode(&groups); err != nil {
		return nil, err
	}
	if len(groups) == 0 || len(groups) > maxGroupedPostings {
		return nil, errors.New("invalid answer groups")
	}
	index := make(map[string][]int)
	total := 0
	for _, group := range groups {
		if len(group.Surfaces) == 0 || len(group.TokenIDs) == 0 ||
			len(group.Surfaces) > (maxGroupedPostings-total)/len(group.TokenIDs) {
			return nil, errors.New("invalid grouped posting count")
		}
		total += len(group.Surfaces) * len(group.TokenIDs)
		ids := make([]int, len(group.TokenIDs))
		for i, id := range group.TokenIDs {
			if id == nil {
				return nil, errors.New("null grouped token ID")
			}
			ids[i] = *id
		}
		for _, surface := range group.Surfaces {
			if _, exists := index[surface]; exists {
				return nil, errors.New("duplicate grouped answer")
			}
			// Share the underlying immutable slice; validation below checks
			// every logical posting and preserves existing game semantics.
			index[surface] = ids
		}
	}
	return index, nil
}

func DecodePuzzle(data []byte) (*Puzzle, error) {
	if len(data) > MaxArtifactBytes || !utf8.Valid(data) {
		return nil, errors.New("invalid artifact size or encoding")
	}
	var wire struct {
		Puzzle
		Expanded json.RawMessage `json:"answerIndex"`
		Grouped  json.RawMessage `json:"answerGroups"`
	}
	dec := json.NewDecoder(bytes.NewReader(data))
	dec.DisallowUnknownFields()
	if err := dec.Decode(&wire); err != nil {
		return nil, err
	}
	if dec.Decode(new(any)) != io.EOF {
		return nil, errors.New("trailing artifact data")
	}
	p := wire.Puzzle
	switch p.SchemaVersion {
	case 1:
		if wire.Expanded == nil || wire.Grouped != nil {
			return nil, errors.New("invalid v1 answer representation")
		}
		if err := json.Unmarshal(wire.Expanded, &p.AnswerIndex); err != nil {
			return nil, err
		}
	case 2:
		if wire.Grouped == nil || wire.Expanded != nil {
			return nil, errors.New("invalid v2 answer representation")
		}
		index, err := expandAnswerGroups(wire.Grouped)
		if err != nil {
			return nil, err
		}
		p.AnswerIndex = index
		p.SchemaVersion = 1
	default:
		return nil, errors.New("unsupported puzzle schema")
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
		for _, c := range key {
			if unicode.IsControl(c) {
				return errors.New("invalid answer key characters")
			}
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
			Options          struct {
				VisibilityVersion string `json:"visibilityVersion"`
			} `json:"options"`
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
		if meta.Options.VisibilityVersion == "family-answer-protection-v1" {
			visibleBody := make(map[string]bool)
			for _, t := range p.Tokens[nTitle:] {
				if t.InitiallyVisible {
					visibleBody[normalization.Normalize(t.Text)] = true
				}
			}
			for key, ids := range p.AnswerIndex {
				titleMatch, hintMatch := false, false
				for _, id := range ids {
					titleMatch = titleMatch || id < nTitle
					hintMatch = hintMatch || hints[id]
				}
				if titleMatch && (hintMatch || visibleBody[key]) {
					return errors.New("family answer exposes title")
				}
			}
		}
	}
	return nil
}
