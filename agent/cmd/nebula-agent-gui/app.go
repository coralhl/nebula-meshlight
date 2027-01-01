package main

import (
	"encoding/json"
	"errors"
	"fmt"
	"net/url"
	"os"
	"path/filepath"
	"strings"
	"time"

	"fyne.io/fyne/v2"
	fyneapp "fyne.io/fyne/v2/app"
	"fyne.io/fyne/v2/canvas"
	"fyne.io/fyne/v2/container"
	"fyne.io/fyne/v2/dialog"
	"fyne.io/fyne/v2/driver/desktop"
	"fyne.io/fyne/v2/widget"
	fynetooltip "github.com/dweymouth/fyne-tooltip"

	"nebula-meshlight/agent/internal/config"
	"nebula-meshlight/agent/internal/statusfile"
)

const refreshInterval = 2 * time.Second

var currentGUI *gui

type gui struct {
	app          fyne.App
	win          fyne.Window
	instance     *instanceLock
	desk         desktop.App
	dataDir      string
	configDir    string
	statusPath   string
	statusPinned bool
	cfg          *config.AgentConfig
	configErr    error
	configMeta   agentConfigMeta

	root        *fyne.Container
	tabViews    map[string]*fyne.Container
	tabItems    map[string]*tabItem
	activeTab   string
	overview    *overviewTab
	logs        *logsTab
	connection  *connectionTab
	agentPanel  *servicePanel
	nebulaPanel *servicePanel

	lastSnapshot *statusfile.Status
	snapshotErr  error
	networkInfo  networkInfo
	nmlDetails   *nmlPeerDetails
	nmlUpdates   *nmlUpdateInfo

	serviceStates    map[string]*serviceState
	serviceChecking  bool
	lastServiceCheck time.Time

	latestGUI         *guiReleaseInfo
	verifiedGUI       *verifiedGUIUpdate
	guiUpdateErr      error
	guiUpdateChecking bool
	lastGUICheck      time.Time

	lastTrayKey string
}

func newGUI(dataDir, configDir, statusPath string, statusPinned bool) *gui {
	return &gui{
		dataDir:       dataDir,
		configDir:     configDir,
		statusPath:    statusPath,
		statusPinned:  statusPinned,
		tabViews:      map[string]*fyne.Container{},
		tabItems:      map[string]*tabItem{},
		serviceStates: map[string]*serviceState{},
	}
}

func (g *gui) run() {
	clearLegacyAPIToken()
	g.buildUI()
	if g.instance != nil {
		if activations := g.instance.Activations(); activations != nil {
			go func() {
				for range activations {
					fyne.Do(func() { g.showWindow() })
				}
			}()
		}
	}
	g.refreshStatusSync()
	g.setupTray()
	go func() {
		ticker := time.NewTicker(refreshInterval)
		defer ticker.Stop()
		for range ticker.C {
			g.refreshStatus()
		}
	}()
	g.win.ShowAndRun()
}

func (g *gui) reloadConfig() bool {
	cfg, err := config.Load(g.dataDir)
	if err != nil {
		g.cfg = nil
		g.configErr = err
		if !g.statusPinned {
			g.statusPath = config.DefaultStatusFile
		}
		meta := loadAgentConfigMeta()
		mergeMetaFromStatus(&meta, g.lastSnapshot)
		g.configMeta = meta
		if g.connection != nil {
			g.connection.updateConfig(g)
		}
		g.updateServiceUnits()
		return false
	}
	g.cfg = cfg
	g.configErr = nil
	g.configMeta = metaFromConfig(cfg)
	_ = writeAgentConfigMeta(g.configMeta)
	if !g.statusPinned {
		g.statusPath = cfg.StatusFile
	}
	if g.connection != nil {
		g.connection.updateConfig(g)
	}
	g.updateServiceUnits()
	return true
}

func (g *gui) updateServiceUnits() {
	for _, name := range serviceOrder {
		unit := serviceUnit(name, g.cfg)
		state, ok := g.serviceStates[name]
		if !ok {
			state = newServiceState(name, unit)
			g.serviceStates[name] = state
		} else {
			state.Unit = unit
		}
	}
}

// ---------- Window and tabs ----------

