//go:build windows

package selfupdate

import (
	"fmt"
	"os"
	"os/exec"
	"syscall"

	"nebula-meshlight/agent/internal/config"
)

const windowsServiceName = "NebulaMeshlightAgent"

func replaceExecutable(tmpName, exe string) error {
	oldName := exe + ".old"
	_ = os.Remove(oldName)
	if err := os.Rename(exe, oldName); err != nil {
		return err
	}
	if err := os.Rename(tmpName, exe); err != nil {
		_ = os.Rename(oldName, exe)
		return err
	}
	_ = os.Remove(oldName)
	return nil
}

func scheduleWindowsServiceRestart() error {
	cmd := exec.Command(
		"cmd.exe", "/C",
		"ping -n 3 127.0.0.1 >NUL & sc.exe start "+windowsServiceName,
	)
	cmd.SysProcAttr = &syscall.SysProcAttr{
		CreationFlags: 0x00000008 | 0x00000200, // DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
	}
	if err := cmd.Start(); err != nil {
		return err
	}
	_ = exec.Command("sc.exe", "stop", windowsServiceName).Run()
	return nil
}

func restartAfterCLIUpdate(cfg *config.AgentConfig) error {
	if err := scheduleWindowsServiceRestart(); err != nil {
		fmt.Println("binary updated; restart the agent service manually")
	}
	return nil
}

func restartAfterAgentUpdate(cfg *config.AgentConfig, exe string) error {
	return scheduleWindowsServiceRestart()
}

func ReexecAfterRollback(cfg *config.AgentConfig) error {
	return scheduleWindowsServiceRestart()
}
