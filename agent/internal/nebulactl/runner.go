package nebulactl

import (
	"context"
	"fmt"
	"os/exec"
	"strings"
)

// Runner executes external commands (nebula-cert keygen, nebula -test).
type Runner interface {
	Run(ctx context.Context, name string, args ...string) ([]byte, error)
}

// ExecRunner runs commands with os/exec.
type ExecRunner struct{}

// Run executes a command and returns combined output.
func (ExecRunner) Run(ctx context.Context, name string, args ...string) ([]byte, error) {
	return exec.CommandContext(ctx, name, args...).CombinedOutput()
}

// Service manages the nebula daemon lifecycle.
type Service interface {
	IsActive(ctx context.Context) (bool, error)
	Start(ctx context.Context) error
	Reload(ctx context.Context) error
	Restart(ctx context.Context) error
	Stop(ctx context.Context) error
}

// Systemd controls a systemd unit with systemctl.
type Systemd struct {
	Unit string
}

func (s Systemd) run(ctx context.Context, args ...string) ([]byte, error) {
	out, err := ExecRunner{}.Run(ctx, "systemctl", args...)
	if err != nil {
		message := strings.TrimSpace(string(out))
		if message != "" {
			return out, fmt.Errorf("systemctl %s: %w: %s", strings.Join(args, " "), err, message)
		}
		return out, fmt.Errorf("systemctl %s: %w", strings.Join(args, " "), err)
	}
	return out, nil
}

// IsActive reports whether the unit is active.
func (s Systemd) IsActive(ctx context.Context) (bool, error) {
	_, err := ExecRunner{}.Run(ctx, "systemctl", "is-active", "--quiet", s.Unit)
	if err == nil {
		return true, nil
	}
	if exitErr, ok := err.(*exec.ExitError); ok {
		_ = exitErr
		return false, nil
	}
	return false, fmt.Errorf("systemctl is-active %s: %w", s.Unit, err)
}

// Start starts the unit.
func (s Systemd) Start(ctx context.Context) error {
	_, err := s.run(ctx, "start", s.Unit)
	return err
}

// Reload reloads the unit via systemctl reload, falling back to SIGHUP.
func (s Systemd) Reload(ctx context.Context) error {
	if _, err := s.run(ctx, "reload", s.Unit); err == nil {
		return nil
	}
	_, err := s.run(ctx, "kill", "-s", "HUP", s.Unit)
	return err
}

// Restart restarts the unit.
func (s Systemd) Restart(ctx context.Context) error {
	_, err := s.run(ctx, "restart", s.Unit)
	return err
}

// Stop stops the unit.
func (s Systemd) Stop(ctx context.Context) error {
	_, err := s.run(ctx, "stop", s.Unit)
	return err
}
