package main

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"runtime"
	"strings"
	"time"

	"fyne.io/fyne/v2"
	"fyne.io/fyne/v2/dialog"
)

var guiReleaseAPI = "https://api.github.com/repos/coralhl/nebula-meshlight/releases/latest"

const (
	guiReleaseTimeout       = 15 * time.Second
	guiAssetDownloadTimeout = 2 * time.Minute
	maxGUIAssetBytes        = 256 << 20
	guiUpdateCheckInterval  = 10 * time.Minute
)

type guiReleaseInfo struct {
	Version      string
	Tag          string
	AssetName    string
	AssetURL     string
	ChecksumsURL string
}

func guiAssetName() string {
	ext := ""
	if runtime.GOOS == "windows" {
		ext = ".exe"
	}
	return fmt.Sprintf("nebula-agent-gui-%s-%s%s", runtime.GOOS, runtime.GOARCH, ext)
}

func fetchLatestGUIRelease() (guiReleaseInfo, error) {
	req, err := http.NewRequest(http.MethodGet, guiReleaseAPI, nil)
	if err != nil {
		return guiReleaseInfo{}, err
	}
	req.Header.Set("Accept", "application/vnd.github+json")
	req.Header.Set("User-Agent", "nebula-meshlight-gui")
	client := &http.Client{Timeout: guiReleaseTimeout}
	resp, err := client.Do(req)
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
	var assetURL, checksumsURL string
	for _, asset := range payload.Assets {
		switch asset.Name {
		case assetName:
			assetURL = asset.URL
		case "sha256sums.txt":
			checksumsURL = asset.URL
		}
	}
	if assetURL == "" || checksumsURL == "" {
		return guiReleaseInfo{}, fmt.Errorf(
			"в релизе %s нет GUI-сборки для %s/%s", tag, runtime.GOOS, runtime.GOARCH,
		)
	}
	return guiReleaseInfo{
		Version:      version,
		Tag:          tag,
		AssetName:    assetName,
		AssetURL:     assetURL,
		ChecksumsURL: checksumsURL,
	}, nil
}

func (g *gui) maybeCheckGUIUpdate() {
	if g.guiUpdateChecking {
		return
	}
	if !g.lastGUICheck.IsZero() && time.Since(g.lastGUICheck) < guiUpdateCheckInterval {
		return
	}
	g.guiUpdateChecking = true
	g.lastGUICheck = time.Now()
	go func() {
		info, err := fetchLatestGUIRelease()
		fyne.Do(func() {
			g.guiUpdateChecking = false
			if err != nil {
				g.guiUpdateErr = err
				return
			}
			g.guiUpdateErr = nil
			g.latestGUI = &info
			g.applyUpdateInfo()
		})
	}()
}

func (g *gui) setGUIUpdateButton(available bool, version string) {
	if g.guiUpdateBtn == nil {
		return
	}
	if !available {
		g.guiUpdateBtn.Hide()
		g.guiUpdateBtn.Disable()
		return
	}
	g.guiUpdateBtn.SetText(fmt.Sprintf("Обновить GUI до %s", version))
	g.guiUpdateBtn.SetToolTip(fmt.Sprintf(
		"Скачать GUI %s с GitHub, проверить SHA-256 и перезапустить приложение", version,
	))
	g.guiUpdateBtn.Enable()
	g.guiUpdateBtn.Show()
}

func (g *gui) installGUIUpdate() {
	if g.latestGUI == nil || g.latestGUI.AssetURL == "" {
		return
	}
	info := *g.latestGUI
	if g.guiUpdateBtn != nil {
		g.guiUpdateBtn.Disable()
		g.guiUpdateBtn.SetText("Загрузка обновления...")
	}
	go func() {
		message, err := applyGUIUpdateFromRelease(info)
		fyne.Do(func() {
			if err != nil {
				if g.guiUpdateBtn != nil {
					g.guiUpdateBtn.Enable()
					g.applyUpdateInfo()
				}
				dialog.ShowError(fmt.Errorf("не удалось обновить GUI: %w", err), g.win)
				return
			}
			if message != "" {
				if g.guiUpdateBtn != nil {
					g.guiUpdateBtn.Disable()
				}
				dialog.ShowInformation("Обновление GUI", message, g.win)
				return
			}
			if err := restartGUIApplication(); err != nil {
				if g.guiUpdateBtn != nil {
					g.guiUpdateBtn.Enable()
					g.applyUpdateInfo()
				}
				dialog.ShowError(
					fmt.Errorf("GUI обновлён, но не удалось перезапустить: %w", err), g.win,
				)
			}
		})
	}()
}

func downloadGUIURL(url string) ([]byte, error) {
	if !strings.HasPrefix(url, "https://") {
		return nil, fmt.Errorf("ссылка на файл обновления должна использовать HTTPS")
	}
	req, err := http.NewRequest(http.MethodGet, url, nil)
	if err != nil {
		return nil, err
	}
	req.Header.Set("User-Agent", "nebula-meshlight-gui")
	client := &http.Client{Timeout: guiAssetDownloadTimeout}
	resp, err := client.Do(req)
	if err != nil {
		return nil, err
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		return nil, fmt.Errorf("загрузка %s: HTTP %d", url, resp.StatusCode)
	}
	data, err := io.ReadAll(io.LimitReader(resp.Body, maxGUIAssetBytes+1))
	if err != nil {
		return nil, err
	}
	if len(data) > maxGUIAssetBytes {
		return nil, fmt.Errorf("файл обновления слишком большой")
	}
	return data, nil
}

func parseChecksum(text, assetName string) (string, error) {
	for _, line := range strings.Split(text, "\n") {
		fields := strings.Fields(line)
		if len(fields) >= 2 && strings.TrimPrefix(fields[1], "*") == assetName {
			value := strings.ToLower(fields[0])
			if len(value) != 64 {
				return "", fmt.Errorf("некорректная контрольная сумма для %s", assetName)
			}
			return value, nil
		}
	}
	return "", fmt.Errorf("в sha256sums.txt нет файла %s", assetName)
}

func applyGUIUpdateFromRelease(info guiReleaseInfo) (string, error) {
	checksums, err := downloadGUIURL(info.ChecksumsURL)
	if err != nil {
		return "", fmt.Errorf("не удалось скачать sha256sums.txt: %w", err)
	}
	expected, err := parseChecksum(string(checksums), info.AssetName)
	if err != nil {
		return "", err
	}
	data, err := downloadGUIURL(info.AssetURL)
	if err != nil {
		return "", fmt.Errorf("не удалось скачать %s: %w", info.AssetName, err)
	}
	sum := sha256.Sum256(data)
	actual := hex.EncodeToString(sum[:])
	if !strings.EqualFold(actual, expected) {
		return "", fmt.Errorf("SHA-256 загруженного файла не совпадает с sha256sums.txt")
	}
	return installGUIUpdateBinary(data)
}
