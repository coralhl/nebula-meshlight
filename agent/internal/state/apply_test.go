package state

import (
	"context"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"nebula-meshlight/agent/internal/api"
)

type fakeRunner struct {
	calls       [][]string
	fail        bool
	output      string
	validateOut string
}

func (f *fakeRunner) Run(ctx context.Context, name string, args ...string) ([]byte, error) {
	call := append([]string{name}, args...)
	f.calls = append(f.calls, call)
	if f.fail {
		return []byte(f.output), errors.New("exit status 1")
	}
	return []byte(f.validateOut), nil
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

func writeKey(t *testing.T, dir string) {
	t.Helper()
	if err := os.WriteFile(filepath.Join(dir, "node.key"), []byte("PRIVATE"), 0o600); err != nil {
		t.Fatal(err)
	}
}

func desiredState(cfg string) *api.State {
	return &api.State{
		StateVersion: 1,
		StateHash:    "sha256:" + strings.Repeat("a", 64),
		NebulaConfig: cfg,
		Cert:         "NEW-CERT",
		CACrt:        "NEW-CA",
	}
}

const baseConfig = `pki:
  ca: /etc/nebula/ca.crt
  cert: /etc/nebula/node.crt
  key: /etc/nebula/node.key
lighthouse:
  am_lighthouse: false
  hosts: []
tun:
  dev: nebula0
`

func TestApplyFirstStartThenReloadAndRestart(t *testing.T) {
	dir := t.TempDir()
	writeKey(t, dir)
	runner := &fakeRunner{}
	svc := &fakeService{active: false}
	applier := &Applier{ConfigDir: dir, NebulaBin: "nebula", Service: svc, Runner: runner}

	if err := applier.Apply(context.Background(), desiredState(baseConfig)); err != nil {
		t.Fatalf("first apply: %v", err)
	}
	if len(svc.actions) != 1 || svc.actions[0] != "start" {
		t.Fatalf("expected start on inactive service, got %v", svc.actions)
	}
	if len(runner.calls) != 1 || runner.calls[0][0] != "nebula" || runner.calls[0][1] != "-test" {
		t.Fatalf("expected nebula -test call, got %v", runner.calls)
	}
	written, err := os.ReadFile(filepath.Join(dir, "config.yml"))
	if err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(string(written), dir+"/ca.crt") || strings.Contains(string(written), "/etc/nebula/") {
		t.Fatalf("paths were not rewritten: %s", written)
	}
	if key, _ := os.ReadFile(filepath.Join(dir, "node.key")); string(key) != "PRIVATE" {
		t.Fatalf("private key was modified")
	}

	// Config content changed but non-reloadable fields are equal -> reload.
	newConfig := strings.Replace(baseConfig, "hosts: []", "hosts:\n    - 10.50.0.1", 1)
	if err := applier.Apply(context.Background(), desiredState(newConfig)); err != nil {
		t.Fatalf("second apply: %v", err)
	}
	if len(svc.actions) != 2 || svc.actions[1] != "reload" {
		t.Fatalf("expected reload, got %v", svc.actions)
	}

	// am_lighthouse changed -> restart.
	restartConfig := strings.Replace(newConfig, "am_lighthouse: false", "am_lighthouse: true", 1)
	if err := applier.Apply(context.Background(), desiredState(restartConfig)); err != nil {
		t.Fatalf("third apply: %v", err)
	}
	if len(svc.actions) != 3 || svc.actions[2] != "restart" {
		t.Fatalf("expected restart, got %v", svc.actions)
	}
}

func TestApplyRollbackOnValidationFailure(t *testing.T) {
	dir := t.TempDir()
	writeKey(t, dir)
	_ = os.WriteFile(filepath.Join(dir, "node.crt"), []byte("OLD-CERT"), 0o644)
	_ = os.WriteFile(filepath.Join(dir, "config.yml"), []byte("OLD-CONFIG"), 0o600)

	runner := &fakeRunner{fail: true, output: "bad config"}
	svc := &fakeService{active: true}
	applier := &Applier{ConfigDir: dir, NebulaBin: "nebula", Service: svc, Runner: runner}

	err := applier.Apply(context.Background(), desiredState(baseConfig))
	if err == nil || !strings.Contains(err.Error(), "bad config") {
		t.Fatalf("expected validation error, got %v", err)
	}
	if len(svc.actions) != 0 {
		t.Fatalf("service must not be touched on validation failure: %v", svc.actions)
	}
	cert, _ := os.ReadFile(filepath.Join(dir, "node.crt"))
	if string(cert) != "OLD-CERT" {
		t.Fatalf("certificate was not rolled back: %q", cert)
	}
	cfg, _ := os.ReadFile(filepath.Join(dir, "config.yml"))
	if string(cfg) != "OLD-CONFIG" {
		t.Fatalf("config was not rolled back: %q", cfg)
	}
}

func TestApplyRequiresPrivateKey(t *testing.T) {
	dir := t.TempDir()
	applier := &Applier{ConfigDir: dir, NebulaBin: "nebula", Service: &fakeService{}, Runner: &fakeRunner{}}
	err := applier.Apply(context.Background(), desiredState(baseConfig))
	if err == nil || !strings.Contains(err.Error(), "private key") {
		t.Fatalf("expected missing key error, got %v", err)
	}
}
