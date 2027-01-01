package api

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"strings"
	"time"
)

// Error is returned for non-successful control plane responses.
type Error struct {
	StatusCode int
	Code       string
	Detail     string
}

func (e *Error) Error() string {
	if e.Code != "" {
		return fmt.Sprintf("control plane error %d (%s): %s", e.StatusCode, e.Code, e.Detail)
	}
	return fmt.Sprintf("control plane error %d: %s", e.StatusCode, e.Detail)
}

// Client talks to the agent API of the control plane.
type Client struct {
	BaseURL   string
	HTTP      *http.Client
	UserAgent string
}

// New creates a control plane API client.
func New(baseURL string, timeout time.Duration) *Client {
	return &Client{
		BaseURL:   strings.TrimRight(baseURL, "/"),
		HTTP:      &http.Client{Timeout: timeout},
		UserAgent: "nebula-agent/0.2",
	}
}

// PeerInfo identifies the peer in desired state.
type PeerInfo struct {
	ID        int    `json:"id"`
	NetworkID int    `json:"network_id"`
	Name      string `json:"name"`
	IP        string `json:"ip"`
}

// DNSRecord is an authoritative A record for the lighthouse DNS server.
type DNSRecord struct {
	FQDN  string `json:"fqdn"`
	Type  string `json:"type"`
	Value string `json:"value"`
}

// DNSState describes DNS role and records.
type DNSState struct {
	Role    string      `json:"role"`
	Domain  string      `json:"domain"`
	Servers []string    `json:"servers"`
	Listen  *string     `json:"listen"`
	Records []DNSRecord `json:"records"`
}

// ResolverState configures systemd-resolved on the peer.
type ResolverState struct {
	Mechanism string   `json:"mechanism"`
	Domain    string   `json:"domain"`
	Servers   []string `json:"servers"`
}

// GatewayState configures subnet/exit gateway NAT and forwarding.
type GatewayState struct {
	Enabled     bool     `json:"enabled"`
	Routes      []string `json:"routes"`
	OverlayCIDR string   `json:"overlay_cidr"`
}

// ExitNodeState configures client routing through an exit node.
type ExitNodeState struct {
	Enabled bool     `json:"enabled"`
	Via     *string  `json:"via"`
	Exclude []string `json:"exclude"`
}

// OSState groups OS-level actions for the agent.
type OSState struct {
	Resolver *ResolverState `json:"resolver"`
	Gateway  GatewayState   `json:"gateway"`
	ExitNode ExitNodeState  `json:"exit_node"`
}

type ProbeTarget struct {
	PeerID int    `json:"peer_id"`
	IP     string `json:"ip"`
}

// State is the desired state returned by GET /api/agent/v1/state.
type State struct {
	StateVersion int           `json:"state_version"`
	StateHash    string        `json:"state_hash"`
	Peer         PeerInfo      `json:"peer"`
	NebulaConfig string        `json:"nebula_config"`
	Cert         string        `json:"cert"`
	CACrt        string        `json:"ca_crt"`
	ProbeTargets []ProbeTarget `json:"probe_targets,omitempty"`
	DNS          DNSState      `json:"dns"`
	OS           OSState       `json:"os"`
}

// EnrollRequest is the body for POST /api/agent/v1/enroll.
type EnrollRequest struct {
	SetupKey      string `json:"setup_key"`
	Name          string `json:"name"`
	Hostname      string `json:"hostname"`
	PublicKey     string `json:"public_key"`
	OS            string `json:"os"`
	Arch          string `json:"arch,omitempty"`
	OSVersion     string `json:"os_version,omitempty"`
	KernelVersion string `json:"kernel_version,omitempty"`
	AgentVersion  string `json:"agent_version"`
}

// EnrollResponse is returned after successful enrollment.
type EnrollResponse struct {
	PeerID     int    `json:"peer_id"`
	NetworkID  int    `json:"network_id"`
	AgentToken string `json:"agent_token"`
	State      State  `json:"state"`
}

