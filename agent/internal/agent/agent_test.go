package agent

import (
	"context"
	"encoding/json"
	"errors"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"nebula-meshlight/agent/internal/api"
	"nebula-meshlight/agent/internal/config"
	"nebula-meshlight/agent/internal/platform"
	"nebula-meshlight/agent/internal/state"
)

type fakeRunner struct {
	fail bool
}

func (f *fakeRunner) Run(ctx context.Context, name string, args ...string) ([]byte, error) {
	if f.fail {
		return []byte("config test failed"), errors.New("exit status 1")
	}
	return nil, nil
}

type fakeService struct {
	active  bool
	actions []string
}

func (f *fakeService) IsActive(ctx context.Context) (bool, error) { return f.active, nil }
func (f *fakeService) Start(ctx context.Context) error {
	f.actions = append(f.actions, "start")
	f.active = true
	return nil
}
func (f *fakeService) Reload(ctx context.Context) error {
	f.actions = append(f.actions, "reload")
	return nil
}
func (f *fakeService) Restart(ctx context.Context) error {
	f.actions = append(f.actions, "restart")
	return nil
}
func (f *fakeService) Stop(ctx context.Context) error {
	f.actions = append(f.actions, "stop")
	f.active = false
	return nil
}

const hashA = "sha256:" + "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
const hashB = "sha256:" + "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"

func stateJSON(hash string) string {
	payload := map[string]interface{}{
		"state_version": 3,
		"state_hash":    hash,
		"peer": map[string]interface{}{
			"id": 7, "network_id": 1, "name": "laptop-1", "ip": "10.50.0.2",
		},
		"nebula_config": "pki:\n  ca: /etc/nebula/ca.crt\n  cert: /etc/nebula/node.crt\n  key: /etc/nebula/node.key\nlighthouse:\n  am_lighthouse: false\n",
		"cert":          "CERT",
		"ca_crt":        "CA",
		"dns":           map[string]interface{}{"role": "disabled", "domain": nil, "servers": []string{}, "listen": nil, "records": []interface{}{}},
		"os": map[string]interface{}{
			"resolver":  nil,
			"gateway":   map[string]interface{}{"enabled": false, "routes": []string{}},
			"exit_node": map[string]interface{}{"enabled": false, "via": nil, "exclude": []string{}},
		},
	}
	data, _ := json.Marshal(payload)
	return string(data)
}

func newTestAgent(t *testing.T, serverURL string, failRunner bool, active bool) (*Agent, *fakeService, string) {
	t.Helper()
	dataDir := t.TempDir()
	cfgDir := t.TempDir()
	if err := os.WriteFile(filepath.Join(cfgDir, "node.key"), []byte("PRIVATE"), 0o600); err != nil {
		t.Fatal(err)
	}
	svc := &fakeService{active: active}
	a := &Agent{
		Cfg: &config.AgentConfig{
			ManagementURL: serverURL,
			Token:         "nbat_token",
			DataDir:       dataDir,
			ConfigDir:     cfgDir,
			NebulaBin:     "nebula",
		},
		Client:  api.New(serverURL, 2*time.Second),
		Applier: &state.Applier{ConfigDir: cfgDir, NebulaBin: "nebula", Service: svc, Runner: &fakeRunner{fail: failRunner}},
		Version: "test", Hostname: "testhost",
		Platform: platform.Info{
			OS: "linux", Arch: "amd64",
			OSVersion: "Arch Linux", KernelVersion: "7.3.9-arch1-1",
		},
		first: true,
	}
	return a, svc, cfgDir
}

