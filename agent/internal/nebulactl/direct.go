package nebulactl

import (
	"context"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"strconv"
	"strings"
	"syscall"
	"time"
)

// Direct manages nebula as a child process without systemd. Useful for
// containers, network namespaces and tests.
type Direct struct {
	NebulaBin  string
	ConfigPath string
	DataDir    string
	LogPath    string
}

// NewDirect creates a direct process controller.
func NewDirect(nebulaBin, configPath, dataDir string) *Direct {
	return &Direct{
		NebulaBin:  nebulaBin,
		ConfigPath: configPath,
		DataDir:    dataDir,
		LogPath:    filepath.Join(dataDir, "nebula.log"),
	}
}

func (d *Direct) pidFile() string {
	return filepath.Join(d.DataDir, "nebula.pid")
}

func (d *Direct) readPID() int {
	data, err := os.ReadFile(d.pidFile())
	if err != nil {
		return 0
	}
	pid, err := strconv.Atoi(strings.TrimSpace(string(data)))
	if err != nil {
		return 0
	}
	return pid
}

func processAlive(pid int) bool {
	if pid <= 0 {
		return false
	}
	return syscall.Kill(pid, 0) == nil
}

// IsActive reports whether the direct nebula process is alive.
func (d *Direct) IsActive(ctx context.Context) (bool, error) {
	return processAlive(d.readPID()), nil
}

// Start launches nebula in its own session.
func (d *Direct) Start(ctx context.Context) error {
	if processAlive(d.readPID()) {
		return nil
	}
	if err := os.MkdirAll(d.DataDir, 0o700); err != nil {
		return err
	}
	if err := os.MkdirAll(filepath.Dir(d.ConfigPath), 0o755); err != nil {
		return err
	}
	logFile, err := os.OpenFile(d.LogPath, os.O_CREATE|os.O_APPEND|os.O_WRONLY, 0o640)
	if err != nil {
		return err
	}
	cmd := exec.Command(d.NebulaBin, "-config", d.ConfigPath)
	cmd.Stdout = logFile
	cmd.Stderr = logFile
	cmd.SysProcAttr = &syscall.SysProcAttr{Setsid: true}
	if err := cmd.Start(); err != nil {
		_ = logFile.Close()
		return err
	}
	pid := cmd.Process.Pid
	if err := os.WriteFile(d.pidFile(), []byte(fmt.Sprintf("%d\n", pid)), 0o600); err != nil {
		_ = cmd.Process.Kill()
		_ = logFile.Close()
		return err
	}
	go func() {
		_ = cmd.Wait()
		_ = logFile.Close()
		if d.readPID() == pid {
			_ = os.Remove(d.pidFile())
		}
	}()
	return nil
}

// Stop sends SIGTERM, then SIGKILL after a timeout.
func (d *Direct) Stop(ctx context.Context) error {
	pid := d.readPID()
	if pid == 0 {
		return nil
	}
	if err := syscall.Kill(-pid, syscall.SIGTERM); err != nil && err != syscall.ESRCH {
		_ = syscall.Kill(pid, syscall.SIGTERM)
	}
	deadline := time.Now().Add(5 * time.Second)
	for processAlive(pid) && time.Now().Before(deadline) {
		time.Sleep(50 * time.Millisecond)
	}
	if processAlive(pid) {
		_ = syscall.Kill(-pid, syscall.SIGKILL)
	}
	_ = os.Remove(d.pidFile())
	return nil
}

// Reload sends SIGHUP to the direct nebula process.
func (d *Direct) Reload(ctx context.Context) error {
	pid := d.readPID()
	if !processAlive(pid) {
		return fmt.Errorf("nebula process is not running")
	}
	return syscall.Kill(pid, syscall.SIGHUP)
}

// Restart restarts the direct nebula process.
func (d *Direct) Restart(ctx context.Context) error {
	if err := d.Stop(ctx); err != nil {
		return err
	}
	return d.Start(ctx)
}
