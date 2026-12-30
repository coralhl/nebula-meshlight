package state

import (
	"context"
	"fmt"
	"os"
	"path/filepath"
	"strings"

	"nebula-meshlight/agent/internal/api"
	"nebula-meshlight/agent/internal/logging"
	"nebula-meshlight/agent/internal/nebulactl"
)

// Applier writes desired state to disk, validates it and reloads/starts nebula.
type Applier struct {
	ConfigDir string
	NebulaBin string
	Service   nebulactl.Service
	Runner    nebulactl.Runner
	Log       *logging.Logger
}

type fileBackup struct {
	path   string
	exists bool
	data   []byte
	perm   os.FileMode
}

type fileSpec struct {
	path    string
	content []byte
	perm    os.FileMode
}

// Apply writes certs and config, validates with nebula -test and applies them.
func (a *Applier) Apply(ctx context.Context, st *api.State) error {
	if st == nil {
		return fmt.Errorf("nil desired state")
	}
	if a.Service == nil {
		return fmt.Errorf("service controller is not configured")
	}
	runner := a.Runner
	if runner == nil {
		runner = nebulactl.ExecRunner{}
	}
	nebulaBin := a.NebulaBin
	if nebulaBin == "" {
		nebulaBin = "nebula"
	}

	if err := os.MkdirAll(a.ConfigDir, 0o755); err != nil {
		return fmt.Errorf("create config dir: %w", err)
	}
	keyPath := filepath.Join(a.ConfigDir, "node.key")
	if _, err := os.Stat(keyPath); err != nil {
		return fmt.Errorf("private key is missing at %s: %w", keyPath, err)
	}

	cfgPath := filepath.Join(a.ConfigDir, "config.yml")
	newConfig := rewritePaths(st.NebulaConfig, a.ConfigDir)
	specs := []fileSpec{
		{path: filepath.Join(a.ConfigDir, "ca.crt"), content: []byte(st.CACrt), perm: 0o644},
		{path: filepath.Join(a.ConfigDir, "node.crt"), content: []byte(st.Cert), perm: 0o644},
		{path: cfgPath, content: []byte(newConfig), perm: 0o600},
	}

	backups := make([]fileBackup, 0, len(specs))
	for _, spec := range specs {
		backup, err := backupFile(spec.path)
		if err != nil {
			return err
		}
		backups = append(backups, backup)
	}

	rollback := func() {
		for _, backup := range backups {
			_ = restoreFile(backup)
		}
		a.Log.Warn("desired state rolled back")
	}

	for _, spec := range specs {
		if err := atomicWriteFile(spec.path, spec.content, spec.perm); err != nil {
			rollback()
			return fmt.Errorf("write %s: %w", spec.path, err)
		}
	}

	oldConfig := ""
	for _, backup := range backups {
		if backup.path == cfgPath && backup.exists {
			oldConfig = string(backup.data)
		}
	}

	out, err := runner.Run(ctx, nebulaBin, "-test", "-config", cfgPath)
	if err != nil {
		rollback()
		message := strings.TrimSpace(string(out))
		if message == "" {
			a.Log.Error("nebula config validation failed", "error", err)
			return fmt.Errorf("nebula config test failed: %w", err)
		}
		a.Log.Error("nebula config validation failed", "error", err, "output", message)
		return fmt.Errorf("nebula config test failed: %w: %s", err, message)
	}

	active, err := a.Service.IsActive(ctx)
	if err != nil {
		rollback()
		return fmt.Errorf("check nebula service: %w", err)
	}

	var applyErr error
	action := "reload"
	if !active {
		action = "start"
		applyErr = a.Service.Start(ctx)
	} else if needsRestart(oldConfig, newConfig) {
		action = "restart"
		applyErr = a.Service.Restart(ctx)
	} else {
		applyErr = a.Service.Reload(ctx)
	}
	if applyErr != nil {
		a.Log.Error("nebula service action failed", "action", action, "error", applyErr)
		rollback()
		if active {
			_ = a.Service.Restart(ctx)
		}
		return fmt.Errorf("apply nebula service change: %w", applyErr)
	}
	a.Log.Info("nebula service updated", "action", action, "config_dir", a.ConfigDir)
	return nil
}

func rewritePaths(configYAML, configDir string) string {
	dir := strings.TrimRight(filepath.ToSlash(configDir), "/")
	return strings.ReplaceAll(configYAML, "/etc/nebula/", dir+"/")
}

func sectionValue(configYAML, section, key string) string {
	inSection := false
	for _, rawLine := range strings.Split(configYAML, "\n") {
		trimmed := strings.TrimSpace(rawLine)
		if trimmed == "" || strings.HasPrefix(trimmed, "#") {
			continue
		}
		isTopLevel := rawLine == trimmed
		if isTopLevel {
			inSection = strings.HasPrefix(trimmed, section+":")
			continue
		}
		if inSection && strings.HasPrefix(trimmed, key+":") {
			parts := strings.SplitN(trimmed, ":", 2)
			if len(parts) == 2 {
				return strings.TrimSpace(parts[1])
			}
		}
	}
	return ""
}

var nonReloadableKeys = [][2]string{
	{"lighthouse", "am_lighthouse"},
	{"tun", "dev"},
	{"tun", "disabled"},
	{"listen", "host"},
	{"listen", "port"},
}

func needsRestart(oldConfig, newConfig string) bool {
	if oldConfig == newConfig {
		return false
	}
	if strings.TrimSpace(oldConfig) == "" {
		return true
	}
	for _, pair := range nonReloadableKeys {
		if sectionValue(oldConfig, pair[0], pair[1]) != sectionValue(newConfig, pair[0], pair[1]) {
			return true
		}
	}
	return false
}

func backupFile(path string) (fileBackup, error) {
	info, err := os.Stat(path)
	if os.IsNotExist(err) {
		return fileBackup{path: path, exists: false}, nil
	}
	if err != nil {
		return fileBackup{}, err
	}
	data, err := os.ReadFile(path)
	if err != nil {
		return fileBackup{}, err
	}
	return fileBackup{
		path:   path,
		exists: true,
		data:   data,
		perm:   info.Mode().Perm(),
	}, nil
}

func restoreFile(backup fileBackup) error {
	if !backup.exists {
		if err := os.Remove(backup.path); err != nil && !os.IsNotExist(err) {
			return err
		}
		return nil
	}
	return atomicWriteFile(backup.path, backup.data, backup.perm)
}

func atomicWriteFile(path string, data []byte, perm os.FileMode) error {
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
