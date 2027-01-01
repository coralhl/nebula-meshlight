package main

import (
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"

	"nebula-meshlight/agent/internal/config"
	"nebula-meshlight/agent/internal/statusfile"
)

// agentConfigMeta is non-secret configuration metadata exported for the GUI.
// It lives in the user's config directory so the GUI can show saved settings
// even when agent.json is readable only by root. Secrets are never written here.
type agentConfigMeta struct {
	ManagementURL   string `json:"management_url,omitempty"`
	Name            string `json:"name,omitempty"`
	LogLevel        string `json:"log_level,omitempty"`
	TokenConfigured bool   `json:"token_configured"`
}

type agentConfigPatch struct {
	DataDir       string  `json:"data_dir"`
	MetaPath      string  `json:"meta_path,omitempty"`
	ManagementURL *string `json:"management_url,omitempty"`
	Name          *string `json:"name,omitempty"`
	LogLevel      *string `json:"log_level,omitempty"`
	Token         *string `json:"token,omitempty"`
}

func guiMetaPath() string {
	dir, err := os.UserConfigDir()
	if err != nil {
		dir = os.TempDir()
	}
	return filepath.Join(dir, "nebula-meshlight-agent", "agent-meta.json")
}

func metaFromConfig(cfg *config.AgentConfig) agentConfigMeta {
	if cfg == nil {
		return agentConfigMeta{}
	}
	return agentConfigMeta{
		ManagementURL:   cfg.ManagementURL,
		Name:            cfg.Name,
		LogLevel:        cfg.LogLevel,
		TokenConfigured: cfg.Token != "",
	}
}

func loadAgentConfigMeta() agentConfigMeta {
	data, err := os.ReadFile(guiMetaPath())
	if err != nil {
		return agentConfigMeta{}
	}
	var meta agentConfigMeta
	if err := json.Unmarshal(data, &meta); err != nil {
		return agentConfigMeta{}
	}
	return meta
}

func writeAgentConfigMetaTo(path string, meta agentConfigMeta) error {
	if path == "" {
		return nil
	}
	if err := os.MkdirAll(filepath.Dir(path), 0o700); err != nil {
		return err
	}
	data, err := json.MarshalIndent(meta, "", "  ")
	if err != nil {
		return err
	}
	tmp, err := os.CreateTemp(filepath.Dir(path), ".agent-meta-*")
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

func writeAgentConfigMeta(meta agentConfigMeta) error {
	return writeAgentConfigMetaTo(guiMetaPath(), meta)
}

func applyAgentConfigPatch(patch agentConfigPatch) error {
	if patch.DataDir == "" {
		return fmt.Errorf("data_dir is required")
	}
	cfg, err := config.Load(patch.DataDir)
	if err != nil {
		return fmt.Errorf("не удалось прочитать agent.json: %w", err)
	}
	if patch.ManagementURL != nil {
		cfg.ManagementURL = *patch.ManagementURL
	}
	if patch.Name != nil {
		cfg.Name = *patch.Name
	}
	if patch.LogLevel != nil {
		cfg.LogLevel = *patch.LogLevel
	}
	if patch.Token != nil {
		cfg.Token = *patch.Token
	}
	if err := config.Save(cfg); err != nil {
		return fmt.Errorf("не удалось сохранить agent.json: %w", err)
	}
	meta := metaFromConfig(cfg)
	metaPath := patch.MetaPath
	if metaPath == "" {
		metaPath = guiMetaPath()
	}
	if err := writeAgentConfigMetaTo(metaPath, meta); err != nil {
		return fmt.Errorf("не удалось сохранить метаданные настроек: %w", err)
	}
	return nil
}

func runConfigHelperIfRequested() (bool, int) {
	if len(os.Args) < 3 || os.Args[1] != "--apply-agent-config" {
		return false, 0
	}
	data, err := os.ReadFile(os.Args[2])
	if err != nil {
		fmt.Fprintf(os.Stderr, "agent config helper: %v\n", err)
		return true, 1
	}
	var patch agentConfigPatch
	if err := json.Unmarshal(data, &patch); err != nil {
		fmt.Fprintf(os.Stderr, "agent config helper: %v\n", err)
		return true, 1
	}
	if err := applyAgentConfigPatch(patch); err != nil {
		fmt.Fprintf(os.Stderr, "agent config helper: %v\n", err)
		return true, 1
	}
	return true, 0
}

func mergeMetaFromStatus(meta *agentConfigMeta, snapshot *statusfile.Status) bool {
	if meta == nil || snapshot == nil {
		return false
	}
	changed := false
	if meta.ManagementURL == "" && snapshot.ManagementURL != "" {
		meta.ManagementURL = snapshot.ManagementURL
		changed = true
	}
	if meta.Name == "" && snapshot.PeerName != "" {
		meta.Name = snapshot.PeerName
		changed = true
	}
	if meta.LogLevel == "" && snapshot.LogLevel != "" {
		meta.LogLevel = snapshot.LogLevel
		changed = true
	}
	if !meta.TokenConfigured && snapshot.TokenConfigured {
		meta.TokenConfigured = true
		changed = true
	}
	// Older agents do not publish token_configured in status.json. If such an
	// agent has a successful heartbeat and applied state, it necessarily had a
	// working token, so show the saved token mask without reading agent.json.
	if !meta.TokenConfigured && snapshot.Status == "ok" && snapshot.PeerID != 0 && snapshot.NetworkID != 0 {
		meta.TokenConfigured = true
		changed = true
	}
	return changed
}
