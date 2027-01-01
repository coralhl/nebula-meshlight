package main

import (
	"os"
	"path/filepath"
	"strings"
	"testing"

	"nebula-meshlight/agent/internal/config"
	"nebula-meshlight/agent/internal/statusfile"
)

func TestApplyAgentConfigPatchAndMeta(t *testing.T) {
	t.Setenv("XDG_CONFIG_HOME", t.TempDir())
	dataDir := t.TempDir()
	base := &config.AgentConfig{
		ManagementURL: "https://old.example:8300",
		Token:         "old-token",
		Name:          "old-peer",
		DataDir:       dataDir,
		ConfigDir:     t.TempDir(),
		LogLevel:      "info",
	}
	if err := config.Save(base); err != nil {
		t.Fatalf("save base config: %v", err)
	}
	metaPath := guiMetaPath()
	newURL := "https://control.example:8300"
	newName := "new-peer"
	newLevel := "debug"
	newToken := "nbat_new_token"
	patch := agentConfigPatch{
		DataDir:       dataDir,
		MetaPath:      metaPath,
		ManagementURL: &newURL,
		Name:          &newName,
		LogLevel:      &newLevel,
		Token:         &newToken,
	}
	if err := applyAgentConfigPatch(patch); err != nil {
		t.Fatalf("apply patch: %v", err)
	}
	cfg, err := config.Load(dataDir)
	if err != nil {
		t.Fatalf("reload config: %v", err)
	}
	if cfg.ManagementURL != newURL || cfg.Name != newName || cfg.LogLevel != newLevel || cfg.Token != newToken {
		t.Fatalf("unexpected config after patch: %+v", cfg)
	}
	meta := loadAgentConfigMeta()
	if meta.ManagementURL != newURL || meta.Name != newName || meta.LogLevel != newLevel || !meta.TokenConfigured {
		t.Fatalf("unexpected meta: %+v", meta)
	}
	info, err := os.Stat(metaPath)
	if err != nil {
		t.Fatal(err)
	}
	if info.Mode().Perm()&0o044 == 0 {
		t.Fatalf("meta file is not readable by user: %v", info.Mode().Perm())
	}
	if _, err := os.Stat(filepath.Join(dataDir, "agent.json")); err != nil {
		t.Fatal(err)
	}
}

func TestConnectionTabShowsSavedTokensAndKeepsSavingAvailable(t *testing.T) {
	t.Setenv("XDG_CONFIG_HOME", t.TempDir())
	g := &gui{
		dataDir: t.TempDir(),
		cfg: &config.AgentConfig{
			ManagementURL: "https://control.example:8300",
			Name:          "peer-1",
			LogLevel:      "debug",
			Token:         "nbat_saved",
		},
	}
	tab := newConnectionTab()
	tab.updateConfig(g)
	if tab.mgmtEntry.Text != "https://control.example:8300" {
		t.Fatalf("management URL not populated: %q", tab.mgmtEntry.Text)
	}
	if tab.agentTokenEntry.Text != "nbat_saved" {
		t.Fatalf("saved agent token not populated")
	}
	if tab.agentStatus.Text != "настроен" {
		t.Fatalf("unexpected agent token status: %q", tab.agentStatus.Text)
	}
	if !tab.saveAgentBtn.enabled || !tab.saveConnBtn.enabled {
		t.Fatal("save buttons must stay enabled")
	}
}

func TestConnectionTabRestrictedConfigMarksAccessError(t *testing.T) {
	t.Setenv("XDG_CONFIG_HOME", t.TempDir())
	g := &gui{
		dataDir:   t.TempDir(),
		configErr: os.ErrPermission,
		configMeta: agentConfigMeta{
			ManagementURL:   "https://control.example:8300",
			Name:            "peer-from-status",
			LogLevel:        "warn",
			TokenConfigured: true,
		},
	}
	tab := newConnectionTab()
	tab.updateConfig(g)
	if tab.mgmtEntry.Text != g.configMeta.ManagementURL || tab.nameEntry.Text != g.configMeta.Name {
		t.Fatalf("saved settings fallback not populated: %q %q", tab.mgmtEntry.Text, tab.nameEntry.Text)
	}
	if tab.agentTokenEntry.Text != savedTokenMask {
		t.Fatalf("saved agent token mask not shown: %q", tab.agentTokenEntry.Text)
	}
	if tab.agentStatus.Text != "настроен" {
		t.Fatalf("agent token status = %q", tab.agentStatus.Text)
	}
	if tab.saveAgentBtn == nil || !tab.saveAgentBtn.enabled {
		t.Fatal("token save button should be enabled")
	}
	if !strings.Contains(tab.configPath.Text, "pkexec") {
		t.Fatalf("config path hint missing: %q", tab.configPath.Text)
	}
}

func TestMergeMetaInfersSavedTokenFromOldAgentStatus(t *testing.T) {
	var meta agentConfigMeta
	snapshot := &statusfile.Status{
		ManagementURL: "https://control.example:8300",
		PeerName:      "hpha",
		NetworkID:     7,
		PeerID:        12,
		Status:        "ok",
	}
	if !mergeMetaFromStatus(&meta, snapshot) {
		t.Fatal("expected inferred meta change")
	}
	if !meta.TokenConfigured || meta.ManagementURL != snapshot.ManagementURL || meta.Name != "hpha" {
		t.Fatalf("unexpected inferred meta: %+v", meta)
	}
}

func TestMergeMetaFromStatusFallback(t *testing.T) {
	var meta agentConfigMeta
	snapshot := &statusfile.Status{
		ManagementURL:   "https://status.example:8300",
		PeerName:        "peer-from-status",
		LogLevel:        "warn",
		TokenConfigured: true,
	}
	if !mergeMetaFromStatus(&meta, snapshot) {
		t.Fatal("expected meta change")
	}
	if meta.ManagementURL != snapshot.ManagementURL ||
		meta.Name != snapshot.PeerName ||
		meta.LogLevel != snapshot.LogLevel ||
		!meta.TokenConfigured {
		t.Fatalf("unexpected merged meta: %+v", meta)
	}
	if mergeMetaFromStatus(&meta, snapshot) {
		t.Fatal("expected no change on second merge")
	}
}
