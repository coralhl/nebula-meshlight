package main

import (
	"image/color"
	"strings"

	"fyne.io/fyne/v2"
	"fyne.io/fyne/v2/canvas"
	"fyne.io/fyne/v2/container"
	"fyne.io/fyne/v2/driver/desktop"
	"fyne.io/fyne/v2/widget"
	ttwidget "github.com/dweymouth/fyne-tooltip/widget"
)

func newSizedText(value string, size float32, color color.Color, bold bool) *canvas.Text {
	t := canvas.NewText(value, color)
	t.TextSize = size
	t.TextStyle = fyne.TextStyle{Bold: bold}
	return t
}

func setSizedText(t *canvas.Text, value string) {
	if t == nil || t.Text == value {
		return
	}
	t.Text = value
	t.Refresh()
}

func fitText(value string, maxWidth, size float32, bold bool) string {
	style := fyne.TextStyle{Bold: bold}
	if fyne.MeasureText(value, size, style).Width <= maxWidth {
		return value
	}
	runes := []rune(value)
	for len(runes) > 0 {
		runes = runes[:len(runes)-1]
		candidate := string(runes) + "…"
		if fyne.MeasureText(candidate, size, style).Width <= maxWidth {
			return candidate
		}
	}
	return "…"
}

func wrapText(value string, maxWidth, size float32, bold bool) string {
	style := fyne.TextStyle{Bold: bold}
	var result []string
	for _, paragraph := range strings.Split(value, "\n") {
		words := strings.Fields(paragraph)
		if len(words) == 0 {
			result = append(result, "")
			continue
		}
		line := ""
		for _, word := range words {
			candidate := word
			if line != "" {
				candidate = line + " " + word
			}
			if line == "" || fyne.MeasureText(candidate, size, style).Width <= maxWidth {
				line = candidate
				continue
			}
			result = append(result, line)
			line = word
		}
		if line != "" {
			result = append(result, line)
		}
	}
	return strings.Join(result, "\n")
}

func setFittedText(t *canvas.Text, value string, maxWidth float32) {
	if t == nil {
		return
	}
	value = fitText(value, maxWidth, t.TextSize, t.TextStyle.Bold)
	setSizedText(t, value)
}

func addRect(parent *fyne.Container, x, y, w, h float32, fill, stroke color.Color, radius float32) *canvas.Rectangle {
	r := canvas.NewRectangle(fill)
	r.CornerRadius = radius
	if stroke != nil {
		r.StrokeColor = stroke
		r.StrokeWidth = 1
	}
	r.Resize(fyne.NewSize(w, h))
	r.Move(fyne.NewPos(x, y))
	parent.Add(r)
	return r
}

func addCircle(parent *fyne.Container, x, y, size float32, fill color.Color) *canvas.Circle {
	c := canvas.NewCircle(fill)
	c.Resize(fyne.NewSize(size, size))
	c.Move(fyne.NewPos(x, y))
	parent.Add(c)
	return c
}

func addText(parent *fyne.Container, t *canvas.Text, x, y float32) *canvas.Text {
	t.Move(fyne.NewPos(x, y))
	parent.Add(t)
	return t
}

// fixedLayout keeps absolutely positioned children at their coordinates while
// reporting a fixed minimum size, so Fyne cannot grow the 640x480 window.
type fixedLayout struct {
	width  float32
	height float32
}

func (fixedLayout) Layout([]fyne.CanvasObject, fyne.Size) {}

func (f fixedLayout) MinSize([]fyne.CanvasObject) fyne.Size {
	return fyne.NewSize(f.width, f.height)
}

func newFixedRoot() *fyne.Container {
	return container.New(fixedLayout{width: 640, height: 480})
}

func newSecretEntry() *widget.Entry {
	e := widget.NewEntry()
	e.Password = true
	e.Wrapping = fyne.TextWrap(fyne.TextTruncateClip)
	return e
}

// textBlock renders multi-line text as separate single-line canvas.Text
// objects. It supports optional wrapping and monospace text and always aligns
// lines to the top-left corner.
type textBlock struct {
	widget.BaseWidget
	text      string
	textColor color.Color
	size      float32
	bold      bool
	monospace bool
	maxWidth  float32
	lineGap   float32
}

func newTextBlock(text string, textColor color.Color, size float32, bold, monospace bool, maxWidth float32) *textBlock {
	b := &textBlock{
		textColor: textColor,
		size:      size,
		bold:      bold,
		monospace: monospace,
		maxWidth:  maxWidth,
		lineGap:   3,
	}
	b.ExtendBaseWidget(b)
	b.SetText(text)
	return b
}

