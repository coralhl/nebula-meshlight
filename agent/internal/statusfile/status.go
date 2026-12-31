// Package statusfile defines the safe runtime status snapshot written by the
// agent and read by the GUI companion.
package statusfile

import (
	"encoding/json"
	"os"
)

// Status is the non-secret runtime snapshot exposed to the GUI/observability.
type Status struct {
	UpdatedAt           string   `json:"updated_at"`
	AgentVersion        string   `json:"agent_version"`
	Hostname            string   `json:"hostname"`
	PeerID              int      `json:"peer_id,omitempty"`
	PeerName            string   `json:"peer_name,omitempty"`
	OverlayIP           string   `json:"overlay_ip,omitempty"`
	NetworkID           int      `json:"network_id,omitempty"`
	ManagementURL       string   `json:"management_url"`
	ServiceMode         string   `json:"service_mode"`
	OS                  string   `json:"os,omitempty"`
	Arch                string   `json:"arch,omitempty"`
	OSVersion           string   `json:"os_version,omitempty"`
	KernelVersion       string   `json:"kernel_version,omitempty"`
	Status              string   `json:"status"`
	LastError           string   `json:"last_error,omitempty"`
	AppliedStateVersion int      `json:"applied_state_version"`
	AppliedStateHash    string   `json:"applied_state_hash,omitempty"`
	DriftDetected       bool     `json:"drift_detected"`
	DriftFiles          []string `json:"drift_files,omitempty"`
	Logs                []string `json:"logs,omitempty"`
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
