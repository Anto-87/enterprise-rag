package api

import (
	"math"
	"sync"
	"time"
)

// Limiter is a token bucket per key: each key may spend up to perMinute
// requests at once, refilled evenly over a minute.
type Limiter struct {
	mu        sync.Mutex
	perMinute float64
	now       func() time.Time
	buckets   map[string]*bucket
}

type bucket struct {
	tokens float64
	last   time.Time
}

const maxBuckets = 10_000

func NewLimiter(perMinute int) *Limiter {
	return &Limiter{
		perMinute: float64(perMinute),
		now:       time.Now,
		buckets:   make(map[string]*bucket),
	}
}

func (l *Limiter) Allow(key string) bool {
	l.mu.Lock()
	defer l.mu.Unlock()

	now := l.now()
	b, ok := l.buckets[key]
	if !ok {
		if len(l.buckets) >= maxBuckets {
			l.dropIdle(now)
		}
		b = &bucket{tokens: l.perMinute, last: now}
		l.buckets[key] = b
	}
	b.tokens = math.Min(l.perMinute, b.tokens+now.Sub(b.last).Minutes()*l.perMinute)
	b.last = now
	if b.tokens < 1 {
		return false
	}
	b.tokens--
	return true
}

// dropIdle removes buckets unused for long enough to be full again.
func (l *Limiter) dropIdle(now time.Time) {
	for key, b := range l.buckets {
		if now.Sub(b.last) > 2*time.Minute {
			delete(l.buckets, key)
		}
	}
}
