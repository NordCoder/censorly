package transport

import (
	"context"
	"encoding/hex"
	"encoding/json"
	"errors"
	"io"
	"log"
	"net/http"
	"path"
	"strings"
	"time"

	"github.com/NordCoder/censorly/apps/server/internal/game"
	"github.com/NordCoder/censorly/apps/server/internal/storage"
)

const cookieName = "censorly_session"

type Backend interface {
	Archive(context.Context, string, string) ([]storage.Entry, error)
	Start(context.Context, string, string, string, string) (game.View, error)
	Get(context.Context, string, string) (game.View, error)
	Act(context.Context, string, string, game.Action, time.Time) (game.View, error)
	Statistics(context.Context, string) (storage.Stats, error)
}

type Config struct {
	WebDir       string
	Backend      Backend
	SecureCookie bool
	PublicOrigin string
	Now          func() time.Time
	Ready        func(context.Context) error
	Production   bool
}

func NewHandler(webDir string) http.Handler {
	return New(Config{WebDir: webDir})
}

func respond(w http.ResponseWriter, status int, body any) {
	w.Header().Set("Content-Type", "application/json")
	w.Header().Set("Cache-Control", "no-store")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(body)
}

func fail(w http.ResponseWriter, err error) {
	status, code := http.StatusInternalServerError, "internal_error"
	switch {
	case errors.Is(err, game.ErrInvalid):
		status, code = 400, "invalid_request"
	case errors.Is(err, game.ErrNotFound):
		status, code = 404, "not_found"
	case errors.Is(err, game.ErrConflict):
		status, code = 409, "conflict"
	case errors.Is(err, game.ErrFinished):
		status, code = 409, "game_finished"
	case errors.Is(err, game.ErrNoHint):
		status, code = 409, "no_hint"
	case errors.Is(err, game.ErrRateLimit):
		status, code = 429, "rate_limit"
	}
	if status == 500 {
		log.Print("game request failed")
	}
	respond(w, status, map[string]string{"error": code})
}

func readJSON(w http.ResponseWriter, r *http.Request, dst any) error {
	if !strings.EqualFold(strings.TrimSpace(strings.Split(r.Header.Get("Content-Type"), ";")[0]), "application/json") {
		return game.ErrInvalid
	}
	r.Body = http.MaxBytesReader(w, r.Body, 8192)
	dec := json.NewDecoder(r.Body)
	dec.DisallowUnknownFields()
	if err := dec.Decode(dst); err != nil {
		return game.ErrInvalid
	}
	if dec.Decode(new(any)) != io.EOF {
		return game.ErrInvalid
	}
	return nil
}

func tokenOK(value string) bool {
	b, err := hex.DecodeString(value)
	return err == nil && len(b) == 32 && len(value) == 64
}

func owner(r *http.Request) string {
	c, err := r.Cookie(cookieName)
	if err != nil || !tokenOK(c.Value) {
		return ""
	}
	return storage.OwnerHash(c.Value)
}

