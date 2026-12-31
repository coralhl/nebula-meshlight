package main

import (
	"context"
	_ "embed"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"image/color"
	"io"
	"net/http"
	"net/url"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"time"

	"fyne.io/fyne/v2"
	fyneapp "fyne.io/fyne/v2/app"
	"fyne.io/fyne/v2/canvas"
	"fyne.io/fyne/v2/container"
	"fyne.io/fyne/v2/dialog"
	"fyne.io/fyne/v2/driver/desktop"
	"fyne.io/fyne/v2/theme"
	"fyne.io/fyne/v2/widget"
	fynetooltip "github.com/dweymouth/fyne-tooltip"
	ttwidget "github.com/dweymouth/fyne-tooltip/widget"

	"nebula-meshlight/agent/internal/config"
	"nebula-meshlight/agent/internal/enroll"
	"nebula-meshlight/agent/internal/statusfile"
)

//go:embed icon.png
var iconPNG []byte

var version = "0.8.2"

const refreshInterval = 2 * time.Second

type gui struct {
	app          fyne.App
	win          fyne.Window
	desk         desktop.App
	dataDir      string
	configDir    string
	statusPath   string
	statusPinned bool
	cfg          *config.AgentConfig

	statusLabel    *widget.Label
	headerSubtitle *widget.Label
	versionLabel   *widget.Label
	platformLabel  *widget.Label
	presenceLabel  *widget.Label
	lastSeenLabel  *widget.Label
	certLabel      *widget.Label
	renewLabel     *widget.Label
	updateLabel    *widget.Label
	updateDetail   *widget.Label
	hostLabel      *widget.Label
	peerLabel      *widget.Label
	ipLabel        *widget.Label
	netLabel       *widget.Label
	urlLabel       *widget.Label
	modeLabel      *widget.Label
	stateLabel     *widget.Label
	updatedLabel   *widget.Label
	driftLabel     *widget.Label
	errorLabel     *widget.Label
	logsEntry      *widget.Entry

	mgmtEntry       *widget.Entry
	nameEntry       *widget.Entry
	levelSel        *widget.Select
	connInfo        *ttwidget.Label
	connStatus      *widget.Label
	saveBtn         *widget.Button
	agentTokenEntry *widget.Entry
	agentTokenState *widget.Label
	agentTokenBtn   *widget.Button

	lastSnapshot  *statusfile.Status
	apiToken      string
	peerFetching  bool
	lastPeerFetch time.Time
	nmlDetails    *nmlPeerDetails
	nmlUpdates    *nmlUpdateInfo
	nmlUpdateErr  error
	apiTokenEntry *widget.Entry
	apiTokenState *widget.Label

	guiUpdateBtn      *ttwidget.Button
	latestGUI         *guiReleaseInfo
	guiUpdateErr      error
	guiUpdateChecking bool
	lastGUICheck      time.Time

	serviceLabel     *widget.Label
	serviceState     string
	serviceErr       string
	serviceBusy      bool
	serviceChecking  bool
	lastServiceCheck time.Time
	toggleBtn        *ttwidget.Button

	enrollMgmt   *widget.Entry
	enrollKey    *widget.Entry
	enrollName   *widget.Entry
	enrollHost   *widget.Entry
	enrollMode   *widget.Select
	enrollStatus *widget.Label
	enrollBtn    *widget.Button

	lastTrayLabel string
}

func main() {
	dataDir := flag.String("data-dir", config.DefaultDataDir, "agent state directory")
	configDir := flag.String("config-dir", config.DefaultConfigDir, "nebula config directory")
	statusFlag := flag.String("status-file", "", "status JSON path (default: from agent config or platform default)")
	flag.Parse()

	g := &gui{
		dataDir:    *dataDir,
		configDir:  *configDir,
		statusPath: *statusFlag,
	}
	instance, err := acquireSingleInstance()
	if err != nil {
		if errors.Is(err, errAlreadyRunning) {
			fmt.Fprintln(os.Stderr, "nebula-agent-gui: already running")
			return
		}
		fmt.Fprintf(os.Stderr, "nebula-agent-gui: %v\n", err)
		os.Exit(1)
	}
	defer instance.Close()

	g.statusPinned = *statusFlag != ""
	g.apiToken = loadAPIToken()
	g.reloadConfig()
	g.buildUI()
	if activations := instance.Activations(); activations != nil {
		go func() {
			for range activations {
				fyne.Do(func() { g.showWindow() })
			}
		}()
	}
	g.refreshStatusSync()
	g.setupTray()
	g.win.ShowAndRun()
}

func (g *gui) reloadConfig() bool {
	cfg, err := config.Load(g.dataDir)
	if err != nil {
		g.cfg = nil
		if g.connStatus != nil {
			g.connStatus.SetText(fmt.Sprintf(
				"Не удалось прочитать %s: %v (для настройки подключения запустите GUI с правами администратора/root)",
				filepath.Join(g.dataDir, "agent.json"), err,
			))
		}
		if g.saveBtn != nil {
			g.saveBtn.Disable()
		}
		if g.agentTokenBtn != nil {
			g.agentTokenBtn.Disable()
		}
		if g.agentTokenState != nil {
			g.agentTokenState.SetText("Токен агента: agent.json недоступен")
		}
		if !g.statusPinned {
			g.statusPath = config.DefaultStatusFile
		}
		return false
	}
	g.cfg = cfg
	if !g.statusPinned {
		g.statusPath = cfg.StatusFile
	}
	if g.connInfo != nil {
		g.connInfo.SetText(fmt.Sprintf(
			"agent.json: %s\nКаталог данных: %s\nКаталог Nebula: %s\nТокен агента: настроен (не отображается)\nСтатус: %s",
			filepath.Join(g.dataDir, "agent.json"),
			cfg.DataDir, cfg.ConfigDir, g.statusPath,
		))
	}
	if g.mgmtEntry != nil {
		g.mgmtEntry.SetText(cfg.ManagementURL)
	}
	if g.nameEntry != nil {
		g.nameEntry.SetText(cfg.Name)
	}
	if g.levelSel != nil {
		g.levelSel.SetSelected(cfg.LogLevel)
	}
	if g.saveBtn != nil {
		g.saveBtn.Enable()
	}
	if g.agentTokenBtn != nil {
		g.agentTokenBtn.Enable()
	}
	if g.agentTokenState != nil {
		if strings.TrimSpace(cfg.Token) != "" {
			g.agentTokenState.SetText("Токен агента: настроен (не отображается)")
		} else {
			g.agentTokenState.SetText("Токен агента: не настроен")
		}
	}
	if g.connStatus != nil {
		g.connStatus.SetText("")
	}
	return true
}

