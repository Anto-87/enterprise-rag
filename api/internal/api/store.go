package api

import (
	"sync"
	"time"
)

type User struct {
	ID     string   `json:"id"`
	Name   string   `json:"name"`
	Groups []string `json:"groups"`
}

// testUsers are simulated identities. The dataset has no permission data and
// there is no sign-in yet, so these stand in for an identity provider.
var testUsers = []User{
	{ID: "u-eng", Name: "Engineering user", Groups: []string{"engineering"}},
	{ID: "u-sales", Name: "Sales user", Groups: []string{"sales"}},
	{ID: "u-support", Name: "Support user", Groups: []string{"support"}},
	{ID: "u-admin", Name: "Admin (all groups)", Groups: []string{"engineering", "sales", "support"}},
}

// EvalRow is one scored configuration. Rows are written by the Python
// evaluation runner to data/eval/results.json; none exist until it runs.
type EvalRow struct {
	Config       string   `json:"config"`
	RecallAt5    float64  `json:"recall_at_5"`
	PrecisionAt5 float64  `json:"precision_at_5"`
	MRR          float64  `json:"mrr"`
	Factuality   *float64 `json:"factuality"`
	P50MS        float64  `json:"p50_ms"`
	P95MS        float64  `json:"p95_ms"`
	Chosen       bool     `json:"chosen"`
}

// QueryEntry records one search for later analysis.
type QueryEntry struct {
	RequestID  string
	UserID     string
	Question   string
	At         time.Time
	DurationMS int64
	Refused    bool
	Citations  int
	Error      string
}

// QueryLog keeps recent searches in memory. It is the seam where the
// Postgres-backed log goes; entries are lost on restart until then.
type QueryLog struct {
	mu      sync.Mutex
	max     int
	entries []QueryEntry
}

func NewQueryLog(max int) *QueryLog {
	return &QueryLog{max: max}
}

func (q *QueryLog) Add(e QueryEntry) {
	q.mu.Lock()
	defer q.mu.Unlock()
	q.entries = append(q.entries, e)
	if len(q.entries) > q.max {
		q.entries = q.entries[len(q.entries)-q.max:]
	}
}

func (q *QueryLog) Entries() []QueryEntry {
	q.mu.Lock()
	defer q.mu.Unlock()
	return append([]QueryEntry(nil), q.entries...)
}
