//go:build !windows

package main

import (
	"errors"
	"net"
	"os"
	"path/filepath"
	"strconv"
	"syscall"
	"time"
)

func instanceLockPaths() (string, string) {
	dir := filepath.Dir(guiSettingsPath())
	_ = os.MkdirAll(dir, 0o700)
	return filepath.Join(dir, "gui.lock"), filepath.Join(dir, "gui.sock")
}

func acquireSingleInstance() (*instanceLock, error) {
	lockPath, sockPath := instanceLockPaths()
	file, err := os.OpenFile(lockPath, os.O_CREATE|os.O_RDWR, 0o600)
	if err != nil {
		return nil, err
	}
	if err := syscall.Flock(int(file.Fd()), syscall.LOCK_EX|syscall.LOCK_NB); err != nil {
		_ = file.Close()
		if errors.Is(err, syscall.EWOULDBLOCK) || errors.Is(err, syscall.EAGAIN) {
			notifyRunningInstance(sockPath)
			return nil, errAlreadyRunning
		}
		return nil, err
	}
	_ = file.Truncate(0)
	_, _ = file.WriteAt([]byte(strconv.Itoa(os.Getpid())+"\n"), 0)

	_ = os.Remove(sockPath)
	listener, err := net.Listen("unix", sockPath)
	if err != nil {
		_ = syscall.Flock(int(file.Fd()), syscall.LOCK_UN)
		_ = file.Close()
		return nil, err
	}
	_ = os.Chmod(sockPath, 0o600)

	activations := make(chan struct{}, 1)
	go func() {
		for {
			conn, err := listener.Accept()
			if err != nil {
				return
			}
			go func(c net.Conn) {
				_ = c.SetReadDeadline(time.Now().Add(time.Second))
				var buf [32]byte
				_, _ = c.Read(buf[:])
				_ = c.Close()
				select {
				case activations <- struct{}{}:
				default:
				}
			}(conn)
		}
	}()

	var closed bool
	return &instanceLock{
		activations: activations,
		closeFn: func() {
			if closed {
				return
			}
			closed = true
			_ = listener.Close()
			_ = os.Remove(sockPath)
			_ = syscall.Flock(int(file.Fd()), syscall.LOCK_UN)
			_ = file.Close()
		},
	}, nil
}

func notifyRunningInstance(sockPath string) {
	for attempt := 0; attempt < 5; attempt++ {
		conn, err := net.DialTimeout("unix", sockPath, 200*time.Millisecond)
		if err == nil {
			_, _ = conn.Write([]byte("show\n"))
			_ = conn.Close()
			return
		}
		time.Sleep(50 * time.Millisecond)
	}
}
