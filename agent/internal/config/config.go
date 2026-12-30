package config

import (
	"encoding/json"
	"os"
	"path/filepath"
	"runtime"
)

// DefaultServiceMode returns the default Nebula service manager for this OS.
func DefaultServiceMode() string {
	if runtime.GOOS == "windows" {
		return "direct"
	}
	return "systemd"
}

// DefaultLogTarget returns the default log destination for this OS.
func DefaultLogTarget() string {
	if runtime.GOOS == "windows" {
		return "file"
	}
	return "journald"
}

// AgentConfig is persisted in <data_dir>/agent.json with mode 0600.
type AgentConfig struct {
	ManagementURL string `json:"management_url"`
	Token         string `json:"token"`
	Name          string `json:"name"`
	DataDir       string `json:"data_dir"`
	ConfigDir     string `json:"config_dir"`
	NebulaBin     string `json:"nebula_bin"`
	NebulaCertBin string `json:"nebula_cert_bin"`
	ServiceName   string `json:"service_name"`
	ServiceMode   string `json:"service_mode,omitempty"`
	OSRoot        string `json:"os_root,omitempty"`
	StatusFile    string `json:"status_file,omitempty"`

	// Logging settings. Default target is journald (stderr).
	LogTarget    string `json:"log_target,omitempty"`
	LogFile      string `json:"log_file,omitempty"`
	LogLevel     string `json:"log_level,omitempty"`
	LogMaxSizeMB int    `json:"log_max_size_mb,omitempty"`
	LogMaxFiles  int    `json:"log_max_files,omitempty"`
}

// AppliedState stores the last successfully applied desired state.
type AppliedState struct {
	StateVersion int    `json:"state_version"`
	StateHash    string `json:"state_hash"`
}

func agentConfigPath(dataDir string) string {
	return filepath.Join(dataDir, "agent.json")
}

func appliedStatePath(dataDir string) string {
	return filepath.Join(dataDir, "applied.json")
}

// Save persists the agent configuration atomically with 0600 permissions.
func Save(cfg *AgentConfig) error {
	if err := ensureDir(cfg.DataDir, 0o700); err != nil {
		return err
	}
	data, err := json.MarshalIndent(cfg, "", "  ")
	if err != nil {
		return err
	}
	return atomicWrite(agentConfigPath(cfg.DataDir), data, 0o600)
}

// Load reads the agent configuration from <data_dir>/agent.json.
func Load(dataDir string) (*AgentConfig, error) {
	data, err := os.ReadFile(agentConfigPath(dataDir))
	if err != nil {
		return nil, err
	}
	cfg := &AgentConfig{}
	if err := json.Unmarshal(data, cfg); err != nil {
		return nil, err
	}
	if cfg.DataDir == "" {
		cfg.DataDir = dataDir
	}
	if cfg.ConfigDir == "" {
		cfg.ConfigDir = DefaultConfigDir
	}
	if cfg.NebulaBin == "" {
		cfg.NebulaBin = DefaultNebulaBin
	}
	if cfg.NebulaCertBin == "" {
		cfg.NebulaCertBin = DefaultCertBin
	}
	if cfg.ServiceName == "" {
		cfg.ServiceName = DefaultService
	}
	if cfg.ServiceMode == "" {
		cfg.ServiceMode = DefaultServiceMode()
	}
	if cfg.StatusFile == "" {
		cfg.StatusFile = DefaultStatusFile
	}
	if cfg.LogTarget == "" {
		cfg.LogTarget = DefaultLogTarget()
	}
	if cfg.LogFile == "" {
		cfg.LogFile = filepath.Join(cfg.DataDir, "agent.log")
	}
	if cfg.LogLevel == "" {
		cfg.LogLevel = "info"
	}
	if cfg.LogMaxSizeMB <= 0 {
		cfg.LogMaxSizeMB = 10
	}
	if cfg.LogMaxFiles <= 0 {
		cfg.LogMaxFiles = 5
	}
	return cfg, nil
}

// SaveAppliedState stores the last applied state metadata.
func SaveAppliedState(dataDir string, applied AppliedState) error {
	if err := ensureDir(dataDir, 0o700); err != nil {
		return err
	}
	data, err := json.MarshalIndent(applied, "", "  ")
	if err != nil {
		return err
	}
	return atomicWrite(appliedStatePath(dataDir), data, 0o600)
}

// LoadAppliedState reads applied state metadata; missing file returns zero value.
func LoadAppliedState(dataDir string) (AppliedState, error) {
	data, err := os.ReadFile(appliedStatePath(dataDir))
	if os.IsNotExist(err) {
		return AppliedState{}, nil
	}
	if err != nil {
		return AppliedState{}, err
	}
	var applied AppliedState
	if err := json.Unmarshal(data, &applied); err != nil {
		return AppliedState{}, err
	}
	return applied, nil
}

func ensureDir(path string, perm os.FileMode) error {
	if err := os.MkdirAll(path, perm); err != nil {
		return err
	}
	return os.Chmod(path, perm)
}

func atomicWrite(path string, data []byte, perm os.FileMode) error {
	dir := filepath.Dir(path)
	if err := os.MkdirAll(dir, 0o755); err != nil {
		return err
	}
	tmp, err := os.CreateTemp(dir, ".tmp-*")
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
	if err := tmp.Chmod(perm); err != nil {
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
