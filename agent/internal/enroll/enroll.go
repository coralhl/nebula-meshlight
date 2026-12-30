package enroll

import (
	"context"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"time"

	"nebula-meshlight/agent/internal/api"
	"nebula-meshlight/agent/internal/config"
	"nebula-meshlight/agent/internal/nebulactl"
	"nebula-meshlight/agent/internal/platform"
)

// Options describes enrollment parameters.
type Options struct {
	ManagementURL string
	SetupKey      string
	Name          string
	Hostname      string
	DataDir       string
	ConfigDir     string
	NebulaBin     string
	NebulaCertBin string
	ServiceName   string
	ServiceMode   string
	OSRoot        string
	Version       string
	Runner        nebulactl.Runner
}

func applyDefaults(opts *Options) error {
	opts.ManagementURL = strings.TrimRight(strings.TrimSpace(opts.ManagementURL), "/")
	opts.SetupKey = strings.TrimSpace(opts.SetupKey)
	opts.Name = strings.TrimSpace(opts.Name)
	if opts.ManagementURL == "" {
		return fmt.Errorf("management URL is required")
	}
	if opts.SetupKey == "" {
		return fmt.Errorf("setup key is required")
	}
	if opts.Name == "" {
		return fmt.Errorf("peer name is required")
	}
	if opts.DataDir == "" {
		opts.DataDir = config.DefaultDataDir
	}
	if opts.ConfigDir == "" {
		opts.ConfigDir = config.DefaultConfigDir
	}
	if opts.NebulaBin == "" {
		opts.NebulaBin = config.DefaultNebulaBin
	}
	if opts.NebulaCertBin == "" {
		opts.NebulaCertBin = config.DefaultCertBin
	}
	if opts.ServiceName == "" {
		opts.ServiceName = config.DefaultService
	}
	if opts.ServiceMode == "" {
		opts.ServiceMode = config.DefaultServiceMode()
	}
	if opts.ServiceMode != "systemd" && opts.ServiceMode != "direct" {
		return fmt.Errorf("unknown service mode %q", opts.ServiceMode)
	}
	if opts.Hostname == "" {
		opts.Hostname, _ = os.Hostname()
	}
	if opts.Runner == nil {
		opts.Runner = nebulactl.ExecRunner{}
	}
	return nil
}

// Run generates a keypair, enrolls the peer and persists the agent config.
func Run(ctx context.Context, opts Options) (*api.EnrollResponse, *config.AgentConfig, error) {
	if err := applyDefaults(&opts); err != nil {
		return nil, nil, err
	}
	if err := os.MkdirAll(opts.DataDir, 0o700); err != nil {
		return nil, nil, fmt.Errorf("create data dir: %w", err)
	}
	if err := os.Chmod(opts.DataDir, 0o700); err != nil {
		return nil, nil, err
	}
	if err := os.MkdirAll(opts.ConfigDir, 0o755); err != nil {
		return nil, nil, fmt.Errorf("create config dir: %w", err)
	}

	keyPath := filepath.Join(opts.ConfigDir, "node.key")
	if _, err := os.Stat(keyPath); err == nil {
		return nil, nil, fmt.Errorf("private key already exists at %s", keyPath)
	} else if !os.IsNotExist(err) {
		return nil, nil, err
	}

	tmpDir, err := os.MkdirTemp("", "nebula-agent-enroll-")
	if err != nil {
		return nil, nil, err
	}
	defer os.RemoveAll(tmpDir)

	tmpKey := filepath.Join(tmpDir, "node.key")
	tmpPub := filepath.Join(tmpDir, "node.pub")
	out, err := opts.Runner.Run(
		ctx,
		opts.NebulaCertBin,
		"keygen",
		"-out-key", tmpKey,
		"-out-pub", tmpPub,
	)
	if err != nil {
		return nil, nil, fmt.Errorf(
			"nebula-cert keygen failed: %w: %s", err, strings.TrimSpace(string(out)),
		)
	}
	pub, err := os.ReadFile(tmpPub)
	if err != nil {
		return nil, nil, err
	}

	info := platform.Current()
	client := api.New(opts.ManagementURL, 20*time.Second)
	resp, err := client.Enroll(ctx, api.EnrollRequest{
		SetupKey:      opts.SetupKey,
		Name:          opts.Name,
		Hostname:      opts.Hostname,
		PublicKey:     strings.TrimSpace(string(pub)),
		OS:            info.OS,
		Arch:          info.Arch,
		OSVersion:     info.OSVersion,
		KernelVersion: info.KernelVersion,
		AgentVersion:  opts.Version,
	})
	if err != nil {
		return nil, nil, err
	}

	keyData, err := os.ReadFile(tmpKey)
	if err != nil {
		return nil, nil, err
	}
	if err := writeSecretFile(keyPath, keyData); err != nil {
		return nil, nil, fmt.Errorf("write private key: %w", err)
	}

	cfg := &config.AgentConfig{
		ManagementURL: opts.ManagementURL,
		Token:         resp.AgentToken,
		Name:          opts.Name,
		DataDir:       opts.DataDir,
		ConfigDir:     opts.ConfigDir,
		NebulaBin:     opts.NebulaBin,
		NebulaCertBin: opts.NebulaCertBin,
		ServiceName:   opts.ServiceName,
		ServiceMode:   opts.ServiceMode,
		OSRoot:        opts.OSRoot,
	}
	if err := config.Save(cfg); err != nil {
		return nil, nil, fmt.Errorf("save agent config: %w", err)
	}
	return resp, cfg, nil
}

func writeSecretFile(path string, data []byte) error {
	f, err := os.OpenFile(path, os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0o600)
	if err != nil {
		return err
	}
	ok := false
	defer func() {
		_ = f.Close()
		if !ok {
			_ = os.Remove(path)
		}
	}()
	if _, err := f.Write(data); err != nil {
		return err
	}
	if err := f.Close(); err != nil {
		return err
	}
	ok = true
	return nil
}