type guiSettings struct {
	APIToken string `json:"api_token,omitempty"`
}

func guiSettingsPath() string {
	dir, err := os.UserConfigDir()
	if err != nil {
		dir = os.TempDir()
	}
	return filepath.Join(dir, "nebula-meshlight-agent", "gui.json")
}

func loadAPIToken() string {
	if env := strings.TrimSpace(os.Getenv("NML_API_TOKEN")); env != "" {
		return env
	}
	data, err := os.ReadFile(guiSettingsPath())
	if err != nil {
		return ""
	}
	var settings guiSettings
	if err := json.Unmarshal(data, &settings); err != nil {
		return ""
	}
	return strings.TrimSpace(settings.APIToken)
}

func storeAPIToken(token string) error {
	path := guiSettingsPath()
	if err := os.MkdirAll(filepath.Dir(path), 0o700); err != nil {
		return err
	}
	data, err := json.MarshalIndent(guiSettings{APIToken: token}, "", "  ")
	if err != nil {
		return err
	}
	if err := os.WriteFile(path, data, 0o600); err != nil {
		return err
	}
	return os.Chmod(path, 0o600)
}

func nmlErrorFromResponse(resp *http.Response) error {
	raw, _ := io.ReadAll(io.LimitReader(resp.Body, 4096))
	var envelope struct {
		Detail string `json:"detail"`
		Code   string `json:"code"`
	}
	if json.Unmarshal(raw, &envelope) == nil && envelope.Detail != "" {
		return fmt.Errorf("NML API %d (%s): %s", resp.StatusCode, envelope.Code, envelope.Detail)
	}
	return fmt.Errorf("NML API HTTP %d", resp.StatusCode)
}

type nmlPeerDetails struct {
	Status        string
	Presence      string
	ValidUntil    string
	CertRenewAt   string
	LastSeen      string
	Hostname      string
	OS            string
	Arch          string
	OSVersion     string
	KernelVersion string
}

type nmlUpdateInfo struct {
	AgentInstalled       string
	AgentUpdateAvailable bool
	PeerStatus           string
}

func derefString(value *string) string {
	if value == nil {
		return ""
	}
	return *value
}

func fetchPeerNMLDetails(baseURL, token string, networkID, peerID int) (nmlPeerDetails, error) {
	req, err := http.NewRequest(
		http.MethodGet,
		fmt.Sprintf("%s/api/v1/networks/%d/peers/%d", strings.TrimRight(baseURL, "/"), networkID, peerID),
		nil,
	)
	if err != nil {
		return nmlPeerDetails{}, err
	}
	req.Header.Set("Authorization", "Bearer "+token)
	req.Header.Set("Accept", "application/json")
	client := &http.Client{Timeout: 10 * time.Second}
	resp, err := client.Do(req)
	if err != nil {
		return nmlPeerDetails{}, err
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		return nmlPeerDetails{}, nmlErrorFromResponse(resp)
	}
	var peer struct {
		Status        string  `json:"status"`
		Presence      string  `json:"presence"`
		ValidUntil    *string `json:"valid_until"`
		CertRenewAt   *string `json:"cert_renew_at"`
		LastSeen      *string `json:"last_seen"`
		Hostname      *string `json:"hostname"`
		OS            *string `json:"os"`
		Arch          *string `json:"arch"`
		OSVersion     *string `json:"os_version"`
		KernelVersion *string `json:"kernel_version"`
	}
	if err := json.NewDecoder(resp.Body).Decode(&peer); err != nil {
		return nmlPeerDetails{}, err
	}
	return nmlPeerDetails{
		Status:        peer.Status,
		Presence:      peer.Presence,
		ValidUntil:    derefString(peer.ValidUntil),
		CertRenewAt:   derefString(peer.CertRenewAt),
		LastSeen:      derefString(peer.LastSeen),
		Hostname:      derefString(peer.Hostname),
		OS:            derefString(peer.OS),
		Arch:          derefString(peer.Arch),
		OSVersion:     derefString(peer.OSVersion),
		KernelVersion: derefString(peer.KernelVersion),
	}, nil
}

func fetchNMLUpdates(baseURL, token string, networkID, peerID int) (nmlUpdateInfo, error) {
	req, err := http.NewRequest(
		http.MethodGet,
		fmt.Sprintf("%s/api/v1/updates?network_id=%d", strings.TrimRight(baseURL, "/"), networkID),
		nil,
	)
	if err != nil {
		return nmlUpdateInfo{}, err
	}
	req.Header.Set("Authorization", "Bearer "+token)
	req.Header.Set("Accept", "application/json")
	client := &http.Client{Timeout: 10 * time.Second}
	resp, err := client.Do(req)
	if err != nil {
		return nmlUpdateInfo{}, err
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		return nmlUpdateInfo{}, nmlErrorFromResponse(resp)
	}
	var payload struct {
		NebulaAgent struct {
			Installed       *string `json:"installed"`
			UpdateAvailable bool    `json:"update_available"`
		} `json:"nebula_agent"`
		Peers struct {
			Items []struct {
				PeerID int    `json:"peer_id"`
				Status string `json:"status"`
			} `json:"items"`
		} `json:"peers"`
	}
	if err := json.NewDecoder(resp.Body).Decode(&payload); err != nil {
		return nmlUpdateInfo{}, err
	}
	info := nmlUpdateInfo{
		AgentInstalled:       derefString(payload.NebulaAgent.Installed),
		AgentUpdateAvailable: payload.NebulaAgent.UpdateAvailable,
	}
	for _, item := range payload.Peers.Items {
		if item.PeerID == peerID {
			info.PeerStatus = item.Status
			break
		}
	}
	return info, nil
}

func compareVersions(a, b string) int {
	parse := func(v string) []int {
		v = strings.TrimPrefix(strings.TrimPrefix(strings.TrimSpace(v), "v"), "V")
		if i := strings.IndexAny(v, "-+"); i >= 0 {
			v = v[:i]
		}
		parts := strings.Split(v, ".")
		out := make([]int, 3)
		for i := 0; i < len(parts) && i < 3; i++ {
			var n int
			fmt.Sscanf(parts[i], "%d", &n)
			out[i] = n
		}
		return out
	}
	av, bv := parse(a), parse(b)
	for i := 0; i < 3; i++ {
		if av[i] < bv[i] {
			return -1
		}
		if av[i] > bv[i] {
			return 1
		}
	}
	return 0
}

