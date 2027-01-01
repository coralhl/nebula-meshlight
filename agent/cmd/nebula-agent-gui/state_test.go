package main

import (
	"fmt"
	"image/color"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"fyne.io/fyne/v2"
	"fyne.io/fyne/v2/canvas"
	fynetheme "fyne.io/fyne/v2/theme"

	"nebula-meshlight/agent/internal/statusfile"
)

func TestLogLineLocalizedToCurrentTimezone(t *testing.T) {
	oldLocal := time.Local
	time.Local = time.FixedZone("TEST", 3*3600)
	defer func() { time.Local = oldLocal }()
	line := `time=2027-01-01T10:14:36Z level=INFO msg="agent started"`
	got := localizeLogLine(line)
	want := `time=2027-01-01T13:14:36+03:00 level=INFO msg="agent started"`
	if got != want {
		t.Fatalf("localizeLogLine = %q, want %q", got, want)
	}
	if unchanged := localizeLogLine("plain line"); unchanged != "plain line" {
		t.Fatalf("plain line changed: %q", unchanged)
	}
}

func TestTabRootsKeepFixedSizeAndLogWrapsTopAligned(t *testing.T) {
	tabs := []struct {
		name string
		root *fyne.Container
	}{
		{"overview", newOverviewTab().container},
		{"logs", newLogsTab().container},
		{"connection", newConnectionTab().container},
	}
	for _, tab := range tabs {
		if got := tab.root.MinSize(); got != fyne.NewSize(640, 480) {
			t.Fatalf("%s root MinSize = %v, want 640x480", tab.name, got)
		}
	}
	logs := newLogsTab()
	logs.SetLogs([]string{strings.Repeat("x", 5000)}, "")
	if got := logs.container.MinSize(); got != fyne.NewSize(640, 480) {
		t.Fatalf("logs root MinSize after long line = %v", got)
	}
	if strings.Contains(logs.block.Text(), "\n") && logs.block.MinSize().Width <= 600 {
		t.Fatalf("long log line did not create horizontal scroll: %v", logs.block.MinSize())
	}
	if logs.block.MinSize().Height >= 302 {
		t.Fatalf("single log line should stay shorter than viewport: %v", logs.block.MinSize())
	}
}

func TestTextBlockHasSingleLineObjects(t *testing.T) {
	sample := "Первый абзац с довольно длинным текстом для проверки переноса по словам.\n\nВторой абзац."
	block := newTextBlock(sample, colText2, fontBody, false, false, 285)
	if block.MinSize().Width > 286 {
		t.Fatalf("wrapped block width = %v", block.MinSize().Width)
	}
	if block.MinSize().Height < 3*fontBody {
		t.Fatalf("wrapped block did not create multiple lines: %v", block.MinSize())
	}
	renderer := block.CreateRenderer()
	renderer.Refresh()
	objects := renderer.Objects()
	if len(objects) < 3 {
		t.Fatalf("expected multiple rendered lines, got %d", len(objects))
	}
	for _, obj := range objects {
		text, ok := obj.(*canvas.Text)
		if !ok {
			continue
		}
		if strings.ContainsAny(text.Text, "\n\r") {
			t.Fatalf("rendered line contains newline: %q", text.Text)
		}
	}
}

func TestApplyStatusInfoUsesAgentPublishedFields(t *testing.T) {
	g := &gui{}
	g.applyStatusInfo(&statusfile.Status{
		AgentVersion: "0.8.2",
		Hostname:     "hpha",
		Network: &statusfile.NetworkStatus{
			Name: "office", CIDR: "10.100.0.0/16", Online: 3, Total: 4,
		},
		Certificate: &statusfile.CertificateStatus{
			Status:      "active",
			Presence:    "active",
			ValidUntil:  "2027-12-30T14:17:49Z",
			CertRenewAt: "2027-08-30T22:17:49Z",
			LastSeen:    "2027-01-01T17:12:46Z",
		},
		Versions: &statusfile.VersionsStatus{
			NebulaInstalled:       "1.12.0",
			NebulaLatest:          "1.13.0",
			NebulaUpdateAvailable: true,
			AgentInstalled:        "0.8.2",
			AgentLatest:           "0.8.2",
			AgentUpdateAvailable:  false,
			PeerStatus:            "up_to_date",
		},
	})
	if g.networkInfo.Name != "office" || g.networkInfo.CIDR != "10.100.0.0/16" || g.networkInfo.Online != 3 || g.networkInfo.Total != 4 {
		t.Fatalf("unexpected network info: %+v", g.networkInfo)
	}
	if g.nmlDetails == nil || g.nmlDetails.ValidUntil != "2027-12-30T14:17:49Z" || g.nmlDetails.CertRenewAt != "2027-08-30T22:17:49Z" {
		t.Fatalf("unexpected certificate info: %+v", g.nmlDetails)
	}
	if g.nmlUpdates == nil || g.nmlUpdates.NebulaInstalled != "1.12.0" || !g.nmlUpdates.NebulaUpdateAvailable || !g.nebulaUpdateAvailable() {
		t.Fatalf("unexpected update info: %+v", g.nmlUpdates)
	}
}

