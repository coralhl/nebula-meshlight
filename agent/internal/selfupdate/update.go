package selfupdate

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"fmt"
	"io"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
	"time"

	"nebula-meshlight/agent/internal/api"
	"nebula-meshlight/agent/internal/config"
)

// Run downloads and installs the latest agent binary from the control plane.
func Run(ctx context.Context, cfg *config.AgentConfig, currentVersion string, force bool) error {
	if runtime.GOOS == "windows" {
		return fmt.Errorf(
			"self-update is not supported on Windows yet; install a new package with install.ps1",
		)
	}
	client := api.New(cfg.ManagementURL, 30*time.Second)
	info, err := client.GetUpdateInfo(ctx, cfg.Token)
	if err != nil {
		return fmt.Errorf("get update info: %w", err)
	}
	if !force && info.Version == currentVersion {
		fmt.Printf("nebula-agent %s is up to date\n", currentVersion)
		return nil
	}

	downloadURL := info.DownloadURL
	if strings.HasPrefix(downloadURL, "/") {
		downloadURL = strings.TrimRight(cfg.ManagementURL, "/") + downloadURL
	}
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, downloadURL, nil)
	if err != nil {
		return err
	}
	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		return fmt.Errorf("download agent: %w", err)
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		return fmt.Errorf("download agent: HTTP %d", resp.StatusCode)
	}

	exe, err := os.Executable()
	if err != nil {
		return err
	}
	if resolved, err := filepath.EvalSymlinks(exe); err == nil {
		exe = resolved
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
	if _, err := io.Copy(io.MultiWriter(tmp, hasher), resp.Body); err != nil {
		_ = tmp.Close()
		return fmt.Errorf("download agent: %w", err)
	}
	if info.SHA256 != "" {
		actual := hex.EncodeToString(hasher.Sum(nil))
		if !strings.EqualFold(actual, info.SHA256) {
			_ = tmp.Close()
			return fmt.Errorf("sha256 mismatch: got %s, expected %s", actual, info.SHA256)
		}
	}
	if err := tmp.Chmod(0o755); err != nil {
		_ = tmp.Close()
		return err
	}
	if err := tmp.Close(); err != nil {
		return err
	}
	if err := os.Rename(tmpName, exe); err != nil {
		return fmt.Errorf("replace agent binary: %w", err)
	}
	cleanup = false

	if cfg.ServiceMode == "" || cfg.ServiceMode == "systemd" {
		if _, err := exec.LookPath("systemctl"); err == nil {
			out, err := exec.Command("systemctl", "restart", "nebula-agent").CombinedOutput()
			if err != nil {
				return fmt.Errorf(
					"binary updated to %s, but systemd restart failed: %w: %s",
					info.Version, err, strings.TrimSpace(string(out)),
				)
			}
		} else {
			fmt.Println("binary updated; restart nebula-agent manually")
		}
	} else {
		fmt.Println("binary updated; restart nebula-agent manually")
	}
	fmt.Printf("nebula-agent updated to %s\n", info.Version)
	return nil
}
