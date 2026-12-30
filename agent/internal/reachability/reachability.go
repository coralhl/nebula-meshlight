package reachability

import (
	"context"
	"encoding/binary"
	"net"
	"os"
	"sync"
	"time"

	"nebula-meshlight/agent/internal/api"
)

// Prober checks whether an overlay IP replies to an ICMP echo request.
type Prober interface {
	Ping(ctx context.Context, ip string) bool
}

// ICMPProber sends raw ICMP echo requests (requires root / CAP_NET_RAW).
type ICMPProber struct {
	Timeout time.Duration
}

func NewICMPProber(timeout time.Duration) *ICMPProber {
	if timeout <= 0 {
		timeout = time.Second
	}
	return &ICMPProber{Timeout: timeout}
}

func checksum(data []byte) uint16 {
	var sum uint32
	for i := 0; i+1 < len(data); i += 2 {
		sum += uint32(binary.BigEndian.Uint16(data[i : i+2]))
	}
	if len(data)%2 == 1 {
		sum += uint32(data[len(data)-1]) << 8
	}
	for sum>>16 != 0 {
		sum = (sum & 0xffff) + (sum >> 16)
	}
	return ^uint16(sum)
}

func echoPacket(id, seq uint16, payload []byte) []byte {
	packet := make([]byte, 8+len(payload))
	packet[0] = 8 // echo request
	binary.BigEndian.PutUint16(packet[4:6], id)
	binary.BigEndian.PutUint16(packet[6:8], seq)
	copy(packet[8:], payload)
	binary.BigEndian.PutUint16(packet[2:4], checksum(packet))
	return packet
}

func (p *ICMPProber) Ping(ctx context.Context, ip string) bool {
	addr := net.ParseIP(ip)
	if addr == nil || addr.To4() == nil {
		return false
	}
	conn, err := net.ListenPacket("ip4:icmp", "0.0.0.0")
	if err != nil {
		return false
	}
	defer conn.Close()

	timeout := p.Timeout
	if timeout <= 0 {
		timeout = time.Second
	}
	deadline := time.Now().Add(timeout)
	if ctxDeadline, ok := ctx.Deadline(); ok && ctxDeadline.Before(deadline) {
		deadline = ctxDeadline
	}
	if err := conn.SetDeadline(deadline); err != nil {
		return false
	}
	id := uint16(os.Getpid() & 0xffff)
	seq := uint16(time.Now().UnixNano() & 0xffff)
	packet := echoPacket(id, seq, []byte("meshlight"))
	if _, err := conn.WriteTo(packet, &net.IPAddr{IP: addr}); err != nil {
		return false
	}
	buf := make([]byte, 1500)
	for {
		if ctx.Err() != nil {
			return false
		}
		n, from, err := conn.ReadFrom(buf)
		if err != nil {
			return false
		}
		if n < 8 || buf[0] != 0 || buf[1] != 0 {
			continue
		}
		if binary.BigEndian.Uint16(buf[4:6]) != id ||
			binary.BigEndian.Uint16(buf[6:8]) != seq {
			continue
		}
		if ipAddr, ok := from.(*net.IPAddr); ok && !ipAddr.IP.Equal(addr) {
			continue
		}
		return true
	}
}

// ProbeAll pings targets concurrently and returns reachability by peer ID.
func ProbeAll(
	ctx context.Context, prober Prober, targets []api.ProbeTarget, workers int,
) map[int]bool {
	results := make(map[int]bool, len(targets))
	if len(targets) == 0 || prober == nil {
		return results
	}
	if workers <= 0 {
		workers = 16
	}
	if workers > len(targets) {
		workers = len(targets)
	}
	var mu sync.Mutex
	var wg sync.WaitGroup
	sem := make(chan struct{}, workers)
	for _, target := range targets {
		wg.Add(1)
		sem <- struct{}{}
		go func(t api.ProbeTarget) {
			defer wg.Done()
			defer func() { <-sem }()
			reachable := prober.Ping(ctx, t.IP)
			mu.Lock()
			results[t.PeerID] = reachable
			mu.Unlock()
		}(target)
	}
	wg.Wait()
	return results
}
