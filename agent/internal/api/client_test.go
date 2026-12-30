package api

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"
)

func readJSON(r *http.Request, v interface{}) error {
	return json.NewDecoder(r.Body).Decode(v)
}

func TestClientEnrollStateHeartbeat(t *testing.T) {
	var sawAuth string
	var sawIfNoneMatch string
	var heartbeatStateVersion int
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch r.URL.Path {
		case "/api/agent/v1/enroll":
			if r.Method != http.MethodPost {
				t.Errorf("unexpected method %s", r.Method)
			}
			var req EnrollRequest
			if err := readJSON(r, &req); err != nil {
				t.Errorf("decode enroll: %v", err)
			}
			if req.SetupKey != "nbsk_test" || req.Name != "laptop-1" {
				t.Errorf("unexpected enroll payload: %+v", req)
			}
			w.WriteHeader(http.StatusCreated)
			_, _ = w.Write([]byte(`{"peer_id":7,"network_id":1,"agent_token":"nbat_secret","state":{"state_version":2,"state_hash":"sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}}`))
		case "/api/agent/v1/state":
			sawAuth = r.Header.Get("Authorization")
			sawIfNoneMatch = r.Header.Get("If-None-Match")
			if sawIfNoneMatch != "" {
				w.Header().Set("ETag", sawIfNoneMatch)
				w.WriteHeader(http.StatusNotModified)
				return
			}
			w.Header().Set("ETag", `"sha256:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"`)
			_, _ = w.Write([]byte(`{"state_version":2,"state_hash":"sha256:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb","peer":{"id":7,"network_id":1,"name":"laptop-1","ip":"10.50.0.2"},"nebula_config":"pki: {}","cert":"CERT","ca_crt":"CA","dns":{"role":"disabled","domain":null,"servers":[],"listen":null,"records":[]},"os":{"resolver":null,"gateway":{"enabled":false,"routes":[]},"exit_node":{"enabled":false,"via":null,"exclude":[]}}}`))
		case "/api/agent/v1/heartbeat":
			if r.Header.Get("Authorization") != "Bearer nbat_secret" {
				t.Errorf("bad auth header: %s", r.Header.Get("Authorization"))
			}
			var req HeartbeatRequest
			if err := readJSON(r, &req); err != nil {
				t.Errorf("decode heartbeat: %v", err)
			}
			heartbeatStateVersion = req.AppliedStateVersion
			_, _ = w.Write([]byte(`{"state_version":2,"state_hash":"sha256:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb","has_update":false,"next_poll_seconds":15}`))
		default:
			http.NotFound(w, r)
		}
	}))
	defer server.Close()

	client := New(server.URL, 2*time.Second)
	ctx := context.Background()

	enrollResp, err := client.Enroll(ctx, EnrollRequest{
		SetupKey: "nbsk_test", Name: "laptop-1", Hostname: "h",
		PublicKey: "pub", OS: "linux", AgentVersion: "0.1.0",
	})
	if err != nil {
		t.Fatalf("enroll: %v", err)
	}
	if enrollResp.PeerID != 7 || enrollResp.AgentToken != "nbat_secret" {
		t.Fatalf("unexpected enroll response: %+v", enrollResp)
	}

	state, notModified, etag, err := client.GetState(ctx, "nbat_secret", "")
	if err != nil || notModified || state == nil {
		t.Fatalf("get state: %v notModified=%v state=%v", err, notModified, state)
	}
	if !strings.Contains(etag, "sha256:bbbb") || state.Peer.Name != "laptop-1" {
		t.Fatalf("unexpected state/etag: %q %+v", etag, state)
	}
	if sawAuth != "Bearer nbat_secret" {
		t.Fatalf("unexpected auth header: %q", sawAuth)
	}

	state2, notModified2, _, err := client.GetState(ctx, "nbat_secret", etag)
	if err != nil || !notModified2 || state2 != nil {
		t.Fatalf("expected 304, got state=%v notModified=%v err=%v", state2, notModified2, err)
	}

	hb, err := client.Heartbeat(ctx, "nbat_secret", HeartbeatRequest{
		AppliedStateVersion: 2,
		AppliedStateHash:    state.StateHash,
		AgentVersion:        "0.1.0",
		Hostname:            "h",
		Status:              "ok",
	})
	if err != nil {
		t.Fatalf("heartbeat: %v", err)
	}
	if hb.NextPollSeconds != 15 || heartbeatStateVersion != 2 {
		t.Fatalf("unexpected heartbeat response: %+v reqVersion=%d", hb, heartbeatStateVersion)
	}
}

func TestClientErrorEnvelope(t *testing.T) {
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.WriteHeader(http.StatusForbidden)
		_, _ = w.Write([]byte(`{"detail":"Peer is disabled","code":"peer_disabled"}`))
	}))
	defer server.Close()

	client := New(server.URL, time.Second)
	_, _, _, err := client.GetState(context.Background(), "token", "")
	apiErr, ok := err.(*Error)
	if !ok {
		t.Fatalf("expected *Error, got %T: %v", err, err)
	}
	if apiErr.StatusCode != 403 || apiErr.Code != "peer_disabled" {
		t.Fatalf("unexpected error: %+v", apiErr)
	}
}