func formatAPITime(value string) string {
	if value == "" {
		return "—"
	}
	parsed, err := time.Parse(time.RFC3339, value)
	if err != nil {
		return value
	}
	return parsed.Local().Format("2006-01-02 15:04:05")
}

func fieldLabel() *widget.Label {
	label := widget.NewLabel("—")
	label.Wrapping = fyne.TextWrapWord
	label.Selectable = true
	return label
}

func tooltipNote(text, detail string) *ttwidget.Label {
	label := ttwidget.NewLabel(text)
	label.Importance = widget.LowImportance
	label.SetToolTip(detail)
	return label
}

func compactCard(content fyne.CanvasObject) fyne.CanvasObject {
	bg := canvas.NewRectangle(color.NRGBA{R: 0x12, G: 0x1c, B: 0x2e, A: 0xff})
	bg.CornerRadius = 10
	bg.StrokeColor = color.NRGBA{R: 0x33, G: 0x41, B: 0x55, A: 0xff}
	bg.StrokeWidth = 1
	return container.NewStack(bg, container.NewPadded(content))
}

func smallHeading(text string) *widget.Label {
	return widget.NewLabelWithStyle(text, fyne.TextAlignLeading, fyne.TextStyle{Bold: true})
}

func kvRow(label string, value *widget.Label) fyne.CanvasObject {
	caption := widget.NewLabelWithStyle(label, fyne.TextAlignLeading, fyne.TextStyle{})
	return container.NewBorder(nil, nil, container.NewGridWrap(fyne.NewSize(88, 20), caption), nil, value)
}

