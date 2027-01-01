//go:build linux

package main

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"time"
)

func applyConfigPatchWithPrivileges(patch agentConfigPatch) error {
	if patch.MetaPath == "" {
		patch.MetaPath = guiMetaPath()
	}
	if os.Geteuid() == 0 {
		return applyAgentConfigPatch(patch)
	}
	exe, err := os.Executable()
	if err != nil {
		return err
	}
	if resolved, err := filepath.EvalSymlinks(exe); err == nil {
		exe = resolved
	}
	pkexec, err := exec.LookPath("pkexec")
	if err != nil {
		return errors.New("нужны права root: запустите GUI через sudo или установите polkit (pkexec)")
	}
	tmp, err := os.CreateTemp("", "nebula-agent-gui-config-*.json")
	if err != nil {
		return err
	}
	tmpName := tmp.Name()
	defer os.Remove(tmpName)
	if err := tmp.Chmod(0o600); err != nil {
		_ = tmp.Close()
		return err
	}
	if err := json.NewEncoder(tmp).Encode(patch); err != nil {
		_ = tmp.Close()
		return err
	}
	if err := tmp.Close(); err != nil {
		return err
	}
	ctx, cancel := context.WithTimeout(context.Background(), 120*time.Second)
	defer cancel()
	cmd := exec.CommandContext(ctx, pkexec, exe, "--apply-agent-config", tmpName)
	out, err := cmd.CombinedOutput()
	if err == nil {
		return nil
	}
	message := strings.TrimSpace(string(out))
	var exitErr *exec.ExitError
	if errors.As(err, &exitErr) {
		if exitErr.ExitCode() == 126 || exitErr.ExitCode() == 127 {
			if message == "" {
				message = "авторизация отменена или недоступна"
			}
			return fmt.Errorf("сохранение настроек отменено: %s", message)
		}
	}
	if message != "" {
		return fmt.Errorf("%s", message)
	}
	return fmt.Errorf("не удалось сохранить настройки с правами root: %w", err)
}
