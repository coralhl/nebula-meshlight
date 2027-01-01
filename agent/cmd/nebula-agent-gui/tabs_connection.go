package main

import (
	"image/color"
	"path/filepath"
	"strings"

	"fyne.io/fyne/v2"
	"fyne.io/fyne/v2/canvas"
	"fyne.io/fyne/v2/widget"

	"nebula-meshlight/agent/internal/config"
)

// savedTokenMask is placed into a masked token field when the GUI knows a
// token is configured but cannot read agent.json (it is readable only by root).
// It is never sent back as a token value.
const savedTokenMask = "saved-token-mask-placeholder"

type connectionTab struct {
	container *fyne.Container

	mgmtEntry       *widget.Entry
	nameEntry       *widget.Entry
	levelSel        *widget.Select
	agentTokenEntry *widget.Entry
	agentStatus     *canvas.Text
	configPath      *canvas.Text
	dataPath        *canvas.Text
	nebulaPath      *canvas.Text
	statusPath      *canvas.Text
	saveConnBtn     *textButton
	saveAgentBtn    *textButton
}

func addField(parent *fyne.Container, label string, entry fyne.CanvasObject, x, labelY, fieldY, width float32) {
	addText(parent, newSizedText(label, fontBody, colText2, false), x, labelY)
	entry.Resize(fyne.NewSize(width, 30))
	entry.Move(fyne.NewPos(x, fieldY))
	parent.Add(entry)
}

func newConnectionTab() *connectionTab {
	root := newFixedRoot()
	root.Resize(fyne.NewSize(640, 480))
	tab := &connectionTab{container: root}

	// Left card: connection settings.
	addRect(root, 10, 122, 305, 348, colCard, colBorder, 6)
	addText(root, newSizedText("Подключение", fontHeading, colText, true), 20, 132)

	tab.mgmtEntry = widget.NewEntry()
	tab.mgmtEntry.SetPlaceHolder("https://control.example.com:8300")
	addField(root, "Control plane URL", tab.mgmtEntry, 20, 152, 170, 285)

	tab.nameEntry = widget.NewEntry()
	tab.nameEntry.SetPlaceHolder("laptop-1")
	addField(root, "Peer name", tab.nameEntry, 20, 208, 226, 285)

	tab.levelSel = widget.NewSelect([]string{"debug", "info", "warn", "error"}, nil)
	tab.levelSel.SetSelected("info")
	addField(root, "Log level", tab.levelSel, 20, 264, 282, 285)

	tab.configPath = addText(root, newSizedText("", fontBody, colMuted, false), 20, 322)
	tab.dataPath = addText(root, newSizedText("", fontBody, colMuted, false), 20, 344)
	tab.nebulaPath = addText(root, newSizedText("", fontBody, colMuted, false), 20, 366)
	tab.statusPath = addText(root, newSizedText("", fontBody, colMuted, false), 20, 388)

	tab.saveConnBtn = newTextButton("Сохранить настройки подключения", func() {
		if g := currentGUI; g != nil {
			g.saveConnection()
		}
	})
	tab.saveConnBtn.SetToolTip("Сохранить management_url, имя peer'а и log level в agent.json")
	tab.saveConnBtn.Resize(fyne.NewSize(285, 32))
	tab.saveConnBtn.Move(fyne.NewPos(20, 428))
	root.Add(tab.saveConnBtn)

	// Right card: agent token. The GUI does not need a user NML API token;
	// network/certificate/version data is published by nebula-agent.
	addRect(root, 325, 122, 305, 348, colCard, colBorder, 6)
	addText(root, newSizedText("Токен агента", fontHeading, colText, true), 335, 132)

	addText(root, newSizedText("Токен агента", fontBody, colText2, false), 335, 152)
	tab.agentStatus = addText(root, newSizedText("не настроен", fontBody, colMuted, true), 525, 152)
	tab.agentTokenEntry = newSecretEntry()
	tab.agentTokenEntry.SetPlaceHolder("nbat_... (Peer'ы → ⋮ → Токен)")
	tab.agentTokenEntry.Resize(fyne.NewSize(285, 30))
	tab.agentTokenEntry.Move(fyne.NewPos(335, 170))
	root.Add(tab.agentTokenEntry)

	addText(root, newSizedText("Сохранённый токен скрыт в поле", fontBody, colMuted, false), 335, 220)
	addText(root, newSizedText("Нужен агенту для связи с control plane", fontBody, colMuted, false), 335, 244)

	tab.saveAgentBtn = newTextButton("Сохранить токен агента", func() {
		if g := currentGUI; g != nil {
			g.saveAgentToken()
		}
	})
	tab.saveAgentBtn.SetToolTip("Токен из NML UI: Peer'ы → ⋮ → Токен (nbat_...)")
	tab.saveAgentBtn.Resize(fyne.NewSize(285, 32))
	tab.saveAgentBtn.Move(fyne.NewPos(335, 428))
	root.Add(tab.saveAgentBtn)

	return tab
}