func (g *gui) buildUI() {
	icon := fyne.NewStaticResource("icon.png", iconPNG)
	g.app = fyneapp.NewWithID("io.nebulameshlight.agent")
	g.app.Settings().SetTheme(&nebulaTheme{})
	g.app.SetIcon(icon)
	g.win = g.app.NewWindow(fmt.Sprintf("Nebula Meshlight Agent %s", version))
	g.win.Resize(fyne.NewSize(640, 600))
	g.win.CenterOnScreen()

	g.statusLabel = widget.NewLabelWithStyle("Загрузка...", fyne.TextAlignLeading, fyne.TextStyle{Bold: true})
	g.versionLabel = fieldLabel()
	g.hostLabel = fieldLabel()
	g.peerLabel = fieldLabel()
	g.ipLabel = fieldLabel()
	g.netLabel = fieldLabel()
	g.urlLabel = fieldLabel()
	g.modeLabel = fieldLabel()
	g.stateLabel = fieldLabel()
	g.updatedLabel = fieldLabel()
	g.driftLabel = fieldLabel()
	g.errorLabel = fieldLabel()
	g.errorLabel.Importance = widget.DangerImportance
	g.platformLabel = fieldLabel()
	g.presenceLabel = fieldLabel()
	g.lastSeenLabel = fieldLabel()
	g.certLabel = fieldLabel()
	g.renewLabel = fieldLabel()
	g.updateLabel = fieldLabel()
	g.updateDetail = fieldLabel()
	g.updateDetail.Wrapping = fyne.TextWrapWord
	g.serviceLabel = fieldLabel()
	g.serviceLabel.SetText("проверка")
	g.toggleBtn = ttwidget.NewButtonWithIcon("", theme.MediaStopIcon(), func() { g.toggleNebulaService() })
	g.toggleBtn.SetToolTip("Запустить или остановить службу Nebula")
	g.toggleBtn.Disable()

	openButton := ttwidget.NewButtonWithIcon("", theme.HomeIcon(), func() { g.openControlPanel() })
	openButton.SetToolTip("Открыть панель управления в браузере")
	refreshButton := ttwidget.NewButtonWithIcon("", theme.ViewRefreshIcon(), func() { go g.refreshStatus() })
	refreshButton.SetToolTip("Обновить статус")
	quitButton := ttwidget.NewButtonWithIcon("", theme.LogoutIcon(), func() { g.app.Quit() })
	quitButton.SetToolTip("Выйти из GUI (служба nebula-agent продолжит работу)")
	g.guiUpdateBtn = ttwidget.NewButton("Обновить GUI", func() { g.installGUIUpdate() })
	g.guiUpdateBtn.Hide()

	serviceTile := compactCard(container.NewVBox(
		smallHeading("Nebula"),
		g.serviceLabel,
	))
	peerTile := compactCard(container.NewVBox(
		smallHeading("Peer"),
		g.peerLabel,
		g.ipLabel,
	))
	updateTile := compactCard(container.NewVBox(
		smallHeading("Обновления"),
		g.updateLabel,
		g.guiUpdateBtn,
	))
	tiles := container.NewGridWithColumns(3, serviceTile, peerTile, updateTile)

	leftCard := compactCard(container.NewVBox(
		smallHeading("Узел"),
		kvRow("Сеть", g.netLabel),
		kvRow("Host", g.hostLabel),
		kvRow("ОС", g.platformLabel),
		kvRow("State", g.stateLabel),
		kvRow("Drift", g.driftLabel),
		kvRow("Ошибка", g.errorLabel),
	))
	rightCard := compactCard(container.NewVBox(
		smallHeading("Связь"),
		kvRow("Доступ.", g.presenceLabel),
		kvRow("Серт.", g.certLabel),
		kvRow("Продл.", g.renewLabel),
		kvRow("Обновл.", g.updatedLabel),
		kvRow("Режим", g.modeLabel),
		kvRow("Детали", g.updateDetail),
	))
	overviewContent := container.NewVBox(
		tiles,
		container.NewGridWithColumns(2, leftCard, rightCard),
	)
	statusTab := container.NewPadded(overviewContent)

	g.logsEntry = widget.NewMultiLineEntry()
	g.logsEntry.Wrapping = fyne.TextWrapOff
	g.logsEntry.TextStyle = fyne.TextStyle{Monospace: true}
	logsTab := container.NewBorder(
		tooltipNote("Лог агента", "Последние строки лога агента (из status.json)"),
		nil, nil, nil,
		g.logsEntry,
	)

	g.connInfo = ttwidget.NewLabel("—")
	g.connInfo.Wrapping = fyne.TextWrapWord
	g.mgmtEntry = widget.NewEntry()
	g.mgmtEntry.SetPlaceHolder("https://control.example.com:8300")
	g.nameEntry = widget.NewEntry()
	g.nameEntry.SetPlaceHolder("laptop-1")
	g.levelSel = widget.NewSelect([]string{"debug", "info", "warn", "error"}, nil)
	g.levelSel.SetSelected("info")
	g.connStatus = widget.NewLabel("")
	g.connStatus.Wrapping = fyne.TextWrapWord
	g.saveBtn = widget.NewButton("Сохранить настройки подключения", func() { g.saveConnection() })
	connForm := widget.NewForm(
		widget.NewFormItem("Control plane URL", g.mgmtEntry),
		widget.NewFormItem("Peer name", g.nameEntry),
		widget.NewFormItem("Log level", g.levelSel),
	)
	g.agentTokenEntry = widget.NewPasswordEntry()
	g.agentTokenEntry.SetPlaceHolder("nbat_... (в UI: Peer'ы → ⋮ → Токен)")
	g.agentTokenState = widget.NewLabel("")
	g.agentTokenState.Wrapping = fyne.TextWrapWord
	g.agentTokenBtn = widget.NewButton("Сохранить токен агента", func() { g.saveAgentToken() })
	agentTokenNote := tooltipNote(
		"ⓘ Токен агента",
		"Токен агента (nbat_...) выдаётся в интерфейсе NML: Peer'ы → ⋮ → Токен. Он нужен самому агенту для подключения к control plane. Это не NML API-токен (nml_pat_...).",
	)
	g.apiTokenEntry = widget.NewPasswordEntry()
	g.apiTokenEntry.SetPlaceHolder("nml_pat_... (создать в UI: Безопасность → API-токены)")
	g.apiTokenState = widget.NewLabel("")
	g.apiTokenState.Wrapping = fyne.TextWrapWord
	saveTokenBtn := widget.NewButton("Сохранить API-токен", func() { g.saveAPIToken() })
	tokenNote := tooltipNote(
		"ⓘ API-токен",
		"NML API-токен (nml_pat_...) нужен только GUI: по нему GUI запрашивает сведения о peer'е (доступность, срок сертификата, last seen) и проверку обновлений через NML API. Это не токен агента; токен агента — nbat_... (Peer'ы → ⋮ → Токен).",
	)
	connTab := container.NewVScroll(container.NewVBox(
		g.connInfo,
		widget.NewSeparator(),
		connForm,
		container.NewHBox(g.saveBtn),
		g.connStatus,
		widget.NewSeparator(),
		widget.NewForm(widget.NewFormItem("Токен агента", g.agentTokenEntry)),
		container.NewHBox(g.agentTokenBtn),
		g.agentTokenState,
		agentTokenNote,
		widget.NewSeparator(),
		widget.NewForm(widget.NewFormItem("NML API-токен", g.apiTokenEntry)),
		container.NewHBox(saveTokenBtn),
		g.apiTokenState,
		tokenNote,
	))

	g.enrollMgmt = widget.NewEntry()
	g.enrollMgmt.SetPlaceHolder("https://control.example.com:8300")
	g.enrollKey = widget.NewPasswordEntry()
	g.enrollKey.SetPlaceHolder("nbsk_...")
	g.enrollName = widget.NewEntry()
	g.enrollName.SetPlaceHolder("laptop-1")
	g.enrollHost = widget.NewEntry()
	g.enrollHost.SetPlaceHolder("необязательно; по умолчанию имя хоста ОС")
	modes := []string{"direct", "systemd"}
	if runtime.GOOS == "windows" {
		modes = []string{"direct"}
	}
	g.enrollMode = widget.NewSelect(modes, nil)
	g.enrollMode.SetSelected(config.DefaultServiceMode())
	g.enrollStatus = widget.NewLabel("")
	g.enrollStatus.Wrapping = fyne.TextWrapWord
	g.enrollBtn = widget.NewButton("Выполнить enroll", func() { g.startEnroll() })
	enrollForm := widget.NewForm(
		widget.NewFormItem("Control plane URL", g.enrollMgmt),
		widget.NewFormItem("Setup key", g.enrollKey),
		widget.NewFormItem("Peer name", g.enrollName),
		widget.NewFormItem("Hostname", g.enrollHost),
		widget.NewFormItem("Режим службы", g.enrollMode),
	)
	enrollNote := tooltipNote(
		"ⓘ Enroll",
		"Enroll записывает node.key и agent.json в системные каталоги; для этого GUI нужны права root/администратора. После enroll запустите службу nebula-agent (или перезапустите её).",
	)
	enrollTab := container.NewVScroll(container.NewVBox(
		enrollNote,
		enrollForm,
		container.NewHBox(g.enrollBtn),
		g.enrollStatus,
	))

	tabs := container.NewAppTabs(
		container.NewTabItem("Обзор", statusTab),
		container.NewTabItem("Логи", logsTab),
		container.NewTabItem("Подключение", connTab),
		container.NewTabItem("Enroll", enrollTab),
	)
	iconImage := canvas.NewImageFromResource(icon)
	iconImage.FillMode = canvas.ImageFillContain
	iconImage.SetMinSize(fyne.NewSize(32, 32))
	title := widget.NewLabelWithStyle(
		"Nebula Meshlight",
		fyne.TextAlignLeading,
		fyne.TextStyle{Bold: true},
	)
	g.headerSubtitle = widget.NewLabel(version)
	headerLeft := container.NewHBox(iconImage, container.NewVBox(title, g.headerSubtitle))
	headerRight := container.NewHBox(g.statusLabel, g.toggleBtn, openButton, refreshButton, quitButton)
	header := container.NewVBox(
		container.NewBorder(nil, nil, headerLeft, headerRight),
		widget.NewSeparator(),
	)
	content := container.NewBorder(header, nil, nil, nil, tabs)
	g.win.SetContent(fynetooltip.AddWindowToolTipLayer(content, g.win.Canvas()))
	g.win.SetCloseIntercept(func() { g.win.Hide() })
	if g.cfg == nil {
		g.connInfo.SetText("agent.json не прочитан — нужны права root")
		g.connInfo.SetToolTip("agent.json не прочитан; запустите GUI с правами администратора/root для настройки.")
		if g.agentTokenBtn != nil {
			g.agentTokenBtn.Disable()
		}
		if g.agentTokenState != nil {
			g.agentTokenState.SetText("Токен агента: agent.json недоступен")
		}
	} else {
		g.reloadConfig()
	}
	if g.cfg != nil && g.cfg.ManagementURL != "" {
		g.enrollMgmt.SetText(g.cfg.ManagementURL)
		g.enrollName.SetText(g.cfg.Name)
	}
	g.updateAPITokenUI()
}

func (g *gui) setupTray() {
	desk, ok := g.app.(desktop.App)
	if !ok {
		return
	}
	g.desk = desk
	icon := fyne.NewStaticResource("icon.png", iconPNG)
	desk.SetSystemTrayIcon(icon)
	desk.SetSystemTrayWindow(g.win)
	g.updateTray("Nebula Meshlight")
}