func TestStepApplyAndETag(t *testing.T) {
	var sawIfNoneMatch string
	var heartbeats []api.HeartbeatRequest
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch r.URL.Path {
		case "/api/agent/v1/state":
			sawIfNoneMatch = r.Header.Get("If-None-Match")
			if sawIfNoneMatch != "" {
				w.Header().Set("ETag", sawIfNoneMatch)
				w.WriteHeader(http.StatusNotModified)
				return
			}
			w.Header().Set("ETag", `"`+hashA+`"`)
			_, _ = w.Write([]byte(stateJSON(hashA)))
		case "/api/agent/v1/heartbeat":
			var req api.HeartbeatRequest
			_ = json.NewDecoder(r.Body).Decode(&req)
			heartbeats = append(heartbeats, req)
			_, _ = w.Write([]byte(`{"state_version":3,"state_hash":"` + hashA + `","has_update":false,"next_poll_seconds":15}`))
		default:
			http.NotFound(w, r)
		}
	}))
	defer server.Close()

	a, svc, cfgDir := newTestAgent(t, server.URL, false, false)
	poll, err := a.Step(context.Background())
	if err != nil {
		t.Fatalf("step: %v", err)
	}
	if poll != 15*time.Second {
		t.Fatalf("unexpected poll: %v", poll)
	}
	if len(svc.actions) != 1 || svc.actions[0] != "start" {
		t.Fatalf("expected start, got %v", svc.actions)
	}
	if len(heartbeats) != 1 || heartbeats[0].Status != "ok" || heartbeats[0].AppliedStateHash != hashA || heartbeats[0].AppliedStateVersion != 3 {
		t.Fatalf("unexpected heartbeat: %+v", heartbeats)
	}
	if heartbeats[0].OS != "linux" || heartbeats[0].Arch != "amd64" ||
		heartbeats[0].OSVersion != "Arch Linux" ||
		heartbeats[0].KernelVersion != "7.3.9-arch1-1" {
		t.Fatalf("platform fields missing in heartbeat: %+v", heartbeats[0])
	}
	if sawIfNoneMatch != "" {
		t.Fatalf("first request must not send If-None-Match, got %q", sawIfNoneMatch)
	}
	if _, err := os.Stat(filepath.Join(cfgDir, "config.yml")); err != nil {
		t.Fatalf("config was not written: %v", err)
	}
	applied, err := config.LoadAppliedState(a.Cfg.DataDir)
	if err != nil || applied.StateHash != hashA {
		t.Fatalf("applied state not persisted: %+v %v", applied, err)
	}

	poll, err = a.Step(context.Background())
	if err != nil {
		t.Fatalf("second step: %v", err)
	}
	if poll != 15*time.Second {
		t.Fatalf("unexpected poll: %v", poll)
	}
	if sawIfNoneMatch != `"`+hashA+`"` {
		t.Fatalf("expected If-None-Match with ETag, got %q", sawIfNoneMatch)
	}
	if len(heartbeats) != 2 || heartbeats[1].AppliedStateHash != hashA {
		t.Fatalf("unexpected second heartbeat: %+v", heartbeats)
	}
}

func TestStepApplyFailureReportsError(t *testing.T) {
	var hb api.HeartbeatRequest
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch r.URL.Path {
		case "/api/agent/v1/state":
			_, _ = w.Write([]byte(stateJSON(hashB)))
		case "/api/agent/v1/heartbeat":
			_ = json.NewDecoder(r.Body).Decode(&hb)
			_, _ = w.Write([]byte(`{"state_version":3,"state_hash":"` + hashB + `","has_update":true,"next_poll_seconds":15}`))
		}
	}))
	defer server.Close()

	a, _, _ := newTestAgent(t, server.URL, true, true)
	poll, err := a.Step(context.Background())
	if err != nil {
		t.Fatalf("step should report error via heartbeat, got %v", err)
	}
	if poll != time.Second {
		t.Fatalf("expected fast retry poll on has_update, got %v", poll)
	}
	if hb.Status != "error" || hb.LastError == nil || !strings.Contains(*hb.LastError, "config test failed") {
		t.Fatalf("unexpected heartbeat: %+v", hb)
	}
	if hb.AppliedStateHash != zeroHash() || hb.AppliedStateVersion != 0 {
		t.Fatalf("applied state should remain zero: %+v", hb)
	}
}

