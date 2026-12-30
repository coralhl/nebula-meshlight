//go:build !windows

package nebulactl

import (
	"context"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func TestDirectServiceLifecycle(t *testing.T) {
	dir := t.TempDir()
	hupLog := filepath.Join(dir, "hup.log")
	t.Setenv("HUP_LOG", hupLog)
	script := filepath.Join(dir, "fake-nebula.sh")
	content := "#!/bin/sh\ntrap 'echo hup >> \"$HUP_LOG\"' HUP\nwhile true; do sleep 1; done\n"
	if err := os.WriteFile(script, []byte(content), 0o755); err != nil {
		t.Fatal(err)
	}
	svc := NewDirect(script, filepath.Join(dir, "config.yml"), filepath.Join(dir, "data"))
	ctx := context.Background()
	if active, err := svc.IsActive(ctx); err != nil || active {
		t.Fatalf("expected inactive: active=%v err=%v", active, err)
	}
	if err := svc.Start(ctx); err != nil {
		t.Fatalf("start: %v", err)
	}
	time.Sleep(150 * time.Millisecond)
	if active, err := svc.IsActive(ctx); err != nil || !active {
		t.Fatalf("expected active: active=%v err=%v", active, err)
	}
	if err := svc.Reload(ctx); err != nil {
		t.Fatalf("reload: %v", err)
	}
	deadline := time.Now().Add(2 * time.Second)
	for time.Now().Before(deadline) {
		data, err := os.ReadFile(hupLog)
		if err == nil && strings.Contains(string(data), "hup") {
			break
		}
		time.Sleep(100 * time.Millisecond)
	}
	data, err := os.ReadFile(hupLog)
	if err != nil || !strings.Contains(string(data), "hup") {
		t.Fatalf("expected SIGHUP handling, data=%q err=%v", data, err)
	}
	if err := svc.Restart(ctx); err != nil {
		t.Fatalf("restart: %v", err)
	}
	time.Sleep(150 * time.Millisecond)
	if active, _ := svc.IsActive(ctx); !active {
		t.Fatalf("expected active after restart")
	}
	if err := svc.Stop(ctx); err != nil {
		t.Fatalf("stop: %v", err)
	}
	if active, _ := svc.IsActive(ctx); active {
		t.Fatalf("expected inactive after stop")
	}
}
