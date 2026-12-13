package main

import (
	"context"
	"errors"
	"flag"
	"io"
	"log"
	"net/http"
	"net/url"
	"os"
	"os/signal"
	"syscall"
	"time"

	"github.com/NordCoder/censorly/apps/server/internal/game"
	"github.com/NordCoder/censorly/apps/server/internal/storage"
	"github.com/NordCoder/censorly/apps/server/internal/transport"
)

func main() {
	if len(os.Args) == 2 && os.Args[1] == "healthcheck" {
		client := &http.Client{Timeout: 3 * time.Second}
		res, err := client.Get("http://127.0.0.1:8080/api/v1/ready")
		if err != nil {
			log.Fatal("readiness probe failed")
		}
		res.Body.Close()
		if res.StatusCode != http.StatusOK {
			log.Fatal("server is not ready")
		}
		return
	}
	production := os.Getenv("CENSORLY_ENV") == "production"
	if production {
		origin, err := url.Parse(os.Getenv("PUBLIC_ORIGIN"))
		if os.Getenv("DATABASE_URL") == "" || os.Getenv("COOKIE_SECURE") == "false" ||
			err != nil || origin.Scheme != "https" || origin.Hostname() == "" ||
			origin.User != nil || origin.Path != "" || origin.RawQuery != "" || origin.Fragment != "" {
			log.Fatal("production requires DATABASE_URL, secure cookies and an HTTPS PUBLIC_ORIGIN without a path")
		}
	}
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()
	var db *storage.Store
	if dsn := os.Getenv("DATABASE_URL"); dsn != "" {
		startup, cancel := context.WithTimeout(ctx, 30*time.Second)
		var err error
		db, err = storage.Open(startup, dsn)
		cancel()
		if err != nil {
			log.Fatal("database startup failed")
		}
		defer db.DB.Close()
	}
	if len(os.Args) > 1 {
		if db == nil {
			log.Fatal("DATABASE_URL is required for admin commands")
		}
		if os.Args[1] != "import" {
			log.Fatal("unknown command")
		}
		fs := flag.NewFlagSet("import", flag.ExitOnError)
		date := fs.String("date", "", "publication date (UTC)")
		file := fs.String("file", "", "private puzzle JSON path")
		_ = fs.Parse(os.Args[2:])
		f, err := os.Open(*file)
		if err != nil {
			log.Fatal(err)
		}
		defer f.Close()
		data, err := io.ReadAll(io.LimitReader(f, game.MaxArtifactBytes+1))
		if err != nil {
			log.Fatal(err)
		}
		if err := db.Import(ctx, *date, data); err != nil {
			log.Fatal(err)
		}
		log.Print("puzzle imported")
		return
	}
	addr := os.Getenv("HTTP_ADDR")
	if addr == "" {
		addr = ":8080"
	}
	config := transport.Config{WebDir: os.Getenv("WEB_DIR"), SecureCookie: os.Getenv("COOKIE_SECURE") != "false",
		PublicOrigin: os.Getenv("PUBLIC_ORIGIN"), Production: production}
	if db != nil {
		config.Backend = db
		config.Ready = db.DB.PingContext
	}
	srv := &http.Server{
		Addr: addr, Handler: transport.New(config),
		ReadHeaderTimeout: 5 * time.Second, ReadTimeout: 10 * time.Second,
		WriteTimeout: 30 * time.Second, IdleTimeout: 60 * time.Second,
		MaxHeaderBytes: 16 << 10,
	}
	go func() {
		<-ctx.Done()
		shutdown, cancel := context.WithTimeout(context.Background(), 10*time.Second)
		defer cancel()
		if err := srv.Shutdown(shutdown); err != nil {
			log.Printf("shutdown: %v", err)
		}
	}()
	log.Printf("listening on %s", addr)
	if err := srv.ListenAndServe(); err != nil && !errors.Is(err, http.ErrServerClosed) {
		log.Fatal(err)
	}
}