func (g *gui) updateTray(label string) {
	if g.desk == nil || label == g.lastTrayLabel {
		return
	}
	g.lastTrayLabel = label
	menu := fyne.NewMenu("Nebula Meshlight",
		fyne.NewMenuItem(label, func() { g.showWindow() }),
		fyne.NewMenuItem("Открыть панель управления", func() { g.openControlPanel() }),
		fyne.NewMenuItemSeparator(),
		fyne.NewMenuItem("Выход", func() { g.app.Quit() }),
	)
	g.desk.SetSystemTrayMenu(menu)
}

func (g *gui) showWindow() {
	g.win.Show()
	g.win.RequestFocus()
}

func (g *gui) openControlPanel() {
	raw := ""
	if g.cfg != nil {
		raw = g.cfg.ManagementURL
	}
	if raw == "" {
		raw = g.urlLabel.Text
	}
	parsed, err := url.Parse(strings.TrimSpace(raw))
	if err != nil || parsed.Scheme == "" || parsed.Host == "" {
		dialog.ShowError(errors.New("Control plane URL не задан"), g.win)
		return
	}
	if err := g.app.OpenURL(parsed); err != nil {
		dialog.ShowError(err, g.win)
	}
}

func (g *gui) refreshStatusSync() {
	var snapshot *statusfile.Status
	var err error
	if g.statusPath != "" {
		snapshot, err = statusfile.Read(g.statusPath)
	}
	g.applyStatus(snapshot, err)
}

func (g *gui) refreshStatus() {
	var snapshot *statusfile.Status
	var err error
	if g.statusPath != "" {
		snapshot, err = statusfile.Read(g.statusPath)
	}
	fyne.Do(func() { g.applyStatus(snapshot, err) })
}

func (g *gui) applyStatus(snapshot *statusfile.Status, err error) {
	g.lastSnapshot = snapshot
	g.maybeCheckGUIUpdate()
	if err != nil || snapshot == nil {
		g.maybeCheckServiceState()
		g.updateServiceToggleUI()
		g.statusLabel.SetText("● нет статуса")
		g.statusLabel.Importance = widget.WarningImportance
		if g.headerSubtitle != nil {
			g.headerSubtitle.SetText(version)
		}
		g.statusLabel.Refresh()
		g.versionLabel.SetText(version)
		for _, label := range []*widget.Label{
			g.hostLabel, g.peerLabel, g.ipLabel, g.netLabel,
			g.urlLabel, g.modeLabel, g.stateLabel, g.updatedLabel,
			g.driftLabel, g.errorLabel, g.platformLabel,
			g.presenceLabel, g.lastSeenLabel, g.certLabel, g.renewLabel,
			g.updateLabel, g.updateDetail,
		} {
			label.SetText("—")
		}
		g.platformLabel.SetText("—")
		g.updateLabel.SetText("Обновления: —")
		g.updateDetail.SetText("status.json недоступен; проверьте запуск агента")
		updated := time.Now().Format("2006-01-02 15:04:05")
		if err != nil {
			g.updatedLabel.SetText(fmt.Sprintf("%s (status.json не прочитан: %v)", updated, err))
		} else {
			g.updatedLabel.SetText(updated + " (status.json недоступен)")
		}
		if err != nil {
			g.logsEntry.SetText("status.json недоступен: " + err.Error())
		} else {
			g.logsEntry.SetText("status.json недоступен")
		}
		g.updateTray("Nebula Meshlight: нет статуса")
		return
	}
	statusText := "Работает"
	importance := widget.SuccessImportance
	trayText := "Nebula Meshlight"
	switch snapshot.Status {
	case "ok":
		statusText = "Работает"
	case "degraded":
		statusText = "Требует внимания"
		importance = widget.WarningImportance
	case "error":
		statusText = "Ошибка"
		importance = widget.DangerImportance
	case "starting":
		statusText = "Запуск..."
		importance = widget.WarningImportance
	default:
		statusText = snapshot.Status
		importance = widget.WarningImportance
	}
	if snapshot.PeerName != "" {
		trayText = fmt.Sprintf("Nebula Meshlight: %s (%s) — %s", snapshot.PeerName, snapshot.OverlayIP, statusText)
	} else {
		trayText = "Nebula Meshlight: " + statusText
	}
	g.statusLabel.SetText("● " + statusText)
	g.statusLabel.Importance = importance
	g.statusLabel.Refresh()
	if g.headerSubtitle != nil {
		if snapshot.PeerName != "" && snapshot.OverlayIP != "" {
			g.headerSubtitle.SetText(snapshot.PeerName + " · " + snapshot.OverlayIP)
		} else if snapshot.PeerName != "" {
			g.headerSubtitle.SetText(snapshot.PeerName)
		} else {
			g.headerSubtitle.SetText("v" + version)
		}
	}
	g.versionLabel.SetText(fmt.Sprintf("%s · GUI %s", snapshot.AgentVersion, version))
	g.hostLabel.SetText(snapshot.Hostname)
	if snapshot.PeerName == "" {
		g.peerLabel.SetText("—")
	} else {
		g.peerLabel.SetText(snapshot.PeerName)
	}
	if snapshot.OverlayIP == "" {
		g.ipLabel.SetText("—")
	} else {
		g.ipLabel.SetText(snapshot.OverlayIP)
	}
	if snapshot.NetworkID == 0 {
		g.netLabel.SetText("—")
	} else {
		g.netLabel.SetText(fmt.Sprintf("%d", snapshot.NetworkID))
	}
	platform := snapshot.OS
	if snapshot.Arch != "" {
		if platform != "" {
			platform += "/"
		}
		platform += snapshot.Arch
	}
	if snapshot.OSVersion != "" {
		if platform != "" {
			platform += " · "
		}
		platform += snapshot.OSVersion
	}
	if platform == "" {
		g.platformLabel.SetText("—")
	} else {
		g.platformLabel.SetText(platform)
	}
	g.urlLabel.SetText(snapshot.ManagementURL)
	g.modeLabel.SetText(snapshot.ServiceMode)
	stateHash := strings.TrimPrefix(snapshot.AppliedStateHash, "sha256:")
	if len(stateHash) > 12 {
		stateHash = stateHash[:8] + "…" + stateHash[len(stateHash)-4:]
	}
	g.stateLabel.SetText(fmt.Sprintf("v%d · %s", snapshot.AppliedStateVersion, stateHash))
	updatedText := snapshot.UpdatedAt
	if parsed, parseErr := time.Parse(time.RFC3339, snapshot.UpdatedAt); parseErr == nil {
		age := time.Since(parsed)
		updatedText = parsed.Local().Format("15:04:05")
		if parsed.Local().YearDay() != time.Now().YearDay() {
			updatedText = parsed.Local().Format("01-02 15:04")
		}
		if age > 60*time.Second {
			updatedText += " !"
		}
	}
	g.updatedLabel.SetText(updatedText)
	if snapshot.DriftDetected {
		g.driftLabel.SetText("Обнаружен drift: " + strings.Join(snapshot.DriftFiles, ", "))
		g.driftLabel.Importance = widget.DangerImportance
	} else {
		g.driftLabel.SetText("нет")
		g.driftLabel.Importance = widget.MediumImportance
	}
	g.driftLabel.Refresh()
	if snapshot.LastError == "" {
		g.errorLabel.SetText("—")
	} else {
		g.errorLabel.SetText(snapshot.LastError)
	}
	if len(snapshot.Logs) == 0 {
		g.logsEntry.SetText("Логов пока нет")
	} else {
		g.logsEntry.SetText(strings.Join(snapshot.Logs, "\n"))
	}
	g.updateTray(trayText)
	g.maybeRefreshNMLData(snapshot)
	g.maybeCheckServiceState()
	g.updateServiceToggleUI()
	g.applyPeerDetails()
	g.applyUpdateInfo()
}