func (g *gui) buildUI() {
	icon := fyne.NewStaticResource("icon.png", iconPNG)
	g.app = fyneapp.NewWithID("io.nebulameshlight.agent")
	g.app.Settings().SetTheme(&nebulaTheme{})
	g.app.SetIcon(icon)
	g.win = g.app.NewWindow(fmt.Sprintf("Nebula Meshlight Agent %s", version))
	g.win.SetPadded(false)

	currentGUI = g
	g.root = newFixedRoot()
	g.root.Resize(fyne.NewSize(640, 480))

	g.overview = newOverviewTab()
	g.logs = newLogsTab()
	g.connection = newConnectionTab()
	g.tabViews["overview"] = g.overview.container
	g.tabViews["logs"] = g.logs.container
	g.tabViews["connection"] = g.connection.container
	for _, key := range []string{"overview", "logs", "connection"} {
		g.root.Add(g.tabViews[key])
		g.tabViews[key].Hide()
	}

	// Header: 64x64 icon and two service panels.
	addRect(g.root, 10, 6, 64, 64, colIconBg, colAccent, 6)
	logo := newSizedText("N", 30, colAccent, true)
	logo.Alignment = fyne.TextAlignCenter
	logo.Resize(fyne.NewSize(64, 38))
	logo.Move(fyne.NewPos(10, 18))
	g.root.Add(logo)

	g.agentPanel = newServicePanel(g, serviceAgent, 82, 6)
	g.nebulaPanel = newServicePanel(g, serviceNebula, 360, 6)

	// Tabs.
	addRect(g.root, 0, 112, 640, 1, colSeparator, nil, 0)
	tabDefs := []struct {
		key   string
		label string
		x     float32
	}{
		{"overview", "Обзор", 24},
		{"logs", "Логи", 96},
		{"connection", "Подключение", 156},
	}
	for _, def := range tabDefs {
		item := newTabItem(def.label, def.x, 84, func(key string) func() {
			return func() { g.showTab(key) }
		}(def.key))
		g.tabItems[def.key] = item
		g.root.Add(item)
	}
	g.showTab("overview")

	// Tooltip layer and fixed window content.
	content := container.NewStack(g.root)
	g.win.SetContent(fynetooltip.AddWindowToolTipLayer(content, g.win.Canvas()))
	g.win.Resize(fyne.NewSize(640, 480))
	g.win.SetFixedSize(true)
	g.win.CenterOnScreen()
	g.win.SetCloseIntercept(func() { g.win.Hide() })
	g.reloadConfig()
	g.connection.updateTokens(g)
	g.updateServicePanels()
	g.updateTrayMenu()
}

func (g *gui) showTab(key string) {
	if _, ok := g.tabViews[key]; !ok {
		return
	}
	for name, tab := range g.tabViews {
		if name == key {
			tab.Show()
		} else {
			tab.Hide()
		}
	}
	for name, item := range g.tabItems {
		item.SetActive(name == key)
	}
	g.activeTab = key
	go g.refreshStatus()
}

type tabItem struct {
	widget.BaseWidget
	rootContainer *fyne.Container
	label         string
	textWidth     float32
	active        bool
	onTapped      func()
}

func newTabItem(label string, x, y float32, onTapped func()) *tabItem {
	t := &tabItem{label: label, onTapped: onTapped}
	t.textWidth = fyne.MeasureText(label, fontHeading, fyne.TextStyle{}).Width
	t.ExtendBaseWidget(t)
	// The widget is placed directly in the fixed 640x480 root.
	t.Move(fyne.NewPos(x, y))
	t.Resize(fyne.NewSize(t.textWidth+8, 26))
	return t
}

func (t *tabItem) MinSize() fyne.Size { return fyne.NewSize(t.textWidth+8, 26) }
func (t *tabItem) SetActive(active bool) {
	if t.active == active {
		return
	}
	t.active = active
	t.Refresh()
}
func (t *tabItem) Tapped(*fyne.PointEvent) {
	if t.onTapped != nil {
		t.onTapped()
	}
}
func (t *tabItem) Cursor() desktop.Cursor { return desktop.PointerCursor }

type tabItemRenderer struct {
	item      *tabItem
	label     *canvas.Text
	underline *canvas.Rectangle
}

func (t *tabItem) CreateRenderer() fyne.WidgetRenderer {
	label := canvas.NewText(t.label, colText2)
	label.TextSize = fontHeading
	underline := canvas.NewRectangle(colAccent)
	underline.CornerRadius = 1
	return &tabItemRenderer{item: t, label: label, underline: underline}
}

