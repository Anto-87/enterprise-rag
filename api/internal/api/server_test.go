package api

import (
	"encoding/json"
	"io"
	"log/slog"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"enterprise-rag/api/internal/ai"
	"enterprise-rag/api/internal/config"
)

const testToken = "test-token"

// fakeAI stands in for the Python service and records what it was sent.
type fakeAI struct {
	listed    ai.DocumentListRequest
	search    ai.SearchRequest
	requestID string
	ingested  []string
	llmUpdate ai.LLMUpdate
	llmModels ai.LLMModelsRequest
	forgotten string
}

func (f *fakeAI) handler(t *testing.T) http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("GET /internal/health", func(w http.ResponseWriter, _ *http.Request) {
		_, _ = w.Write([]byte(`{}`))
	})
	mux.HandleFunc("POST /internal/search", func(w http.ResponseWriter, r *http.Request) {
		f.requestID = r.Header.Get("X-Request-Id")
		_ = json.NewDecoder(r.Body).Decode(&f.search)
		_ = json.NewEncoder(w).Encode(ai.SearchResponse{
			Answer:    "The limit is 10 MiB [1].",
			Citations: []ai.Citation{{Marker: 1, ChunkID: "d1:0", DocID: "d1", Title: "Uploads"}},
			TimingsMS: map[string]float64{"total": 12},
		})
	})
	mux.HandleFunc("POST /internal/documents/lookup", func(w http.ResponseWriter, r *http.Request) {
		var req ai.DocumentRequest
		_ = json.NewDecoder(r.Body).Decode(&req)
		if req.DocID != "d1" || len(req.Groups) != 1 || req.Groups[0] != "engineering" {
			http.NotFound(w, r)
			return
		}
		_ = json.NewEncoder(w).Encode(ai.DocumentDetail{DocID: "d1", Title: "Uploads", Content: "body"})
	})
	mux.HandleFunc("POST /internal/documents/list", func(w http.ResponseWriter, r *http.Request) {
		_ = json.NewDecoder(r.Body).Decode(&f.listed)
		_ = json.NewEncoder(w).Encode(ai.DocumentPage{
			Total:     120,
			Documents: []ai.DocumentSummary{{DocID: "d1", Title: "Uploads", SourceType: "jira", Chars: 4}},
		})
	})
	llmState := func(ready bool) ai.LLMSettings {
		return ai.LLMSettings{Provider: "groq", Model: "model-a", Ready: ready,
			Providers: []ai.LLMProvider{{ID: "groq", Label: "Groq", KeySet: ready, KeyHint: "9f3c"}}}
	}
	mux.HandleFunc("GET /internal/llm", func(w http.ResponseWriter, _ *http.Request) {
		_ = json.NewEncoder(w).Encode(llmState(false))
	})
	mux.HandleFunc("PUT /internal/llm", func(w http.ResponseWriter, r *http.Request) {
		_ = json.NewDecoder(r.Body).Decode(&f.llmUpdate)
		if f.llmUpdate.APIKey == "" {
			w.WriteHeader(http.StatusBadRequest)
			_, _ = w.Write([]byte(`{"detail":"Enter an API key for this provider."}`))
			return
		}
		_ = json.NewEncoder(w).Encode(llmState(true))
	})
	mux.HandleFunc("POST /internal/llm/models", func(w http.ResponseWriter, r *http.Request) {
		_ = json.NewDecoder(r.Body).Decode(&f.llmModels)
		_ = json.NewEncoder(w).Encode(ai.LLMModels{Models: []string{"model-a", "model-b"}})
	})
	mux.HandleFunc("POST /internal/llm/forget-key", func(w http.ResponseWriter, r *http.Request) {
		var req struct {
			Provider string `json:"provider"`
		}
		_ = json.NewDecoder(r.Body).Decode(&req)
		f.forgotten = req.Provider
		_ = json.NewEncoder(w).Encode(llmState(false))
	})
	mux.HandleFunc("POST /internal/ingestion/jobs", func(w http.ResponseWriter, r *http.Request) {
		var req ai.IngestionRequest
		_ = json.NewDecoder(r.Body).Decode(&req)
		f.ingested = req.SourceTypes
		_ = json.NewEncoder(w).Encode(ai.IngestionJob{ID: "job-1", Status: "running", Total: 5})
	})
	mux.HandleFunc("GET /internal/ingestion/jobs/{id}", func(w http.ResponseWriter, r *http.Request) {
		if r.PathValue("id") != "job-1" {
			http.NotFound(w, r)
			return
		}
		_ = json.NewEncoder(w).Encode(ai.IngestionJob{ID: "job-1", Status: "completed", Total: 5, Processed: 5})
	})
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Header.Get("Authorization") != "Bearer "+testToken {
			t.Errorf("AI service called without the service token: %s %s", r.Method, r.URL.Path)
			w.WriteHeader(http.StatusUnauthorized)
			return
		}
		mux.ServeHTTP(w, r)
	})
}

