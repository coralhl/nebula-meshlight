package selfupdate

import (
	"context"
	"crypto/ed25519"
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"nebula-meshlight/agent/internal/api"
	"nebula-meshlight/agent/internal/config"
)

func signedInfo(t *testing.T, content []byte, version string) (*api.AgentUpdateInfo, string) {
	t.Helper()
	pub, priv, err := ed25519.GenerateKey(nil)
	if err != nil {
		t.Fatal(err)
	}
	previous := releasePublicKeyBase64
	releasePublicKeyBase64 = base64.StdEncoding.EncodeToString(pub)
	t.Cleanup(func() { releasePublicKeyBase64 = previous })
	sum := sha256.Sum256(content)
	manifest := Manifest{
		Schema:  ManifestSchema,
		Version: version,
		Artifacts: []Artifact{{
			OS: "linux", Arch: "amd64", Filename: "nebula-agent-linux-amd64",
			SHA256: hex.EncodeToString(sum[:]), Size: int64(len(content)),
		}},
	}
	raw, err := json.Marshal(manifest)
	if err != nil {
		t.Fatal(err)
	}
	signature := base64.StdEncoding.EncodeToString(ed25519.Sign(priv, raw))
	return &api.AgentUpdateInfo{
		Version: version, SHA256: manifest.Artifacts[0].SHA256,
		Size: int64(len(content)), DownloadURL: "/download",
		Manifest: string(raw), ManifestSignature: signature,
	}, releasePublicKeyBase64
}

func TestVerifyUpdateRejectsTampering(t *testing.T) {
	info, _ := signedInfo(t, []byte("binary"), "0.8.0")
	verified, err := VerifyUpdate(info, "linux", "amd64")
	if err != nil {
		t.Fatalf("verify: %v", err)
	}
	if verified.Artifact.Filename != "nebula-agent-linux-amd64" {
		t.Fatalf("unexpected artifact: %+v", verified.Artifact)
	}
	tampered := *info
	tampered.Manifest = strings.Replace(info.Manifest, "0.8.0", "0.9.0", 1)
	if _, err := VerifyUpdate(&tampered, "linux", "amd64"); err == nil {
		t.Fatal("expected signature failure")
	}
	if _, err := VerifyUpdate(info, "windows", "amd64"); err == nil {
		t.Fatal("expected missing platform failure")
	}
}

func TestInstallVerifiesSignatureAndKeepsLastGood(t *testing.T) {
	content := []byte("#!/bin/sh\necho new\n")
	info, _ := signedInfo(t, content, "0.8.0")
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		_, _ = w.Write(content)
	}))
	defer server.Close()
	info.DownloadURL = server.URL + "/agent"

	dir := t.TempDir()
	exe := filepath.Join(dir, "nebula-agent")
	if err := os.WriteFile(exe, []byte("#!/bin/sh\necho old\n"), 0o755); err != nil {
		t.Fatal(err)
	}
	cfg := &config.AgentConfig{ManagementURL: server.URL}
	if err := installTo(context.Background(), cfg, info, exe, "0.7.0"); err != nil {
		t.Fatalf("install: %v", err)
	}
	got, err := os.ReadFile(exe)
	if err != nil || string(got) != string(content) {
		t.Fatalf("installed=%q err=%v", got, err)
	}
	lastGood, err := os.ReadFile(exe + ".last-good")
	if err != nil || string(lastGood) != "#!/bin/sh\necho old\n" {
		t.Fatalf("last-good=%q err=%v", lastGood, err)
	}

	tampered := *info
	tampered.SHA256 = strings.Repeat("0", 64)
	if err := installTo(context.Background(), cfg, &tampered, exe, "0.7.0"); err == nil {
		t.Fatal("expected checksum failure")
	}
}