func (r *tabItemRenderer) Layout(size fyne.Size) {
	textSize := r.label.MinSize()
	r.label.Resize(fyne.NewSize(textSize.Width, textSize.Height))
	r.label.Move(fyne.NewPos(0, 0))
	r.underline.Resize(fyne.NewSize(r.item.textWidth, 2))
	r.underline.Move(fyne.NewPos(0, 24))
}
func (r *tabItemRenderer) MinSize() fyne.Size { return fyne.NewSize(r.item.textWidth+8, 26) }
func (r *tabItemRenderer) Refresh() {
	if r.item.active {
		r.label.Color = colAccent
		r.label.TextStyle = fyne.TextStyle{Bold: true}
		r.underline.Hidden = false
	} else {
		r.label.Color = colText2
		r.label.TextStyle = fyne.TextStyle{}
		r.underline.Hidden = true
	}
	r.label.Text = r.item.label
	r.label.Refresh()
	r.underline.Refresh()
}
func (r *tabItemRenderer) Objects() []fyne.CanvasObject {
	return []fyne.CanvasObject{r.label, r.underline}
}
func (r *tabItemRenderer) Destroy() {}

// ---------- Header service panels ----------

type servicePanel struct {
	name       string
	statusText *canvas.Text
	dot        *canvas.Circle
	startBtn   *iconButton
	stopBtn    *iconButton
	restartBtn *iconButton
}

func newServicePanel(g *gui, name string, x, y float32) *servicePanel {
	addRect(g.root, x, y, 270, 64, colCard, colBorder, 6)
	addText(g.root, newSizedText(serviceDisplayName(name), fontHeading, colText, true), x+10, y+7)
	dot := addCircle(g.root, x+10, y+38, 6, colMuted)
	status := newSizedText("неизвестно", fontBody, colMuted, true)
	addText(g.root, status, x+22, y+31)

	panel := &servicePanel{name: name, statusText: status, dot: dot}
	panel.startBtn = newIconButton("⏻", colOk, "Запустить "+name, func() {
		g.requestServiceAction(name, "start")
	})
	panel.stopBtn = newIconButton("■", colError, "Остановить "+name, func() {
		g.requestServiceAction(name, "stop")
	})
	panel.restartBtn = newIconButton("↻", colAccent, "Перезапустить "+name, func() {
		g.requestServiceAction(name, "restart")
	})
	buttons := []*iconButton{panel.startBtn, panel.stopBtn, panel.restartBtn}
	for i, btn := range buttons {
		btn.Resize(fyne.NewSize(32, 32))
		btn.Move(fyne.NewPos(x+152+float32(i)*38, y+16))
		g.root.Add(btn)
	}
	return panel
}

func (p *servicePanel) update(state *serviceState) {
	if p == nil || state == nil {
		return
	}
	phase := state.Phase
	if state.Busy {
		setSizedText(p.statusText, "выполняется…")
		p.statusText.Color = colWarn
	} else {
		label, col := serviceStatusText(phase)
		setSizedText(p.statusText, label)
		p.statusText.Color = col
	}
	p.statusText.Refresh()
	p.dot.FillColor = p.statusText.Color
	p.dot.Refresh()
	enabled := state.Phase != phaseDirect
	if enabled {
		p.startBtn.SetEnabled(serviceCanStart(state))
		p.stopBtn.SetEnabled(serviceCanStop(state))
		p.restartBtn.SetEnabled(serviceCanRestart(state))
	} else {
		p.startBtn.SetEnabled(false)
		p.stopBtn.SetEnabled(false)
		p.restartBtn.SetEnabled(false)
	}
}

func (g *gui) updateServicePanels() {
	if g.agentPanel != nil {
		g.agentPanel.update(g.serviceStates[serviceAgent])
	}
	if g.nebulaPanel != nil {
		g.nebulaPanel.update(g.serviceStates[serviceNebula])
	}
}

// ---------- Service polling and actions ----------