type harness struct {
	t      *testing.T
	server *Server
	ai     *fakeAI
}

// newHarness builds a Server. With aiUp false the AI service URL points at a
// closed port.
func newHarness(t *testing.T, aiUp bool, searchPerMinute int) *harness {
	t.Helper()
	dataDir := t.TempDir()
	if err := os.MkdirAll(filepath.Join(dataDir, "subset"), 0o755); err != nil {
		t.Fatal(err)
	}
	manifest := `{"documents":{"by_source":{"jira":302,"slack":1864,"gmail":903}}}`
	if err := os.WriteFile(filepath.Join(dataDir, "subset", "manifest.json"), []byte(manifest), 0o644); err != nil {
		t.Fatal(err)
	}

	fake := &fakeAI{}
	upstream := httptest.NewServer(fake.handler(t))
	if aiUp {
		t.Cleanup(upstream.Close)
	} else {
		upstream.Close()
	}

	cfg := config.Config{
		AIServiceURL: upstream.URL, AIServiceToken: testToken,
		DataDir: dataDir, SearchPerMinute: searchPerMinute,
	}
	log := slog.New(slog.NewTextHandler(io.Discard, nil))
	return &harness{t: t, server: New(cfg, ai.NewHTTPClient(cfg.AIServiceURL, cfg.AIServiceToken), log), ai: fake}
}

func (h *harness) do(method, path, userID, body string) *httptest.ResponseRecorder {
	h.t.Helper()
	req := httptest.NewRequest(method, path, strings.NewReader(body))
	if userID != "" {
		req.Header.Set(userHeader, userID)
	}
	rec := httptest.NewRecorder()
	h.server.Handler().ServeHTTP(rec, req)
	return rec
}

func wantStatus(t *testing.T, rec *httptest.ResponseRecorder, want int) {
	t.Helper()
	if rec.Code != want {
		t.Fatalf("status = %d, want %d; body: %s", rec.Code, want, rec.Body.String())
	}
}

func TestListUsers(t *testing.T) {
	rec := newHarness(t, true, 30).do("GET", "/api/users", "", "")
	wantStatus(t, rec, http.StatusOK)
	var users []User
	if err := json.Unmarshal(rec.Body.Bytes(), &users); err != nil || len(users) != 4 {
		t.Fatalf("users = %v, err = %v", users, err)
	}
}

func TestSearchForwardsVerifiedIdentity(t *testing.T) {
	h := newHarness(t, true, 30)
	rec := h.do("POST", "/api/search", "u-eng", `{"question":"  upload limit?  "}`)
	wantStatus(t, rec, http.StatusOK)

	if h.ai.search.Question != "upload limit?" || h.ai.search.UserID != "u-eng" {
		t.Errorf("forwarded request = %+v", h.ai.search)
	}
	if len(h.ai.search.Groups) != 1 || h.ai.search.Groups[0] != "engineering" {
		t.Errorf("forwarded groups = %v, want [engineering]", h.ai.search.Groups)
	}
	id := rec.Header().Get("X-Request-Id")
	if id == "" || h.ai.requestID != id || h.ai.search.RequestID != id {
		t.Errorf("request id not propagated: response %q, header %q, body %q",
			id, h.ai.requestID, h.ai.search.RequestID)
	}

	var resp ai.SearchResponse
	if err := json.Unmarshal(rec.Body.Bytes(), &resp); err != nil || len(resp.Citations) != 1 {
		t.Fatalf("response = %+v, err = %v", resp, err)
	}
	entries := h.server.queries.Entries()
	if len(entries) != 1 || entries[0].Citations != 1 || entries[0].Error != "" {
		t.Errorf("query log = %+v", entries)
	}
}

func TestSearchIgnoresGroupsSentByTheClient(t *testing.T) {
	h := newHarness(t, true, 30)
	rec := h.do("POST", "/api/search", "u-sales", `{"question":"q","groups":["engineering"]}`)
	// Unknown fields are rejected outright, so a client cannot smuggle groups in.
	wantStatus(t, rec, http.StatusBadRequest)
	if h.ai.search.Question != "" {
		t.Error("the AI service was called")
	}
}