func TestStepRevertsConfigDrift(t *testing.T) {
	var stateRequests int
	var sawIfNoneMatch []string
	var hb api.HeartbeatRequest
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch r.URL.Path {
		case "/api/agent/v1/state":
			stateRequests++
			sawIfNoneMatch = append(sawIfNoneMatch, r.Header.Get("If-None-Match"))
			if r.Header.Get("If-None-Match") != "" {
				w.WriteHeader(http.StatusNotModified)
				return
			}
			w.Header().Set("ETag", `"`+hashA+`"`)
			_, _ = w.Write([]byte(stateJSON(hashA)))
		case "/api/agent/v1/heartbeat":
			_ = json.NewDecoder(r.Body).Decode(&hb)
			_, _ = w.Write([]byte(`{"state_version":3,"state_hash":"` + hashA + `","has_update":false,"next_poll_seconds":15}`))
		}
	}))
	defer server.Close()

	a, svc, cfgDir := newTestAgent(t, server.URL, false, false)
	if _, err := a.Step(context.Background()); err != nil {
		t.Fatalf("first step: %v", err)
	}
	if _, err := os.Stat(state.AppliedFilesPath(a.Cfg.DataDir)); err != nil {
		t.Fatalf("manifest not written: %v", err)
	}
	configPath := filepath.Join(cfgDir, "config.yml")
	original, err := os.ReadFile(configPath)
	if err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(configPath, []byte("TAMPERED"), 0o600); err != nil {
		t.Fatal(err)
	}

	if _, err := a.Step(context.Background()); err != nil {
		t.Fatalf("drift step: %v", err)
	}
	if len(sawIfNoneMatch) != 2 || sawIfNoneMatch[0] != "" || sawIfNoneMatch[1] != "" {
		t.Fatalf("expected drift step to force state fetch without ETag, got %v", sawIfNoneMatch)
	}
	restored, err := os.ReadFile(configPath)
	if err != nil {
		t.Fatal(err)
	}
	if string(restored) != string(original) {
		t.Fatalf("config was not restored: %q", restored)
	}
	if hb.Status != "ok" || hb.DriftDetected {
		t.Fatalf("unexpected heartbeat after revert: %+v", hb)
	}
	if len(svc.actions) != 2 || svc.actions[0] != "start" || (svc.actions[1] != "restart" && svc.actions[1] != "reload") {
		t.Fatalf("unexpected service actions: %v", svc.actions)
	}
	if stateRequests != 2 {
		t.Fatalf("expected 2 state requests, got %d", stateRequests)
	}

	// After revert, normal ETag polling resumes.
	if _, err := a.Step(context.Background()); err != nil {
		t.Fatalf("third step: %v", err)
	}
	if len(sawIfNoneMatch) != 3 || sawIfNoneMatch[2] != `"`+hashA+`"` {
		t.Fatalf("expected ETag after revert, got %v", sawIfNoneMatch)
	}
}

func TestStepReportsKeyDriftWithoutAcceptingNewBaseline(t *testing.T) {
	var hb api.HeartbeatRequest
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch r.URL.Path {
		case "/api/agent/v1/state":
			if r.Header.Get("If-None-Match") != "" {
				w.WriteHeader(http.StatusNotModified)
				return
			}
			w.Header().Set("ETag", `"`+hashA+`"`)
			_, _ = w.Write([]byte(stateJSON(hashA)))
		case "/api/agent/v1/heartbeat":
			_ = json.NewDecoder(r.Body).Decode(&hb)
			_, _ = w.Write([]byte(`{"state_version":3,"state_hash":"` + hashA + `","has_update":false,"next_poll_seconds":15}`))
		}
	}))
	defer server.Close()

	a, _, cfgDir := newTestAgent(t, server.URL, false, true)
	if _, err := a.Step(context.Background()); err != nil {
		t.Fatalf("first step: %v", err)
	}
	keyPath := filepath.Join(cfgDir, "node.key")
	if err := os.WriteFile(keyPath, []byte("REPLACED"), 0o600); err != nil {
		t.Fatal(err)
	}
	if _, err := a.Step(context.Background()); err != nil {
		t.Fatalf("drift step: %v", err)
	}
	if !hb.DriftDetected || hb.Status != "degraded" {
		t.Fatalf("expected drift heartbeat, got %+v", hb)
	}
	if len(hb.DriftFiles) != 1 || hb.DriftFiles[0] != "node.key" {
		t.Fatalf("unexpected drift files: %v", hb.DriftFiles)
	}
	if _, err := a.Step(context.Background()); err != nil {
		t.Fatalf("second drift step: %v", err)
	}
	if !hb.DriftDetected {
		t.Fatalf("key drift must persist until key restored: %+v", hb)
	}

	if err := os.WriteFile(keyPath, []byte("PRIVATE"), 0o600); err != nil {
		t.Fatal(err)
	}
	if _, err := a.Step(context.Background()); err != nil {
		t.Fatalf("recovered step: %v", err)
	}
	if hb.DriftDetected || hb.Status != "ok" {
		t.Fatalf("expected drift cleared, got %+v", hb)
	}
}

