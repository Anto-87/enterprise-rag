// Package reqid carries a request ID through a context, so one ID links the
// API's log line to the Python service's trace.
package reqid

import (
	"context"
	"crypto/rand"
	"encoding/hex"
)

type key struct{}

func New() string {
	b := make([]byte, 8)
	_, _ = rand.Read(b) // crypto/rand.Read does not fail on supported platforms
	return hex.EncodeToString(b)
}

func With(ctx context.Context, id string) context.Context {
	return context.WithValue(ctx, key{}, id)
}

func From(ctx context.Context) string {
	id, _ := ctx.Value(key{}).(string)
	return id
}
