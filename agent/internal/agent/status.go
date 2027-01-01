package agent

import (
	"encoding/json"
	"fmt"
	"net/url"
	"os"
	"path/filepath"
	"strings"
	"time"

	"nebula-meshlight/agent/internal/platform"
	"nebula-meshlight/agent/internal/statusfile"
)

// Status aliases the shared safe status snapshot.
type Status = statusfile.Status

func sanitizeManagementURL(raw string) string {
	parsed, err := url.Parse(raw)
	if err != nil {
		return raw
	}
	parsed.User = nil
	return parsed.String()
}

func (a *Agent) statusFilePath() string {
	if a.StatusPath != "" {
		return a.StatusPath
	}
	if a.Cfg != nil && a.Cfg.StatusFile != "" {
		return a.Cfg.StatusFile
	}
	if a.Cfg != nil && a.Cfg.DataDir != "" {
		return filepath.Join(a.Cfg.DataDir, "status.json")
	}
	return "status.json"
}

func (a *Agent) buildStatus(status, lastError string) Status {
	snapshot := statusfile.Status{
		UpdatedAt:           time.Now().UTC().Format(time.RFC3339),
		AgentVersion:        a.Version,
		Hostname:            a.Hostname,
		ServiceMode:         "",
		Status:              status,
		LastError:           lastError,
		AppliedStateVersion: a.Applied.StateVersion,
		AppliedStateHash:    a.Applied.StateHash,
		DriftDetected:       a.driftActive,
		DriftFiles:          append([]string(nil), a.driftFiles...),
	}
	if a.Cfg != nil {
		snapshot.ManagementURL = sanitizeManagementURL(a.Cfg.ManagementURL)
		snapshot.ServiceMode = a.Cfg.ServiceMode
		snapshot.LogLevel = a.Cfg.LogLevel
		snapshot.TokenConfigured = a.Cfg.Token != ""
	}
	info := a.Platform
	if info.OS == "" {
		info = platform.Current()
	}
	snapshot.OS = info.OS
	snapshot.Arch = info.Arch
	snapshot.OSVersion = info.OSVersion
	snapshot.KernelVersion = info.KernelVersion
	if a.lastState != nil {
		snapshot.PeerID = a.lastState.Peer.ID
		snapshot.PeerName = a.lastState.Peer.Name
		snapshot.OverlayIP = a.lastState.Peer.IP
		snapshot.NetworkID = a.lastState.Peer.NetworkID
	}
	if a.instanceInfo != nil {
		info := a.instanceInfo
		snapshot.Network = &statusfile.NetworkStatus{
			ID:     info.Network.ID,
			Name:   info.Network.Name,
			CIDR:   info.Network.CIDR,
			Online: info.Network.Online,
			Total:  info.Network.Total,
		}
		snapshot.Certificate = &statusfile.CertificateStatus{
			Status:      info.Certificate.Status,
			Presence:    info.Certificate.Presence,
			ValidUntil:  info.Certificate.ValidUntil,
			CertRenewAt: info.Certificate.CertRenewAt,
			LastSeen:    info.Certificate.LastSeen,
		}
		snapshot.Versions = &statusfile.VersionsStatus{
			NebulaInstalled:       info.Versions.NebulaInstalled,
			NebulaLatest:          info.Versions.NebulaLatest,
			NebulaUpdateAvailable: info.Versions.NebulaUpdateAvailable,
			AgentInstalled:        info.Versions.AgentInstalled,
			AgentLatest:           info.Versions.AgentLatest,
			AgentUpdateAvailable:  info.Versions.AgentUpdateAvailable,
			PeerStatus:            info.Versions.PeerStatus,
		}
	}
	token := ""
	if a.Cfg != nil {
		token = a.Cfg.Token
	}
	if a.Log != nil {
		logs := a.Log.Recent()
		if len(logs) > 60 {
			logs = logs[len(logs)-60:]
		}
		sanitized := make([]string, 0, len(logs))
		for _, line := range logs {
			if token != "" {
				line = strings.ReplaceAll(line, token, "***")
			}
			sanitized = append(sanitized, line)
		}
		snapshot.Logs = sanitized
	}
	return snapshot
}

func writeStatusJSON(path string, snapshot Status) error {
	if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
		return err
	}
	data, err := json.MarshalIndent(snapshot, "", "  ")
	if err != nil {
		return err
	}
	tmp, err := os.CreateTemp(filepath.Dir(path), ".tmp-status-*")
	if err != nil {
		return err
	}
	tmpName := tmp.Name()
	cleanup := true
	defer func() {
		if cleanup {
			_ = os.Remove(tmpName)
		}
	}()
	if _, err := tmp.Write(data); err != nil {
		_ = tmp.Close()
		return err
	}
	if err := tmp.Chmod(0o644); err != nil {
		_ = tmp.Close()
		return err
	}
	if err := tmp.Close(); err != nil {
		return err
	}
	if err := os.Rename(tmpName, path); err != nil {
		return err
	}
	cleanup = false
	return nil
}

func (a *Agent) writeStatus(status, lastError string) {
	if a == nil || a.Cfg == nil {
		return
	}
	snapshot := a.buildStatus(status, lastError)
	path := a.statusFilePath()
	if err := writeStatusJSON(path, snapshot); err == nil {
		return
	} else {
		fallback := filepath.Join(a.Cfg.DataDir, "status.json")
		if fallback != path && a.Cfg.DataDir != "" {
			if fallbackErr := writeStatusJSON(fallback, snapshot); fallbackErr == nil {
				a.StatusPath = fallback
				if a.Log != nil {
					a.Log.Info("status file fallback enabled", "path", fallback)
				}
				return
			}
		}
		if !a.statusWarned && a.Log != nil {
			a.statusWarned = true
			a.Log.Warn("status file write failed", "path", path, "error", fmt.Sprintf("%v", err))
		}
	}
}