func TestSearchRejectsBadInput(t *testing.T) {
	h := newHarness(t, true, 30)
	cases := []struct {
		name, user, body string
		want             int
	}{
		{"no user", "", `{"question":"q"}`, http.StatusUnauthorized},
		{"unknown user", "u-nobody", `{"question":"q"}`, http.StatusUnauthorized},
		{"empty question", "u-eng", `{"question":"   "}`, http.StatusBadRequest},
		{"too long", "u-eng", `{"question":"` + strings.Repeat("a", maxQuestionRunes+1) + `"}`, http.StatusBadRequest},
		{"not json", "u-eng", `question`, http.StatusBadRequest},
		{"too large", "u-eng", `{"question":"` + strings.Repeat("a", maxBodyBytes) + `"}`, http.StatusRequestEntityTooLarge},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			wantStatus(t, h.do("POST", "/api/search", c.user, c.body), c.want)
		})
	}
	if h.ai.search.Question != "" {
		t.Error("the AI service was called for invalid input")
	}
}

func TestSearchWhenAIServiceIsDown(t *testing.T) {
	h := newHarness(t, false, 30)
	rec := h.do("POST", "/api/search", "u-eng", `{"question":"q"}`)
	wantStatus(t, rec, http.StatusServiceUnavailable)
	if strings.Contains(rec.Body.String(), "127.0.0.1") {
		t.Errorf("internal address leaked to the client: %s", rec.Body.String())
	}
	if entries := h.server.queries.Entries(); len(entries) != 1 || entries[0].Error == "" {
		t.Errorf("failed search not logged: %+v", entries)
	}
}

func TestSearchRateLimitIsPerUser(t *testing.T) {
	h := newHarness(t, true, 2)
	for range 2 {
		wantStatus(t, h.do("POST", "/api/search", "u-eng", `{"question":"q"}`), http.StatusOK)
	}
	rec := h.do("POST", "/api/search", "u-eng", `{"question":"q"}`)
	wantStatus(t, rec, http.StatusTooManyRequests)
	if rec.Header().Get("Retry-After") == "" {
		t.Error("missing Retry-After")
	}
	wantStatus(t, h.do("POST", "/api/search", "u-sales", `{"question":"q"}`), http.StatusOK)
}

func TestDocumentUsesTheUsersGroups(t *testing.T) {
	h := newHarness(t, true, 30)
	wantStatus(t, h.do("GET", "/api/documents/d1", "u-eng", ""), http.StatusOK)
	wantStatus(t, h.do("GET", "/api/documents/d1", "u-sales", ""), http.StatusNotFound)
	wantStatus(t, h.do("GET", "/api/documents/missing", "u-eng", ""), http.StatusNotFound)
	wantStatus(t, h.do("GET", "/api/documents/d1", "", ""), http.StatusUnauthorized)
}

func TestDocumentsListForwardsFiltersAndPaging(t *testing.T) {
	h := newHarness(t, true, 30)
	rec := h.do("GET", "/api/documents?source=jira&q=upload+limits&offset=50&limit=25", "u-eng", "")
	wantStatus(t, rec, http.StatusOK)
	var page ai.DocumentPage
	_ = json.Unmarshal(rec.Body.Bytes(), &page)
	if page.Total != 120 || len(page.Documents) != 1 || page.Documents[0].DocID != "d1" {
		t.Errorf("page = %+v", page)
	}
	got := h.ai.listed
	if got.SourceType != "jira" || got.Query != "upload limits" || got.Offset != 50 || got.Limit != 25 ||
		got.UserID != "u-eng" || len(got.Groups) != 1 {
		t.Errorf("forwarded = %+v", got)
	}

	wantStatus(t, h.do("GET", "/api/documents", "u-eng", ""), http.StatusOK)
	if h.ai.listed.Limit != 50 || h.ai.listed.Offset != 0 {
		t.Errorf("defaults = %+v", h.ai.listed)
	}
	wantStatus(t, h.do("GET", "/api/documents", "", ""), http.StatusUnauthorized)
	for _, bad := range []string{"limit=0", "limit=101", "offset=-1", "limit=abc"} {
		wantStatus(t, h.do("GET", "/api/documents?"+bad, "u-eng", ""), http.StatusBadRequest)
	}
}

