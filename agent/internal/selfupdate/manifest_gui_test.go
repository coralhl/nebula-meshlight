package selfupdate

import (
	"crypto/ed25519"
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"strings"
	"testing"
)

func signedGUIManifest(
	t *testing.T, schema int, version string, guiContent map[string]string,
) (raw []byte, signature, publicKey string) {
	t.Helper()
	pub, priv, err := ed25519.GenerateKey(nil)
	if err != nil {
		t.Fatal(err)
	}
	agentSum := sha256.Sum256([]byte("agent-binary"))
	manifest := Manifest{
		Schema:  schema,
		Version: version,
		Artifacts: []Artifact{{
			OS: "linux", Arch: "amd64", Filename: "nebula-agent-linux-amd64",
			SHA256: hex.EncodeToString(agentSum[:]), Size: 12,
		}},
	}
	for platform, content := range guiContent {
		parts := strings.Split(platform, "/")
		sum := sha256.Sum256([]byte(content))
		manifest.GUIArtifacts = append(manifest.GUIArtifacts, Artifact{
			OS: parts[0], Arch: parts[1],
			Filename: GUIArtifactFilename(parts[0], parts[1]),
			SHA256:   hex.EncodeToString(sum[:]),
			Size:     int64(len(content)),
		})
	}
	raw, err = json.Marshal(manifest)
	if err != nil {
		t.Fatal(err)
	}
	signature = base64.StdEncoding.EncodeToString(ed25519.Sign(priv, raw))
	publicKey = base64.StdEncoding.EncodeToString(pub)
	return raw, signature, publicKey
}

func TestVerifyGUIManifest(t *testing.T) {
	raw, signature, publicKey := signedGUIManifest(t, ManifestSchemaWithGUI, "0.8.2", map[string]string{
		"linux/amd64":   "linux-gui",
		"windows/amd64": "windows-gui",
	})
	verified, err := VerifyGUIManifestWithKey(string(raw), signature, "0.8.2", "linux", "amd64", publicKey)
	if err != nil {
		t.Fatalf("verify GUI manifest: %v", err)
	}
	if verified.Artifact.Filename != "nebula-agent-gui-linux-amd64" {
		t.Fatalf("unexpected artifact: %+v", verified.Artifact)
	}
	if string(verified.Raw) != string(raw) {
		t.Fatal("raw manifest was not preserved")
	}
	if _, err := VerifyGUIManifestWithKey(string(raw), signature, "0.8.2", "windows", "amd64", publicKey); err != nil {
		t.Fatalf("verify windows GUI manifest: %v", err)
	}
	if _, err := VerifyGUIManifestWithKey(string(raw), signature, "0.9.0", "linux", "amd64", publicKey); err == nil {
		t.Fatal("expected version mismatch error")
	}
	if _, err := VerifyGUIManifestWithKey(string(raw), signature, "0.8.2", "linux", "arm64", publicKey); err == nil {
		t.Fatal("expected missing platform error")
	}
}

func TestVerifyGUIManifestRejectsMissingOrBadSignature(t *testing.T) {
	raw, signature, publicKey := signedGUIManifest(t, ManifestSchemaWithGUI, "0.8.2", map[string]string{
		"linux/amd64": "linux-gui",
	})
	if _, err := VerifyGUIManifestWithKey(string(raw), "", "0.8.2", "linux", "amd64", publicKey); err == nil {
		t.Fatal("expected unsigned manifest error")
	}
	if _, err := VerifyGUIManifestWithKey(string(raw)+" ", signature, "0.8.2", "linux", "amd64", publicKey); err == nil {
		t.Fatal("expected signature mismatch error")
	}
	tampered := strings.Replace(string(raw), "linux-gui", "other", 1)
	if tampered == string(raw) {
		// Manifest stores hashes, so alter a hash hex character instead.
		tampered = strings.Replace(string(raw), `"size":9`, `"size":8`, 1)
	}
	if _, err := VerifyGUIManifestWithKey(tampered, signature, "0.8.2", "linux", "amd64", publicKey); err == nil {
		t.Fatal("expected tampered manifest rejection")
	}
	// The production entry point uses the embedded key, not a key supplied by the caller.
	if _, err := VerifyGUIManifest(string(raw), signature, "0.8.2", "linux", "amd64"); err == nil {
		t.Fatal("expected verification failure with embedded public key")
	}
}

func TestVerifyGUIManifestRequiresSchema2AndGUIArtifacts(t *testing.T) {
	raw, signature, publicKey := signedGUIManifest(t, ManifestSchema, "0.8.2", map[string]string{
		"linux/amd64": "linux-gui",
	})
	if _, err := VerifyGUIManifestWithKey(string(raw), signature, "0.8.2", "linux", "amd64", publicKey); err == nil {
		t.Fatal("expected schema 1 with GUI artifact to be rejected by GUI verifier")
	}
	raw, signature, publicKey = signedGUIManifest(t, ManifestSchemaWithGUI, "0.8.2", nil)
	if _, err := VerifyGUIManifestWithKey(string(raw), signature, "0.8.2", "linux", "amd64", publicKey); err == nil {
		t.Fatal("expected schema 2 without GUI artifacts to be rejected")
	}
}

func TestVerifyGUIManifestRejectsUnexpectedFilename(t *testing.T) {
	raw, signature, publicKey := signedGUIManifest(t, ManifestSchemaWithGUI, "0.8.2", map[string]string{
		"linux/amd64": "linux-gui",
	})
	bad := strings.Replace(string(raw), "nebula-agent-gui-linux-amd64", "evil-name", 1)
	pub, priv, err := ed25519.GenerateKey(nil)
	if err != nil {
		t.Fatal(err)
	}
	// Re-sign the malformed manifest to prove filename validation is independent of trust.
	badSig := base64.StdEncoding.EncodeToString(ed25519.Sign(priv, []byte(bad)))
	badPub := base64.StdEncoding.EncodeToString(pub)
	if _, err := VerifyGUIManifestWithKey(bad, badSig, "0.8.2", "linux", "amd64", badPub); err == nil {
		t.Fatal("expected unexpected GUI filename rejection")
	}
	_ = signature
	_ = publicKey
}
