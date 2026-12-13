package transport

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"strings"
	"testing"
	"time"

	"github.com/NordCoder/censorly/apps/server/internal/game"
	"github.com/NordCoder/censorly/apps/server/internal/storage"
)

func TestHTTPGameFlow(t *testing.T) {
	dsn := os.Getenv("TEST_DATABASE_URL")
	if dsn == "" {
		t.Skip("PostgreSQL integration database not configured")
	}
	db, err := storage.Open(context.Background(), dsn)
	if err != nil {
		t.Fatal(err)
	}
	defer db.DB.Close()
	data, err := os.ReadFile("../../../../datasets/fixtures/puzzle-v1.json")
	if err != nil {
		t.Fatal(err)
	}
	date := "2027-01-03"
	if err := db.Import(context.Background(), date, data); err != nil {
		t.Fatal(err)
	}
	handler := New(Config{Backend: db, SecureCookie: true, PublicOrigin: "https://game.example",
		Now: func() time.Time { return time.Date(2027, 1, 3, 10, 0, 0, 0, time.UTC) }})
	request := func(method, path, body string, cookie *http.Cookie) *httptest.ResponseRecorder {
		r := httptest.NewRequest(method, "https://game.example"+path, strings.NewReader(body))
		r.Header.Set("Content-Type", "application/json")
		r.Header.Set("Origin", "https://game.example")
		if cookie != nil {
			r.AddCookie(cookie)
		}
		w := httptest.NewRecorder()
		handler.ServeHTTP(w, r)
		return w
	}
	decode := func(w *httptest.ResponseRecorder) game.View {
		t.Helper()
		var v game.View
		if w.Code != 200 {
			t.Fatalf("unexpected HTTP status %d: %s", w.Code, w.Body)
		}
		if err := json.Unmarshal(w.Body.Bytes(), &v); err != nil {
			t.Fatal(err)
		}
		return v
	}
	start := request("POST", "/api/v1/sessions", `{"language":"ru"}`, nil)
	first := decode(start)
	if strings.Contains(start.Body.String(), "Город") || strings.Contains(start.Body.String(), "answerIndex") || first.Source != nil {
		t.Fatal("spoiler leak")
	}
	cookies := start.Result().Cookies()
	if len(cookies) != 1 || !cookies[0].HttpOnly || !cookies[0].Secure || cookies[0].SameSite != http.SameSiteStrictMode {
		t.Fatal("unsafe cookie")
	}
	cookie := cookies[0]
	second := request("POST", "/api/v1/sessions", `{"language":"ru"}`, nil)
	other := second.Result().Cookies()[0]
	if decode(second).ID == first.ID {
		t.Fatal("users share a session")
	}
	path := "/api/v1/sessions/" + first.ID
	if w := request("GET", path, "", other); w.Code != 404 {
		t.Fatal("cross-owner access")
	}
	if got := decode(request("POST", "/api/v1/sessions", `{"language":"ru"}`, cookie)); got.ID != first.ID {
		t.Fatal("resume failed")
	}
	miss := decode(request("POST", path+"/guesses", `{"requestId":"request-1","guess":"кошка"}`, cookie))
	if miss.GuessCount != 1 || miss.Won || miss.History[0].Outcome != "miss" {
		t.Fatal("invalid miss result")
	}
	body := `{"requestId":"request-2","guess":"город"}`
	won := decode(request("POST", path+"/guesses", body, cookie))
	if !won.Won || won.Source == nil || won.GuessCount != 2 {
		t.Fatal("winning response invalid")
	}
	retry := decode(request("POST", path+"/guesses", body, cookie))
	if retry.GuessCount != 2 || len(retry.History) != 2 {
		t.Fatal("retry changed session")
	}
	if got := decode(request("GET", "/api/v1/sessions/"+decode(second).ID, "", other)); got.Won || got.GuessCount != 0 {
		t.Fatal("independent session changed")
	}
}
