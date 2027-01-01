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
		case "/api/agent/v1/info":
			if r.Header.Get("Authorization") != "Bearer nbat_token" {
				t.Errorf("bad info auth: %s", r.Header.Get("Authorization"))
			}
			_, _ = w.Write([]byte(`{"network":{"id":1,"name":"office","cidr":"10.50.0.0/16","online":2,"total":3},"certificate":{"status":"active","presence":"active","valid_until":"2027-12-30T14:17:49Z","cert_renew_at":"2027-08-30T22:17:49Z","last_seen":"2027-01-01T17:12:46Z"},"versions":{"nebula_installed":"1.12.0","nebula_latest":"1.13.0","nebula_update_available":true,"agent_installed":"test","agent_latest":"0.9.0","agent_update_available":true,"peer_status":"outdated"}}`))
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
	if snapshot.Network == nil || snapshot.Network.Name != "office" || snapshot.Network.CIDR != "10.50.0.0/16" || snapshot.Network.Online != 2 || snapshot.Network.Total != 3 {
		t.Fatalf("unexpected network status: %+v", snapshot.Network)
	}
	if snapshot.Certificate == nil || snapshot.Certificate.Status != "active" || snapshot.Certificate.ValidUntil == "" || snapshot.Certificate.CertRenewAt == "" || snapshot.Certificate.LastSeen == "" {
		t.Fatalf("unexpected certificate status: %+v", snapshot.Certificate)
	}
	if snapshot.Versions == nil || snapshot.Versions.NebulaInstalled != "1.12.0" || snapshot.Versions.NebulaLatest != "1.13.0" || !snapshot.Versions.NebulaUpdateAvailable || snapshot.Versions.AgentLatest != "0.9.0" || snapshot.Versions.PeerStatus != "outdated" {
		t.Fatalf("unexpected versions status: %+v", snapshot.Versions)
	}
}
