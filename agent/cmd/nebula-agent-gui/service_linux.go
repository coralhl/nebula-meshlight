//go:build linux

package main

import (
	"context"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"strings"
	"time"
)

func detectNebulaServiceState(unit string) (string, error) {
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	out, err := exec.CommandContext(ctx, "systemctl", "is-active", unit).CombinedOutput()
	state := strings.TrimSpace(string(out))
	if err == nil {
		if state == "" {
			return "active", nil
		}
		return state, nil
	}
	var exitErr *exec.ExitError
	if errors.As(err, &exitErr) {
		switch state {
		case "inactive", "failed", "activating", "deactivating", "reloading":
			return state, nil
		}
	}
	if state != "" {
		return "", fmt.Errorf("systemctl is-active: %s", state)
	}
	return "", err
}

func controlNebulaService(unit, action string) error {
	if action != "start" && action != "stop" && action != "restart" {
		return fmt.Errorf("unsupported service action %q", action)
	}
	ctx, cancel := context.WithTimeout(context.Background(), 60*time.Second)
	defer cancel()
	if os.Geteuid() == 0 {
		return runServiceCommand(ctx, "systemctl", action, unit)
	}
	pkexec, err := exec.LookPath("pkexec")
	if err != nil {
		return errors.New("нужны права root: запустите GUI через sudo или установите polkit (pkexec)")
	}
	return runServiceCommand(ctx, pkexec, "systemctl", action, unit)
}

func restartAgentService() error {
	return controlNebulaService("nebula-agent.service", "restart")
}

func runServiceCommand(ctx context.Context, name string, args ...string) error {
	out, err := exec.CommandContext(ctx, name, args...).CombinedOutput()
	if err != nil {
		message := strings.TrimSpace(string(out))
		if message != "" {
			return fmt.Errorf("%s: %w", message, err)
		}
		return err
	}
	return nil
}
