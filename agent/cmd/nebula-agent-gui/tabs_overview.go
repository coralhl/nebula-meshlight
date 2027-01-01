package main

import (
	"fmt"
	"strings"

	"fyne.io/fyne/v2"
	"fyne.io/fyne/v2/canvas"
)

type overviewTab struct {
	container *fyne.Container

	networkName   *canvas.Text
	networkID     *canvas.Text
	networkCIDR   *canvas.Text
	networkNodes  *canvas.Text
	host          *canvas.Text
	ip            *canvas.Text
	os            *canvas.Text
	state         *canvas.Text
	drift         *canvas.Text
	lastError     *canvas.Text
	cert          *canvas.Text
	renew         *canvas.Text
	statusGot     *canvas.Text
	mode          *canvas.Text
	guiVersion    *canvas.Text
	agentVersion  *canvas.Text
	nebulaVersion *canvas.Text
	notice        *noticeWidget
}

func newOverviewTab() *overviewTab {
	root := newFixedRoot()
	root.Resize(fyne.NewSize(640, 480))
	tab := &overviewTab{container: root}

	// Left card: network and node.
	addRect(root, 10, 122, 305, 348, colCard, colBorder, 6)
	addText(root, newSizedText("Сеть", fontHeading, colText, true), 20, 132)
	addText(root, newSizedText("Узел", fontHeading, colText, true), 20, 274)
	addRect(root, 20, 264, 285, 1, colSeparator, nil, 0)

	// Right card: information and versions.
	addRect(root, 325, 122, 305, 348, colCard, colBorder, 6)
	addText(root, newSizedText("Информация", fontHeading, colText, true), 335, 132)
	addText(root, newSizedText("Версии", fontHeading, colText, true), 335, 274)
	addRect(root, 335, 264, 285, 1, colSeparator, nil, 0)

	addKV := func(label string, labelX, valueX, y float32) *canvas.Text {
		addText(root, newSizedText(label, fontBody, colText2, false), labelX, y)
		value := newSizedText("—", fontBody, colText, false)
		addText(root, value, valueX, y)
		return value
	}

	// Network rows.
	tab.networkName = addKV("Название", 20, 130, 158)
	tab.networkID = addKV("ID", 20, 130, 184)
	tab.networkCIDR = addKV("CIDR", 20, 130, 210)
	tab.networkNodes = addKV("Узлы", 20, 130, 236)

	// Node rows.
	tab.host = addKV("Host", 20, 130, 300)
	tab.ip = addKV("IP", 20, 130, 326)
	tab.os = addKV("ОС", 20, 130, 352)
	tab.state = addKV("State", 20, 130, 378)
	tab.drift = addKV("Drift", 20, 130, 404)
	tab.lastError = addKV("Ошибка", 20, 130, 430)

	// Information rows.
	tab.cert = addKV("Сертификат", 335, 445, 158)
	tab.renew = addKV("Продление", 335, 445, 184)
	tab.statusGot = addKV("Статус получен", 335, 445, 210)
	tab.mode = addKV("Режим", 335, 445, 236)

	// Version rows.
	tab.guiVersion = addKV("nebula-agent-gui", 335, 445, 300)
	tab.agentVersion = addKV("nebula-agent", 335, 445, 326)
	tab.nebulaVersion = addKV("nebula", 335, 445, 352)

	tab.notice = newNoticeWidget()
	tab.notice.Resize(fyne.NewSize(285, 22))
	tab.notice.Move(fyne.NewPos(335, 378))
	root.Add(tab.notice)

	return tab
}

func shortStateHash(hash string) string {
	h := strings.TrimPrefix(strings.TrimSpace(hash), "sha256:")
	if h == "" {
		return ""
	}
	if len(h) > 12 {
		return h[:8] + "…" + h[len(h)-4:]
	}
	return h
}

func combineOS(osName, arch, version string) string {
	if osName == "" && arch == "" && version == "" {
		return "—"
	}
	base := osName
	if arch != "" {
		if base != "" {
			base += "/"
		}
		base += arch
	}
	if version != "" {
		if base != "" {
			base += " · "
		}
		base += version
	}
	return base
}

