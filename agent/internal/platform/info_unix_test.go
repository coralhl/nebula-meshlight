//go:build !windows

package platform

import (
	"os"
	"path/filepath"
	"testing"
)

func TestParseOSRelease(t *testing.T) {
	data := `NAME="Arch Linux"
PRETTY_NAME="Arch Linux"
ID=arch
VERSION_ID="rolling"
`
	if got := parseOSRelease(data); got != "Arch Linux" {
		t.Fatalf("unexpected PRETTY_NAME result: %q", got)
	}
	fallback := "NAME=\"EndeavourOS\"\nVERSION_ID=\"2026.01\"\n"
	if got := parseOSRelease(fallback); got != "EndeavourOS 2026.01" {
		t.Fatalf("unexpected fallback result: %q", got)
	}
	if got := parseOSRelease("# comment\n"); got != "" {
		t.Fatalf("expected empty result, got %q", got)
	}
}

func TestDetectUnixReadsReleaseFiles(t *testing.T) {
	dir := t.TempDir()
	osRelease := filepath.Join(dir, "os-release")
	kernel := filepath.Join(dir, "osrelease")
	if err := os.WriteFile(osRelease, []byte("PRETTY_NAME=\"Arch Linux\"\n"), 0o644); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(kernel, []byte("7.3.9-arch1-1\n"), 0o644); err != nil {
		t.Fatal(err)
	}
	osVersion, kernelVersion := detectUnix(osRelease, kernel)
	if osVersion != "Arch Linux" || kernelVersion != "7.3.9-arch1-1" {
		t.Fatalf("unexpected values: %q %q", osVersion, kernelVersion)
	}
	info := Current()
	if info.OS == "" || info.Arch == "" {
		t.Fatalf("current platform is incomplete: %+v", info)
	}
}
