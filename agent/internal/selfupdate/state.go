package selfupdate

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"io"
	"os"
	"path/filepath"
	"strings"

	"nebula-meshlight/agent/internal/config"
)

const maxPendingAttempts = 3

// updateState tracks the last known-good binary and any binary waiting for a
// successful heartbeat. The state file never contains secrets.
type updateState struct {
	GoodVersion     string `json:"good_version,omitempty"`
	GoodSHA256      string `json:"good_sha256,omitempty"`
	PendingVersion  string `json:"pending_version,omitempty"`
	PendingSHA256   string `json:"pending_sha256,omitempty"`
	PendingAttempts int    `json:"pending_attempts,omitempty"`
}

func stateFilePath(cfg *config.AgentConfig, exe string) string {
	if cfg != nil && cfg.DataDir != "" {
		return filepath.Join(cfg.DataDir, "selfupdate.json")
	}
	return filepath.Join(filepath.Dir(exe), "selfupdate.json")
}

func readUpdateState(cfg *config.AgentConfig, exe string) (updateState, error) {
	data, err := os.ReadFile(stateFilePath(cfg, exe))
	if errors.Is(err, os.ErrNotExist) {
		return updateState{}, nil
	}
	if err != nil {
		return updateState{}, err
	}
	var state updateState
	if err := json.Unmarshal(data, &state); err != nil {
		return updateState{}, err
	}
	return state, nil
}

func writeUpdateState(cfg *config.AgentConfig, exe string, state updateState) error {
	path := stateFilePath(cfg, exe)
	if err := os.MkdirAll(filepath.Dir(path), 0o700); err != nil {
		return err
	}
	data, err := json.MarshalIndent(state, "", "  ")
	if err != nil {
		return err
	}
	data = append(data, '\n')
	tmp, err := os.CreateTemp(filepath.Dir(path), ".selfupdate-state-*")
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
	if err := tmp.Chmod(0o600); err != nil {
		_ = tmp.Close()
		return err
	}
	if _, err := tmp.Write(data); err != nil {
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

func sha256File(path string) (string, error) {
	file, err := os.Open(path)
	if err != nil {
		return "", err
	}
	defer file.Close()
	hash := sha256.New()
	if _, err := io.Copy(hash, file); err != nil {
		return "", err
	}
	return hex.EncodeToString(hash.Sum(nil)), nil
}

// ensureGoodBaseline initializes last-good from current exe only when no valid
// recorded last-good exists. Later updates never overwrite it before heartbeat.
func ensureGoodBaseline(exe, currentVersion string, state *updateState) error {
	lastGood := exe + ".last-good"
	if state.GoodSHA256 != "" {
		if info, err := os.Stat(lastGood); err == nil && info.Mode().IsRegular() {
			if sum, err := sha256File(lastGood); err == nil && strings.EqualFold(sum, state.GoodSHA256) {
				return nil
			}
		}
	}
	if err := backupExecutable(exe, lastGood); err != nil {
		return err
	}
	sum, err := sha256File(lastGood)
	if err != nil {
		return err
	}
	state.GoodVersion = currentVersion
	state.GoodSHA256 = sum
	return nil
}

func prepareLastGood(cfg *config.AgentConfig, exe, currentVersion, pendingVersion, pendingSHA256 string) error {
	state, err := readUpdateState(cfg, exe)
	if err != nil {
		return err
	}
	if err := ensureGoodBaseline(exe, currentVersion, &state); err != nil {
		return err
	}
	state.PendingVersion = pendingVersion
	state.PendingSHA256 = strings.ToLower(pendingSHA256)
	state.PendingAttempts = 0
	return writeUpdateState(cfg, exe, state)
}

func clearPendingAt(cfg *config.AgentConfig, exe string) error {
	state, err := readUpdateState(cfg, exe)
	if err != nil {
		return err
	}
	if state.PendingSHA256 == "" && state.PendingAttempts == 0 {
		return nil
	}
	state.PendingVersion = ""
	state.PendingSHA256 = ""
	state.PendingAttempts = 0
	return writeUpdateState(cfg, exe, state)
}

// MarkCurrentHealthy records the running binary as last-good after a
// successful heartbeat. A failed candidate therefore cannot replace last-good.
func MarkCurrentHealthy(cfg *config.AgentConfig, version string) error {
	exe, err := executablePath()
	if err != nil {
		return err
	}
	return markCurrentHealthyAt(cfg, version, exe)
}

func markCurrentHealthyAt(cfg *config.AgentConfig, version, exe string) error {
	currentSHA, err := sha256File(exe)
	if err != nil {
		return err
	}
	state, err := readUpdateState(cfg, exe)
	if err != nil {
		return err
	}
	lastGood := exe + ".last-good"
	if strings.EqualFold(state.GoodSHA256, currentSHA) {
		if info, statErr := os.Stat(lastGood); statErr == nil && info.Mode().IsRegular() {
			if state.PendingSHA256 != "" || state.PendingAttempts != 0 {
				state.PendingVersion = ""
				state.PendingSHA256 = ""
				state.PendingAttempts = 0
				return writeUpdateState(cfg, exe, state)
			}
			return nil
		}
	}
	if err := backupExecutable(exe, lastGood); err != nil {
		return err
	}
	state.GoodVersion = version
	state.GoodSHA256 = strings.ToLower(currentSHA)
	state.PendingVersion = ""
	state.PendingSHA256 = ""
	state.PendingAttempts = 0
	return writeUpdateState(cfg, exe, state)
}

// CheckPendingStartup counts launches of an unproven pending binary. After
// maxPendingAttempts it restores the verified last-good binary on disk.
func CheckPendingStartup(cfg *config.AgentConfig) (bool, error) {
	exe, err := executablePath()
	if err != nil {
		return false, err
	}
	return checkPendingStartupAt(cfg, exe)
}

func checkPendingStartupAt(cfg *config.AgentConfig, exe string) (bool, error) {
	state, err := readUpdateState(cfg, exe)
	if err != nil {
		return false, err
	}
	if state.PendingSHA256 == "" {
		return false, nil
	}
	currentSHA, err := sha256File(exe)
	if err != nil {
		return false, err
	}
	if !strings.EqualFold(currentSHA, state.PendingSHA256) {
		// Binary already changed (for example after manual rollback).
		return false, clearPendingAt(cfg, exe)
	}

	state.PendingAttempts++
	if state.PendingAttempts < maxPendingAttempts {
		return false, writeUpdateState(cfg, exe, state)
	}

	lastGood := exe + ".last-good"
	goodSHA, err := sha256File(lastGood)
	if err != nil {
		return false, err
	}
	if state.GoodSHA256 != "" && !strings.EqualFold(goodSHA, state.GoodSHA256) {
		return false, errors.New("last-good binary does not match recorded sha256")
	}
	state.PendingVersion = ""
	state.PendingSHA256 = ""
	state.PendingAttempts = 0
	if err := writeUpdateState(cfg, exe, state); err != nil {
		return false, err
	}
	if err := restoreExecutable(lastGood, exe); err != nil {
		return false, err
	}
	return true, nil
}