func (g *gui) saveConnection() {
	if g.cfg == nil {
		dialog.ShowError(errors.New("agent.json недоступен: запустите GUI с правами администратора/root"), g.win)
		return
	}
	rawURL := strings.TrimSpace(g.mgmtEntry.Text)
	parsed, err := url.Parse(rawURL)
	if err != nil || (parsed.Scheme != "http" && parsed.Scheme != "https") || parsed.Host == "" {
		dialog.ShowError(errors.New("укажите корректный http(s) URL control plane"), g.win)
		return
	}
	name := strings.TrimSpace(g.nameEntry.Text)
	g.cfg.ManagementURL = strings.TrimRight(rawURL, "/")
	if name != "" {
		g.cfg.Name = name
	}
	if g.levelSel.Selected != "" {
		g.cfg.LogLevel = g.levelSel.Selected
	}
	if err := config.Save(g.cfg); err != nil {
		dialog.ShowError(fmt.Errorf(
			"не удалось сохранить agent.json: %w (запустите GUI с правами администратора/root)", err,
		), g.win)
		return
	}
	g.connStatus.SetText("Настройки сохранены. Перезапустите службу nebula-agent, чтобы применить изменения.")
	g.connInfo.SetText(fmt.Sprintf(
		"agent.json: %s\nКаталог данных: %s\nКаталог Nebula: %s\nТокен агента: настроен (не отображается)\nСтатус: %s",
		filepath.Join(g.dataDir, "agent.json"),
		g.cfg.DataDir, g.cfg.ConfigDir, g.statusPath,
	))
}

func (g *gui) updateAgentTokenUI() {
	if g.agentTokenState == nil {
		return
	}
	if g.cfg != nil && strings.TrimSpace(g.cfg.Token) != "" {
		g.agentTokenState.SetText("Токен агента: настроен (не отображается)")
		return
	}
	g.agentTokenState.SetText("Токен агента: не настроен")
}

func (g *gui) saveAgentToken() {
	if g.cfg == nil {
		dialog.ShowError(errors.New("agent.json недоступен: запустите GUI с правами администратора/root"), g.win)
		return
	}
	token := strings.TrimSpace(g.agentTokenEntry.Text)
	if token == "" {
		dialog.ShowError(errors.New("Введите токен агента (Peer'ы → ⋮ → Токен)"), g.win)
		return
	}
	if strings.HasPrefix(token, "nml_pat_") {
		dialog.ShowError(errors.New("Это NML API-токен (nml_pat_...), а не токен агента. Нужен токен из Peer'ы → ⋮ → Токен (nbat_...)"), g.win)
		return
	}
	if !strings.HasPrefix(token, "nbat_") {
		dialog.ShowError(errors.New("Токен агента должен начинаться с nbat_"), g.win)
		return
	}
	g.cfg.Token = token
	if err := config.Save(g.cfg); err != nil {
		dialog.ShowError(fmt.Errorf(
			"не удалось сохранить agent.json: %w (запустите GUI с правами администратора/root)", err,
		), g.win)
		return
	}
	g.agentTokenEntry.SetText("")
	g.updateAgentTokenUI()
	g.connStatus.SetText("Токен агента сохранён. Перезапускаю службу nebula-agent...")
	if g.agentTokenBtn != nil {
		g.agentTokenBtn.Disable()
	}
	go func() {
		restartErr := restartAgentService()
		fyne.Do(func() {
			if g.agentTokenBtn != nil {
				g.agentTokenBtn.Enable()
			}
			if restartErr != nil {
				g.connStatus.SetText("Токен сохранён, но службу nebula-agent не удалось перезапустить автоматически: " + restartErr.Error())
				dialog.ShowInformation(
					"Токен агента",
					"Токен сохранён. Перезапустите службу nebula-agent вручную:\nsudo systemctl restart nebula-agent",
					g.win,
				)
				return
			}
			g.connStatus.SetText("Токен агента сохранён, служба nebula-agent перезапущена.")
			dialog.ShowInformation("Токен агента", "Токен сохранён, служба nebula-agent перезапущена.", g.win)
		})
	}()
}

func (g *gui) updateAPITokenUI() {
	if g.apiTokenState != nil {
		if g.apiToken != "" {
			g.apiTokenState.SetText("API-токен: настроен (не отображается)")
		} else {
			g.apiTokenState.SetText("API-токен: не настроен")
		}
	}
}

func (g *gui) saveAPIToken() {
	token := strings.TrimSpace(g.apiTokenEntry.Text)
	if token == "" {
		dialog.ShowError(errors.New("Введите API-токен (создайте его в NML UI: Безопасность → API-токены)"), g.win)
		return
	}
	if err := storeAPIToken(token); err != nil {
		dialog.ShowError(fmt.Errorf("не удалось сохранить API-токен: %w", err), g.win)
		return
	}
	g.apiToken = token
	g.apiTokenEntry.SetText("")
	g.lastPeerFetch = time.Time{}
	g.updateAPITokenUI()
	dialog.ShowInformation("API-токен", "Токен сохранён. Сведения о peer'е и проверка обновлений обновятся автоматически.", g.win)
	g.maybeRefreshNMLData(g.lastSnapshot)
}

