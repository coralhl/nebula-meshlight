//go:build !windows

package main

import (
	"errors"
	"testing"
	"time"
)

func TestSingleInstanceLockAndActivation(t *testing.T) {
	t.Setenv("XDG_CONFIG_HOME", t.TempDir())
	first, err := acquireSingleInstance()
	if err != nil {
		t.Fatalf("first acquire: %v", err)
	}
	defer first.Close()

	second, err := acquireSingleInstance()
	if !errors.Is(err, errAlreadyRunning) || second != nil {
		t.Fatalf("expected already running, got lock=%v err=%v", second, err)
	}
	select {
	case <-first.Activations():
	case <-time.After(2 * time.Second):
		t.Fatal("running instance did not receive activation")
	}

	first.Close()
	third, err := acquireSingleInstance()
	if err != nil {
		t.Fatalf("acquire after close: %v", err)
	}
	third.Close()
}