func (t *overviewTab) update(g *gui) {
	if t == nil {
		return
	}
	snapshot := g.lastSnapshot
	net := g.networkInfo

	if net.Name != "" {
		setFittedText(t.networkName, net.Name, 175)
	} else {
		setSizedText(t.networkName, "—")
	}
	if snapshot != nil && snapshot.NetworkID != 0 {
		setSizedText(t.networkID, fmt.Sprintf("%d", snapshot.NetworkID))
	} else {
		setSizedText(t.networkID, "—")
	}
	if net.CIDR != "" {
		setFittedText(t.networkCIDR, net.CIDR, 175)
	} else {
		setSizedText(t.networkCIDR, "—")
	}
	if net.Name != "" {
		setFittedText(t.networkNodes, fmt.Sprintf("%d из %d онлайн", net.Online, net.Total), 175)
		if net.Total > 0 && net.Online == net.Total {
			t.networkNodes.Color = colOk
		} else if net.Online == 0 {
			t.networkNodes.Color = colWarn
		} else {
			t.networkNodes.Color = colText
		}
	} else {
		setSizedText(t.networkNodes, "—")
		t.networkNodes.Color = colText
	}
	t.networkNodes.Refresh()

	host, ip, osText, stateText, driftText, errText, modeText, updatedAt := "—", "—", "—", "—", "—", "—", "—", ""
	if snapshot != nil {
		host = firstNonEmpty(snapshot.Hostname, "—")
		ip = firstNonEmpty(snapshot.OverlayIP, "—")
		detailOS, detailArch, detailVersion := "", "", ""
		if g.nmlDetails != nil {
			detailOS = g.nmlDetails.OS
			detailArch = g.nmlDetails.Arch
			detailVersion = g.nmlDetails.OSVersion
		}
		osText = combineOS(
			firstNonEmpty(snapshot.OS, detailOS),
			firstNonEmpty(snapshot.Arch, detailArch),
			firstNonEmpty(snapshot.OSVersion, detailVersion),
		)
		hash := shortStateHash(snapshot.AppliedStateHash)
		if snapshot.AppliedStateVersion != 0 && hash != "" {
			stateText = fmt.Sprintf("v%d · %s", snapshot.AppliedStateVersion, hash)
		} else if snapshot.AppliedStateVersion != 0 {
			stateText = fmt.Sprintf("v%d", snapshot.AppliedStateVersion)
		} else if hash != "" {
			stateText = hash
		}
		if snapshot.DriftDetected {
			driftText = "да"
		} else {
			driftText = "нет"
		}
		errText = formatAgentError(snapshot.Status, snapshot.LastError)
		modeText = firstNonEmpty(snapshot.ServiceMode, "—")
		updatedAt = snapshot.UpdatedAt
	}
	setFittedText(t.host, host, 175)
	setFittedText(t.ip, ip, 175)
	setFittedText(t.os, osText, 175)
	setFittedText(t.state, stateText, 175)
	setFittedText(t.drift, driftText, 175)
	if errText == "—" {
		setFittedText(t.lastError, "—", 175)
		t.lastError.Color = colText
	} else {
		t.lastError.Color = colError
		setFittedText(t.lastError, errText, 175)
	}
	t.lastError.Refresh()
	setFittedText(t.mode, modeText, 175)

	cert, renew, statusGot := "—", "—", "—"
	if g.nmlDetails != nil {
		cert = formatAPIDate(g.nmlDetails.ValidUntil)
		renew = formatAPIDate(g.nmlDetails.CertRenewAt)
		if strings.TrimSpace(g.nmlDetails.LastSeen) != "" {
			statusGot = formatClock(g.nmlDetails.LastSeen)
		}
	}
	if statusGot == "—" && updatedAt != "" {
		statusGot = formatClock(updatedAt)
	}
	setFittedText(t.cert, cert, 175)
	setFittedText(t.renew, renew, 175)
	setFittedText(t.statusGot, statusGot, 175)

	// Versions.
	guiCur := version
	guiLatest := ""
	if g.latestGUI != nil {
		guiLatest = g.latestGUI.Version
	}
	setVersionValue(t.guiVersion, guiCur, guiLatest, g.guiUpdateAvailable())

	agentCur := "—"
	if snapshot != nil {
		agentCur = firstNonEmpty(snapshot.AgentVersion, "—")
	}
	agentLatest := g.agentLatestVersion()
	setVersionValue(t.agentVersion, agentCur, agentLatest, g.agentUpdateAvailable())

	nebulaCur, nebulaLatest := "—", ""
	if g.nmlUpdates != nil {
		nebulaCur = firstNonEmpty(g.nmlUpdates.NebulaInstalled, "—")
		nebulaLatest = firstNonEmpty(g.nmlUpdates.NebulaLatest, g.nmlUpdates.NebulaInstalled)
	}
	setVersionValue(t.nebulaVersion, nebulaCur, nebulaLatest, g.nebulaUpdateAvailable())

	count := g.updateCount()
	switch {
	case count > 0:
		t.notice.Set(pluralUpdates(count), colWarnText, colWarn, true, g.onUpdateNoticeClick)
	default:
		t.notice.Set("Обновлений нет", colMuted, colWarn, false, nil)
	}
}

func formatAgentError(status, lastError string) string {
	status = strings.TrimSpace(status)
	lastError = strings.TrimSpace(lastError)
	var parts []string
	if status != "" && status != "ok" && status != "running" && status != "healthy" {
		parts = append(parts, status)
	}
	if lastError != "" {
		parts = append(parts, lastError)
	}
	if len(parts) == 0 {
		return "—"
	}
	return strings.Join(parts, ": ")
}

func setVersionValue(target *canvas.Text, current, latest string, available bool) {
	if target == nil {
		return
	}
	if available && latest != "" && compareVersions(latest, current) > 0 {
		setFittedText(target, current+" → "+latest, 175)
		target.Color = colWarnText
		target.TextStyle = fyne.TextStyle{Bold: true}
	} else {
		setFittedText(target, current, 175)
		target.Color = colText
		target.TextStyle = fyne.TextStyle{}
	}
	target.Refresh()
}