func New(config Config) http.Handler {
	now := config.Now
	if now == nil {
		now = time.Now
	}
	today := func() string { return now().UTC().Format("2006-01-02") }
	mux := http.NewServeMux()
	mux.HandleFunc("GET /api/v1/health", func(w http.ResponseWriter, _ *http.Request) {
		respond(w, 200, map[string]string{"status": "ok"})
	})
	mux.HandleFunc("GET /api/v1/ready", func(w http.ResponseWriter, r *http.Request) {
		ctx, cancel := context.WithTimeout(r.Context(), 2*time.Second)
		defer cancel()
		if config.Ready == nil || config.Ready(ctx) != nil {
			respond(w, 503, map[string]string{"status": "unavailable"})
			return
		}
		respond(w, 200, map[string]string{"status": "ready"})
	})
	withBackend := func(fn http.HandlerFunc) http.HandlerFunc {
		return func(w http.ResponseWriter, r *http.Request) {
			if config.Backend == nil {
				respond(w, 503, map[string]string{"error": "backend_unavailable"})
				return
			}
			fn(w, r)
		}
	}
	mux.HandleFunc("GET /api/v1/archive", withBackend(func(w http.ResponseWriter, r *http.Request) {
		lang := r.URL.Query().Get("lang")
		if !game.LanguageOK(lang) {
			fail(w, game.ErrInvalid)
			return
		}
		entries, err := config.Backend.Archive(r.Context(), lang, today())
		if err != nil {
			fail(w, err)
			return
		}
		respond(w, 200, map[string]any{"today": today(), "entries": entries})
	}))
	mux.HandleFunc("POST /api/v1/sessions", withBackend(func(w http.ResponseWriter, r *http.Request) {
		var req struct {
			Language string `json:"language"`
			Date     string `json:"date"`
		}
		if err := readJSON(w, r, &req); err != nil {
			fail(w, err)
			return
		}
		if req.Date == "" {
			req.Date = today()
		}
		if !game.LanguageOK(req.Language) || !storage.DateOK(req.Date) {
			fail(w, game.ErrInvalid)
			return
		}
		hash := owner(r)
		var token string
		if hash == "" {
			var err error
			token, err = storage.RandomID()
			if err != nil {
				fail(w, err)
				return
			}
			hash = storage.OwnerHash(token)
		}
		view, err := config.Backend.Start(r.Context(), hash, req.Language, req.Date, today())
		if err != nil {
			fail(w, err)
			return
		}
		if token != "" {
			http.SetCookie(w, &http.Cookie{Name: cookieName, Value: token, Path: "/", HttpOnly: true,
				Secure: config.SecureCookie, SameSite: http.SameSiteStrictMode, MaxAge: 31536000})
		}
		respond(w, 200, view)
	}))
	mux.HandleFunc("GET /api/v1/sessions/{id}", withBackend(func(w http.ResponseWriter, r *http.Request) {
		hash, id := owner(r), r.PathValue("id")
		if hash == "" || !tokenOK(id) {
			fail(w, game.ErrNotFound)
			return
		}
		view, err := config.Backend.Get(r.Context(), hash, id)
		if err != nil {
			fail(w, err)
			return
		}
		respond(w, 200, view)
	}))
	for _, kind := range []string{"guess", "hint"} {
		path := "POST /api/v1/sessions/{id}/hints"
		if kind == "guess" {
			path = "POST /api/v1/sessions/{id}/guesses"
		}
		mux.HandleFunc(path, withBackend(func(w http.ResponseWriter, r *http.Request) {
			hash, id := owner(r), r.PathValue("id")
			if hash == "" || !tokenOK(id) {
				fail(w, game.ErrNotFound)
				return
			}
			var req struct {
				RequestID string `json:"requestId"`
				Guess     string `json:"guess,omitempty"`
			}
			if err := readJSON(w, r, &req); err != nil {
				fail(w, err)
				return
			}
			action, err := game.NormalizeAction(game.Action{RequestID: req.RequestID, Kind: kind, Guess: req.Guess})
			if err != nil {
				fail(w, err)
				return
			}
			view, err := config.Backend.Act(r.Context(), hash, id, action, now())
			if err != nil {
				fail(w, err)
				return
			}
			respond(w, 200, view)
		}))
	}
	mux.HandleFunc("GET /api/v1/stats", withBackend(func(w http.ResponseWriter, r *http.Request) {
		hash := owner(r)
		if hash == "" {
			respond(w, 200, storage.Stats{})
			return
		}
		stats, err := config.Backend.Statistics(r.Context(), hash)
		if err != nil {
			fail(w, err)
			return
		}
		respond(w, 200, stats)
	}))
	mux.HandleFunc("/api/", func(w http.ResponseWriter, _ *http.Request) {
		fail(w, game.ErrNotFound)
	})
	if config.WebDir != "" {
		static := http.FileServer(http.Dir(config.WebDir))
		mux.HandleFunc("/", func(w http.ResponseWriter, r *http.Request) {
			if r.Method != http.MethodGet && r.Method != http.MethodHead {
				w.WriteHeader(http.StatusMethodNotAllowed)
				return
			}
			name := r.URL.Path
			if name != "/" && (path.Clean(name) != name || !strings.HasPrefix(name, "/assets/") ||
				strings.Contains(strings.TrimPrefix(name, "/assets/"), "/") || strings.HasSuffix(name, ".map")) {
				http.NotFound(w, r)
				return
			}
			if name == "/" {
				w.Header().Set("Cache-Control", "no-cache")
			} else {
				w.Header().Set("Cache-Control", "public, max-age=31536000, immutable")
			}
			static.ServeHTTP(w, r)
		})
	}
	// Limit concurrent API work independently of the connection pool.
	inflight := make(chan struct{}, 64)
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("X-Content-Type-Options", "nosniff")
		w.Header().Set("Referrer-Policy", "no-referrer")
		w.Header().Set("X-Frame-Options", "DENY")
		w.Header().Set("Content-Security-Policy", "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'; object-src 'none'")
		w.Header().Set("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
		if config.Production {
			w.Header().Set("Strict-Transport-Security", "max-age=31536000")
		}
		if strings.HasPrefix(r.URL.Path, "/api/") {
			w.Header().Set("Cache-Control", "no-store")
			if r.URL.Path != "/api/v1/health" && r.URL.Path != "/api/v1/ready" {
				select {
				case inflight <- struct{}{}:
					defer func() { <-inflight }()
				default:
					w.Header().Set("Retry-After", "1")
					respond(w, 429, map[string]string{"error": "rate_limit"})
					return
				}
				ctx, cancel := context.WithTimeout(r.Context(), 15*time.Second)
				defer cancel()
				r = r.WithContext(ctx)
			}
		}
		if r.Method == http.MethodPost {
			origin := r.Header.Get("Origin")
			expected := config.PublicOrigin
			if expected == "" {
				scheme := "http"
				if r.TLS != nil {
					scheme = "https"
				}
				expected = scheme + "://" + r.Host
			}
			if r.Header.Get("Sec-Fetch-Site") == "cross-site" || (origin != "" && origin != expected) {
				respond(w, 403, map[string]string{"error": "origin_forbidden"})
				return
			}
		}
		mux.ServeHTTP(w, r)
	})
}