func TestClearLegacyAPIToken(t *testing.T) {
	t.Setenv("XDG_CONFIG_HOME", t.TempDir())
	path := guiSettingsPath()
	if err := os.MkdirAll(filepath.Dir(path), 0o700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(path, []byte(`{"api_token":"nml_pat_legacy"}`), 0o600); err != nil {
		t.Fatal(err)
	}
	clearLegacyAPIToken()
	if _, err := os.Stat(path); !os.IsNotExist(err) {
		t.Fatalf("legacy token file should be removed: %v", err)
	}
}

func TestCompareVersions(t *testing.T) {
	cases := []struct {
		a, b string
		want int
	}{
		{"0.8.2", "0.8.2", 0},
		{"v0.8.2", "0.8.3", -1},
		{"0.10.0", "0.9.9", 1},
		{"1.12.0", "1.12.0", 0},
		{"0.8.2-1", "0.8.2", 0},
	}
	for _, tc := range cases {
		got := compareVersions(tc.a, tc.b)
		if (got < 0 && tc.want >= 0) || (got > 0 && tc.want <= 0) || (got == 0 && tc.want != 0) {
			t.Fatalf("compareVersions(%q, %q) = %d, want sign %d", tc.a, tc.b, got, tc.want)
		}
	}
}

func TestPluralUpdates(t *testing.T) {
	cases := map[int]string{
		1:  "Доступно 1 обновление",
		2:  "Доступно 2 обновления",
		5:  "Доступно 5 обновлений",
		11: "Доступно 11 обновлений",
		21: "Доступно 21 обновление",
		24: "Доступно 24 обновления",
	}
	for n, want := range cases {
		if got := pluralUpdates(n); got != want {
			t.Fatalf("pluralUpdates(%d) = %q, want %q", n, got, want)
		}
	}
}

func TestFormatAgentError(t *testing.T) {
	if got := formatAgentError("ok", ""); got != "—" {
		t.Fatalf("ok status = %q", got)
	}
	if got := formatAgentError("degraded", "dns failed"); got != "degraded: dns failed" {
		t.Fatalf("degraded status = %q", got)
	}
	if got := formatAgentError("", "boom"); got != "boom" {
		t.Fatalf("only error = %q", got)
	}
}

func TestShortStateHash(t *testing.T) {
	hash := "sha256:" + strings.Repeat("a", 64)
	got := shortStateHash(hash)
	if got != strings.Repeat("a", 8)+"…"+strings.Repeat("a", 4) {
		t.Fatalf("shortStateHash = %q", got)
	}
}

func TestServiceStateMappingAndButtons(t *testing.T) {
	systemd := map[string]string{
		"active":       phaseRunning,
		"inactive":     phaseStopped,
		"dead":         phaseStopped,
		"failed":       phaseFailed,
		"activating":   phaseStarting,
		"deactivating": phaseStopping,
		"":             phaseUnknown,
	}
	for raw, want := range systemd {
		if got := mapSystemdState(raw); got != want {
			t.Fatalf("mapSystemdState(%q) = %q, want %q", raw, got, want)
		}
	}
	windowsStates := map[string]string{
		"RUNNING":       phaseRunning,
		"STOPPED":       phaseStopped,
		"START_PENDING": phaseStarting,
		"STOP_PENDING":  phaseStopping,
		"PAUSED":        phaseStopped,
	}
	for raw, want := range windowsStates {
		if got := mapWindowsState(raw); got != want {
			t.Fatalf("mapWindowsState(%q) = %q, want %q", raw, got, want)
		}
	}
	stopped := &serviceState{Name: serviceNebula, Unit: "nebula.service", Phase: phaseStopped}
	if !serviceCanStart(stopped) || serviceCanStop(stopped) || !serviceCanRestart(stopped) {
		t.Fatalf("unexpected stopped capabilities: start=%v stop=%v restart=%v",
			serviceCanStart(stopped), serviceCanStop(stopped), serviceCanRestart(stopped))
	}
	running := &serviceState{Name: serviceAgent, Unit: "nebula-agent.service", Phase: phaseRunning}
	if serviceCanStart(running) || !serviceCanStop(running) || !serviceCanRestart(running) {
		t.Fatalf("unexpected running capabilities: start=%v stop=%v restart=%v",
			serviceCanStart(running), serviceCanStop(running), serviceCanRestart(running))
	}
	busy := &serviceState{Name: serviceAgent, Busy: true, Phase: phaseRunning}
	if serviceCanStart(busy) || serviceCanStop(busy) || serviceCanRestart(busy) {
		t.Fatal("busy service must disable all controls")
	}
	direct := &serviceState{Name: serviceNebula, Phase: phaseDirect}
	if serviceCanStart(direct) || serviceCanStop(direct) || serviceCanRestart(direct) {
		t.Fatal("direct mode must disable service actions")
	}
	label, col := serviceStatusText(phaseRunning)
	if label != "активен" || col != color.Color(colOk) {
		t.Fatalf("running status = %q, %v", label, col)
	}
}

func TestThemeTokensMatchMock(t *testing.T) {
	if fontHeading != 13 || fontBody != 11.5 {
		t.Fatalf("unexpected font sizes: heading=%v body=%v", fontHeading, fontBody)
	}
	th := &nebulaTheme{}
	checks := map[fyne.ThemeColorName]color.Color{
		fynetheme.ColorNameBackground: colBg,
		fynetheme.ColorNamePrimary:    colAccent,
		fynetheme.ColorNameSuccess:    colOk,
		fynetheme.ColorNameWarning:    colWarn,
		fynetheme.ColorNameError:      colError,
	}
	for name, want := range checks {
		if got := th.Color(name, fynetheme.VariantDark); got != want {
			t.Fatalf("theme color %s = %v, want %v", name, got, want)
		}
	}
	if got := th.Size(fynetheme.SizeNameText); got != fontBody {
		t.Fatalf("text size = %v", got)
	}
	if got := th.Size(fynetheme.SizeNameHeadingText); got != fontHeading {
		t.Fatalf("heading size = %v", got)
	}
	if got := th.Size(fynetheme.SizeNameInputRadius); got != 5 {
		t.Fatalf("input radius = %v", got)
	}
}

func TestOverviewLayoutMatchesMock(t *testing.T) {
	tab := newOverviewTab()
	findRect := func(x, y, w, h float32) bool {
		for _, obj := range tab.container.Objects {
			rect, ok := obj.(interface {
				Position() fyne.Position
				Size() fyne.Size
			})
			if !ok {
				continue
			}
			pos, size := rect.Position(), rect.Size()
			if pos.X == x && pos.Y == y && size.Width == w && size.Height == h {
				return true
			}
		}
		return false
	}
	for _, card := range [][4]float32{
		{10, 122, 305, 348},
		{325, 122, 305, 348},
		{20, 264, 285, 1},
		{335, 264, 285, 1},
	} {
		if !findRect(card[0], card[1], card[2], card[3]) {
			t.Fatalf("missing rectangle at %v", card)
		}
	}
	noticePos := tab.notice.Position()
	if noticePos.X != 335 || noticePos.Y != 378 {
		t.Fatalf("notice position = %v", noticePos)
	}
	if tab.notice.Size().Width != 285 {
		t.Fatalf("notice size = %v", tab.notice.Size())
	}
}

func TestWrapTextFitsCardWidth(t *testing.T) {
	for _, network := range []string{"office", "очень-длинное-имя-сети"} {
		text := "Enroll регистрирует новый peer в сети " + network +
			" по одноразовому setup key.\n\nНа целевом хосте будут установлены nebula,\nnebula-agent и systemd-юниты, выполнен enroll\nи запущена служба."
		wrapped := wrapText(text, 285, fontBody, false)
		for _, line := range strings.Split(wrapped, "\n") {
			if width := fyne.MeasureText(line, fontBody, fyne.TextStyle{}).Width; width > 285 {
				t.Fatalf("line %q is %v px wide (max 285)", line, width)
			}
		}
	}
	if got := fmt.Sprintf("%s", wrapText("", 285, fontBody, false)); got != "" {
		t.Fatalf("empty wrap = %q", got)
	}
}
