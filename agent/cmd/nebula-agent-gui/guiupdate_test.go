package main

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

func TestParseChecksum(t *testing.T) {
	sum := strings.Repeat("a", 64)
	text := sum + "  nebula-agent-gui-linux-amd64\n" + strings.Repeat("b", 64) + " *other\n"
	got, err := parseChecksum(text, "nebula-agent-gui-linux-amd64")
	if err != nil || got != sum {
		t.Fatalf("parseChecksum = %q, %v", got, err)
	}
	if _, err := parseChecksum(text, "missing-file"); err == nil {
		t.Fatal("expected missing checksum error")
	}
	if _, err := parseChecksum("short  file", "file"); err == nil {
		t.Fatal("expected invalid checksum length error")
	}
}

func TestFetchLatestGUIRelease(t *testing.T) {
	assetName := guiAssetName()
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		payload := map[string]any{
			"tag_name":   "v0.8.1",
			"draft":      false,
			"prerelease": false,
			"assets": []map[string]string{
				{"name": assetName, "browser_download_url": "https://github.com/example/gui"},
				{"name": "sha256sums.txt", "browser_download_url": "https://github.com/example/sums"},
			},
		}
		_ = json.NewEncoder(w).Encode(payload)
	}))
	defer server.Close()
	oldAPI := guiReleaseAPI
	guiReleaseAPI = server.URL
	defer func() { guiReleaseAPI = oldAPI }()

	info, err := fetchLatestGUIRelease()
	if err != nil {
		t.Fatalf("fetchLatestGUIRelease error: %v", err)
	}
	if info.Version != "0.8.1" || info.Tag != "v0.8.1" || info.AssetName != assetName {
		t.Fatalf("unexpected release info: %+v", info)
	}
	if info.AssetURL != "https://github.com/example/gui" || info.ChecksumsURL != "https://github.com/example/sums" {
		t.Fatalf("unexpected asset URLs: %+v", info)
	}
}

func TestFetchLatestGUIReleaseMissingPlatformAsset(t *testing.T) {
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		payload := map[string]any{
			"tag_name": "v0.8.1",
			"assets": []map[string]string{
				{"name": "sha256sums.txt", "browser_download_url": "https://github.com/example/sums"},
			},
		}
		_ = json.NewEncoder(w).Encode(payload)
	}))
	defer server.Close()
	oldAPI := guiReleaseAPI
	guiReleaseAPI = server.URL
	defer func() { guiReleaseAPI = oldAPI }()

	if _, err := fetchLatestGUIRelease(); err == nil || !strings.Contains(err.Error(), "нет GUI-сборки") {
		t.Fatalf("expected missing platform asset error, got %v", err)
	}
}
