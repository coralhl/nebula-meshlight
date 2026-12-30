package dns

import (
	"fmt"
	"strings"
	"sync"

	"nebula-meshlight/agent/internal/api"
	"nebula-meshlight/agent/internal/logging"
)

// Manager reconciles a running authoritative DNS server with desired state.
type Manager struct {
	mu     sync.Mutex
	server *Server
	key    string
	Log    *logging.Logger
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
	if err := server.Start(); err != nil {
		return fmt.Errorf("start DNS server: %w", err)
	}
	m.server = server
	m.key = key
	m.Log.Info("dns server started", "listen", *state.Listen, "domain", state.Domain, "records", len(state.Records))
	return nil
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
