package transport

import (
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

func TestCrossOriginRejected(t *testing.T) {
	handler := New(Config{PublicOrigin: "https://game.example"})
	r := httptest.NewRequest(http.MethodPost, "/api/v1/sessions", strings.NewReader("{}"))
	r.Header.Set("Origin", "https://other.example")
	w := httptest.NewRecorder()
	handler.ServeHTTP(w, r)
	if w.Code != 403 {
		t.Fatal(w.Code)
	}
}

func TestNoBackend(t *testing.T) {
	r := httptest.NewRequest(http.MethodGet, "/api/v1/archive?lang=ru", nil)
	w := httptest.NewRecorder()
	NewHandler("").ServeHTTP(w, r)
	if w.Code != 503 || w.Header().Get("Cache-Control") != "no-store" {
		t.Fatal(w.Code)
	}
}
