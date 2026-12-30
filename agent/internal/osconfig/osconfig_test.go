package osconfig

import (
	"context"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"nebula-meshlight/agent/internal/api"
)

type fakeRunner struct {
	calls [][]string
}

func (f *fakeRunner) Run(ctx context.Context, name string, args ...string) ([]byte, error) {
	f.calls = append(f.calls, append([]string{name}, args...))
	return nil, nil
}

func (f *fakeRunner) has(prefix ...string) bool {
	for _, call := range f.calls {
		if len(call) < len(prefix) {
			continue
		}
		ok := true
		for i := range prefix {
			if call[i] != prefix[i] {
				ok = false
				break
			}
		}
		if ok {
			return true
		}
	}
	return false
}

func newApplier(t *testing.T, runner *fakeRunner) *Applier {
	t.Helper()
	base := t.TempDir()
	a := New(runner)
	a.ResolvedDir = filepath.Join(base, "resolved")
	a.NftDir = filepath.Join(base, "nft")
	a.SysctlDir = filepath.Join(base, "sysctl")
	a.Resolve = func(ctx context.Context, host string) []string {
		if host == "vpn.example.com" {
			return []string{"203.0.113.10"}
		}
		return nil
	}
	return a
}

func TestResolverDropIn(t *testing.T) {
	runner := &fakeRunner{}
	a := newApplier(t, runner)
	state := api.OSState{
		Resolver: &api.ResolverState{
			Domain:  "office.nebula",
			Servers: []string{"10.50.0.1"},
		},
	}
	if err := a.Apply(context.Background(), state); err != nil {
		t.Fatal(err)
	}
	data, err := os.ReadFile(filepath.Join(a.ResolvedDir, resolvedDropIn))
	if err != nil {
		t.Fatal(err)
	}
	expected := "[Resolve]\nDNS=10.50.0.1\nDomains=~office.nebula\n"
	if string(data) != expected {
		t.Fatalf("unexpected drop-in: %q", data)
	}
	if !runner.has("resolvectl", "flush-caches") {
		t.Fatalf("expected resolvectl flush-caches")
	}
	runner.calls = nil
	if err := a.Apply(context.Background(), state); err != nil {
		t.Fatal(err)
	}
	if runner.has("resolvectl") {
		t.Fatalf("unchanged resolver should not run resolvectl: %v", runner.calls)
	}
	if err := a.Apply(context.Background(), api.OSState{}); err != nil {
		t.Fatal(err)
	}
	if _, err := os.Stat(filepath.Join(a.ResolvedDir, resolvedDropIn)); !os.IsNotExist(err) {
		t.Fatalf("drop-in should be removed")
	}
	if !runner.has("resolvectl", "flush-caches") {
		t.Fatalf("expected flush after removal")
	}
}

func TestGatewayNftables(t *testing.T) {
	runner := &fakeRunner{}
	a := newApplier(t, runner)
	state := api.OSState{
		Gateway: api.GatewayState{
			Enabled:     true,
			Routes:      []string{"192.168.10.0/24"},
			OverlayCIDR: "10.50.0.0/16",
		},
	}
	if err := a.Apply(context.Background(), state); err != nil {
		t.Fatal(err)
	}
	nft, err := os.ReadFile(filepath.Join(a.NftDir, nftFileName))
	if err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(string(nft), "ip saddr 10.50.0.0/16") || !strings.Contains(string(nft), "masquerade") {
		t.Fatalf("unexpected nftables config:\n%s", nft)
	}
	if !runner.has("sysctl", "-w", "net.ipv4.ip_forward=1") {
		t.Fatalf("expected sysctl call")
	}
	if !runner.has("nft", "-f", filepath.Join(a.NftDir, nftFileName)) {
		t.Fatalf("expected nft call, got %v", runner.calls)
	}
	runner.calls = nil
	if err := a.Apply(context.Background(), api.OSState{}); err != nil {
		t.Fatal(err)
	}
	if _, err := os.Stat(filepath.Join(a.NftDir, nftFileName)); !os.IsNotExist(err) {
		t.Fatalf("nft file should be removed")
	}
	if !runner.has("nft", "delete", "table", "ip", "nebula_gateway") {
		t.Fatalf("expected nft delete call, got %v", runner.calls)
	}
}

func TestExitRouting(t *testing.T) {
	runner := &fakeRunner{}
	a := newApplier(t, runner)
	via := "10.50.0.5"
	state := api.OSState{
		ExitNode: api.ExitNodeState{
			Enabled: true,
			Via:     &via,
			Exclude: []string{"vpn.example.com:4242"},
		},
	}
	if err := a.Apply(context.Background(), state); err != nil {
		t.Fatal(err)
	}
	if !runner.has("ip", "route", "replace", "default", "dev", "nebula0", "table", "4242") {
		t.Fatalf("expected exit route, got %v", runner.calls)
	}
	if !runner.has("ip", "rule", "add", "pref", "42421", "lookup", "4242") {
		t.Fatalf("expected exit rule, got %v", runner.calls)
	}
	if !runner.has("ip", "rule", "add", "pref", "42420", "to", "203.0.113.10", "lookup", "main") {
		t.Fatalf("expected exception rule, got %v", runner.calls)
	}

	runner.calls = nil
	if err := a.Apply(context.Background(), api.OSState{}); err != nil {
		t.Fatal(err)
	}
	if runner.has("ip", "route", "replace") {
		t.Fatalf("disabled exit must not install route: %v", runner.calls)
	}
	if !runner.has("ip", "route", "flush", "table", "4242") {
		t.Fatalf("expected exit table flush: %v", runner.calls)
	}
}
