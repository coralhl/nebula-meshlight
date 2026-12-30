//go:build !windows

package nebulactl

import (
	"errors"
	"os/exec"
	"syscall"
)

var errReloadUnsupported = errors.New("reload unsupported")

func configureCommand(cmd *exec.Cmd) {
	cmd.SysProcAttr = &syscall.SysProcAttr{Setsid: true}
}

func processAlive(pid int) bool {
	if pid <= 0 {
		return false
	}
	return syscall.Kill(pid, 0) == nil
}

func terminateProcess(pid int) {
	if err := syscall.Kill(-pid, syscall.SIGTERM); err != nil && err != syscall.ESRCH {
		_ = syscall.Kill(pid, syscall.SIGTERM)
	}
}

func killProcess(pid int) {
	_ = syscall.Kill(-pid, syscall.SIGKILL)
}

func reloadProcess(pid int) error {
	return syscall.Kill(pid, syscall.SIGHUP)
}
