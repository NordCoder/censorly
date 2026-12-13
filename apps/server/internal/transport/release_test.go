package transport

import (
	"context"
	"errors"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestReleaseHeadersAndStaticBoundary(t *testing.T) {
	dir := t.TempDir()
	if err := os.Mkdir(filepath.Join(dir, "assets"), 0700); err != nil {
		t.Fatal(err)
	}
	for name, content := range map[string]string{"index.html": "<title>Censorly</title>", "secret.json": "secret", "assets/app.js": "export {}", "assets/app.js.map": "private source"} {
		if err := os.WriteFile(filepath.Join(dir, name), []byte(content), 0600); err != nil {
			t.Fatal(err)
		}
	}
	handler := New(Config{WebDir: dir, Production: true, Ready: func(context.Context) error { return nil }})
	for _, item := range []struct {
		path string
		code int
	}{
		{"/", 200}, {"/assets/app.js", 200}, {"/assets/", 404},
		{"/secret.json", 404}, {"/assets/app.js.map", 404}, {"/api/v1/ready", 200},
	} {
		w := httptest.NewRecorder()
		handler.ServeHTTP(w, httptest.NewRequest(http.MethodGet, item.path, nil))
		if w.Code != item.code {
			t.Fatalf("%s: %d != %d", item.path, w.Code, item.code)
		}
		if w.Header().Get("X-Frame-Options") != "DENY" || !strings.Contains(w.Header().Get("Content-Security-Policy"), "frame-ancestors 'none'") || w.Header().Get("Strict-Transport-Security") == "" {
			t.Fatal("missing production security headers")
		}
		if item.path == "/api/v1/ready" && w.Header().Get("Cache-Control") != "no-store" {
			t.Fatal("cached readiness")
		}
	}
}

func TestReadinessFailure(t *testing.T) {
	for _, ready := range []func(context.Context) error{nil, func(context.Context) error { return errors.New("private database detail") }} {
		w := httptest.NewRecorder()
		New(Config{Ready: ready}).ServeHTTP(w, httptest.NewRequest(http.MethodGet, "/api/v1/ready", nil))
		if w.Code != 503 || strings.Contains(w.Body.String(), "private") {
			t.Fatal("invalid readiness failure", w.Body.String())
		}
	}
}