func setStatusLabel(target *canvas.Text, label string, col color.Color) {
	if target == nil {
		return
	}
	target.Text = label
	target.Color = col
	target.Refresh()
}

func (t *connectionTab) updateTokens(g *gui) {
	if t == nil {
		return
	}
	if t.agentStatus != nil {
		label, col := "не настроен", color.Color(colMuted)
		switch {
		case g.cfg != nil && strings.TrimSpace(g.cfg.Token) != "":
			label, col = "настроен", colOk
		case g.cfg != nil:
			label, col = "не настроен", colMuted
		case g.configMeta.TokenConfigured:
			label, col = "настроен", colOk
		case g.configErr != nil:
			label, col = "нет доступа", colWarn
		}
		setStatusLabel(t.agentStatus, label, col)
	}
	if t.agentTokenEntry != nil && strings.TrimSpace(t.agentTokenEntry.Text) == "" {
		switch {
		case g.cfg != nil && strings.TrimSpace(g.cfg.Token) != "":
			t.agentTokenEntry.SetText(g.cfg.Token)
		case g.configMeta.TokenConfigured:
			t.agentTokenEntry.SetText(savedTokenMask)
		}
	}
	g.updateTrayMenu()
}

func (t *connectionTab) updatePaths(g *gui) {
	if t == nil {
		return
	}
	dataDir := g.dataDir
	configDir := g.configDir
	statusPath := g.statusPath
	if g.cfg != nil {
		if strings.TrimSpace(g.cfg.DataDir) != "" {
			dataDir = g.cfg.DataDir
		}
		if strings.TrimSpace(g.cfg.ConfigDir) != "" {
			configDir = g.cfg.ConfigDir
		}
		if !g.statusPinned && strings.TrimSpace(g.cfg.StatusFile) != "" {
			statusPath = g.cfg.StatusFile
		}
	}
	if statusPath == "" {
		statusPath = config.DefaultStatusFile
	}
	configText := "agent.json: " + filepath.Join(g.dataDir, "agent.json")
	if g.cfg == nil && g.configErr != nil {
		configText = "agent.json (pkexec): " + filepath.Join(g.dataDir, "agent.json")
		if t.configPath != nil {
			t.configPath.Color = colText2
		}
	} else if t.configPath != nil {
		t.configPath.Color = colMuted
	}
	setFittedText(t.configPath, configText, 285)
	if t.configPath != nil {
		t.configPath.Refresh()
	}
	setFittedText(t.dataPath, "Каталог данных: "+dataDir, 285)
	setFittedText(t.nebulaPath, "Каталог Nebula: "+configDir, 285)
	setFittedText(t.statusPath, "Статус: "+statusPath, 285)
}

func (t *connectionTab) updateConfig(g *gui) {
	if t == nil {
		return
	}
	t.updatePaths(g)
	mgmt, name, level := "", "", ""
	if g.cfg != nil {
		mgmt = g.cfg.ManagementURL
		name = g.cfg.Name
		level = g.cfg.LogLevel
	} else {
		mgmt = g.configMeta.ManagementURL
		name = g.configMeta.Name
		level = g.configMeta.LogLevel
	}
	if t.mgmtEntry != nil && mgmt != "" {
		t.mgmtEntry.SetText(mgmt)
	}
	if t.nameEntry != nil && name != "" {
		t.nameEntry.SetText(name)
	}
	if t.levelSel != nil && level != "" {
		t.levelSel.SetSelected(level)
	}
	if t.saveConnBtn != nil {
		t.saveConnBtn.SetEnabled(true)
	}
	if t.saveAgentBtn != nil {
		t.saveAgentBtn.SetEnabled(true)
	}
	t.updateTokens(g)
}