func TestRollbackRestoresBackup(t *testing.T) {
	dir := t.TempDir()
	exe := filepath.Join(dir, "nebula-agent")
	lastGood := exe + ".last-good"
	if err := os.WriteFile(exe, []byte("broken"), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(lastGood, []byte("good"), 0o755); err != nil {
		t.Fatal(err)
	}
	// Replace helper logic directly without restarting a service.
	if err := restoreExecutable(lastGood, exe); err != nil {
		t.Fatal(err)
	}
	data, err := os.ReadFile(exe)
	if err != nil || string(data) != "good" {
		t.Fatalf("restored=%q err=%v", data, err)
	}
}

func TestInstallToHonorsDownloadTimeout(t *testing.T) {
	content := []byte("binary-content")
	info, _ := signedInfo(t, content, "0.8.1")
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		time.Sleep(150 * time.Millisecond)
		_, _ = w.Write(content)
	}))
	defer server.Close()
	info.DownloadURL = server.URL + "/agent"

	previousTimeout := downloadTimeout
	downloadTimeout = 30 * time.Millisecond
	t.Cleanup(func() { downloadTimeout = previousTimeout })

	dir := t.TempDir()
	exe := filepath.Join(dir, "nebula-agent")
	if err := os.WriteFile(exe, []byte("old-binary"), 0o755); err != nil {
		t.Fatal(err)
	}
	cfg := &config.AgentConfig{ManagementURL: server.URL}
	if err := installTo(context.Background(), cfg, info, exe, "0.7.0"); err == nil {
		t.Fatal("expected download timeout error")
	}
	data, err := os.ReadFile(exe)
	if err != nil || string(data) != "old-binary" {
		t.Fatalf("binary changed after timeout: %q err=%v", data, err)
	}
}

func TestLastGoodNotOverwrittenBeforeHealthyHeartbeat(t *testing.T) {
	cfg := &config.AgentConfig{DataDir: t.TempDir()}
	dir := t.TempDir()
	exe := filepath.Join(dir, "nebula-agent")
	if err := os.WriteFile(exe, []byte("good-v1"), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := markCurrentHealthyAt(cfg, "0.7.0", exe); err != nil {
		t.Fatal(err)
	}

	content := []byte("candidate-v2")
	info, _ := signedInfo(t, content, "0.8.0")
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		_, _ = w.Write(content)
	}))
	defer server.Close()
	info.DownloadURL = server.URL + "/agent"

	if err := installTo(context.Background(), cfg, info, exe, "0.7.0"); err != nil {
		t.Fatalf("install candidate: %v", err)
	}
	lastGood, err := os.ReadFile(exe + ".last-good")
	if err != nil || string(lastGood) != "good-v1" {
		t.Fatalf("last-good overwritten by unproven binary: %q err=%v", lastGood, err)
	}

	for attempt := 1; attempt <= 2; attempt++ {
		rolledBack, err := checkPendingStartupAt(cfg, exe)
		if err != nil || rolledBack {
			t.Fatalf("attempt %d: rolledBack=%v err=%v", attempt, rolledBack, err)
		}
	}
	rolledBack, err := checkPendingStartupAt(cfg, exe)
	if err != nil || !rolledBack {
		t.Fatalf("expected rollback on attempt %d: rolledBack=%v err=%v", maxPendingAttempts, rolledBack, err)
	}
	restored, err := os.ReadFile(exe)
	if err != nil || string(restored) != "good-v1" {
		t.Fatalf("restored binary=%q err=%v", restored, err)
	}
	state, err := readUpdateState(cfg, exe)
	if err != nil || state.PendingSHA256 != "" {
		t.Fatalf("pending state not cleared: %+v err=%v", state, err)
	}
}

func TestHealthyCandidateAdvancesLastGood(t *testing.T) {
	cfg := &config.AgentConfig{DataDir: t.TempDir()}
	dir := t.TempDir()
	exe := filepath.Join(dir, "nebula-agent")
	if err := os.WriteFile(exe, []byte("v1"), 0o755); err != nil {
		t.Fatal(err)
	}
	content := []byte("v2-binary")
	info, _ := signedInfo(t, content, "0.8.0")
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		_, _ = w.Write(content)
	}))
	defer server.Close()
	info.DownloadURL = server.URL + "/agent"

	if err := installTo(context.Background(), cfg, info, exe, "0.7.0"); err != nil {
		t.Fatal(err)
	}
	if err := markCurrentHealthyAt(cfg, "0.8.0", exe); err != nil {
		t.Fatal(err)
	}
	lastGood, err := os.ReadFile(exe + ".last-good")
	if err != nil || string(lastGood) != "v2-binary" {
		t.Fatalf("last-good did not advance after heartbeat: %q err=%v", lastGood, err)
	}
	rolledBack, err := checkPendingStartupAt(cfg, exe)
	if err != nil || rolledBack {
		t.Fatalf("healthy candidate should not be rolled back: %v %v", rolledBack, err)
	}
}
