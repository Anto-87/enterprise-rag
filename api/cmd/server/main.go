package main

import (
	"context"
	"errors"
	"log/slog"
	"net/http"
	"os"
	"os/signal"
	"time"

	"enterprise-rag/api/internal/ai"
	"enterprise-rag/api/internal/api"
	"enterprise-rag/api/internal/config"
)

func main() {
	log := slog.New(slog.NewJSONHandler(os.Stdout, nil))
	cfg := config.Load()
	if cfg.AIServiceToken == "" {
		log.Warn("AI_SERVICE_TOKEN is not set; calls to the AI service are unauthenticated")
	}

	server := &http.Server{
		Addr:              cfg.Addr,
		Handler:           api.New(cfg, ai.NewHTTPClient(cfg.AIServiceURL, cfg.AIServiceToken), log).Handler(),
		ReadHeaderTimeout: 5 * time.Second,
		ReadTimeout:       15 * time.Second,
		WriteTimeout:      100 * time.Second, // longer than the AI client's timeout
		IdleTimeout:       60 * time.Second,
	}

	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt)
	defer stop()

	go func() {
		log.Info("listening", "addr", cfg.Addr, "ai_service", cfg.AIServiceURL)
		if err := server.ListenAndServe(); !errors.Is(err, http.ErrServerClosed) {
			log.Error("server stopped", "error", err)
			os.Exit(1)
		}
	}()

	<-ctx.Done()
	shutdownCtx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()
	if err := server.Shutdown(shutdownCtx); err != nil {
		log.Error("shutdown", "error", err)
	}
}