func (b *textBlock) SetText(text string) {
	text = strings.ReplaceAll(text, "\r\n", "\n")
	text = strings.ReplaceAll(text, "\r", "\n")
	if b.maxWidth > 0 {
		text = wrapText(text, b.maxWidth, b.size, b.bold)
	}
	b.text = text
	b.Refresh()
	b.Resize(b.MinSize())
}

func (b *textBlock) Text() string {
	if b == nil {
		return ""
	}
	return b.text
}

func (b *textBlock) style() fyne.TextStyle {
	return fyne.TextStyle{Bold: b.bold, Monospace: b.monospace}
}

func (b *textBlock) lineHeight() float32 {
	h := fyne.MeasureText("Ag", b.size, b.style()).Height
	if h < b.size {
		h = b.size
	}
	return h + b.lineGap
}

func (b *textBlock) lines() []string {
	return strings.Split(b.text, "\n")
}

func (b *textBlock) MinSize() fyne.Size {
	lines := b.lines()
	var maxWidth float32
	for _, line := range lines {
		if w := fyne.MeasureText(line, b.size, b.style()).Width; w > maxWidth {
			maxWidth = w
		}
	}
	if maxWidth < 1 {
		maxWidth = 1
	}
	return fyne.NewSize(maxWidth, float32(len(lines))*b.lineHeight())
}

func (b *textBlock) CreateRenderer() fyne.WidgetRenderer {
	return &textBlockRenderer{block: b}
}

type textBlockRenderer struct {
	block *textBlock
	lines []*canvas.Text
}

func (r *textBlockRenderer) Refresh() {
	lines := r.block.lines()
	for len(r.lines) < len(lines) {
		r.lines = append(r.lines, canvas.NewText("", r.block.textColor))
	}
	for i, t := range r.lines {
		if i < len(lines) {
			t.Text = lines[i]
			t.Color = r.block.textColor
			t.TextSize = r.block.size
			t.TextStyle = r.block.style()
			t.Alignment = fyne.TextAlignLeading
			t.Hidden = false
		} else {
			t.Hidden = true
		}
		t.Refresh()
	}
	r.Layout(r.block.Size())
}

func (r *textBlockRenderer) Layout(fyne.Size) {
	lineHeight := r.block.lineHeight()
	var y float32
	for _, t := range r.lines {
		if t.Hidden {
			continue
		}
		t.Resize(fyne.NewSize(t.MinSize().Width, lineHeight))
		t.Move(fyne.NewPos(0, y))
		y += lineHeight
	}
}

func (r *textBlockRenderer) MinSize() fyne.Size {
	return r.block.MinSize()
}

func (r *textBlockRenderer) Objects() []fyne.CanvasObject {
	objects := make([]fyne.CanvasObject, len(r.lines))
	for i, t := range r.lines {
		objects[i] = t
	}
	return objects
}

func (r *textBlockRenderer) Destroy() {}

// ---------- Buttons ----------

type textButton struct {
	widget.BaseWidget
	ttwidget.ToolTipWidgetExtend
	label    string
	enabled  bool
	hovered  bool
	onTapped func()
}

func newTextButton(label string, onTapped func()) *textButton {
	b := &textButton{label: label, enabled: true, onTapped: onTapped}
	b.ExtendBaseWidget(b)
	return b
}

func (b *textButton) ExtendBaseWidget(wid fyne.Widget) {
	b.ExtendToolTipWidget(wid)
	b.BaseWidget.ExtendBaseWidget(wid)
}

func (b *textButton) SetLabel(label string) {
	b.label = label
	b.Refresh()
}

func (b *textButton) SetEnabled(enabled bool) {
	b.enabled = enabled
	b.Refresh()
}

func (b *textButton) Tapped(*fyne.PointEvent) {
	if b.enabled && b.onTapped != nil {
		b.onTapped()
	}
}

