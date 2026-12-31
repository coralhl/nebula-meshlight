//go:build !windows

package selfupdate

import (
	"fmt"
	"os"
	"os/exec"
	"strings"
	"syscall"

	"nebula-meshlight/agent/internal/config"
)

func replaceExecutable(tmpName, exe string) error {
	return os.Rename(tmpName, exe)
}

func restartAfterCLIUpdate(cfg *config.AgentConfig) error {
	if cfg.ServiceMode == "" || cfg.ServiceMode == "systemd" {
		if _, err := exec.LookPath("systemctl"); err == nil {
			out, err := exec.Command("systemctl", "restart", "nebula-agent").CombinedOutput()
			if err != nil {
				return fmt.Errorf(
					"binary updated, but systemd restart failed: %w: %s",
					err, strings.TrimSpace(string(out)),
				)
			}
			return nil
		}
	}
	fmt.Println("binary updated; restart nebula-agent manually")
	return nil
}

func restartAfterAgentUpdate(cfg *config.AgentConfig, exe string) error {
	return syscall.Exec(exe, os.Args, os.Environ())
}

func ReexecAfterRollback(cfg *config.AgentConfig) error {
	exe, err := executablePath()
	if err != nil {
		return err
	}
	return syscall.Exec(exe, os.Args, os.Environ())
}
