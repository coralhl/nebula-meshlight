package state

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"sort"
)

const AppliedFilesFile = "applied_files.json"

var ManagedFiles = []string{"config.yml", "ca.crt", "node.crt"}

// AppliedFiles is the manifest of files written by the last successful Apply.
type AppliedFiles struct {
	StateVersion  int               `json:"state_version"`
	StateHash     string            `json:"state_hash"`
	Files         map[string]string `json:"files"`
	NodeKeySHA256 string            `json:"node_key_sha256,omitempty"`
}

func AppliedFilesPath(dataDir string) string {
	return filepath.Join(dataDir, AppliedFilesFile)
}

func HashFile(path string) (string, error) {
	data, err := os.ReadFile(path)
	if err != nil {
		return "", err
	}
	sum := sha256.Sum256(data)
	return hex.EncodeToString(sum[:]), nil
}

func BuildAppliedFiles(
	configDir string, stateVersion int, stateHash string,
) (*AppliedFiles, error) {
	files := make(map[string]string, len(ManagedFiles))
	for _, name := range ManagedFiles {
		sum, err := HashFile(filepath.Join(configDir, name))
		if err != nil {
			return nil, fmt.Errorf("hash %s: %w", name, err)
		}
		files[name] = sum
	}
	keySum, err := HashFile(filepath.Join(configDir, "node.key"))
	if err != nil {
		return nil, fmt.Errorf("hash node.key: %w", err)
	}
	return &AppliedFiles{
		StateVersion:  stateVersion,
		StateHash:     stateHash,
		Files:         files,
		NodeKeySHA256: keySum,
	}, nil
}

func SaveAppliedFiles(dataDir string, manifest *AppliedFiles) error {
	if manifest == nil {
		return fmt.Errorf("nil applied files manifest")
	}
	if err := os.MkdirAll(dataDir, 0o700); err != nil {
		return err
	}
	data, err := json.MarshalIndent(manifest, "", "  ")
	if err != nil {
		return err
	}
	tmp, err := os.CreateTemp(dataDir, ".tmp-applied-*")
	if err != nil {
		return err
	}
	tmpName := tmp.Name()
	cleanup := true
	defer func() {
		if cleanup {
			_ = os.Remove(tmpName)
		}
	}()
	if _, err := tmp.Write(data); err != nil {
		_ = tmp.Close()
		return err
	}
	if err := tmp.Chmod(0o600); err != nil {
		_ = tmp.Close()
		return err
	}
	if err := tmp.Close(); err != nil {
		return err
	}
	if err := os.Rename(tmpName, AppliedFilesPath(dataDir)); err != nil {
		return err
	}
	cleanup = false
	return nil
}

func LoadAppliedFiles(dataDir string) (*AppliedFiles, error) {
	data, err := os.ReadFile(AppliedFilesPath(dataDir))
	if os.IsNotExist(err) {
		return nil, nil
	}
	if err != nil {
		return nil, err
	}
	var manifest AppliedFiles
	if err := json.Unmarshal(data, &manifest); err != nil {
		return nil, err
	}
	return &manifest, nil
}

func MissingManagedFiles(configDir string) []string {
	var missing []string
	for _, name := range append(append([]string{}, ManagedFiles...), "node.key") {
		if _, err := os.Stat(filepath.Join(configDir, name)); err != nil {
			missing = append(missing, name)
		}
	}
	sort.Strings(missing)
	return missing
}

func VerifyAppliedFiles(configDir string, manifest *AppliedFiles) []string {
	if manifest == nil {
		return nil
	}
	var drift []string
	for name, want := range manifest.Files {
		got, err := HashFile(filepath.Join(configDir, name))
		if err != nil || got != want {
			drift = append(drift, name)
		}
	}
	if manifest.NodeKeySHA256 != "" {
		got, err := HashFile(filepath.Join(configDir, "node.key"))
		if err != nil || got != manifest.NodeKeySHA256 {
			drift = append(drift, "node.key")
		}
	}
	sort.Strings(drift)
	return drift
}