func (g *gui) maybeCheckServices() {
	if g.serviceChecking {
		return
	}
	if !g.lastServiceCheck.IsZero() && time.Since(g.lastServiceCheck) < 4*time.Second {
		return
	}
	g.serviceChecking = true
	g.lastServiceCheck = time.Now()
	type result struct {
		name  string
		phase string
		err   error
	}
	units := map[string]string{}
	for _, name := range serviceOrder {
		state := g.serviceStates[name]
		if state == nil {
			state = newServiceState(name, serviceUnit(name, g.cfg))
			g.serviceStates[name] = state
		}
		if g.cfg != nil && g.cfg.ServiceMode == "direct" && name == serviceNebula {
			state.Phase = phaseDirect
			continue
		}
		units[name] = state.Unit
	}
	go func() {
		results := make([]result, 0, len(units))
		for _, name := range serviceOrder {
			unit, ok := units[name]
			if !ok {
				continue
			}
			phase, err := detectServicePhase(unit)
			results = append(results, result{name: name, phase: phase, err: err})
		}
		fyne.Do(func() {
			g.serviceChecking = false
			for _, res := range results {
				state := g.serviceStates[res.name]
				if state == nil {
					continue
				}
				state.Phase = res.phase
				if res.err != nil {
					state.LastError = res.err.Error()
				} else {
					state.LastError = ""
				}
			}
			g.updateServicePanels()
			g.updateTrayMenu()
		})
	}()
}

func (g *gui) requestServiceAction(name, action string) {
	state := g.serviceStates[name]
	if state == nil || state.Busy {
		return
	}
	unit := state.Unit
	run := func() {
		state.Busy = true
		state.LastError = ""
		g.updateServicePanels()
		g.updateTrayMenu()
		go func() {
			actionErr := controlService(unit, action)
			phase, detectErr := detectServicePhase(unit)
			fyne.Do(func() {
				state.Busy = false
				if detectErr == nil {
					state.Phase = phase
				}
				state.LastError = ""
				g.lastServiceCheck = time.Now()
				g.updateServicePanels()
				g.updateTrayMenu()
				if actionErr != nil {
					state.LastError = actionErr.Error()
					dialog.ShowError(fmt.Errorf("%s: %w", serviceActionLabel(name, action), actionErr), g.win)
				}
			})
		}()
	}
	if action == "stop" {
		dialog.NewConfirm(
			"Остановить службу "+serviceDisplayName(name)+"?",
			"Служба будет остановлена. Потребуется подтверждение прав администратора.",
			func(ok bool) {
				if ok {
					run()
				}
			},
			g.win,
		).Show()
		return
	}
	run()
}

// ---------- Tray ----------

func (g *gui) setupTray() {
	desk, ok := g.app.(desktop.App)
	if !ok {
		return
	}
	g.desk = desk
	icon := fyne.NewStaticResource("icon.png", iconPNG)
	desk.SetSystemTrayIcon(icon)
	desk.SetSystemTrayWindow(g.win)
	g.updateTrayMenu()
}

func (g *gui) trayServiceMenu(name string) (*fyne.Menu, string) {
	state := g.serviceStates[name]
	status := "неизвестно"
	if state != nil {
		if state.Busy {
			status = "выполняется…"
		} else {
			status, _ = serviceStatusText(state.Phase)
		}
	}
	items := []*fyne.MenuItem{
		{Label: "Статус: " + status, Disabled: true},
		{Label: "Запустить", Disabled: state == nil || !serviceCanStart(state) || state.Phase == phaseDirect, Action: func() {
			g.requestServiceAction(name, "start")
		}},
		{Label: "Остановить", Disabled: state == nil || !serviceCanStop(state), Action: func() {
			g.requestServiceAction(name, "stop")
		}},
		{Label: "Перезапустить", Disabled: state == nil || !serviceCanRestart(state) || state.Phase == phaseDirect, Action: func() {
			g.requestServiceAction(name, "restart")
		}},
	}
	return fyne.NewMenu(serviceDisplayName(name), items...), status
}

