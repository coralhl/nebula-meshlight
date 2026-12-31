package agent

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"nebula-meshlight/agent/internal/logging"
)

func TestStepWritesSafeStatusFile(t *testing.T) {
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch r.URL.Path {
		case "/api/agent/v1/state":
			w.Header().Set("ETag", `"`+hashA+`"`)
			_, _ = w.Write([]byte(stateJSON(hashA)))
		case "/api/agent/v1/heartbeat":
			_, _ = w.Write([]byte(`{"state_version":3,"state_hash":"` + hashA + `","has_update":false,"next_poll_seconds":15}`))
		default:
			http.NotFound(w, r)
		}
	}))
	defer server.Close()

	a, _, _ := newTestAgent(t, server.URL, false, false)
	logger, err := logging.New(logging.Config{
		Target: "file",
		File:   filepath.Join(t.TempDir(), "agent.log"),
	})
	if err != nil {
		t.Fatal(err)
	}
	a.Log = logger
	logger.Info("test", "token", a.Cfg.Token)
	a.Cfg.ManagementURL = "http://user:password@example.test:8300"
	a.StatusPath = filepath.Join(t.TempDir(), "status.json")
	if _, err := a.Step(context.Background()); err != nil {
		t.Fatalf("step: %v", err)
	}
	data, err := os.ReadFile(a.StatusPath)
	if err != nil {
		t.Fatalf("read status: %v", err)
	}
	text := string(data)
	if strings.Contains(text, "nbat_token") || strings.Contains(text, "password") {
		t.Fatalf("status file leaked secret: %s", text)
	}
	var snapshot Status
	if err := json.Unmarshal(data, &snapshot); err != nil {
		t.Fatalf("decode status: %v", err)
	}
	if snapshot.Status != "ok" || snapshot.PeerID != 7 || snapshot.PeerName != "laptop-1" || snapshot.OverlayIP != "10.50.0.2" {
		t.Fatalf("unexpected status: %+v", snapshot)
	}
	if snapshot.ManagementURL != "http://example.test:8300" {
		t.Fatalf("management URL was not sanitized: %q", snapshot.ManagementURL)
	}
	if snapshot.OS != "linux" || snapshot.Arch != "amd64" || snapshot.OSVersion != "Arch Linux" || snapshot.KernelVersion != "7.3.9-arch1-1" {
		t.Fatalf("unexpected platform status: %+v", snapshot)
	}
	if snapshot.AppliedStateVersion != 3 || snapshot.AgentVersion != "test" {
		t.Fatalf("unexpected state version: %+v", snapshot)
	}
	if snapshot.UpdatedAt == "" || snapshot.Logs == nil {
		t.Fatalf("expected updated_at and logs: %+v", snapshot)
	}
}
