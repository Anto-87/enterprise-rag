// Package ai is the client for the internal Python AI service.
//
// The Python service implements these endpoints and accepts calls only from
// this API, authenticated with a bearer token:
//
//	GET  /internal/health
//	POST /internal/search              SearchRequest   -> SearchResponse
//	POST /internal/documents/lookup    DocumentRequest -> DocumentDetail (404 if missing or not readable)
//	POST /internal/documents/list      DocumentListRequest -> DocumentPage
//	POST /internal/ingestion/jobs      IngestionRequest -> IngestionJob
//	GET  /internal/ingestion/jobs/{id}                  -> IngestionJob
//	GET  /internal/llm                                  -> LLMSettings (never a key)
//	PUT  /internal/llm                 LLMUpdate        -> LLMSettings
//	POST /internal/llm/models          LLMModelsRequest -> LLMModels
//	POST /internal/llm/forget-key      {provider}       -> LLMSettings
package ai

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"strings"
	"time"

	"enterprise-rag/api/internal/reqid"
)

var (
	// ErrUnavailable means the service could not be reached or failed.
	ErrUnavailable = errors.New("ai service unavailable")
	// ErrNotFound means the item does not exist or the user may not read it.
	ErrNotFound = errors.New("not found")
)

// RejectedError is a request the service refused with a message written for
// the user, such as "Groq rejected the API key."
type RejectedError struct{ Message string }

func (e *RejectedError) Error() string { return "ai service rejected the request: " + e.Message }

type Citation struct {
	Marker     int    `json:"marker"`
	ChunkID    string `json:"chunk_id"`
	DocID      string `json:"doc_id"`
	Title      string `json:"title"`
	SourceType string `json:"source_type"`
	Snippet    string `json:"snippet"`
}

// SearchRequest carries the identity this API verified. The Python service
// trusts user_id and groups only because they come from here.
type SearchRequest struct {
	Question  string   `json:"question"`
	UserID    string   `json:"user_id"`
	Groups    []string `json:"groups"`
	RequestID string   `json:"request_id"`
}

type SearchResponse struct {
	Answer    string             `json:"answer"`
	Refused   bool               `json:"refused"`
	Citations []Citation         `json:"citations"`
	TimingsMS map[string]float64 `json:"timings_ms"`
	// Model names what wrote the answer; empty when no model is set up.
	Model string `json:"model"`
}

type DocumentRequest struct {
	DocID  string   `json:"doc_id"`
	UserID string   `json:"user_id"`
	Groups []string `json:"groups"`
}

type DocumentDetail struct {
	DocID      string `json:"doc_id"`
	Title      string `json:"title"`
	SourceType string `json:"source_type"`
	Content    string `json:"content"`
}

// DocumentListRequest asks for one page of the indexed documents.
type DocumentListRequest struct {
	SourceType string   `json:"source_type"`
	Query      string   `json:"query"`
	Offset     int      `json:"offset"`
	Limit      int      `json:"limit"`
	UserID     string   `json:"user_id"`
	Groups     []string `json:"groups"`
}

type DocumentSummary struct {
	DocID      string `json:"doc_id"`
	Title      string `json:"title"`
	SourceType string `json:"source_type"`
	Chars      int    `json:"chars"`
}

type DocumentPage struct {
	Total     int               `json:"total"`
	Documents []DocumentSummary `json:"documents"`
}

type IngestionRequest struct {
	SourceTypes []string `json:"source_types"`
}

type IngestionJob struct {
	ID          string   `json:"id"`
	Status      string   `json:"status"`
	SourceTypes []string `json:"source_types"`
	Total       int      `json:"total"`
	Processed   int      `json:"processed"`
	Chunks      int      `json:"chunks"`
	Failed      int      `json:"failed"`
	Error       string   `json:"error,omitempty"`
}

// LLMProvider describes one provider and whether a key is held for it. The key
// itself never leaves the Python service.
type LLMProvider struct {
	ID              string   `json:"id"`
	Label           string   `json:"label"`
	KeyEnv          string   `json:"key_env"`
	SuggestedModels []string `json:"suggested_models"`
	KeySet          bool     `json:"key_set"`
	KeySource       string   `json:"key_source"`
	KeyHint         string   `json:"key_hint"`
}

type LLMSettings struct {
	Provider  string        `json:"provider"`
	Model     string        `json:"model"`
	Ready     bool          `json:"ready"`
	Providers []LLMProvider `json:"providers"`
}

// LLMUpdate carries an API key in transit only. Do not log it.
type LLMUpdate struct {
	Provider string `json:"provider"`
	Model    string `json:"model"`
	APIKey   string `json:"api_key"`
}

// LLMModelsRequest carries an API key in transit only. Do not log it.
type LLMModelsRequest struct {
	Provider string `json:"provider"`
	APIKey   string `json:"api_key"`
}

type LLMModels struct {
	Models []string `json:"models"`
}

type Client interface {
	LLM(ctx context.Context) (*LLMSettings, error)
	SetLLM(ctx context.Context, req LLMUpdate) (*LLMSettings, error)
	LLMModels(ctx context.Context, req LLMModelsRequest) (*LLMModels, error)
	ForgetLLMKey(ctx context.Context, provider string) (*LLMSettings, error)
	Search(ctx context.Context, req SearchRequest) (*SearchResponse, error)
	Document(ctx context.Context, req DocumentRequest) (*DocumentDetail, error)
	Documents(ctx context.Context, req DocumentListRequest) (*DocumentPage, error)
	StartIngestion(ctx context.Context, sourceTypes []string) (*IngestionJob, error)
	IngestionJob(ctx context.Context, id string) (*IngestionJob, error)
	Healthy(ctx context.Context) bool
}