func (g *gui) updateTrayMenu() {
	if g.desk == nil {
		return
	}
	agentMenu, agentStatus := g.trayServiceMenu(serviceAgent)
	nebulaMenu, nebulaStatus := g.trayServiceMenu(serviceNebula)
	menu := fyne.NewMenu("Nebula Meshlight",
		fyne.NewMenuItem("Открыть панель управления", g.openControlPanel),
		fyne.NewMenuItemSeparator(),
		&fyne.MenuItem{
			Label:     "nebula-agent: " + agentStatus,
			ChildMenu: agentMenu,
		},
		&fyne.MenuItem{
			Label:     "nebula: " + nebulaStatus,
			ChildMenu: nebulaMenu,
		},
		fyne.NewMenuItemSeparator(),
		&fyne.MenuItem{Label: "Выход", IsQuit: true, Action: g.app.Quit},
	)
	key := agentStatus + "|" + nebulaStatus
	if key == g.lastTrayKey {
		return
	}
	g.lastTrayKey = key
	g.desk.SetSystemTrayMenu(menu)
}

func (g *gui) showWindow() {
	if g.win == nil {
		return
	}
	g.win.Show()
	g.win.RequestFocus()
}

func (g *gui) openControlPanel() {
	raw := ""
	if g.cfg != nil {
		raw = g.cfg.ManagementURL
	}
	if raw == "" && g.lastSnapshot != nil {
		raw = g.lastSnapshot.ManagementURL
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

// ---------- Status and model refresh ----------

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
	g.snapshotErr = err
	g.applyStatusInfo(snapshot)
	if g.cfg == nil && snapshot != nil {
		old := g.configMeta
		if mergeMetaFromStatus(&g.configMeta, snapshot) && g.configMeta != old && g.connection != nil {
			g.connection.updateConfig(g)
		}
	}
	if err != nil || snapshot == nil {
		if g.logs != nil {
			if err != nil {
				g.logs.SetLogs(nil, "status.json недоступен: "+err.Error())
			} else {
				g.logs.SetLogs(nil, "status.json недоступен")
			}
		}
		if g.overview != nil {
			g.overview.update(g)
		}
		g.maybeCheckServices()
		g.maybeCheckGUIUpdate()
		return
	}
	if g.logs != nil {
		g.logs.SetLogs(snapshot.Logs, "Логов пока нет")
	}
	g.maybeCheckGUIUpdate()
	g.maybeCheckServices()
	if g.overview != nil {
		g.overview.update(g)
	}
}

func (g *gui) applyStatusInfo(snapshot *statusfile.Status) {
	if snapshot == nil {
		g.networkInfo = networkInfo{}
		g.nmlDetails = nil
		g.nmlUpdates = nil
		return
	}
	if snapshot.Network != nil {
		g.networkInfo = networkInfo{
			Name:   snapshot.Network.Name,
			CIDR:   snapshot.Network.CIDR,
			Online: snapshot.Network.Online,
			Total:  snapshot.Network.Total,
		}
	} else {
		g.networkInfo = networkInfo{}
	}
	if snapshot.Certificate != nil {
		g.nmlDetails = &nmlPeerDetails{
			Status:        snapshot.Certificate.Status,
			Presence:      snapshot.Certificate.Presence,
			ValidUntil:    snapshot.Certificate.ValidUntil,
			CertRenewAt:   snapshot.Certificate.CertRenewAt,
			LastSeen:      snapshot.Certificate.LastSeen,
			Hostname:      snapshot.Hostname,
			OS:            snapshot.OS,
			Arch:          snapshot.Arch,
			OSVersion:     snapshot.OSVersion,
			KernelVersion: snapshot.KernelVersion,
		}
	} else {
		g.nmlDetails = nil
	}
	if snapshot.Versions != nil {
		v := snapshot.Versions
		g.nmlUpdates = &nmlUpdateInfo{
			NebulaInstalled:       v.NebulaInstalled,
			NebulaLatest:          v.NebulaLatest,
			NebulaUpdateAvailable: v.NebulaUpdateAvailable,
			AgentInstalled:        firstNonEmpty(v.AgentInstalled, snapshot.AgentVersion),
			AgentLatest:           v.AgentLatest,
			AgentUpdateAvailable:  v.AgentUpdateAvailable,
			PeerStatus:            v.PeerStatus,
		}
	} else {
		g.nmlUpdates = nil
	}
}

// ---------- GUI update state and user action ----------

func (g *gui) guiUpdateAvailable() bool {
	if g.latestGUI == nil {
		return false
	}
	if !checkGUIAvailable(version, g.latestGUI.Version) {
		return false
	}
	return g.verifiedGUI != nil && g.verifiedGUI.info.Version == g.latestGUI.Version
}

func (g *gui) agentLatestVersion() string {
	if g.nmlUpdates == nil {
		return ""
	}
	cur := ""
	if g.lastSnapshot != nil {
		cur = g.lastSnapshot.AgentVersion
	}
	candidates := []string{g.nmlUpdates.AgentInstalled, g.nmlUpdates.AgentLatest}
	best := ""
	for _, candidate := range candidates {
		if candidate == "" {
			continue
		}
		if best == "" || compareVersions(candidate, best) > 0 {
			best = candidate
		}
	}
	if best != "" && cur != "" && compareVersions(best, cur) <= 0 {
		return cur
	}
	return best
}

func (g *gui) agentUpdateAvailable() bool {
	if g.nmlUpdates == nil {
		return false
	}
	if g.nmlUpdates.AgentUpdateAvailable || g.nmlUpdates.PeerStatus == "outdated" {
		return true
	}
	cur := ""
	if g.lastSnapshot != nil {
		cur = g.lastSnapshot.AgentVersion
	}
	best := g.agentLatestVersion()
	return best != "" && cur != "" && compareVersions(best, cur) > 0
}

func (g *gui) nebulaLatestVersion() string {
	if g.nmlUpdates == nil {
		return ""
	}
	return firstNonEmpty(g.nmlUpdates.NebulaLatest, g.nmlUpdates.NebulaInstalled)
}

func (g *gui) nebulaUpdateAvailable() bool {
	if g.nmlUpdates == nil {
		return false
	}
	if g.nmlUpdates.NebulaUpdateAvailable {
		return true
	}
	return g.nmlUpdates.NebulaInstalled != "" && g.nmlUpdates.NebulaLatest != "" &&
		compareVersions(g.nmlUpdates.NebulaLatest, g.nmlUpdates.NebulaInstalled) > 0
}

func (g *gui) updateCount() int {
	count := 0
	if g.guiUpdateAvailable() {
		count++
	}
	if g.agentUpdateAvailable() {
		count++
	}
	if g.nebulaUpdateAvailable() {
		count++
	}
	return count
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
		var verified *verifiedGUIUpdate
		if err == nil {
			verified, err = verifyGUIRelease(info)
		}
		fyne.Do(func() {
			g.guiUpdateChecking = false
			if err != nil {
				g.guiUpdateErr = err
				g.verifiedGUI = nil
				g.latestGUI = nil
				if g.overview != nil {
					g.overview.update(g)
				}
				return
			}
			g.guiUpdateErr = nil
			g.latestGUI = &info
			g.verifiedGUI = verified
			if g.overview != nil {
				g.overview.update(g)
			}
		})
	}()
}

