package enroll

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"nebula-meshlight/agent/internal/config"
)

func decodeJSON(r *http.Request, v interface{}) error {
	return json.NewDecoder(r.Body).Decode(v)
}

type fakeKeygen struct {
	calls [][]string
}

func (f *fakeKeygen) Run(ctx context.Context, name string, args ...string) ([]byte, error) {
	call := append([]string{name}, args...)
	f.calls = append(f.calls, call)
	if len(args) > 0 && args[0] == "keygen" {
		keyPath := args[argsIndex(args, "-out-key")+1]
		pubPath := args[argsIndex(args, "-out-pub")+1]
		if err := os.WriteFile(keyPath, []byte("PRIVATE-KEY"), 0o600); err != nil {
			return nil, err
		}
		if err := os.WriteFile(pubPath, []byte("PUBLIC-KEY\n"), 0o644); err != nil {
			return nil, err
		}
	}
	return nil, nil
}

func argsIndex(args []string, flag string) int {
	for i, arg := range args {
		if arg == flag {
			return i
		}
	}
	return -1
}

func TestEnrollSavesConfigAndKey(t *testing.T) {
	var gotKey, gotName string
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/api/agent/v1/enroll" {
			http.NotFound(w, r)
			return
		}
		var payload struct {
			SetupKey      string `json:"setup_key"`
			Name          string `json:"name"`
			PublicKey     string `json:"public_key"`
			OS            string `json:"os"`
			Arch          string `json:"arch"`
			OSVersion     string `json:"os_version"`
			KernelVersion string `json:"kernel_version"`
		}
		if err := decodeJSON(r, &payload); err != nil {
			t.Errorf("decode: %v", err)
		}
		gotKey = payload.PublicKey
		gotName = payload.Name
		if payload.OS == "" || payload.Arch == "" {
			t.Errorf("platform fields missing: %+v", payload)
		}
		w.WriteHeader(http.StatusCreated)
		_, _ = w.Write([]byte(`{"peer_id":5,"network_id":1,"agent_token":"nbat_token","state":{"state_version":1,"state_hash":"` + strings.Repeat("a", 64) + `"}}`))
	}))
	defer server.Close()

	dataDir := filepath.Join(t.TempDir(), "data")
	configDir := filepath.Join(t.TempDir(), "etc-nebula")
	runner := &fakeKeygen{}
	resp, cfg, err := Run(context.Background(), Options{
		ManagementURL: server.URL,
		SetupKey:      "nbsk_test",
		Name:          "laptop-1",
		Hostname:      "h",
		DataDir:       dataDir,
		ConfigDir:     configDir,
		NebulaBin:     "nebula",
		NebulaCertBin: "nebula-cert",
		Version:       "0.1.0",
		Runner:        runner,
	})
	if err != nil {
		t.Fatalf("enroll: %v", err)
	}
	if resp.PeerID != 5 || cfg.Token != "nbat_token" {
		t.Fatalf("unexpected response/config: %+v %+v", resp, cfg)
	}
	if gotKey != "PUBLIC-KEY" || gotName != "laptop-1" {
		t.Fatalf("unexpected enroll payload: key=%q name=%q", gotKey, gotName)
	}
	if len(runner.calls) != 1 || runner.calls[0][0] != "nebula-cert" || runner.calls[0][1] != "keygen" {
		t.Fatalf("unexpected runner calls: %v", runner.calls)
	}

	keyInfo, err := os.Stat(filepath.Join(configDir, "node.key"))
	if err != nil {
		t.Fatal(err)
	}
	if keyInfo.Mode().Perm() != 0o600 {
		t.Fatalf("key permissions: %o", keyInfo.Mode().Perm())
	}
	loaded, err := config.Load(dataDir)
	if err != nil {
		t.Fatal(err)
	}
	if loaded.ManagementURL != server.URL || loaded.Token != "nbat_token" || loaded.Name != "laptop-1" {
		t.Fatalf("unexpected loaded config: %+v", loaded)
	}

	// Second enroll refuses to overwrite the existing private key.
	_, _, err = Run(context.Background(), Options{
		ManagementURL: server.URL, SetupKey: "nbsk_test", Name: "laptop-1",
		DataDir: dataDir, ConfigDir: configDir, Runner: runner,
	})
	if err == nil || !strings.Contains(err.Error(), "already exists") {
		t.Fatalf("expected existing key error, got %v", err)
	}
}
