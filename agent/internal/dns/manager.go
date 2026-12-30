package dns

import (
	"errors"
	"fmt"
	"strings"
	"sync"
	"syscall"
	"time"

	"nebula-meshlight/agent/internal/api"
	"nebula-meshlight/agent/internal/logging"
)

// Manager reconciles a running authoritative DNS server with desired state.
type Manager struct {
	mu     sync.Mutex
	server *Server
	key    string
	Log    *logging.Logger
	// StartTimeout bounds how long Reconcile waits for the overlay listen
	// address to appear after nebula starts. RetryInterval is the poll step.
	StartTimeout  time.Duration
	RetryInterval time.Duration
}

// NewManager creates an idle DNS manager.
func NewManager() *Manager {
	return &Manager{}
}

func dnsStateKey(state api.DNSState) string {
	parts := []string{state.Role, state.Domain}
	if state.Listen != nil {
		parts = append(parts, *state.Listen)
	}
	for _, server := range state.Servers {
		parts = append(parts, "srv:"+server)
	}
	for _, record := range state.Records {
		parts = append(parts, "rec:"+record.FQDN+"="+record.Value+"/"+record.Type)
	}
	return strings.Join(parts, "|")
}

// Reconcile starts, updates or stops the local DNS server.
func (m *Manager) Reconcile(state api.DNSState) error {
	m.mu.Lock()
	defer m.mu.Unlock()

	if state.Role != "server" || state.Listen == nil || strings.TrimSpace(*state.Listen) == "" {
		if m.server != nil {
			m.server.Stop()
			m.server = nil
			m.key = ""
			m.Log.Info("dns server stopped")
		}
		return nil
	}

	key := dnsStateKey(state)
	if m.server != nil && m.key == key {
		return nil
	}
	if m.server != nil {
		m.server.Stop()
		m.server = nil
		m.key = ""
	}

	server, err := NewServer(*state.Listen, state.Records)
	if err != nil {
		return err
	}
	if err := m.startServer(server); err != nil {
		return fmt.Errorf("start DNS server: %w", err)
	}
	m.server = server
	m.key = key
	m.Log.Info("dns server started", "listen", *state.Listen, "domain", state.Domain, "records", len(state.Records))
	return nil
}

// startServer binds the DNS listeners. Right after nebula starts, the tun
// interface may not have its overlay address yet; retry EADDRNOTAVAIL for a
// short grace period instead of reporting a transient error.
func (m *Manager) startServer(server *Server) error {
	err := server.Start()
	if !errors.Is(err, syscall.EADDRNOTAVAIL) {
		return err
	}
	timeout := m.StartTimeout
	if timeout <= 0 {
		timeout = 8 * time.Second
	}
	interval := m.RetryInterval
	if interval <= 0 {
		interval = 200 * time.Millisecond
	}
	deadline := time.Now().Add(timeout)
	for errors.Is(err, syscall.EADDRNOTAVAIL) && time.Now().Before(deadline) {
		if m.Log != nil {
			m.Log.Debug("dns listen address not ready, retrying", "listen", server.listen)
		}
		time.Sleep(interval)
		err = server.Start()
	}
	return err
}

// Stop shuts down the DNS server if it is running.
func (m *Manager) Stop() {
	m.mu.Lock()
	defer m.mu.Unlock()
	if m.server != nil {
		m.server.Stop()
		m.server = nil
		m.key = ""
		m.Log.Info("dns server stopped")
	}
}