func (g *gui) onUpdateNoticeClick() {
	if g.guiUpdateAvailable() && g.latestGUI != nil {
		dialog.ShowInformation(
			"Доступно обновление GUI",
			fmt.Sprintf(
				"Доступна версия %s (установлена %s). Самообновление не выполняется: скачайте новый бинарник GUI из релиза вручную.",
				g.latestGUI.Version, version,
			),
			g.win,
		)
		return
	}
	if g.agentUpdateAvailable() || g.nebulaUpdateAvailable() {
		g.openControlPanel()
	}
}

// ---------- Config and tokens ----------

func (g *gui) saveConnection() {
	rawURL := strings.TrimSpace(g.connection.mgmtEntry.Text)
	parsed, err := url.Parse(rawURL)
	if err != nil || (parsed.Scheme != "http" && parsed.Scheme != "https") || parsed.Host == "" {
		dialog.ShowError(errors.New("укажите корректный http(s) URL control plane"), g.win)
		return
	}
	name := strings.TrimSpace(g.connection.nameEntry.Text)
	level := g.connection.levelSel.Selected
	targetURL := strings.TrimRight(rawURL, "/")
	patch := agentConfigPatch{
		DataDir:       g.dataDir,
		MetaPath:      guiMetaPath(),
		ManagementURL: &targetURL,
	}
	if name != "" {
		patch.Name = &name
	}
	if level != "" {
		patch.LogLevel = &level
	}
	var saveErr error
	if g.cfg != nil {
		old := *g.cfg
		g.cfg.ManagementURL = targetURL
		if name != "" {
			g.cfg.Name = name
		}
		if level != "" {
			g.cfg.LogLevel = level
		}
		if err := config.Save(g.cfg); err != nil {
			*g.cfg = old
			if elevatedErr := applyConfigPatchWithPrivileges(patch); elevatedErr != nil {
				saveErr = fmt.Errorf("прямая запись: %v; через pkexec: %v", err, elevatedErr)
			} else {
				g.cfg.ManagementURL = targetURL
				if name != "" {
					g.cfg.Name = name
				}
				if level != "" {
					g.cfg.LogLevel = level
				}
				_ = writeAgentConfigMeta(metaFromConfig(g.cfg))
			}
		} else {
			_ = writeAgentConfigMeta(metaFromConfig(g.cfg))
		}
	} else {
		saveErr = applyConfigPatchWithPrivileges(patch)
	}
	if saveErr != nil {
		dialog.ShowError(fmt.Errorf("не удалось сохранить agent.json: %w", saveErr), g.win)
		return
	}
	g.configMeta.ManagementURL = targetURL
	if name != "" {
		g.configMeta.Name = name
	}
	if level != "" {
		g.configMeta.LogLevel = level
	}
	_ = writeAgentConfigMeta(g.configMeta)
	dialog.ShowInformation(
		"Подключение",
		"Настройки сохранены. Перезапустите службу nebula-agent, чтобы применить изменения.",
		g.win,
	)
}