// HeartbeatRequest is the body for POST /api/agent/v1/heartbeat.
type HeartbeatRequest struct {
	AppliedStateVersion    int                `json:"applied_state_version"`
	AppliedStateHash       string             `json:"applied_state_hash"`
	AgentVersion           string             `json:"agent_version"`
	Hostname               string             `json:"hostname"`
	Status                 string             `json:"status"`
	LastError              *string            `json:"last_error"`
	Telemetry              map[string]float64 `json:"telemetry,omitempty"`
	Logs                   []string           `json:"logs,omitempty"`
	DriftDetected          bool               `json:"drift_detected"`
	DriftFiles             []string           `json:"drift_files,omitempty"`
	CheckinIntervalSeconds int                `json:"checkin_interval_seconds"`
	OS                     string             `json:"os,omitempty"`
	Arch                   string             `json:"arch,omitempty"`
	OSVersion              string             `json:"os_version,omitempty"`
	KernelVersion          string             `json:"kernel_version,omitempty"`
	PeerReachability       map[string]bool    `json:"peer_reachability,omitempty"`
}

// InstanceNetworkInfo is the non-secret network summary from the control plane.
type InstanceNetworkInfo struct {
	ID     int    `json:"id"`
	Name   string `json:"name"`
	CIDR   string `json:"cidr"`
	Online int    `json:"online"`
	Total  int    `json:"total"`
}

// InstanceCertificateInfo is the non-secret peer certificate summary.
type InstanceCertificateInfo struct {
	Status      string `json:"status"`
	Presence    string `json:"presence"`
	ValidUntil  string `json:"valid_until"`
	CertRenewAt string `json:"cert_renew_at"`
	LastSeen    string `json:"last_seen"`
}

// InstanceVersionsInfo is the non-secret version and update summary.
type InstanceVersionsInfo struct {
	NebulaInstalled       string `json:"nebula_installed"`
	NebulaLatest          string `json:"nebula_latest"`
	NebulaUpdateAvailable bool   `json:"nebula_update_available"`
	AgentInstalled        string `json:"agent_installed"`
	AgentLatest           string `json:"agent_latest"`
	AgentUpdateAvailable  bool   `json:"agent_update_available"`
	PeerStatus            string `json:"peer_status"`
}

// InstanceInfo is returned by GET /api/agent/v1/info.
type InstanceInfo struct {
	Network     InstanceNetworkInfo     `json:"network"`
	Certificate InstanceCertificateInfo `json:"certificate"`
	Versions    InstanceVersionsInfo    `json:"versions"`
}

// AgentUpdateInfo describes the latest agent binary available on the server.
type AgentUpdateInfo struct {
	Version           string `json:"version"`
	SHA256            string `json:"sha256"`
	Size              int64  `json:"size"`
	DownloadURL       string `json:"download_url"`
	Manifest          string `json:"manifest,omitempty"`
	ManifestSignature string `json:"manifest_signature,omitempty"`
	ReleaseID         int    `json:"release_id,omitempty"`
}

// HeartbeatResponse is returned after heartbeat.
type HeartbeatResponse struct {
	StateVersion    int              `json:"state_version"`
	StateHash       string           `json:"state_hash"`
	HasUpdate       bool             `json:"has_update"`
	NextPollSeconds int              `json:"next_poll_seconds"`
	AgentUpdate     *AgentUpdateInfo `json:"agent_update,omitempty"`
}

func (c *Client) doJSON(ctx context.Context, method, path, token string, body interface{}, headers map[string]string) (*http.Response, []byte, error) {
	var reader io.Reader
	if body != nil {
		encoded, err := json.Marshal(body)
		if err != nil {
			return nil, nil, err
		}
		reader = bytes.NewReader(encoded)
	}
	req, err := http.NewRequestWithContext(ctx, method, c.BaseURL+path, reader)
	if err != nil {
		return nil, nil, err
	}
	if body != nil {
		req.Header.Set("Content-Type", "application/json")
	}
	if c.UserAgent != "" {
		req.Header.Set("User-Agent", c.UserAgent)
	}
	if token != "" {
		req.Header.Set("Authorization", "Bearer "+token)
	}
	for key, value := range headers {
		req.Header.Set(key, value)
	}
	resp, err := c.HTTP.Do(req)
	if err != nil {
		return nil, nil, err
	}
	defer resp.Body.Close()
	data, err := io.ReadAll(io.LimitReader(resp.Body, 10<<20))
	if err != nil {
		return resp, nil, err
	}
	return resp, data, nil
}

