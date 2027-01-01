//go:build windows

package main

import (
	"errors"
	"fmt"
	"os/exec"
	"strings"
	"syscall"

	"golang.org/x/sys/windows"
	"golang.org/x/sys/windows/svc"
	"golang.org/x/sys/windows/svc/mgr"

	"nebula-meshlight/agent/internal/config"
)

const (
	windowsAgentService  = "NebulaMeshlightAgent"
	windowsNebulaService = "nebula"
)

func serviceUnit(name string, _ *config.AgentConfig) string {
	if name == serviceAgent {
		return windowsAgentService
	}
	return windowsNebulaService
}

func windowsStateName(state svc.State) string {
	switch state {
	case svc.Running:
		return "RUNNING"
	case svc.Stopped:
		return "STOPPED"
	case svc.StartPending, svc.ContinuePending:
		return "START_PENDING"
	case svc.StopPending:
		return "STOP_PENDING"
	case svc.PausePending:
		return "PAUSE_PENDING"
	case svc.Paused:
		return "PAUSED"
	default:
		return ""
	}
}

func detectServicePhase(unit string) (string, error) {
	manager, err := mgr.Connect()
	if err != nil {
		return phaseUnknown, fmt.Errorf("подключение к менеджеру служб Windows: %w", err)
	}
	defer manager.Disconnect()
	service, err := manager.OpenService(unit)
	if err != nil {
		if errors.Is(err, windows.ERROR_SERVICE_DOES_NOT_EXIST) {
			return phaseUnknown, nil
		}
		return phaseUnknown, fmt.Errorf("открытие службы %s: %w", unit, err)
	}
	defer service.Close()
	status, err := service.Query()
	if err != nil {
		return phaseUnknown, fmt.Errorf("опрос службы %s: %w", unit, err)
	}
	return mapWindowsState(windowsStateName(status.State)), nil
}

func controlService(unit, action string) error {
	if action != "start" && action != "stop" && action != "restart" {
		return fmt.Errorf("unsupported service action %q", action)
	}
	if action == "restart" {
		if out, err := exec.Command("sc.exe", "stop", unit).CombinedOutput(); err != nil {
			return serviceCommandError("sc.exe stop", out, err)
		}
		cmd := exec.Command(
			"cmd.exe", "/C",
			"ping -n 3 127.0.0.1 >NUL & sc.exe start "+unit,
		)
		cmd.SysProcAttr = &syscall.SysProcAttr{
			CreationFlags: 0x00000008 | 0x00000200, // DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
		}
		if err := cmd.Start(); err != nil {
			return fmt.Errorf("не удалось запланировать запуск %s: %w", unit, err)
		}
		return nil
	}
	out, err := exec.Command("sc.exe", action, unit).CombinedOutput()
	if err != nil {
		return serviceCommandError("sc.exe "+action, out, err)
	}
	return nil
}

func serviceCommandError(prefix string, out []byte, err error) error {
	message := strings.TrimSpace(string(out))
	if message == "" {
		return fmt.Errorf("%s: %w", prefix, err)
	}
	if strings.Contains(strings.ToLower(message), "access is denied") ||
		strings.Contains(strings.ToLower(message), "отказано в доступе") {
		message += " (запустите GUI от имени администратора)"
	}
	return errors.New(message)
}

func restartAgentService(cfg *config.AgentConfig) error {
	return controlService(serviceUnit(serviceAgent, cfg), "restart")
}