func (g *gui) saveAgentToken() {
	entry := g.connection.agentTokenEntry
	token := strings.TrimSpace(entry.Text)
	if token == savedTokenMask {
		dialog.ShowInformation("Токен агента", "Токен агента уже сохранён в agent.json.", g.win)
		return
	}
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
	patch := agentConfigPatch{
		DataDir:  g.dataDir,
		MetaPath: guiMetaPath(),
		Token:    &token,
	}
	var saveErr error
	if g.cfg != nil {
		oldToken := g.cfg.Token
		g.cfg.Token = token
		if err := config.Save(g.cfg); err != nil {
			g.cfg.Token = oldToken
			if elevatedErr := applyConfigPatchWithPrivileges(patch); elevatedErr != nil {
				saveErr = fmt.Errorf("прямая запись: %v; через pkexec: %v", err, elevatedErr)
			} else {
				g.cfg.Token = token
				_ = writeAgentConfigMeta(metaFromConfig(g.cfg))
			}
		} else {
			_ = writeAgentConfigMeta(metaFromConfig(g.cfg))
		}
	} else {
		saveErr = applyConfigPatchWithPrivileges(patch)
	}
	if saveErr != nil {
		dialog.ShowError(fmt.Errorf("не удалось сохранить agent.json: %w", saveErr), g.win)
		return
	}
	g.configMeta.TokenConfigured = true
	_ = writeAgentConfigMeta(g.configMeta)
	entry.SetText(token)
	g.connection.updateTokens(g)
	if g.connection.saveAgentBtn != nil {
		g.connection.saveAgentBtn.SetEnabled(false)
	}
	cfg := g.cfg
	go func() {
		restartErr := restartAgentService(cfg)
		fyne.Do(func() {
			if g.connection.saveAgentBtn != nil {
				g.connection.saveAgentBtn.SetEnabled(true)
			}
			if restartErr != nil {
				dialog.ShowError(fmt.Errorf(
					"Токен сохранён, но службу nebula-agent не удалось перезапустить: %w", restartErr,
				), g.win)
				return
			}
			dialog.ShowInformation("Токен агента", "Токен сохранён, служба nebula-agent перезапущена.", g.win)
		})
	}()
}

func clearLegacyAPIToken() {
	path := guiSettingsPath()
	data, err := os.ReadFile(path)
	if err != nil {
		return
	}
	var raw map[string]json.RawMessage
	if err := json.Unmarshal(data, &raw); err != nil {
		return
	}
	if _, ok := raw["api_token"]; !ok {
		return
	}
	delete(raw, "api_token")
	if len(raw) == 0 {
		_ = os.Remove(path)
		return
	}
	encoded, err := json.MarshalIndent(raw, "", "  ")
	if err != nil {
		return
	}
	_ = os.WriteFile(path, encoded, 0o600)
}

func guiSettingsPath() string {
	dir, err := os.UserConfigDir()
	if err != nil {
		dir = os.TempDir()
	}
	return filepath.Join(dir, "nebula-meshlight-agent", "gui.json")
}