func (g *gui) nebulaServiceUnit() string {
	if g.cfg != nil && strings.TrimSpace(g.cfg.ServiceName) != "" {
		return strings.TrimSpace(g.cfg.ServiceName)
	}
	return config.DefaultService
}

func displayServiceUnit(unit string) string {
	if unit == "" {
		unit = config.DefaultService
	}
	if strings.Contains(unit, ".") {
		return unit
	}
	return unit + ".service"
}

func (g *gui) maybeCheckServiceState() {
	if g.serviceChecking || g.serviceBusy {
		return
	}
	if !g.lastServiceCheck.IsZero() && time.Since(g.lastServiceCheck) < 2*time.Second {
		return
	}
	if g.cfg != nil && g.cfg.ServiceMode == "direct" {
		g.serviceState = ""
		g.serviceErr = ""
		g.updateServiceToggleUI()
		return
	}
	unit := g.nebulaServiceUnit()
	g.serviceChecking = true
	go func() {
		state, err := detectNebulaServiceState(unit)
		fyne.Do(func() {
			g.serviceChecking = false
			g.lastServiceCheck = time.Now()
			if err != nil {
				g.serviceState = ""
				g.serviceErr = err.Error()
			} else {
				g.serviceState = state
				g.serviceErr = ""
			}
			g.updateServiceToggleUI()
		})
	}()
}

func (g *gui) updateServiceToggleUI() {
	if g.serviceLabel == nil || g.toggleBtn == nil {
		return
	}
	if g.cfg != nil && g.cfg.ServiceMode == "direct" {
		g.serviceLabel.SetText("direct")
		g.toggleBtn.SetText("")
		g.toggleBtn.SetIcon(theme.MediaStopIcon())
		g.toggleBtn.SetToolTip("Служба Nebula управляется агентом в режиме direct")
		g.toggleBtn.Disable()
		return
	}
	if g.serviceBusy {
		g.serviceLabel.SetText("выполняется...")
		g.toggleBtn.SetText("")
		g.toggleBtn.SetToolTip("Выполняется действие со службой Nebula")
		g.toggleBtn.Disable()
		return
	}
	if g.serviceErr != "" {
		g.serviceLabel.SetText("ошибка")
		g.toggleBtn.SetText("")
		g.toggleBtn.SetIcon(theme.MediaStopIcon())
		g.toggleBtn.SetToolTip("Состояние службы Nebula недоступно: " + g.serviceErr)
		g.toggleBtn.Disable()
		return
	}
	switch g.serviceState {
	case "active":
		g.serviceLabel.SetText("активна")
		g.toggleBtn.SetText("")
		g.toggleBtn.SetIcon(theme.MediaStopIcon())
		g.toggleBtn.SetToolTip("Остановить службу Nebula")
		g.toggleBtn.Enable()
	case "inactive", "failed":
		if g.serviceState == "failed" {
			g.serviceLabel.SetText("сбой")
		} else {
			g.serviceLabel.SetText("остановлена")
		}
		g.toggleBtn.SetText("")
		g.toggleBtn.SetIcon(theme.MediaPlayIcon())
		g.toggleBtn.SetToolTip("Запустить службу Nebula")
		g.toggleBtn.Enable()
	case "activating", "deactivating", "reloading":
		g.serviceLabel.SetText("...")
		g.toggleBtn.SetText("")
		g.toggleBtn.SetToolTip("Служба Nebula изменяет состояние…")
		g.toggleBtn.Disable()
	default:
		g.serviceLabel.SetText("—")
		g.toggleBtn.SetText("")
		g.toggleBtn.SetIcon(theme.MediaStopIcon())
		g.toggleBtn.SetToolTip("Служба Nebula недоступна")
		g.toggleBtn.Disable()
	}
}

func firstNonEmpty(values ...string) string {
	for _, value := range values {
		if strings.TrimSpace(value) != "" {
			return value
		}
	}
	return ""
}

func (g *gui) toggleNebulaService() {
	if g.serviceBusy || g.serviceChecking {
		return
	}
	if g.cfg != nil && g.cfg.ServiceMode == "direct" {
		return
	}
	unit := g.nebulaServiceUnit()
	switch g.serviceState {
	case "inactive", "failed":
		g.startServiceAction("start", unit)
	case "active":
		dialog.NewConfirm(
			"Остановить службу Nebula?",
			"VPN-подключение будет остановлено через systemctl. Потребуется подтверждение прав администратора.",
			func(ok bool) {
				if ok {
					g.startServiceAction("stop", unit)
				}
			},
			g.win,
		).Show()
	}
}

func (g *gui) startServiceAction(action, unit string) {
	g.serviceBusy = true
	g.serviceErr = ""
	g.serviceLabel.SetText("выполняется...")
	g.toggleBtn.Disable()
	go func() {
		actionErr := controlNebulaService(unit, action)
		state, stateErr := detectNebulaServiceState(unit)
		fyne.Do(func() {
			g.serviceBusy = false
			g.lastServiceCheck = time.Now()
			if stateErr == nil {
				g.serviceState = state
				g.serviceErr = ""
			} else {
				g.serviceState = ""
				g.serviceErr = stateErr.Error()
			}
			g.updateServiceToggleUI()
			if actionErr != nil {
				verb := "запустить"
				if action == "stop" {
					verb = "остановить"
				}
				dialog.ShowError(fmt.Errorf("не удалось %s службу %s: %w", verb, displayServiceUnit(unit), actionErr), g.win)
				return
			}
			if action == "stop" {
				dialog.ShowInformation("Nebula", "Служба Nebula остановлена.", g.win)
			} else {
				dialog.ShowInformation("Nebula", "Служба Nebula запущена.", g.win)
			}
		})
	}()
}

func (g *gui) maybeRefreshNMLData(snapshot *statusfile.Status) {
	if snapshot == nil || g.apiToken == "" || snapshot.PeerID == 0 || snapshot.NetworkID == 0 || snapshot.ManagementURL == "" {
		return
	}
	if g.peerFetching || (!g.lastPeerFetch.IsZero() && time.Since(g.lastPeerFetch) < 5*time.Second) {
		return
	}
	g.peerFetching = true
	baseURL := snapshot.ManagementURL
	token := g.apiToken
	networkID := snapshot.NetworkID
	peerID := snapshot.PeerID
	go func() {
		details, detailsErr := fetchPeerNMLDetails(baseURL, token, networkID, peerID)
		updates, updatesErr := fetchNMLUpdates(baseURL, token, networkID, peerID)
		fyne.Do(func() {
			g.peerFetching = false
			g.lastPeerFetch = time.Now()
			if detailsErr == nil {
				g.nmlDetails = &details
			}
			if updatesErr == nil {
				g.nmlUpdates = &updates
				g.nmlUpdateErr = nil
			} else {
				g.nmlUpdateErr = updatesErr
			}
			g.applyPeerDetails()
			g.applyUpdateInfo()
		})
	}()
}

