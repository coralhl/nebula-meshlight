package main

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

func TestFetchLatestGUIRelease(t *testing.T) {
	assetName := guiAssetName()
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		payload := map[string]any{
			"tag_name":   "v0.8.2",
			"draft":      false,
			"prerelease": false,
			"assets": []map[string]string{
				{"name": assetName, "browser_download_url": "https://github.com/example/gui"},
				{"name": "manifest.json", "browser_download_url": "https://github.com/example/manifest"},
				{"name": "manifest.json.signature", "browser_download_url": "https://github.com/example/signature"},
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
	if info.Version != "0.8.2" || info.Tag != "v0.8.2" || info.AssetName != assetName {
		t.Fatalf("unexpected release info: %+v", info)
	}
	if info.AssetURL != "https://github.com/example/gui" {
		t.Fatalf("unexpected asset URL: %+v", info)
	}
	if info.ManifestURL != "https://github.com/example/manifest" ||
		info.SignatureURL != "https://github.com/example/signature" {
		t.Fatalf("unexpected manifest URLs: %+v", info)
	}
}

func TestFetchLatestGUIReleaseMissingSignedManifest(t *testing.T) {
	assetName := guiAssetName()
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		payload := map[string]any{
			"tag_name": "v0.8.2",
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

	if _, err := fetchLatestGUIRelease(); err == nil || !strings.Contains(err.Error(), "нет подписанного GUI-артефакта") {
		t.Fatalf("expected missing signed manifest error, got %v", err)
	}
}

func TestFetchLatestGUIReleaseRejectsPrerelease(t *testing.T) {
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		_ = json.NewEncoder(w).Encode(map[string]any{
			"tag_name":   "v0.9.0",
			"prerelease": true,
		})
	}))
	defer server.Close()
	oldAPI := guiReleaseAPI
	guiReleaseAPI = server.URL
	defer func() { guiReleaseAPI = oldAPI }()

	if _, err := fetchLatestGUIRelease(); err == nil {
		t.Fatal("expected prerelease rejection")
	}
}

func TestCheckGUIAvailable(t *testing.T) {
	cases := []struct {
		current, latest string
		want            bool
	}{
		{"0.8.2", "0.8.3", true},
		{"0.8.2", "0.8.2", false},
		{"0.9.0", "0.8.2", false},
		{"v0.8.2", "v0.10.0", true},
		{"0.8.2", "", false},
	}
	for _, tc := range cases {
		if got := checkGUIAvailable(tc.current, tc.latest); got != tc.want {
			t.Fatalf("checkGUIAvailable(%q, %q) = %v, want %v", tc.current, tc.latest, got, tc.want)
		}
	}
}

func TestValidateGUIURL(t *testing.T) {
	allowed := []string{
		"https://github.com/coralhl/nebula-meshlight/releases/download/v0.8.2/file",
		"https://api.github.com/repos/coralhl/nebula-meshlight/releases/latest",
		"https://objects.githubusercontent.com/file",
		"https://release-assets.githubusercontent.com/file",
	}
	for _, raw := range allowed {
		if err := validateGUIURL(raw, raw); err != nil {
			t.Fatalf("validateGUIURL(%q) rejected: %v", raw, err)
		}
	}
	rejected := []string{
		"http://github.com/file",
		"https://example.com/file",
		"https://github.com.evil.example/file",
		"not a url",
	}
	for _, raw := range rejected {
		if err := validateGUIURL(raw, raw); err == nil {
			t.Fatalf("validateGUIURL(%q) accepted", raw)
		}
	}
}
