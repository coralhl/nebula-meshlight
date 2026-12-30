package selfupdate

import (
	"crypto/ed25519"
	"encoding/base64"
	"encoding/json"
	"errors"
	"fmt"
	"path"
	"regexp"
	"runtime"
	"strings"

	"nebula-meshlight/agent/internal/api"
)

const ManifestSchema = 1

// DefaultReleasePublicKey is the Ed25519 public key used to verify signed
// release manifests. It can be overridden at build time with
// -ldflags "-X nebula-meshlight/agent/internal/selfupdate.releasePublicKeyBase64=...".
const DefaultReleasePublicKey = "HbRVDlVZ2B9OCmNHy6tX8+QI8KR9787QUmgpoL7cEIE="

var releasePublicKeyBase64 = DefaultReleasePublicKey

var (
	manifestVersionRE = regexp.MustCompile(`^[0-9]+\.[0-9]+\.[0-9]+(?:[-+][0-9A-Za-z.-]+)?$`)
	manifestSHA256RE  = regexp.MustCompile(`^[0-9a-f]{64}$`)
	manifestFileRE    = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$`)
)

// Artifact describes one platform binary in a signed release manifest.
type Artifact struct {
	OS       string `json:"os"`
	Arch     string `json:"arch"`
	Filename string `json:"filename"`
	SHA256   string `json:"sha256"`
	Size     int64  `json:"size"`
}

// Manifest is the signed release manifest.
type Manifest struct {
	Schema      int        `json:"schema"`
	Version     string     `json:"version"`
	PublishedAt string     `json:"published_at,omitempty"`
	Artifacts   []Artifact `json:"artifacts"`
}

// VerifiedUpdate is a manifest whose signature and matching platform artifact
// were validated.
type VerifiedUpdate struct {
	Manifest  Manifest
	Artifact  Artifact
	Raw       []byte
	Signature []byte
}

// VerifyUpdate checks the Ed25519 signature over the exact manifest bytes and
// selects the artifact for the current (or supplied) platform.
func VerifyUpdate(info *api.AgentUpdateInfo, goos, goarch string) (*VerifiedUpdate, error) {
	if info == nil {
		return nil, errors.New("update info is missing")
	}
	rawText := info.Manifest
	signatureText := strings.TrimSpace(info.ManifestSignature)
	if strings.TrimSpace(rawText) == "" || signatureText == "" {
		return nil, errors.New("update is not signed: release manifest or signature is missing")
	}
	signature, err := base64.StdEncoding.DecodeString(signatureText)
	if err != nil || len(signature) != ed25519.SignatureSize {
		return nil, errors.New("release manifest signature is malformed")
	}
	publicBytes, err := base64.StdEncoding.DecodeString(strings.TrimSpace(releasePublicKeyBase64))
	if err != nil || len(publicBytes) != ed25519.PublicKeySize {
		return nil, errors.New("embedded release public key is invalid")
	}
	raw := []byte(rawText)
	if !ed25519.Verify(ed25519.PublicKey(publicBytes), raw, signature) {
		return nil, errors.New("release manifest signature verification failed")
	}
	var manifest Manifest
	if err := json.Unmarshal(raw, &manifest); err != nil {
		return nil, fmt.Errorf("release manifest is not valid JSON: %w", err)
	}
	if manifest.Schema != ManifestSchema {
		return nil, fmt.Errorf("unsupported release manifest schema %d", manifest.Schema)
	}
	if !manifestVersionRE.MatchString(manifest.Version) {
		return nil, fmt.Errorf("invalid release manifest version %q", manifest.Version)
	}
	if info.Version != "" && info.Version != manifest.Version {
		return nil, fmt.Errorf("update version %q does not match manifest version %q", info.Version, manifest.Version)
	}
	if len(manifest.Artifacts) == 0 {
		return nil, errors.New("release manifest has no artifacts")
	}
	if goos == "" {
		goos = runtime.GOOS
	}
	if goarch == "" {
		goarch = runtime.GOARCH
	}
	var chosen *Artifact
	seen := map[string]bool{}
	for index := range manifest.Artifacts {
		artifact := manifest.Artifacts[index]
		if !manifestFileRE.MatchString(artifact.Filename) || path.Base(artifact.Filename) != artifact.Filename {
			return nil, fmt.Errorf("invalid artifact filename %q", artifact.Filename)
		}
		if !manifestSHA256RE.MatchString(artifact.SHA256) {
			return nil, fmt.Errorf("invalid sha256 for artifact %s", artifact.Filename)
		}
		if artifact.Size <= 0 {
			return nil, fmt.Errorf("invalid size for artifact %s", artifact.Filename)
		}
		key := artifact.OS + "/" + artifact.Arch
		if seen[key] {
			return nil, fmt.Errorf("duplicate artifact for platform %s", key)
		}
		seen[key] = true
		if artifact.OS == goos && artifact.Arch == goarch {
			copy := artifact
			chosen = &copy
		}
	}
	if chosen == nil {
		return nil, fmt.Errorf("release %s has no artifact for %s/%s", manifest.Version, goos, goarch)
	}
	if info.SHA256 != "" && !strings.EqualFold(info.SHA256, chosen.SHA256) {
		return nil, errors.New("update sha256 does not match signed manifest")
	}
	if info.Size > 0 && info.Size != chosen.Size {
		return nil, errors.New("update size does not match signed manifest")
	}
	return &VerifiedUpdate{
		Manifest:  manifest,
		Artifact:  *chosen,
		Raw:       raw,
		Signature: signature,
	}, nil
}
