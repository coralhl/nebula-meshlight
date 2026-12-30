package state

import (
	"os"
	"path/filepath"
	"testing"
)

func writeManaged(t *testing.T, dir string) {
	t.Helper()
	files := map[string]string{
		"config.yml": "config",
		"ca.crt":     "ca",
		"node.crt":   "cert",
		"node.key":   "key",
	}
	for name, content := range files {
		if err := os.WriteFile(filepath.Join(dir, name), []byte(content), 0o600); err != nil {
			t.Fatal(err)
		}
	}
}

func TestAppliedFilesBuildVerifyAndDrift(t *testing.T) {
	dir := t.TempDir()
	writeManaged(t, dir)
	manifest, err := BuildAppliedFiles(dir, 5, "sha256:abc")
	if err != nil {
		t.Fatalf("build: %v", err)
	}
	if drift := VerifyAppliedFiles(dir, manifest); len(drift) != 0 {
		t.Fatalf("unexpected drift: %v", drift)
	}
	dataDir := t.TempDir()
	if err := SaveAppliedFiles(dataDir, manifest); err != nil {
		t.Fatalf("save: %v", err)
	}
	loaded, err := LoadAppliedFiles(dataDir)
	if err != nil || loaded == nil || loaded.StateVersion != 5 || loaded.StateHash != "sha256:abc" {
		t.Fatalf("load: %+v %v", loaded, err)
	}
	info, err := os.Stat(AppliedFilesPath(dataDir))
	if err != nil || info.Mode().Perm() != 0o600 {
		t.Fatalf("manifest permissions: %v %v", info, err)
	}

	if err := os.WriteFile(filepath.Join(dir, "config.yml"), []byte("tampered"), 0o600); err != nil {
		t.Fatal(err)
	}
	if err := os.Remove(filepath.Join(dir, "ca.crt")); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(dir, "node.key"), []byte("other-key"), 0o600); err != nil {
		t.Fatal(err)
	}
	drift := VerifyAppliedFiles(dir, loaded)
	if len(drift) != 3 || drift[0] != "ca.crt" || drift[1] != "config.yml" || drift[2] != "node.key" {
		t.Fatalf("unexpected drift list: %v", drift)
	}
	missing := MissingManagedFiles(dir)
	if len(missing) != 1 || missing[0] != "ca.crt" {
		t.Fatalf("unexpected missing list: %v", missing)
	}
}

func TestLoadAppliedFilesMissing(t *testing.T) {
	manifest, err := LoadAppliedFiles(t.TempDir())
	if err != nil || manifest != nil {
		t.Fatalf("expected nil manifest without error, got %+v %v", manifest, err)
	}
}
