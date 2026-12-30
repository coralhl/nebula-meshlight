package agent

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"sync"
	"testing"

	"nebula-meshlight/agent/internal/api"
)

type testProber struct {
	mu    sync.Mutex
	calls []string
}

func (p *testProber) Ping(_ context.Context, ip string) bool {
	p.mu.Lock()
	p.calls = append(p.calls, ip)
	p.mu.Unlock()
	return ip == "10.50.0.3"
}

func lighthouseStateJSON(hash string) string {
	payload := map[string]interface{}{
		"state_version": 3,
		"state_hash":    hash,
		"peer": map[string]interface{}{
			"id": 7, "network_id": 1, "name": "lh1", "ip": "10.50.0.1",
		},
		"nebula_config": "pki:\n  ca: /etc/nebula/ca.crt\n  cert: /etc/nebula/node.crt\n  key: /etc/nebula/node.key\nlighthouse:\n  am_lighthouse: true\n",
		"cert":          "CERT",
		"ca_crt":        "CA",
		"probe_targets": []map[string]interface{}{
			{"peer_id": 9, "ip": "10.50.0.3"},
			{"peer_id": 10, "ip": "10.50.0.9"},
		},
		"dns": map[string]interface{}{"role": "disabled", "domain": nil, "servers": []string{}, "listen": nil, "records": []interface{}{}},
		"os": map[string]interface{}{
			"resolver":  nil,
			"gateway":   map[string]interface{}{"enabled": false, "routes": []string{}},
			"exit_node": map[string]interface{}{"enabled": false, "via": nil, "exclude": []string{}},
		},
	}
	data, _ := json.Marshal(payload)
	return string(data)
}

func TestStepLighthouseProbesAndReportsReachability(t *testing.T) {
	var heartbeats []api.HeartbeatRequest
	stateRequests := 0
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch r.URL.Path {
		case "/api/agent/v1/state":
			stateRequests++
			w.Header().Set("ETag", `"`+hashA+`"`)
			_, _ = w.Write([]byte(lighthouseStateJSON(hashA)))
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

	a, _, _ := newTestAgent(t, server.URL, false, false)
	prober := &testProber{}
	a.Prober = prober
	if _, err := a.Step(context.Background()); err != nil {
		t.Fatalf("step: %v", err)
	}
	if len(heartbeats) != 1 {
		t.Fatalf("expected 1 heartbeat, got %d", len(heartbeats))
	}
	hb := heartbeats[0]
	if hb.CheckinIntervalSeconds != 15 {
		t.Fatalf("unexpected checkin interval: %d", hb.CheckinIntervalSeconds)
	}
	if len(hb.PeerReachability) != 2 || !hb.PeerReachability["9"] || hb.PeerReachability["10"] {
		t.Fatalf("unexpected reachability: %v", hb.PeerReachability)
	}
	if len(prober.calls) != 2 {
		t.Fatalf("expected 2 probes, got %v", prober.calls)
	}

	// Second step within ProbeInterval reuses results without new probes.
	if _, err := a.Step(context.Background()); err != nil {
		t.Fatalf("second step: %v", err)
	}
	if len(prober.calls) != 2 {
		t.Fatalf("probe interval was not respected: %v", prober.calls)
	}
	if len(heartbeats) != 2 || len(heartbeats[1].PeerReachability) != 2 {
		t.Fatalf("second heartbeat missing reachability: %+v", heartbeats[1])
	}
}
