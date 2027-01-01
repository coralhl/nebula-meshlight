package main

import (
	"strings"

	"fyne.io/fyne/v2"
	"fyne.io/fyne/v2/container"
)

type logsTab struct {
	container *fyne.Container
	scroll    *container.Scroll
	block     *textBlock
}

func newLogsTab() *logsTab {
	root := newFixedRoot()
	addRect(root, 10, 122, 620, 348, colCard, colBorder, 6)
	addText(root, newSizedText("Лог агента", fontHeading, colText, true), 20, 132)

	block := newTextBlock("Логов пока нет", colText2, fontBody, false, true, 0)
	block.lineGap = 2
	block.SetText("Логов пока нет")
	scroll := container.NewScroll(block)
	scroll.Move(fyne.NewPos(20, 158))
	scroll.Resize(fyne.NewSize(600, 302))
	root.Add(scroll)
	return &logsTab{container: root, scroll: scroll, block: block}
}

func (t *logsTab) SetLogs(lines []string, fallback string) {
	if t == nil || t.block == nil {
		return
	}
	localized := make([]string, 0, len(lines))
	for _, line := range lines {
		localized = append(localized, localizeLogLine(line))
	}
	value := strings.Join(localized, "\n")
	if strings.TrimSpace(value) == "" {
		value = fallback
	}
	if t.block.Text() == value {
		return
	}
	t.block.SetText(value)
	t.block.Resize(t.block.MinSize())
	t.scroll.Refresh()
}