func TestSourcesComeFromTheManifestLargestFirst(t *testing.T) {
	h := newHarness(t, true, 30)
	rec := h.do("GET", "/api/ingestion/sources", "", "")
	wantStatus(t, rec, http.StatusOK)
	var got []sourceCount
	_ = json.Unmarshal(rec.Body.Bytes(), &got)
	if len(got) != 3 || got[0] != (sourceCount{"slack", 1864}) || got[2].SourceType != "jira" {
		t.Errorf("sources = %+v", got)
	}

	if err := os.Remove(filepath.Join(h.server.cfg.DataDir, "subset", "manifest.json")); err != nil {
		t.Fatal(err)
	}
	wantStatus(t, h.do("GET", "/api/ingestion/sources", "", ""), http.StatusServiceUnavailable)
}

func TestIngestion(t *testing.T) {
	h := newHarness(t, true, 30)
	wantStatus(t, h.do("POST", "/api/ingestion/jobs", "", `{"source_types":[]}`), http.StatusBadRequest)
	wantStatus(t, h.do("POST", "/api/ingestion/jobs", "", `{"source_types":["dropbox"]}`), http.StatusBadRequest)
	if h.ai.ingested != nil {
		t.Fatal("the AI service was called for an invalid request")
	}

	rec := h.do("POST", "/api/ingestion/jobs", "", `{"source_types":["slack","jira","slack"]}`)
	wantStatus(t, rec, http.StatusAccepted)
	if strings.Join(h.ai.ingested, ",") != "jira,slack" {
		t.Errorf("forwarded sources = %v, want de-duplicated [jira slack]", h.ai.ingested)
	}
	if !strings.Contains(rec.Body.String(), `"source_types":[]`) {
		t.Errorf("null source_types reached the client: %s", rec.Body.String())
	}

	wantStatus(t, h.do("GET", "/api/ingestion/jobs/job-1", "", ""), http.StatusOK)
	wantStatus(t, h.do("GET", "/api/ingestion/jobs/nope", "", ""), http.StatusNotFound)
}

func TestEvalResultsIsAnEmptyArrayBeforeAnyRun(t *testing.T) {
	rec := newHarness(t, true, 30).do("GET", "/api/eval/results", "", "")
	wantStatus(t, rec, http.StatusOK)
	if strings.TrimSpace(rec.Body.String()) != "[]" {
		t.Errorf("body = %s, want []", rec.Body.String())
	}
}

func TestEvalResultsReturnsHeldOutRows(t *testing.T) {
	h := newHarness(t, true, 30)
	dir := filepath.Join(h.server.cfg.DataDir, "eval")
	if err := os.MkdirAll(dir, 0o755); err != nil {
		t.Fatal(err)
	}
	write := func(body string) {
		t.Helper()
		if err := os.WriteFile(filepath.Join(dir, "results.json"), []byte(body), 0o644); err != nil {
			t.Fatal(err)
		}
	}

	write(`{"chunks":10,"rows":[
		{"config":"Keyword","split":"dev","recall_at_5":0.9,"mrr":0.8,"p50_ms":4,"p95_ms":9,"chosen":false},
		{"config":"Keyword","split":"heldout","recall_at_5":0.85,"precision_at_5":0.2,"mrr":0.84,"p50_ms":5.5,"p95_ms":11,"chosen":false,"unscored":9},
		{"config":"Hybrid","split":"heldout","recall_at_5":0.87,"precision_at_5":0.21,"mrr":0.85,"p50_ms":70,"p95_ms":90,"chosen":true}]}`)
	rec := h.do("GET", "/api/eval/results", "", "")
	wantStatus(t, rec, http.StatusOK)
	var rows []EvalRow
	if err := json.Unmarshal(rec.Body.Bytes(), &rows); err != nil {
		t.Fatal(err)
	}
	if len(rows) != 2 || rows[0].Config != "Keyword" || rows[0].RecallAt5 != 0.85 || rows[0].P50MS != 5.5 {
		t.Fatalf("rows = %+v", rows)
	}
	if rows[0].Factuality != nil || rows[0].Chosen || !rows[1].Chosen {
		t.Errorf("rows = %+v", rows)
	}

	write(`{"rows": oops`)
	rec = h.do("GET", "/api/eval/results", "", "")
	wantStatus(t, rec, http.StatusInternalServerError)
	if strings.Contains(rec.Body.String(), "oops") || strings.Contains(rec.Body.String(), "invalid") {
		t.Errorf("error leaks internals: %s", rec.Body.String())
	}
}

