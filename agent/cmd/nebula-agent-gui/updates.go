package main

import (
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"runtime"
	"strings"
	"time"

	"nebula-meshlight/agent/internal/selfupdate"
)

var guiReleaseAPI = "https://api.github.com/repos/coralhl/nebula-meshlight/releases/latest"

var guiHTTPClient = &http.Client{Timeout: 30 * time.Second}

var guiVerifyManifest = selfupdate.VerifyGUIManifest

const (
	maxGUIManifestBytes    = 1 << 20
	maxGUISignatureBytes   = 16 << 10
	guiUpdateCheckInterval = 10 * time.Minute
)

type guiReleaseInfo struct {
	Version      string
	Tag          string
	AssetName    string
	AssetURL     string
	ManifestURL  string
	SignatureURL string
}

type verifiedGUIUpdate struct {
	info      guiReleaseInfo
	Manifest  []byte
	Signature []byte
	Artifact  selfupdate.Artifact
}

func guiAssetName() string {
	return selfupdate.GUIArtifactFilename(runtime.GOOS, runtime.GOARCH)
}

func validateGUIURL(raw, hostHint string) error {
	parsed, err := url.Parse(raw)
	if err != nil || parsed.Scheme != "https" || parsed.Host == "" {
		return fmt.Errorf("некорректный URL обновления")
	}
	host := strings.ToLower(parsed.Hostname())
	allowed := host == "github.com" || host == "api.github.com" ||
		host == "objects.githubusercontent.com" || host == "release-assets.githubusercontent.com" ||
		strings.HasSuffix(host, ".githubusercontent.com")
	if !allowed {
		return fmt.Errorf("недопустимый хост URL обновления: %s", hostHint)
	}
	return nil
}

func guiHTTPGet(raw string, maxBytes int64, label string, hostHint string) ([]byte, error) {
	if err := validateGUIURL(raw, hostHint); err != nil {
		return nil, err
	}
	req, err := http.NewRequest(http.MethodGet, raw, nil)
	if err != nil {
		return nil, err
	}
	req.Header.Set("User-Agent", "nebula-meshlight-gui")
	client := *guiHTTPClient
	client.CheckRedirect = func(req *http.Request, via []*http.Request) error {
		if len(via) >= 5 {
			return fmt.Errorf("слишком много редиректов при загрузке %s", label)
		}
		return validateGUIURL(req.URL.String(), "редирект")
	}
	resp, err := client.Do(req)
	if err != nil {
		return nil, fmt.Errorf("загрузка %s: %w", label, err)
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		return nil, fmt.Errorf("загрузка %s: HTTP %d", label, resp.StatusCode)
	}
	data, err := io.ReadAll(io.LimitReader(resp.Body, maxBytes+1))
	if err != nil {
		return nil, fmt.Errorf("загрузка %s: %w", label, err)
	}
	if int64(len(data)) > maxBytes {
		return nil, fmt.Errorf("файл %s слишком большой", label)
	}
	return data, nil
}

func fetchLatestGUIRelease() (guiReleaseInfo, error) {
	req, err := http.NewRequest(http.MethodGet, guiReleaseAPI, nil)
	if err != nil {
		return guiReleaseInfo{}, err
	}
	req.Header.Set("Accept", "application/vnd.github+json")
	req.Header.Set("User-Agent", "nebula-meshlight-gui")
	resp, err := guiHTTPClient.Do(req)
	if err != nil {
		return guiReleaseInfo{}, err
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		return guiReleaseInfo{}, fmt.Errorf("GitHub API HTTP %d", resp.StatusCode)
	}
	var payload struct {
		TagName    string `json:"tag_name"`
		Draft      bool   `json:"draft"`
		Prerelease bool   `json:"prerelease"`
		Assets     []struct {
			Name string `json:"name"`
			URL  string `json:"browser_download_url"`
		} `json:"assets"`
	}
	if err := json.NewDecoder(resp.Body).Decode(&payload); err != nil {
		return guiReleaseInfo{}, err
	}
	if payload.Draft || payload.Prerelease {
		return guiReleaseInfo{}, fmt.Errorf("последний релиз не является стабильным")
	}
	tag := strings.TrimSpace(payload.TagName)
	version := strings.TrimPrefix(strings.TrimPrefix(tag, "v"), "V")
	if tag == "" || version == "" {
		return guiReleaseInfo{}, fmt.Errorf("не удалось определить версию релиза")
	}
	assetName := guiAssetName()
	urls := map[string]string{}
	for _, asset := range payload.Assets {
		urls[asset.Name] = asset.URL
	}
	assetURL := urls[assetName]
	manifestURL := urls["manifest.json"]
	signatureURL := urls["manifest.json.signature"]
	if assetURL == "" || manifestURL == "" || signatureURL == "" {
		return guiReleaseInfo{}, fmt.Errorf(
			"в релизе %s нет подписанного GUI-артефакта для %s/%s",
			tag, runtime.GOOS, runtime.GOARCH,
		)
	}
	return guiReleaseInfo{
		Version:      version,
		Tag:          tag,
		AssetName:    assetName,
		AssetURL:     assetURL,
		ManifestURL:  manifestURL,
		SignatureURL: signatureURL,
	}, nil
}

func verifyGUIRelease(info guiReleaseInfo) (*verifiedGUIUpdate, error) {
	manifestRaw, err := guiHTTPGet(info.ManifestURL, maxGUIManifestBytes, "manifest.json", "GitHub")
	if err != nil {
		return nil, err
	}
	signatureRaw, err := guiHTTPGet(info.SignatureURL, maxGUISignatureBytes, "manifest.json.signature", "GitHub")
	if err != nil {
		return nil, err
	}
	verified, err := guiVerifyManifest(
		string(manifestRaw), strings.TrimSpace(string(signatureRaw)),
		info.Version, runtime.GOOS, runtime.GOARCH,
	)
	if err != nil {
		return nil, fmt.Errorf("подпись или манифест релиза не прошли проверку: %w", err)
	}
	return &verifiedGUIUpdate{
		info:      info,
		Manifest:  verified.Raw,
		Signature: verified.Signature,
		Artifact:  verified.Artifact,
	}, nil
}

func checkGUIAvailable(currentVersion, latestVersion string) bool {
	return strings.TrimSpace(latestVersion) != "" &&
		compareVersions(latestVersion, currentVersion) > 0
}