func TestStepStopsServiceOnDisabledPeer(t *testing.T) {
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.WriteHeader(http.StatusForbidden)
		_, _ = w.Write([]byte(`{"detail":"Peer is disabled","code":"peer_disabled"}`))
	}))
	defer server.Close()

	a, svc, _ := newTestAgent(t, server.URL, false, true)
	_, err := a.Step(context.Background())
	if err == nil || !isFatal(err) {
		t.Fatalf("expected fatal error, got %v", err)
	}
	if len(svc.actions) != 1 || svc.actions[0] != "stop" {
		t.Fatalf("expected service stop, got %v", svc.actions)
	}
}

func TestStepAppliesUpdateAndReportsFailure(t *testing.T) {
	var heartbeats []api.HeartbeatRequest
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch r.URL.Path {
		case "/api/agent/v1/state":
			if r.Header.Get("If-None-Match") != "" {
				w.WriteHeader(http.StatusNotModified)
				return
			}
			w.Header().Set("ETag", `"`+hashA+`"`)
			_, _ = w.Write([]byte(stateJSON(hashA)))
		case "/api/agent/v1/heartbeat":
			var req api.HeartbeatRequest
			_ = json.NewDecoder(r.Body).Decode(&req)
			heartbeats = append(heartbeats, req)
			if len(heartbeats) == 1 {
				_, _ = w.Write([]byte(`{"state_version":3,"state_hash":"` + hashA + `","has_update":false,"next_poll_seconds":15,` +
					`"agent_update":{"version":"0.8.0","sha256":"` + strings.Repeat("a", 64) + `","size":1,"download_url":"/downloads/x","manifest":"{}","manifest_signature":"x"}}`))
				return
			}
			_, _ = w.Write([]byte(`{"state_version":3,"state_hash":"` + hashA + `","has_update":false,"next_poll_seconds":15}`))
		default:
			http.NotFound(w, r)
		}
	}))
	defer server.Close()

	a, _, _ := newTestAgent(t, server.URL, false, false)
	var offered []string
	a.UpdateApplier = func(ctx context.Context, cfg *config.AgentConfig, current string, info *api.AgentUpdateInfo) error {
		offered = append(offered, info.Version)
		return errors.New("signature mismatch")
	}
	if _, err := a.Step(context.Background()); err == nil || !strings.Contains(err.Error(), "agent update failed") {
		t.Fatalf("expected update error, got %v", err)
	}
	if len(offered) != 1 || offered[0] != "0.8.0" {
		t.Fatalf("update applier calls: %v", offered)
	}
	if _, err := a.Step(context.Background()); err != nil {
		t.Fatalf("second step: %v", err)
	}
	if len(heartbeats) != 2 {
		t.Fatalf("expected 2 heartbeats, got %d", len(heartbeats))
	}
	second := heartbeats[1]
	if second.Status != "degraded" || second.LastError == nil || !strings.Contains(*second.LastError, "agent update failed") {
		t.Fatalf("update failure was not reported: %+v", second)
	}
	if len(offered) != 1 {
		t.Fatalf("update should not be retried after pause response: %v", offered)
	}
}
