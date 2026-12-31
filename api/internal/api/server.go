// Package api is the HTTP API the browser talks to. It owns identity, limits
// and logging, and forwards search and ingestion to the Python AI service.
package api

import (
	"cmp"
	"context"
	"encoding/json"
	"errors"
	"log/slog"
	"net/http"
	"os"
	"path/filepath"
	"slices"
	"strconv"
	"strings"
	"time"
	"unicode/utf8"

	"enterprise-rag/api/internal/ai"
	"enterprise-rag/api/internal/config"
	"enterprise-rag/api/internal/reqid"
)

const (
	// userHeader selects a test user. It stands in for a session until real
	// sign-in exists, and must not be trusted in a real deployment.
	userHeader       = "X-User-Id"
	maxQuestionRunes = 2000
	maxModelRunes    = 200
	maxAPIKeyBytes   = 500
)

type Server struct {
	cfg     config.Config
	ai      ai.Client
	log     *slog.Logger
	users   map[string]User
	queries *QueryLog
	limiter *Limiter
}

func New(cfg config.Config, client ai.Client, log *slog.Logger) *Server {
	users := make(map[string]User, len(testUsers))
	for _, u := range testUsers {
		users[u.ID] = u
	}
	return &Server{
		cfg:     cfg,
		ai:      client,
		log:     log,
		users:   users,
		queries: NewQueryLog(1000),
		limiter: NewLimiter(cfg.SearchPerMinute),
	}
}

func (s *Server) Handler() http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("GET /api/health", s.health)
	mux.HandleFunc("GET /api/users", s.listUsers)
	mux.HandleFunc("POST /api/search", s.search)
	mux.HandleFunc("GET /api/documents", s.documents)
	mux.HandleFunc("GET /api/documents/{id}", s.document)
	mux.HandleFunc("GET /api/ingestion/sources", s.sources)
	mux.HandleFunc("POST /api/ingestion/jobs", s.startIngestion)
	mux.HandleFunc("GET /api/ingestion/jobs/{id}", s.ingestionJob)
	mux.HandleFunc("GET /api/eval/results", s.evalResults)
	mux.HandleFunc("GET /api/llm", s.llm)
	mux.HandleFunc("PUT /api/llm", s.setLLM)
	mux.HandleFunc("POST /api/llm/models", s.llmModels)
	mux.HandleFunc("DELETE /api/llm/keys/{provider}", s.forgetLLMKey)
	return s.requestID(s.logging(s.recoverer(mux)))
}

func (s *Server) health(w http.ResponseWriter, r *http.Request) {
	ctx, cancel := context.WithTimeout(r.Context(), 2*time.Second)
	defer cancel()
	aiStatus := "down"
	if s.ai.Healthy(ctx) {
		aiStatus = "up"
	}
	writeJSON(w, http.StatusOK, map[string]string{"status": "ok", "ai_service": aiStatus})
}

func (s *Server) listUsers(w http.ResponseWriter, _ *http.Request) {
	writeJSON(w, http.StatusOK, testUsers)
}

func (s *Server) search(w http.ResponseWriter, r *http.Request) {
	user, ok := s.requireUser(w, r)
	if !ok {
		return
	}
	if !s.limiter.Allow(user.ID) {
		w.Header().Set("Retry-After", "60")
		writeError(w, http.StatusTooManyRequests, "Too many searches. Try again in a minute.")
		return
	}
	var body struct {
		Question string `json:"question"`
	}
	if !decode(w, r, &body) {
		return
	}
	question := strings.TrimSpace(body.Question)
	if question == "" {
		writeError(w, http.StatusBadRequest, "Enter a question.")
		return
	}
	if utf8.RuneCountInString(question) > maxQuestionRunes {
		writeError(w, http.StatusBadRequest, "The question is too long.")
		return
	}

	start := time.Now()
	entry := QueryEntry{
		RequestID: reqid.From(r.Context()),
		UserID:    user.ID,
		Question:  question,
		At:        start,
	}
	resp, err := s.ai.Search(r.Context(), ai.SearchRequest{
		Question:  question,
		UserID:    user.ID,
		Groups:    user.Groups,
		RequestID: entry.RequestID,
	})
	entry.DurationMS = time.Since(start).Milliseconds()
	if err != nil {
		entry.Error = err.Error()
		s.queries.Add(entry)
		s.aiError(w, r, err)
		return
	}
	entry.Refused = resp.Refused
	entry.Citations = len(resp.Citations)
	s.queries.Add(entry)

	// The UI expects arrays and objects, never null.
	if resp.Citations == nil {
		resp.Citations = []ai.Citation{}
	}
	if resp.TimingsMS == nil {
		resp.TimingsMS = map[string]float64{}
	}
	writeJSON(w, http.StatusOK, resp)
}