func (b *textButton) MouseIn(e *desktop.MouseEvent) {
	b.ToolTipWidgetExtend.MouseIn(e)
	b.hovered = true
	b.Refresh()
}
func (b *textButton) MouseMoved(e *desktop.MouseEvent) { b.ToolTipWidgetExtend.MouseMoved(e) }
func (b *textButton) MouseOut() {
	b.ToolTipWidgetExtend.MouseOut()
	b.hovered = false
	b.Refresh()
}
func (b *textButton) Cursor() desktop.Cursor {
	if b.enabled {
		return desktop.PointerCursor
	}
	return desktop.DefaultCursor
}
func (b *textButton) CreateRenderer() fyne.WidgetRenderer {
	bg := canvas.NewRectangle(colButton)
	bg.CornerRadius = 5
	bg.StrokeColor = colBorder
	bg.StrokeWidth = 1
	label := canvas.NewText(b.label, colText)
	label.TextSize = fontBody
	label.TextStyle = fyne.TextStyle{Bold: true}
	label.Alignment = fyne.TextAlignCenter
	return &textButtonRenderer{button: b, bg: bg, label: label}
}

type textButtonRenderer struct {
	button *textButton
	bg     *canvas.Rectangle
	label  *canvas.Text
}

func (r *textButtonRenderer) Layout(size fyne.Size) {
	r.bg.Resize(size)
	textH := r.label.MinSize().Height
	r.label.Resize(fyne.NewSize(size.Width, textH))
	r.label.Move(fyne.NewPos(0, (size.Height-textH)/2))
}
func (r *textButtonRenderer) MinSize() fyne.Size { return fyne.NewSize(80, 32) }
func (r *textButtonRenderer) Refresh() {
	fill := colButton
	if r.button.hovered && r.button.enabled {
		fill = color.NRGBA{R: 0x1e, G: 0x3a, B: 0x5f, A: 0xff}
	}
	if !r.button.enabled {
		fill = color.NRGBA{R: 0x13, G: 0x1c, B: 0x2c, A: 0xff}
	}
	r.bg.FillColor = fill
	r.bg.Refresh()
	r.label.Text = r.button.label
	if r.button.enabled {
		r.label.Color = colText
	} else {
		r.label.Color = colMuted
	}
	r.label.Refresh()
	r.bg.Refresh()
}
func (r *textButtonRenderer) Objects() []fyne.CanvasObject {
	return []fyne.CanvasObject{r.bg, r.label}
}
func (r *textButtonRenderer) Destroy() {}

type iconButton struct {
	widget.BaseWidget
	ttwidget.ToolTipWidgetExtend
	glyph    string
	glyphCol color.Color
	enabled  bool
	hovered  bool
	onTapped func()
}

func newIconButton(glyph string, glyphColor color.Color, tooltip string, onTapped func()) *iconButton {
	b := &iconButton{glyph: glyph, glyphCol: glyphColor, enabled: true, onTapped: onTapped}
	b.ExtendBaseWidget(b)
	b.SetToolTip(tooltip)
	return b
}

func (b *iconButton) ExtendBaseWidget(wid fyne.Widget) {
	b.ExtendToolTipWidget(wid)
	b.BaseWidget.ExtendBaseWidget(wid)
}

func (b *iconButton) SetEnabled(enabled bool) {
	b.enabled = enabled
	b.Refresh()
}

func (b *iconButton) Tapped(*fyne.PointEvent) {
	if b.enabled && b.onTapped != nil {
		b.onTapped()
	}
}

func (b *iconButton) MouseIn(e *desktop.MouseEvent) {
	b.ToolTipWidgetExtend.MouseIn(e)
	b.hovered = true
	b.Refresh()
}
func (b *iconButton) MouseMoved(e *desktop.MouseEvent) { b.ToolTipWidgetExtend.MouseMoved(e) }
func (b *iconButton) MouseOut() {
	b.ToolTipWidgetExtend.MouseOut()
	b.hovered = false
	b.Refresh()
}
func (b *iconButton) Cursor() desktop.Cursor {
	if b.enabled {
		return desktop.PointerCursor
	}
	return desktop.DefaultCursor
}
func (b *iconButton) CreateRenderer() fyne.WidgetRenderer {
	bg := canvas.NewRectangle(colButton)
	bg.CornerRadius = 5
	bg.StrokeColor = colBorder
	bg.StrokeWidth = 1
	glyph := canvas.NewText(b.glyph, b.glyphCol)
	glyph.TextSize = 15
	glyph.TextStyle = fyne.TextStyle{Bold: true}
	glyph.Alignment = fyne.TextAlignCenter
	return &iconButtonRenderer{button: b, bg: bg, glyph: glyph}
}

type iconButtonRenderer struct {
	button *iconButton
	bg     *canvas.Rectangle
	glyph  *canvas.Text
}

