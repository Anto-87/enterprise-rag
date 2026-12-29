// Package config loads the API's settings from environment variables.
package config

import (
	"os"
	"strconv"
)

type Config struct {
	// Addr the HTTP server listens on. Loopback by default.
	Addr string
	// AIServiceURL is the internal Python service. It is never exposed to browsers.
	AIServiceURL string
	// AIServiceToken authenticates this API to the Python service.
	AIServiceToken string
	// DataDir holds the dataset subset (for source counts).
	DataDir string
	// SearchPerMinute is the per-user limit on searches.
	SearchPerMinute int
}

func Load() Config {
	return Config{
		Addr:            env("API_ADDR", "127.0.0.1:8080"),
		AIServiceURL:    env("AI_SERVICE_URL", "http://127.0.0.1:8000"),
		AIServiceToken:  os.Getenv("AI_SERVICE_TOKEN"),
		DataDir:         env("DATA_DIR", "../data"),
		SearchPerMinute: envInt("SEARCH_PER_MINUTE", 30),
	}
}

func env(key, fallback string) string {
	if v := os.Getenv(key); v != "" {
		return v
	}
	return fallback
}

func envInt(key string, fallback int) int {
	if n, err := strconv.Atoi(os.Getenv(key)); err == nil && n > 0 {
		return n
	}
	return fallback
}
