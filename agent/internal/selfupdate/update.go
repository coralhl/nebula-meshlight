package selfupdate

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"fmt"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"time"

	"nebula-meshlight/agent/internal/api"
	"nebula-meshlight/agent/internal/config"
)

var downloadTimeout = 2 * time.Minute

// Run downloads, verifies and installs the signed release offered by the
// control plane for the cli `nebula-agent update` command.
func Run(ctx context.Context, cfg *config.AgentConfig, currentVersion string, force bool) error {
	client := api.New(cfg.ManagementURL, 30*time.Second)
	info, err := client.GetUpdateInfo(ctx, cfg.Token)
	if err != nil {
		return fmt.Errorf("get update info: %w", err)
	}
	if !force && info.Version == currentVersion {
		fmt.Printf("nebula-agent %s is up to date\n", currentVersion)
		return nil
	}
	if _, err := install(ctx, cfg, info, currentVersion); err != nil {
		return err
	}
	if err := restartAfterCLIUpdate(cfg); err != nil {
		return err
	}
	fmt.Printf("nebula-agent updated to %s\n", info.Version)
	return nil
}

// ApplyForAgent installs a signed rollout update while the agent is running and
// replaces the current process (Unix) or restarts the agent service (Windows).
func ApplyForAgent(ctx context.Context, cfg *config.AgentConfig, currentVersion string, info *api.AgentUpdateInfo) error {
	if info == nil || info.Version == "" || info.Version == currentVersion {
		return nil
	}
	exe, err := install(ctx, cfg, info, currentVersion)
	if err != nil {
		return err
	}
	return restartAfterAgentUpdate(cfg, exe)
}

// Rollback restores the last-good binary saved before the last update and
// restarts the agent service.
func Rollback(ctx context.Context, cfg *config.AgentConfig) error {
	exe, err := executablePath()
	if err != nil {
		return err
	}
	lastGood := exe + ".last-good"
	if _, err := os.Stat(lastGood); err != nil {
		return fmt.Errorf("last-good binary is not available at %s: %w", lastGood, err)
	}
	if err := restoreExecutable(lastGood, exe); err != nil {
		return fmt.Errorf("restore last-good binary: %w", err)
	}
	if err := clearPendingAt(cfg, exe); err != nil {
		return fmt.Errorf("clear pending update state: %w", err)
	}
	if err := restartAfterCLIUpdate(cfg); err != nil {
		return err
	}
	fmt.Printf("nebula-agent rolled back to %s\n", lastGood)
	return nil
}

func install(ctx context.Context, cfg *config.AgentConfig, info *api.AgentUpdateInfo, currentVersion string) (string, error) {
	exe, err := executablePath()
	if err != nil {
		return "", err
	}
	if err := installTo(ctx, cfg, info, exe, currentVersion); err != nil {
		return "", err
	}
	return exe, nil
}

func installTo(ctx context.Context, cfg *config.AgentConfig, info *api.AgentUpdateInfo, exe, currentVersion string) error {
	verified, err := VerifyUpdate(info, "", "")
	if err != nil {
		return err
	}
	downloadURL := info.DownloadURL
	if strings.HasPrefix(downloadURL, "/") {
		downloadURL = strings.TrimRight(cfg.ManagementURL, "/") + downloadURL
	}
	if downloadURL == "" {
		return errors.New("update download URL is empty")
	}
	downloadCtx, cancel := context.WithTimeout(ctx, downloadTimeout)
	defer cancel()
	req, err := http.NewRequestWithContext(downloadCtx, http.MethodGet, downloadURL, nil)
	if err != nil {
		return err
	}
	req.Header.Set("User-Agent", "nebula-agent/0.2")
	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		return fmt.Errorf("download agent: %w", err)
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		return fmt.Errorf("download agent: HTTP %d", resp.StatusCode)
	}

	dir := filepath.Dir(exe)
	tmp, err := os.CreateTemp(dir, ".nebula-agent-update-*")
	if err != nil {
		return fmt.Errorf("create temp file: %w", err)
	}
	tmpName := tmp.Name()
	cleanup := true
	defer func() {
		if cleanup {
			_ = os.Remove(tmpName)
		}
	}()

	hasher := sha256.New()
	written, err := io.Copy(io.MultiWriter(tmp, hasher), io.LimitReader(resp.Body, verified.Artifact.Size+1))
	if err != nil {
		_ = tmp.Close()
		return fmt.Errorf("download agent: %w", err)
	}
	if written != verified.Artifact.Size {
		_ = tmp.Close()
		return fmt.Errorf("download size mismatch: got %d, expected %d", written, verified.Artifact.Size)
	}
	actual := hex.EncodeToString(hasher.Sum(nil))
	if !strings.EqualFold(actual, verified.Artifact.SHA256) {
		_ = tmp.Close()
		return fmt.Errorf("sha256 mismatch: got %s, expected %s", actual, verified.Artifact.SHA256)
	}
	if err := tmp.Chmod(0o755); err != nil {
		_ = tmp.Close()
		return err
	}
	if err := tmp.Close(); err != nil {
		return err
	}

	if err := prepareLastGood(cfg, exe, currentVersion, verified.Manifest.Version, verified.Artifact.SHA256); err != nil {
		return fmt.Errorf("prepare last-good state: %w", err)
	}
	if err := replaceExecutable(tmpName, exe); err != nil {
		_ = clearPendingAt(cfg, exe)
		return fmt.Errorf("replace agent binary: %w", err)
	}
	cleanup = false
	return nil
}

func executablePath() (string, error) {
	exe, err := os.Executable()
	if err != nil {
		return "", err
	}
	if resolved, err := filepath.EvalSymlinks(exe); err == nil {
		exe = resolved
	}
	return exe, nil
}

func backupExecutable(exe, target string) error {
	src, err := os.Open(exe)
	if err != nil {
		return err
	}
	defer src.Close()
	info, err := src.Stat()
	if err != nil {
		return err
	}
	tmp, err := os.CreateTemp(filepath.Dir(target), ".nebula-last-good-*")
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
	if _, err := io.Copy(tmp, src); err != nil {
		_ = tmp.Close()
		return err
	}
	if err := tmp.Chmod(info.Mode().Perm() | 0o100); err != nil {
		_ = tmp.Close()
		return err
	}
	if err := tmp.Close(); err != nil {
		return err
	}
	if err := os.Rename(tmpName, target); err != nil {
		return err
	}
	cleanup = false
	return nil
}

func restoreExecutable(source, exe string) error {
	src, err := os.Open(source)
	if err != nil {
		return err
	}
	defer src.Close()
	tmp, err := os.CreateTemp(filepath.Dir(exe), ".nebula-rollback-*")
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
	if _, err := io.Copy(tmp, src); err != nil {
		_ = tmp.Close()
		return err
	}
	if err := tmp.Chmod(0o755); err != nil {
		_ = tmp.Close()
		return err
	}
	if err := tmp.Close(); err != nil {
		return err
	}
	if err := replaceExecutable(tmpName, exe); err != nil {
		return err
	}
	cleanup = false
	return nil
}