func (r *iconButtonRenderer) Layout(size fyne.Size) {
	r.bg.Resize(size)
	glyphSize := r.glyph.MinSize()
	r.glyph.Resize(fyne.NewSize(size.Width, glyphSize.Height))
	r.glyph.Move(fyne.NewPos(0, (size.Height-glyphSize.Height)/2))
}
func (r *iconButtonRenderer) MinSize() fyne.Size { return fyne.NewSize(32, 32) }
func (r *iconButtonRenderer) Refresh() {
	fill := colButton
	if r.button.hovered && r.button.enabled {
		fill = color.NRGBA{R: 0x1e, G: 0x3a, B: 0x5f, A: 0xff}
	}
	if !r.button.enabled {
		fill = color.NRGBA{R: 0x13, G: 0x1c, B: 0x2c, A: 0xff}
	}
	r.bg.FillColor = fill
	r.bg.Refresh()
	r.glyph.Text = r.button.glyph
	if r.button.enabled {
		r.glyph.Color = r.button.glyphCol
	} else {
		r.glyph.Color = colMuted
	}
	r.glyph.Refresh()
}
func (r *iconButtonRenderer) Objects() []fyne.CanvasObject {
	return []fyne.CanvasObject{r.bg, r.glyph}
}
func (r *iconButtonRenderer) Destroy() {}

// ---------- Notice ----------

type noticeWidget struct {
	widget.BaseWidget
	ttwidget.ToolTipWidgetExtend
	text     string
	textCol  color.Color
	dotCol   color.Color
	showDot  bool
	onTapped func()
}

func newNoticeWidget() *noticeWidget {
	n := &noticeWidget{text: "Обновлений нет", textCol: colMuted, showDot: false}
	n.ExtendBaseWidget(n)
	return n
}

func (n *noticeWidget) ExtendBaseWidget(wid fyne.Widget) {
	n.ExtendToolTipWidget(wid)
	n.BaseWidget.ExtendBaseWidget(wid)
}

func (n *noticeWidget) Set(text string, textCol, dotCol color.Color, showDot bool, onTapped func()) {
	n.text = text
	n.textCol = textCol
	n.dotCol = dotCol
	n.showDot = showDot
	n.onTapped = onTapped
	n.Refresh()
}

func (n *noticeWidget) Tapped(*fyne.PointEvent) {
	if n.onTapped != nil {
		n.onTapped()
	}
}

func (n *noticeWidget) MouseIn(e *desktop.MouseEvent) {
	n.ToolTipWidgetExtend.MouseIn(e)
}
func (n *noticeWidget) MouseMoved(e *desktop.MouseEvent) { n.ToolTipWidgetExtend.MouseMoved(e) }
func (n *noticeWidget) MouseOut()                        { n.ToolTipWidgetExtend.MouseOut() }
func (n *noticeWidget) Cursor() desktop.Cursor {
	if n.onTapped != nil {
		return desktop.PointerCursor
	}
	return desktop.DefaultCursor
}
func (n *noticeWidget) CreateRenderer() fyne.WidgetRenderer {
	dot := canvas.NewCircle(colWarn)
	label := canvas.NewText(n.text, n.textCol)
	label.TextSize = fontBody
	label.TextStyle = fyne.TextStyle{Bold: true}
	return &noticeRenderer{notice: n, dot: dot, label: label}
}

type noticeRenderer struct {
	notice *noticeWidget
	dot    *canvas.Circle
	label  *canvas.Text
}

func (r *noticeRenderer) Layout(size fyne.Size) {
	r.dot.Resize(fyne.NewSize(6, 6))
	r.dot.Move(fyne.NewPos(0, (size.Height-6)/2))
	textSize := r.label.MinSize()
	r.label.Resize(fyne.NewSize(size.Width-12, textSize.Height))
	r.label.Move(fyne.NewPos(12, (size.Height-textSize.Height)/2))
}
func (r *noticeRenderer) MinSize() fyne.Size { return fyne.NewSize(200, 22) }
func (r *noticeRenderer) Refresh() {
	r.dot.FillColor = r.notice.dotCol
	r.dot.Hidden = !r.notice.showDot
	r.dot.Refresh()
	r.label.Text = r.notice.text
	r.label.Color = r.notice.textCol
	r.label.Refresh()
}
func (r *noticeRenderer) Objects() []fyne.CanvasObject {
	return []fyne.CanvasObject{r.dot, r.label}
}
func (r *noticeRenderer) Destroy() {}