type HTTPClient struct {
	baseURL string
	token   string
	http    *http.Client
}

func NewHTTPClient(baseURL, token string) *HTTPClient {
	return &HTTPClient{
		baseURL: strings.TrimRight(baseURL, "/"),
		token:   token,
		// Generation can be slow; the limit is here so a stuck call ends.
		http: &http.Client{Timeout: 90 * time.Second},
	}
}

func (c *HTTPClient) Search(ctx context.Context, req SearchRequest) (*SearchResponse, error) {
	var out SearchResponse
	if err := c.do(ctx, http.MethodPost, "/internal/search", req, &out); err != nil {
		return nil, err
	}
	return &out, nil
}

func (c *HTTPClient) Document(ctx context.Context, req DocumentRequest) (*DocumentDetail, error) {
	var out DocumentDetail
	if err := c.do(ctx, http.MethodPost, "/internal/documents/lookup", req, &out); err != nil {
		return nil, err
	}
	return &out, nil
}

func (c *HTTPClient) Documents(ctx context.Context, req DocumentListRequest) (*DocumentPage, error) {
	var out DocumentPage
	if err := c.do(ctx, http.MethodPost, "/internal/documents/list", req, &out); err != nil {
		return nil, err
	}
	return &out, nil
}

func (c *HTTPClient) StartIngestion(ctx context.Context, sourceTypes []string) (*IngestionJob, error) {
	var out IngestionJob
	req := IngestionRequest{SourceTypes: sourceTypes}
	if err := c.do(ctx, http.MethodPost, "/internal/ingestion/jobs", req, &out); err != nil {
		return nil, err
	}
	return &out, nil
}

func (c *HTTPClient) IngestionJob(ctx context.Context, id string) (*IngestionJob, error) {
	var out IngestionJob
	path := "/internal/ingestion/jobs/" + url.PathEscape(id)
	if err := c.do(ctx, http.MethodGet, path, nil, &out); err != nil {
		return nil, err
	}
	return &out, nil
}

func (c *HTTPClient) LLM(ctx context.Context) (*LLMSettings, error) {
	var out LLMSettings
	if err := c.do(ctx, http.MethodGet, "/internal/llm", nil, &out); err != nil {
		return nil, err
	}
	return &out, nil
}

func (c *HTTPClient) SetLLM(ctx context.Context, req LLMUpdate) (*LLMSettings, error) {
	var out LLMSettings
	if err := c.do(ctx, http.MethodPut, "/internal/llm", req, &out); err != nil {
		return nil, err
	}
	return &out, nil
}

func (c *HTTPClient) LLMModels(ctx context.Context, req LLMModelsRequest) (*LLMModels, error) {
	var out LLMModels
	if err := c.do(ctx, http.MethodPost, "/internal/llm/models", req, &out); err != nil {
		return nil, err
	}
	return &out, nil
}

func (c *HTTPClient) ForgetLLMKey(ctx context.Context, provider string) (*LLMSettings, error) {
	var out LLMSettings
	req := map[string]string{"provider": provider}
	if err := c.do(ctx, http.MethodPost, "/internal/llm/forget-key", req, &out); err != nil {
		return nil, err
	}
	return &out, nil
}

func (c *HTTPClient) Healthy(ctx context.Context) bool {
	return c.do(ctx, http.MethodGet, "/internal/health", nil, nil) == nil
}

func (c *HTTPClient) do(ctx context.Context, method, path string, in, out any) error {
	var body io.Reader
	if in != nil {
		b, err := json.Marshal(in)
		if err != nil {
			return fmt.Errorf("encode request: %w", err)
		}
		body = bytes.NewReader(b)
	}
	req, err := http.NewRequestWithContext(ctx, method, c.baseURL+path, body)
	if err != nil {
		return fmt.Errorf("build request: %w", err)
	}
	if in != nil {
		req.Header.Set("Content-Type", "application/json")
	}
	if c.token != "" {
		req.Header.Set("Authorization", "Bearer "+c.token)
	}
	if id := reqid.From(ctx); id != "" {
		req.Header.Set("X-Request-Id", id)
	}

	resp, err := c.http.Do(req)
	if err != nil {
		return fmt.Errorf("%w: %v", ErrUnavailable, err)
	}
	defer resp.Body.Close()

	switch {
	case resp.StatusCode == http.StatusNotFound:
		return ErrNotFound
	case resp.StatusCode >= 500:
		return fmt.Errorf("%w: status %d", ErrUnavailable, resp.StatusCode)
	case resp.StatusCode == http.StatusBadRequest:
		// The service explains a refusal in "detail", in words meant for the user.
		var refusal struct {
			Detail string `json:"detail"`
		}
		_ = json.NewDecoder(io.LimitReader(resp.Body, 4<<10)).Decode(&refusal)
		if refusal.Detail != "" {
			return &RejectedError{Message: refusal.Detail}
		}
		return fmt.Errorf("ai service rejected the request: status %d", resp.StatusCode)
	case resp.StatusCode >= 400:
		return fmt.Errorf("ai service rejected the request: status %d", resp.StatusCode)
	}
	if out == nil {
		return nil
	}
	if err := json.NewDecoder(io.LimitReader(resp.Body, 10<<20)).Decode(out); err != nil {
		return fmt.Errorf("decode response: %w", err)
	}
	return nil
}
