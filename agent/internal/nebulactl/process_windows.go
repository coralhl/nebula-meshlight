//go:build windows

package nebulactl

import (
	"errors"
	"os/exec"
	"syscall"
)

var errReloadUnsupported = errors.New("reload unsupported")

const (
	processTerminate = 0x0001
	waitTimeout      = 0x00000102
)

func configureCommand(cmd *exec.Cmd) {
	cmd.SysProcAttr = &syscall.SysProcAttr{HideWindow: true}
}

func processAlive(pid int) bool {
	if pid <= 0 {
		return false
	}
	handle, err := syscall.OpenProcess(syscall.PROCESS_QUERY_INFORMATION, false, uint32(pid))
	if err != nil {
		return false
	}
	defer syscall.CloseHandle(handle)
	event, err := syscall.WaitForSingleObject(handle, 0)
	if err != nil {
		return false
	}
	return event == waitTimeout
}

func terminateProcess(pid int) {
	if pid <= 0 {
		return
	}
	handle, err := syscall.OpenProcess(processTerminate, false, uint32(pid))
	if err != nil {
		return
	}
	defer syscall.CloseHandle(handle)
	_ = syscall.TerminateProcess(handle, 1)
}

func killProcess(pid int) {
	terminateProcess(pid)
}

func reloadProcess(pid int) error {
	return errReloadUnsupported
}