func (s *Server) document(w http.ResponseWriter, r *http.Request) {
	user, ok := s.requireUser(w, r)
	if !ok {
		return
	}
	doc, err := s.ai.Document(r.Context(), ai.DocumentRequest{
		DocID:  r.PathValue("id"),
		UserID: user.ID,
		Groups: user.Groups,
	})
	if err != nil {
		s.aiError(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, doc)
}

// documents lists the indexed documents, one page at a time:
// GET /api/documents?source=jira&q=title+words&offset=0&limit=50
func (s *Server) documents(w http.ResponseWriter, r *http.Request) {
	user, ok := s.requireUser(w, r)
	if !ok {
		return
	}
	q := r.URL.Query()
	offset, errOffset := intParam(q.Get("offset"), 0)
	limit, errLimit := intParam(q.Get("limit"), 50)
	if errOffset != nil || errLimit != nil || offset < 0 || limit < 1 || limit > 100 ||
		utf8.RuneCountInString(q.Get("q")) > 200 || len(q.Get("source")) > 50 {
		writeError(w, http.StatusBadRequest, "The paging or filter values are not valid.")
		return
	}
	page, err := s.ai.Documents(r.Context(), ai.DocumentListRequest{
		SourceType: q.Get("source"),
		Query:      q.Get("q"),
		Offset:     offset,
		Limit:      limit,
		UserID:     user.ID,
		Groups:     user.Groups,
	})
	if err != nil {
		s.aiError(w, r, err)
		return
	}
	if page.Documents == nil {
		page.Documents = []ai.DocumentSummary{}
	}
	writeJSON(w, http.StatusOK, page)
}

func intParam(value string, fallback int) (int, error) {
	if value == "" {
		return fallback, nil
	}
	return strconv.Atoi(value)
}

type sourceCount struct {
	SourceType string `json:"source_type"`
	Documents  int    `json:"documents"`
}

func (s *Server) sources(w http.ResponseWriter, r *http.Request) {
	list, ok := s.loadSources(w, r)
	if ok {
		writeJSON(w, http.StatusOK, list)
	}
}

// loadSources reads the per-source document counts written by the subset
// builder, largest first.
func (s *Server) loadSources(w http.ResponseWriter, r *http.Request) ([]sourceCount, bool) {
	raw, err := os.ReadFile(filepath.Join(s.cfg.DataDir, "subset", "manifest.json"))
	if errors.Is(err, os.ErrNotExist) {
		writeError(w, http.StatusServiceUnavailable, "The dataset subset has not been built yet.")
		return nil, false
	}
	var manifest struct {
		Documents struct {
			BySource map[string]int `json:"by_source"`
		} `json:"documents"`
	}
	if err == nil {
		err = json.Unmarshal(raw, &manifest)
	}
	if err != nil {
		s.log.Error("read manifest", "request_id", reqid.From(r.Context()), "error", err)
		writeError(w, http.StatusInternalServerError, "The dataset subset could not be read.")
		return nil, false
	}
	list := make([]sourceCount, 0, len(manifest.Documents.BySource))
	for source, n := range manifest.Documents.BySource {
		list = append(list, sourceCount{SourceType: source, Documents: n})
	}
	slices.SortFunc(list, func(a, b sourceCount) int {
		return cmp.Or(cmp.Compare(b.Documents, a.Documents), cmp.Compare(a.SourceType, b.SourceType))
	})
	return list, true
}

func (s *Server) startIngestion(w http.ResponseWriter, r *http.Request) {
	var body struct {
		SourceTypes []string `json:"source_types"`
	}
	if !decode(w, r, &body) {
		return
	}
	if len(body.SourceTypes) == 0 {
		writeError(w, http.StatusBadRequest, "Select at least one source.")
		return
	}
	known, ok := s.loadSources(w, r)
	if !ok {
		return
	}
	requested := slices.Compact(slices.Sorted(slices.Values(body.SourceTypes)))
	for _, source := range requested {
		if !slices.ContainsFunc(known, func(k sourceCount) bool { return k.SourceType == source }) {
			writeError(w, http.StatusBadRequest, "Unknown source: "+source)
			return
		}
	}
	job, err := s.ai.StartIngestion(r.Context(), requested)
	if err != nil {
		s.aiError(w, r, err)
		return
	}
	writeJSON(w, http.StatusAccepted, normalise(job))
}

func (s *Server) ingestionJob(w http.ResponseWriter, r *http.Request) {
	job, err := s.ai.IngestionJob(r.Context(), r.PathValue("id"))
	if err != nil {
		s.aiError(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, normalise(job))
}

func normalise(job *ai.IngestionJob) *ai.IngestionJob {
	if job.SourceTypes == nil {
		job.SourceTypes = []string{}
	}
	return job
}

// evalResults returns the rows the Python evaluation runner wrote, scored on
// the held-out questions. The configuration was chosen on the other split, so
// these numbers were not tuned on.
func (s *Server) evalResults(w http.ResponseWriter, r *http.Request) {
	raw, err := os.ReadFile(filepath.Join(s.cfg.DataDir, "eval", "results.json"))
	if errors.Is(err, os.ErrNotExist) {
		writeJSON(w, http.StatusOK, []EvalRow{}) // no evaluation has run yet
		return
	}
	var file struct {
		Rows []struct {
			EvalRow
			Split string `json:"split"`
		} `json:"rows"`
	}
	if err == nil {
		err = json.Unmarshal(raw, &file)
	}
	if err != nil {
		s.log.Error("read evaluation results", "request_id", reqid.From(r.Context()), "error", err)
		writeError(w, http.StatusInternalServerError, "The evaluation results could not be read.")
		return
	}
	rows := []EvalRow{}
	for _, row := range file.Rows {
		if row.Split == "heldout" {
			rows = append(rows, row.EvalRow)
		}
	}
	writeJSON(w, http.StatusOK, rows)
}

// The language model that writes answers. The API key passes through to the
// Python service, which holds it in memory; it is never logged, stored or
// returned by this API.

var llmProviders = []string{"claude", "openai", "groq"}

func (s *Server) llm(w http.ResponseWriter, r *http.Request) {
	if _, ok := s.requireUser(w, r); !ok {
		return
	}
	settings, err := s.ai.LLM(r.Context())
	if err != nil {
		s.aiError(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, normaliseLLM(settings))
}

func (s *Server) setLLM(w http.ResponseWriter, r *http.Request) {
	if _, ok := s.requireUser(w, r); !ok {
		return
	}
	var body ai.LLMUpdate
	if !decode(w, r, &body) {
		return
	}
	body.Model = strings.TrimSpace(body.Model)
	body.APIKey = strings.TrimSpace(body.APIKey)
	if !validLLMInput(w, body.Provider, body.APIKey) {
		return
	}
	if body.Model == "" || utf8.RuneCountInString(body.Model) > maxModelRunes {
		writeError(w, http.StatusBadRequest, "Choose a model.")
		return
	}
	settings, err := s.ai.SetLLM(r.Context(), body)
	if err != nil {
		s.aiError(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, normaliseLLM(settings))
}

func (s *Server) llmModels(w http.ResponseWriter, r *http.Request) {
	if _, ok := s.requireUser(w, r); !ok {
		return
	}
	var body ai.LLMModelsRequest
	if !decode(w, r, &body) {
		return
	}
	body.APIKey = strings.TrimSpace(body.APIKey)
	if !validLLMInput(w, body.Provider, body.APIKey) {
		return
	}
	models, err := s.ai.LLMModels(r.Context(), body)
	if err != nil {
		s.aiError(w, r, err)
		return
	}
	if models.Models == nil {
		models.Models = []string{}
	}
	writeJSON(w, http.StatusOK, models)
}

func (s *Server) forgetLLMKey(w http.ResponseWriter, r *http.Request) {
	if _, ok := s.requireUser(w, r); !ok {
		return
	}
	provider := r.PathValue("provider")
	if !validLLMInput(w, provider, "") {
		return
	}
	settings, err := s.ai.ForgetLLMKey(r.Context(), provider)
	if err != nil {
		s.aiError(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, normaliseLLM(settings))
}

func validLLMInput(w http.ResponseWriter, provider, apiKey string) bool {
	if !slices.Contains(llmProviders, provider) {
		writeError(w, http.StatusBadRequest, "Unknown provider.")
		return false
	}
	if len(apiKey) > maxAPIKeyBytes || strings.ContainsAny(apiKey, " \t\r\n") {
		writeError(w, http.StatusBadRequest, "That does not look like an API key.")
		return false
	}
	return true
}

func normaliseLLM(settings *ai.LLMSettings) *ai.LLMSettings {
	if settings.Providers == nil {
		settings.Providers = []ai.LLMProvider{}
	}
	for i := range settings.Providers {
		if settings.Providers[i].SuggestedModels == nil {
			settings.Providers[i].SuggestedModels = []string{}
		}
	}
	return settings
}

func (s *Server) requireUser(w http.ResponseWriter, r *http.Request) (User, bool) {
	user, ok := s.users[r.Header.Get(userHeader)]
	if !ok {
		writeError(w, http.StatusUnauthorized, "Unknown user.")
	}
	return user, ok
}

// aiError maps a Python-service failure to a response, without passing its
// internals to the browser.
func (s *Server) aiError(w http.ResponseWriter, r *http.Request, err error) {
	var rejected *ai.RejectedError
	switch {
	case errors.As(err, &rejected):
		writeError(w, http.StatusBadRequest, rejected.Message)
	case errors.Is(err, ai.ErrNotFound):
		writeError(w, http.StatusNotFound, "Not found.")
	case errors.Is(err, ai.ErrUnavailable):
		s.log.Warn("ai service unavailable", "request_id", reqid.From(r.Context()), "error", err)
		writeError(w, http.StatusServiceUnavailable, "The search service is not available.")
	default:
		s.log.Error("ai service error", "request_id", reqid.From(r.Context()), "error", err)
		writeError(w, http.StatusBadGateway, "The search service returned an error.")
	}
}
