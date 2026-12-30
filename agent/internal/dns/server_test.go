package dns

import (
	"encoding/binary"
	"io"
	"net"
	"strings"
	"testing"
	"time"

	"nebula-meshlight/agent/internal/api"
)

func freePort(t *testing.T) string {
	t.Helper()
	ln, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	addr := ln.Addr().String()
	_ = ln.Close()
	return addr
}

func buildQuery(id uint16, name string, qtype uint16) []byte {
	msg := make([]byte, 12)
	binary.BigEndian.PutUint16(msg[0:2], id)
	binary.BigEndian.PutUint16(msg[2:4], 0x0100)
	binary.BigEndian.PutUint16(msg[4:6], 1)
	for _, label := range strings.Split(strings.TrimSuffix(name, "."), ".") {
		msg = append(msg, byte(len(label)))
		msg = append(msg, []byte(label)...)
	}
	msg = append(msg, 0)
	var tail [4]byte
	binary.BigEndian.PutUint16(tail[0:2], qtype)
	binary.BigEndian.PutUint16(tail[2:4], 1)
	msg = append(msg, tail[:]...)
	return msg
}

func queryUDP(t *testing.T, addr string, query []byte) []byte {
	t.Helper()
	conn, err := net.DialTimeout("udp", addr, time.Second)
	if err != nil {
		t.Fatal(err)
	}
	defer conn.Close()
	_ = conn.SetDeadline(time.Now().Add(2 * time.Second))
	if _, err := conn.Write(query); err != nil {
		t.Fatal(err)
	}
	buf := make([]byte, 512)
	n, err := conn.Read(buf)
	if err != nil {
		t.Fatal(err)
	}
	return buf[:n]
}

func queryTCP(t *testing.T, addr string, query []byte) []byte {
	t.Helper()
	conn, err := net.DialTimeout("tcp", addr, time.Second)
	if err != nil {
		t.Fatal(err)
	}
	defer conn.Close()
	_ = conn.SetDeadline(time.Now().Add(2 * time.Second))
	out := make([]byte, 2+len(query))
	binary.BigEndian.PutUint16(out[:2], uint16(len(query)))
	copy(out[2:], query)
	if _, err := conn.Write(out); err != nil {
		t.Fatal(err)
	}
	var lenBuf [2]byte
	if _, err := io.ReadFull(conn, lenBuf[:]); err != nil {
		t.Fatal(err)
	}
	resp := make([]byte, binary.BigEndian.Uint16(lenBuf[:]))
	if _, err := io.ReadFull(conn, resp); err != nil {
		t.Fatal(err)
	}
	return resp
}

func TestServerUDPAndTCP(t *testing.T) {
	addr := freePort(t)
	server, err := NewServer(addr, []api.DNSRecord{
		{FQDN: "web.office.nebula", Type: "A", Value: "10.50.0.3"},
	})
	if err != nil {
		t.Fatal(err)
	}
	if err := server.Start(); err != nil {
		t.Fatal(err)
	}
	defer server.Stop()

	for _, queryFn := range []func(*testing.T, string, []byte) []byte{queryUDP, queryTCP} {
		resp := queryFn(t, addr, buildQuery(0x1234, "web.office.nebula", 1))
		if binary.BigEndian.Uint16(resp[0:2]) != 0x1234 {
			t.Fatalf("bad id: %x", resp[0:2])
		}
		if binary.BigEndian.Uint16(resp[6:8]) != 1 {
			t.Fatalf("expected 1 answer, got packet %x", resp)
		}
		if !strings.HasSuffix(string(resp[len(resp)-4:]), "") {
			t.Fatal("unreachable")
		}
		ip := net.IP(resp[len(resp)-4:]).String()
		if ip != "10.50.0.3" {
			t.Fatalf("unexpected answer ip: %s", ip)
		}
	}

	nx := queryUDP(t, addr, buildQuery(0x2222, "unknown.office.nebula", 1))
	if binary.BigEndian.Uint16(nx[2:4])&0x000F != 3 {
		t.Fatalf("expected NXDOMAIN, got flags %x", nx[2:4])
	}
}

func TestManagerReconcileAndStop(t *testing.T) {
	addr := freePort(t)
	manager := NewManager()
	state := api.DNSState{
		Role:   "server",
		Listen: &addr,
		Records: []api.DNSRecord{
			{FQDN: "db.office.nebula", Type: "A", Value: "10.50.0.4"},
		},
	}
	if err := manager.Reconcile(state); err != nil {
		t.Fatalf("reconcile start: %v", err)
	}
	resp := queryUDP(t, addr, buildQuery(1, "db.office.nebula", 1))
	if binary.BigEndian.Uint16(resp[6:8]) != 1 {
		t.Fatalf("expected answer from managed server")
	}

	state.Records = append(state.Records, api.DNSRecord{
		FQDN: "web.office.nebula", Type: "A", Value: "10.50.0.3",
	})
	if err := manager.Reconcile(state); err != nil {
		t.Fatalf("reconcile update: %v", err)
	}
	resp = queryUDP(t, addr, buildQuery(2, "web.office.nebula", 1))
	if binary.BigEndian.Uint16(resp[6:8]) != 1 {
		t.Fatalf("expected updated record")
	}

	if err := manager.Reconcile(api.DNSState{Role: "disabled"}); err != nil {
		t.Fatalf("reconcile disable: %v", err)
	}
	conn, err := net.DialTimeout("udp", addr, 200*time.Millisecond)
	if err == nil {
		_ = conn.SetDeadline(time.Now().Add(200 * time.Millisecond))
		_, _ = conn.Write(buildQuery(3, "db.office.nebula", 1))
		buf := make([]byte, 64)
		_, readErr := conn.Read(buf)
		_ = conn.Close()
		if readErr == nil {
			t.Fatalf("expected DNS server to stop")
		}
	}
	manager.Stop()
}

func TestManagerRetriesAddressNotAvailable(t *testing.T) {
	// 192.0.2.1 is TEST-NET-1 and is not assigned to any local interface.
	addr := "192.0.2.1:5353"
	manager := NewManager()
	manager.StartTimeout = 60 * time.Millisecond
	manager.RetryInterval = 10 * time.Millisecond
	start := time.Now()
	err := manager.Reconcile(api.DNSState{
		Role:   "server",
		Listen: &addr,
	})
	if err == nil {
		t.Fatal("expected bind error for unassigned address")
	}
	if !strings.Contains(err.Error(), "cannot assign requested address") {
		t.Fatalf("unexpected error: %v", err)
	}
	if elapsed := time.Since(start); elapsed > 2*time.Second {
		t.Fatalf("retry loop took too long: %v", elapsed)
	}
	if manager.server != nil {
		t.Fatal("failed server must not be stored as active")
	}
}