func TestHealthReportsAIService(t *testing.T) {
	for _, c := range []struct {
		up   bool
		want string
	}{{true, `"ai_service":"up"`}, {false, `"ai_service":"down"`}} {
		rec := newHarness(t, c.up, 30).do("GET", "/api/health", "", "")
		wantStatus(t, rec, http.StatusOK)
		if !strings.Contains(rec.Body.String(), c.want) {
			t.Errorf("body = %s, want it to contain %s", rec.Body.String(), c.want)
		}
	}
}

func TestLimiterRefillsOverTime(t *testing.T) {
	now := time.Unix(0, 0)
	l := NewLimiter(60)
	l.now = func() time.Time { return now }

	for i := range 60 {
		if !l.Allow("k") {
			t.Fatalf("request %d refused within the limit", i+1)
		}
	}
	if l.Allow("k") {
		t.Fatal("request allowed beyond the limit")
	}
	now = now.Add(time.Second) // 60 per minute refills one per second
	if !l.Allow("k") {
		t.Fatal("request refused after refill")
	}
	if l.Allow("k") {
		t.Fatal("refill granted more than one token")
	}
}

func TestQueryLogKeepsOnlyTheMostRecent(t *testing.T) {
	q := NewQueryLog(2)
	for _, id := range []string{"a", "b", "c"} {
		q.Add(QueryEntry{RequestID: id})
	}
	got := q.Entries()
	if len(got) != 2 || got[0].RequestID != "b" || got[1].RequestID != "c" {
		t.Errorf("entries = %+v", got)
	}
}

func TestLLMSettingsPassThroughWithoutLeakingTheKey(t *testing.T) {
	const key = "sk-test-not-a-real-key-9f3c"
	h := newHarness(t, true, 60)

	wantStatus(t, h.do("GET", "/api/llm", "", ""), http.StatusUnauthorized)
	rec := h.do("GET", "/api/llm", "u-eng", "")
	wantStatus(t, rec, http.StatusOK)
	if !strings.Contains(rec.Body.String(), `"suggested_models":[]`) {
		t.Errorf("missing lists should be empty arrays, got %s", rec.Body)
	}

	rec = h.do("POST", "/api/llm/models", "u-eng", `{"provider":"groq","api_key":"`+key+`"}`)
	wantStatus(t, rec, http.StatusOK)
	if h.ai.llmModels.APIKey != key || !strings.Contains(rec.Body.String(), "model-b") {
		t.Errorf("models request not forwarded: %+v, %s", h.ai.llmModels.Provider, rec.Body)
	}

	rec = h.do("PUT", "/api/llm", "u-eng", `{"provider":"groq","model":" model-a ","api_key":"`+key+`"}`)
	wantStatus(t, rec, http.StatusOK)
	if h.ai.llmUpdate.APIKey != key || h.ai.llmUpdate.Model != "model-a" {
		t.Errorf("update not forwarded as sent: provider %q model %q", h.ai.llmUpdate.Provider, h.ai.llmUpdate.Model)
	}
	if strings.Contains(rec.Body.String(), key) {
		t.Error("the response must never contain the API key")
	}

	// The service's own explanation reaches the user.
	rec = h.do("PUT", "/api/llm", "u-eng", `{"provider":"groq","model":"model-a"}`)
	wantStatus(t, rec, http.StatusBadRequest)
	if !strings.Contains(rec.Body.String(), "Enter an API key for this provider.") {
		t.Errorf("want the service message, got %s", rec.Body)
	}

	wantStatus(t, h.do("PUT", "/api/llm", "u-eng", `{"provider":"other","model":"m"}`), http.StatusBadRequest)
	wantStatus(t, h.do("PUT", "/api/llm", "u-eng", `{"provider":"groq","model":" "}`), http.StatusBadRequest)
	wantStatus(t, h.do("PUT", "/api/llm", "u-eng", `{"provider":"groq","model":"m","api_key":"two words"}`), http.StatusBadRequest)

	wantStatus(t, h.do("DELETE", "/api/llm/keys/groq", "u-eng", ""), http.StatusOK)
	if h.ai.forgotten != "groq" {
		t.Errorf("forget not forwarded, got %q", h.ai.forgotten)
	}
	wantStatus(t, h.do("DELETE", "/api/llm/keys/other", "u-eng", ""), http.StatusBadRequest)
}