func presenceShort(value string) string {
	switch value {
	case "active":
		return "активен"
	case "idle":
		return "простой"
	case "offline":
		return "офлайн"
	case "re-enroll":
		return "нужен enroll"
	case "unknown":
		return "неизвестно"
	case "":
		return "—"
	default:
		return value
	}
}

func formatAPIDate(value string) string {
	if value == "" {
		return "—"
	}
	parsed, err := time.Parse(time.RFC3339, value)
	if err != nil {
		if len(value) >= 10 {
			return value[:10]
		}
		return value
	}
	return parsed.Local().Format("2006-01-02")
}

func (g *gui) applyPeerDetails() {
	if g.presenceLabel == nil {
		return
	}
	if g.nmlDetails == nil {
		if g.apiToken == "" {
			g.presenceLabel.SetText("нужен токен")
		} else {
			g.presenceLabel.SetText("проверка...")
		}
		g.lastSeenLabel.SetText("—")
		g.certLabel.SetText("—")
		g.renewLabel.SetText("—")
		return
	}
	g.presenceLabel.SetText(presenceShort(g.nmlDetails.Presence))
	g.lastSeenLabel.SetText(formatAPITime(g.nmlDetails.LastSeen))
	g.certLabel.SetText(formatAPIDate(g.nmlDetails.ValidUntil))
	g.renewLabel.SetText(formatAPIDate(g.nmlDetails.CertRenewAt))
}

func (g *gui) applyUpdateInfo() {
	if g.updateLabel == nil {
		return
	}
	agentVersion := version
	if g.lastSnapshot != nil && g.lastSnapshot.AgentVersion != "" {
		agentVersion = g.lastSnapshot.AgentVersion
	}
	guiLatest := ""
	guiAvailable := false
	if g.latestGUI != nil && strings.TrimSpace(g.latestGUI.Version) != "" {
		guiLatest = g.latestGUI.Version
		guiAvailable = compareVersions(guiLatest, version) > 0 && g.latestGUI.AssetURL != ""
	}
	g.setGUIUpdateButton(guiAvailable, guiLatest)

	details := []string{fmt.Sprintf("GUI %s", version)}
	if guiAvailable {
		details = append(details, fmt.Sprintf("→ %s", guiLatest))
	}
	agentAvailable := false
	agentChecked := false
	if g.apiToken != "" {
		if g.nmlUpdateErr == nil && g.nmlUpdates != nil {
			info := g.nmlUpdates
			agentChecked = true
			agentAvailable = info.AgentUpdateAvailable || info.PeerStatus == "outdated"
			if info.AgentInstalled != "" && compareVersions(info.AgentInstalled, agentVersion) > 0 {
				agentAvailable = true
			}
			details = append(details, fmt.Sprintf("агент %s", agentVersion))
			if info.AgentInstalled != "" {
				details = append(details, fmt.Sprintf("пакет %s", info.AgentInstalled))
			}
		} else {
			details = append(details, fmt.Sprintf("агент %s", agentVersion))
		}
	}
	if guiAvailable || (agentChecked && agentAvailable) {
		g.updateLabel.SetText("доступно")
		g.updateLabel.Importance = widget.WarningImportance
		g.updateLabel.Refresh()
		g.updateDetail.SetText(strings.Join(details, " · "))
		return
	}
	if g.apiToken == "" {
		g.updateLabel.SetText("нужен токен")
		g.updateLabel.Importance = widget.WarningImportance
		g.updateLabel.Refresh()
		g.updateDetail.SetText("API-токен: вкладка «Подключение»")
		return
	}
	if g.nmlUpdateErr != nil {
		g.updateLabel.SetText("ошибка")
		g.updateLabel.Importance = widget.WarningImportance
		g.updateLabel.Refresh()
		g.updateDetail.SetText(strings.Join(details, " · "))
		return
	}
	if g.nmlUpdates == nil {
		g.updateLabel.SetText("проверка...")
		g.updateLabel.Importance = widget.MediumImportance
		g.updateLabel.Refresh()
		g.updateDetail.SetText(strings.Join(details, " · "))
		return
	}
	g.updateLabel.SetText("актуально")
	g.updateLabel.Importance = widget.SuccessImportance
	g.updateLabel.Refresh()
	g.updateDetail.SetText(strings.Join(details, " · "))
}

func (g *gui) startEnroll() {
	mgmt := strings.TrimSpace(g.enrollMgmt.Text)
	key := strings.TrimSpace(g.enrollKey.Text)
	name := strings.TrimSpace(g.enrollName.Text)
	host := strings.TrimSpace(g.enrollHost.Text)
	mode := g.enrollMode.Selected
	if mgmt == "" || key == "" || name == "" {
		dialog.ShowError(errors.New("заполните Control plane URL, setup key и имя peer'а"), g.win)
		return
	}
	g.enrollBtn.Disable()
	g.enrollStatus.SetText("Выполняется enroll...")
	go func() {
		opts := enroll.Options{
			ManagementURL: mgmt,
			SetupKey:      key,
			Name:          name,
			Hostname:      host,
			DataDir:       g.dataDir,
			ConfigDir:     g.configDir,
			ServiceMode:   mode,
			Version:       version,
		}
		if g.cfg != nil {
			if g.cfg.NebulaBin != "" {
				opts.NebulaBin = g.cfg.NebulaBin
			}
			if g.cfg.NebulaCertBin != "" {
				opts.NebulaCertBin = g.cfg.NebulaCertBin
			}
		}
		ctx, cancel := context.WithTimeout(context.Background(), 60*time.Second)
		defer cancel()
		resp, _, err := enroll.Run(ctx, opts)
		fyne.Do(func() {
			g.enrollBtn.Enable()
			if err != nil {
				g.enrollStatus.SetText("Ошибка enroll: " + err.Error())
				dialog.ShowError(err, g.win)
				return
			}
			g.enrollKey.SetText("")
			g.enrollStatus.SetText(fmt.Sprintf("Enroll выполнен: peer %d, network %d. Запустите/перезапустите службу nebula-agent.", resp.PeerID, resp.NetworkID))
			g.reloadConfig()
			g.refreshStatusSync()
		})
	}()
}
