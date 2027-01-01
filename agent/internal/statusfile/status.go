// Package statusfile defines the safe runtime status snapshot written by the
// agent and read by the GUI companion.
package statusfile

import (
	"encoding/json"
	"os"
)

// NetworkStatus is the non-secret network summary published for the GUI.
type NetworkStatus struct {
	ID     int    `json:"id,omitempty"`
	Name   string `json:"name,omitempty"`
	CIDR   string `json:"cidr,omitempty"`
	Online int    `json:"online"`
	Total  int    `json:"total"`
}

// CertificateStatus is the non-secret peer certificate summary.
type CertificateStatus struct {
	Status      string `json:"status,omitempty"`
	Presence    string `json:"presence,omitempty"`
	ValidUntil  string `json:"valid_until,omitempty"`
	CertRenewAt string `json:"cert_renew_at,omitempty"`
	LastSeen    string `json:"last_seen,omitempty"`
}

// VersionsStatus is the non-secret version/update summary.
type VersionsStatus struct {
	NebulaInstalled       string `json:"nebula_installed,omitempty"`
	NebulaLatest          string `json:"nebula_latest,omitempty"`
	NebulaUpdateAvailable bool   `json:"nebula_update_available"`
	AgentInstalled        string `json:"agent_installed,omitempty"`
	AgentLatest           string `json:"agent_latest,omitempty"`
	AgentUpdateAvailable  bool   `json:"agent_update_available"`
	PeerStatus            string `json:"peer_status,omitempty"`
}

// Status is the non-secret runtime snapshot exposed to the GUI/observability.
type Status struct {
	UpdatedAt           string             `json:"updated_at"`
	AgentVersion        string             `json:"agent_version"`
	Hostname            string             `json:"hostname"`
	PeerID              int                `json:"peer_id,omitempty"`
	PeerName            string             `json:"peer_name,omitempty"`
	OverlayIP           string             `json:"overlay_ip,omitempty"`
	NetworkID           int                `json:"network_id,omitempty"`
	ManagementURL       string             `json:"management_url"`
	ServiceMode         string             `json:"service_mode"`
	OS                  string             `json:"os,omitempty"`
	Arch                string             `json:"arch,omitempty"`
	OSVersion           string             `json:"os_version,omitempty"`
	KernelVersion       string             `json:"kernel_version,omitempty"`
	Status              string             `json:"status"`
	LastError           string             `json:"last_error,omitempty"`
	AppliedStateVersion int                `json:"applied_state_version"`
	AppliedStateHash    string             `json:"applied_state_hash,omitempty"`
	LogLevel            string             `json:"log_level,omitempty"`
	TokenConfigured     bool               `json:"token_configured,omitempty"`
	Network             *NetworkStatus     `json:"network,omitempty"`
	Certificate         *CertificateStatus `json:"certificate,omitempty"`
	Versions            *VersionsStatus    `json:"versions,omitempty"`
	DriftDetected       bool               `json:"drift_detected"`
	DriftFiles          []string           `json:"drift_files,omitempty"`
	Logs                []string           `json:"logs,omitempty"`
}

// Read loads a status snapshot from path.
func Read(path string) (*Status, error) {
	data, err := os.ReadFile(path)
	if err != nil {
		return nil, err
	}
	var snapshot Status
	if err := json.Unmarshal(data, &snapshot); err != nil {
		return nil, err
	}
	return &snapshot, nil
}