func apiError(resp *http.Response, data []byte) error {
	var envelope struct {
		Detail string `json:"detail"`
		Code   string `json:"code"`
	}
	_ = json.Unmarshal(data, &envelope)
	return &Error{
		StatusCode: resp.StatusCode,
		Code:       envelope.Code,
		Detail:     envelope.Detail,
	}
}

// Enroll registers the agent and returns a token and initial state.
func (c *Client) Enroll(ctx context.Context, req EnrollRequest) (*EnrollResponse, error) {
	resp, data, err := c.doJSON(ctx, http.MethodPost, "/api/agent/v1/enroll", "", req, nil)
	if err != nil {
		return nil, err
	}
	if resp.StatusCode != http.StatusCreated {
		return nil, apiError(resp, data)
	}
	out := &EnrollResponse{}
	if err := json.Unmarshal(data, out); err != nil {
		return nil, err
	}
	return out, nil
}

// GetState fetches desired state. If notModified is true, state is nil and
// etag contains the current ETag.
func (c *Client) GetState(ctx context.Context, token, ifNoneMatch string) (state *State, notModified bool, etag string, err error) {
	headers := map[string]string{}
	if ifNoneMatch != "" {
		headers["If-None-Match"] = ifNoneMatch
	}
	resp, data, err := c.doJSON(ctx, http.MethodGet, "/api/agent/v1/state", token, nil, headers)
	if err != nil {
		return nil, false, "", err
	}
	etag = resp.Header.Get("ETag")
	if resp.StatusCode == http.StatusNotModified {
		return nil, true, etag, nil
	}
	if resp.StatusCode != http.StatusOK {
		return nil, false, etag, apiError(resp, data)
	}
	out := &State{}
	if err := json.Unmarshal(data, out); err != nil {
		return nil, false, etag, err
	}
	return out, false, etag, nil
}

// GetInstanceInfo returns non-secret network, certificate and version info for
// the authenticated peer. The GUI reads it from status.json instead of holding
// a user API token.
func (c *Client) GetInstanceInfo(ctx context.Context, token string) (*InstanceInfo, error) {
	resp, data, err := c.doJSON(ctx, http.MethodGet, "/api/agent/v1/info", token, nil, nil)
	if err != nil {
		return nil, err
	}
	if resp.StatusCode != http.StatusOK {
		return nil, apiError(resp, data)
	}
	out := &InstanceInfo{}
	if err := json.Unmarshal(data, out); err != nil {
		return nil, err
	}
	return out, nil
}

// GetUpdateInfo returns version and checksum of the latest agent binary.
func (c *Client) GetUpdateInfo(ctx context.Context, token string) (*AgentUpdateInfo, error) {
	resp, data, err := c.doJSON(ctx, http.MethodGet, "/api/agent/v1/updates", token, nil, nil)
	if err != nil {
		return nil, err
	}
	if resp.StatusCode != http.StatusOK {
		return nil, apiError(resp, data)
	}
	out := &AgentUpdateInfo{}
	if err := json.Unmarshal(data, out); err != nil {
		return nil, err
	}
	return out, nil
}

// Heartbeat reports agent status and returns server polling hints.
func (c *Client) Heartbeat(ctx context.Context, token string, req HeartbeatRequest) (*HeartbeatResponse, error) {
	resp, data, err := c.doJSON(ctx, http.MethodPost, "/api/agent/v1/heartbeat", token, req, nil)
	if err != nil {
		return nil, err
	}
	if resp.StatusCode != http.StatusOK {
		return nil, apiError(resp, data)
	}
	out := &HeartbeatResponse{}
	if err := json.Unmarshal(data, out); err != nil {
		return nil, err
	}
	return out, nil
}
