package reachability

import (
	"context"
	"sync"
	"testing"

	"nebula-meshlight/agent/internal/api"
)

type fakeProber struct {
	mu    sync.Mutex
	calls []string
}

func (f *fakeProber) Ping(ctx context.Context, ip string) bool {
	f.mu.Lock()
	f.calls = append(f.calls, ip)
	f.mu.Unlock()
	return ip != "10.50.0.9"
}

func TestProbeAll(t *testing.T) {
	targets := []api.ProbeTarget{
		{PeerID: 9, IP: "10.50.0.2"},
		{PeerID: 10, IP: "10.50.0.9"},
		{PeerID: 11, IP: "10.50.0.3"},
	}
	prober := &fakeProber{}
	results := ProbeAll(context.Background(), prober, targets, 2)
	if len(results) != 3 || !results[9] || results[10] || !results[11] {
		t.Fatalf("unexpected results: %v", results)
	}
	if len(prober.calls) != 3 {
		t.Fatalf("expected 3 probes, got %v", prober.calls)
	}
	if empty := ProbeAll(context.Background(), prober, nil, 2); len(empty) != 0 {
		t.Fatalf("expected empty results, got %v", empty)
	}
}

func TestEchoPacketChecksum(t *testing.T) {
	packet := echoPacket(7, 42, []byte("meshlight"))
	if len(packet) != 8+9 {
		t.Fatalf("unexpected packet length: %d", len(packet))
	}
	if packet[0] != 8 || packet[1] != 0 {
		t.Fatalf("unexpected header: %v", packet[:4])
	}
	if checksum(packet) != 0 {
		t.Fatalf("packet checksum should verify to zero")
	}
}
