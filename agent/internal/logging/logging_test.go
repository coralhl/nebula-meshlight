package logging

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestFileTargetWritesAndKeepsRing(t *testing.T) {
	dir := t.TempDir()
	path := filepath.Join(dir, "agent.log")
	logger, err := New(Config{Target: "file", File: path, Level: "debug"})
	if err != nil {
		t.Fatalf("new logger: %v", err)
	}
	defer logger.Close()
	logger.Debug("debug event", "count", 1)
	logger.Info("info event", "name", "peer")
	logger.Warn("warn event")
	logger.Error("error event", "error", "boom")

	data, err := os.ReadFile(path)
	if err != nil {
		t.Fatalf("read log file: %v", err)
	}
	content := string(data)
	for _, want := range []string{"level=DEBUG", "level=INFO", "level=WARN", "level=ERROR", "msg=\"info event\"", "name=\"peer\""} {
		if !strings.Contains(content, want) {
			t.Errorf("log file missing %q:\n%s", want, content)
		}
	}
	recent := logger.Recent()
	if len(recent) != 4 {
		t.Fatalf("recent = %d lines, want 4", len(recent))
	}
	if !strings.Contains(recent[3], "msg=\"error event\"") {
		t.Errorf("unexpected recent line: %s", recent[3])
	}
}

func TestLevelFiltersAndRotates(t *testing.T) {
	dir := t.TempDir()
	path := filepath.Join(dir, "agent.log")
	logger, err := New(Config{Target: "file", File: path, Level: "warn", MaxSizeMB: 1, MaxFiles: 2})
	if err != nil {
		t.Fatalf("new logger: %v", err)
	}
	defer logger.Close()
	logger.Info("should not be written")
	logger.Warn("kept")

	// Force rotation by writing more than 1 MB.
	payload := strings.Repeat("x", 900)
	for i := 0; i < 1400; i++ {
		logger.Error("rotation test", "payload", payload)
	}
	if _, err := os.Stat(path + ".1"); err != nil {
		t.Fatalf("expected rotated file: %v", err)
	}
	info, err := os.Stat(path)
	if err != nil {
		t.Fatalf("stat current log: %v", err)
	}
	if info.Size() > 1024*1024 {
		t.Errorf("current log size %d exceeds max", info.Size())
	}
	for _, line := range logger.Recent() {
		if strings.Contains(line, "should not be written") {
			t.Errorf("info line written despite warn level: %s", line)
		}
	}
}

func TestJournaldIsDefaultAndUnknownTargetFails(t *testing.T) {
	logger, err := New(Config{})
	if err != nil {
		t.Fatalf("default logger: %v", err)
	}
	if logger.file != nil {
		t.Fatal("default target must not open a file")
	}
	logger.Info("journald line")
	if _, err := New(Config{Target: "syslog"}); err == nil {
		t.Fatal("expected error for unknown target")
	}
}
