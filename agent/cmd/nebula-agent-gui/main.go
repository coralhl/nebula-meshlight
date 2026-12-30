package main

import (
	"context"
	_ "embed"
	"errors"
	"flag"
	"fmt"
	"net/url"
	"path/filepath"
	"runtime"
	"strings"
	"time"

	"fyne.io/fyne/v2"
	fyneapp "fyne.io/fyne/v2/app"
	"fyne.io/fyne/v2/container"
	"fyne.io/fyne/v2/dialog"
	"fyne.io/fyne/v2/driver/desktop"
	"fyne.io/fyne/v2/layout"
	"fyne.io/fyne/v2/widget"

	"nebula-meshlight/agent/internal/config"
	"nebula-meshlight/agent/internal/enroll"
	"nebula-meshlight/agent/internal/statusfile"
)

//go:embed icon.png
var iconPNG []byte

var version = "0.6.0"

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

	statusLabel  *widget.Label
	versionLabel *widget.Label
	hostLabel    *widget.Label
	peerLabel    *widget.Label
	ipLabel      *widget.Label
	netLabel     *widget.Label
	urlLabel     *widget.Label
	modeLabel    *widget.Label
	stateLabel   *widget.Label
	updatedLabel *widget.Label
	driftLabel   *widget.Label
	errorLabel   *widget.Label
	logsEntry    *widget.Entry

	mgmtEntry  *widget.Entry
	nameEntry  *widget.Entry
	levelSel   *widget.Select
	connInfo   *widget.Label
	connStatus *widget.Label
	saveBtn    *widget.Button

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
	g.statusPinned = *statusFlag != ""
	g.reloadConfig()
	g.buildUI()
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
	if g.connStatus != nil {
		g.connStatus.SetText("")
	}
	return true
}

func fieldLabel() *widget.Label {
	label := widget.NewLabel("—")
	label.Wrapping = fyne.TextWrapWord
	label.Selectable = true
	return label
}

func (g *gui) buildUI() {
	icon := fyne.NewStaticResource("icon.png", iconPNG)
	g.app = fyneapp.NewWithID("io.nebulameshlight.agent")
	g.app.SetIcon(icon)
	g.win = g.app.NewWindow(fmt.Sprintf("Nebula Meshlight Agent %s", version))
	g.win.Resize(fyne.NewSize(780, 600))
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

	openButton := widget.NewButton("Открыть панель управления", func() { g.openControlPanel() })
	refreshButton := widget.NewButton("Обновить", func() { go g.refreshStatus() })
	quitButton := widget.NewButton("Выход", func() { g.app.Quit() })

	statusForm := widget.NewForm(
		widget.NewFormItem("Агент", g.versionLabel),
		widget.NewFormItem("Хост", g.hostLabel),
		widget.NewFormItem("Peer", g.peerLabel),
		widget.NewFormItem("Overlay IP", g.ipLabel),
		widget.NewFormItem("Network ID", g.netLabel),
		widget.NewFormItem("Control plane", g.urlLabel),
		widget.NewFormItem("Режим службы", g.modeLabel),
		widget.NewFormItem("Applied state", g.stateLabel),
		widget.NewFormItem("Обновлено", g.updatedLabel),
		widget.NewFormItem("Drift", g.driftLabel),
		widget.NewFormItem("Последняя ошибка", g.errorLabel),
	)
	statusTab := container.NewBorder(
		container.NewVBox(
			container.NewHBox(g.statusLabel, layout.NewSpacer(), openButton, refreshButton),
			widget.NewSeparator(),
		),
		container.NewHBox(layout.NewSpacer(), quitButton),
		nil,
		nil,
		container.NewVScroll(statusForm),
	)

	g.logsEntry = widget.NewMultiLineEntry()
	g.logsEntry.Wrapping = fyne.TextWrapOff
	g.logsEntry.TextStyle = fyne.TextStyle{Monospace: true}
	logsTab := container.NewBorder(
		widget.NewLabel("Последние строки лога агента (из status.json)"),
		nil, nil, nil,
		g.logsEntry,
	)

	g.connInfo = widget.NewLabel("—")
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
	connTab := container.NewVScroll(container.NewVBox(
		g.connInfo,
		widget.NewSeparator(),
		connForm,
		container.NewHBox(g.saveBtn),
		g.connStatus,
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
	enrollNote := widget.NewLabel("Enroll записывает node.key и agent.json в системные каталоги; для этого GUI нужны права root/администратора. После enroll запустите службу nebula-agent (или перезапустите её).")
	enrollNote.Wrapping = fyne.TextWrapWord
	enrollTab := container.NewVScroll(container.NewVBox(
		enrollNote,
		enrollForm,
		container.NewHBox(g.enrollBtn),
		g.enrollStatus,
	))

	tabs := container.NewAppTabs(
		container.NewTabItem("Статус", statusTab),
		container.NewTabItem("Логи", logsTab),
		container.NewTabItem("Подключение", connTab),
		container.NewTabItem("Enroll", enrollTab),
	)
	g.win.SetContent(tabs)
	g.win.SetCloseIntercept(func() { g.win.Hide() })
	if g.cfg == nil {
		g.connInfo.SetText("agent.json не прочитан; запустите GUI с правами администратора/root для настройки.")
	} else {
		g.reloadConfig()
	}
	if g.cfg != nil && g.cfg.ManagementURL != "" {
		g.enrollMgmt.SetText(g.cfg.ManagementURL)
		g.enrollName.SetText(g.cfg.Name)
	}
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
	if err != nil || snapshot == nil {
		g.statusLabel.SetText("Статус агента недоступен")
		g.statusLabel.Importance = widget.WarningImportance
		g.statusLabel.Refresh()
		g.versionLabel.SetText(version)
		for _, label := range []*widget.Label{
			g.hostLabel, g.peerLabel, g.ipLabel, g.netLabel,
			g.urlLabel, g.modeLabel, g.stateLabel, g.updatedLabel,
			g.driftLabel, g.errorLabel,
		} {
			label.SetText("—")
		}
		updated := time.Now().Format("2006-01-02 15:04:05")
		g.updatedLabel.SetText(fmt.Sprintf("%s (status.json не прочитан: %v)", updated, err))
		g.logsEntry.SetText("status.json недоступен: " + err.Error())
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
	g.statusLabel.SetText(statusText)
	g.statusLabel.Importance = importance
	g.statusLabel.Refresh()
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
	g.urlLabel.SetText(snapshot.ManagementURL)
	g.modeLabel.SetText(snapshot.ServiceMode)
	g.stateLabel.SetText(fmt.Sprintf("v%d · %s", snapshot.AppliedStateVersion, snapshot.AppliedStateHash))
	updatedText := snapshot.UpdatedAt
	if parsed, parseErr := time.Parse(time.RFC3339, snapshot.UpdatedAt); parseErr == nil {
		age := time.Since(parsed)
		updatedText = parsed.Local().Format("2006-01-02 15:04:05")
		if age > 60*time.Second {
			updatedText += fmt.Sprintf(" (устарело %s)", age.Truncate(time.Second))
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
