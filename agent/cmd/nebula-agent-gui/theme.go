package main

import (
	"image/color"

	"fyne.io/fyne/v2"
	"fyne.io/fyne/v2/theme"
)

const (
	fontHeading float32 = 13
	fontBody    float32 = 11.5
)

var (
	colBg        = color.NRGBA{R: 0x0b, G: 0x12, B: 0x20, A: 0xff}
	colCard      = color.NRGBA{R: 0x12, G: 0x1c, B: 0x2e, A: 0xff}
	colBorder    = color.NRGBA{R: 0x33, G: 0x41, B: 0x55, A: 0xff}
	colSeparator = color.NRGBA{R: 0x1e, G: 0x29, B: 0x3b, A: 0xff}
	colText      = color.NRGBA{R: 0xe2, G: 0xe8, B: 0xf0, A: 0xff}
	colText2     = color.NRGBA{R: 0x94, G: 0xa3, B: 0xb8, A: 0xff}
	colMuted     = color.NRGBA{R: 0x64, G: 0x74, B: 0x8b, A: 0xff}
	colAccent    = color.NRGBA{R: 0x22, G: 0xd3, B: 0xee, A: 0xff}
	colOk        = color.NRGBA{R: 0x22, G: 0xc5, B: 0x5e, A: 0xff}
	colWarn      = color.NRGBA{R: 0xf5, G: 0x9e, B: 0x0b, A: 0xff}
	colWarnText  = color.NRGBA{R: 0xfb, G: 0xbf, B: 0x24, A: 0xff}
	colError     = color.NRGBA{R: 0xf8, G: 0x71, B: 0x71, A: 0xff}
	colButton    = color.NRGBA{R: 0x1e, G: 0x29, B: 0x3b, A: 0xff}
	colInput     = color.NRGBA{R: 0x0f, G: 0x17, B: 0x2a, A: 0xff}
	colIconBg    = color.NRGBA{R: 0x12, G: 0x34, B: 0x49, A: 0xff}
)

type nebulaTheme struct{}

var nebulaPalette = map[fyne.ThemeColorName]color.Color{
	theme.ColorNameBackground:          colBg,
	theme.ColorNameForeground:          colText,
	theme.ColorNameButton:              colButton,
	theme.ColorNameDisabledButton:      color.NRGBA{R: 0x13, G: 0x1c, B: 0x2c, A: 0xff},
	theme.ColorNameDisabled:            colMuted,
	theme.ColorNamePlaceHolder:         colMuted,
	theme.ColorNamePrimary:             colAccent,
	theme.ColorNameForegroundOnPrimary: color.NRGBA{R: 0x08, G: 0x2f, B: 0x49, A: 0xff},
	theme.ColorNameHover:               color.NRGBA{R: 0x1e, G: 0x3a, B: 0x5f, A: 0xff},
	theme.ColorNameFocus:               color.NRGBA{R: 0x22, G: 0xd3, B: 0xee, A: 0x80},
	theme.ColorNameInputBackground:     colInput,
	theme.ColorNameInputBorder:         colBorder,
	theme.ColorNameSeparator:           colSeparator,
	theme.ColorNameOverlayBackground:   colInput,
	theme.ColorNameMenuBackground:      color.NRGBA{R: 0x11, G: 0x1a, B: 0x2b, A: 0xff},
	theme.ColorNameHeaderBackground:    color.NRGBA{R: 0x11, G: 0x1a, B: 0x2b, A: 0xff},
	theme.ColorNameSuccess:             colOk,
	theme.ColorNameWarning:             colWarn,
	theme.ColorNameError:               colError,
	theme.ColorNameHyperlink:           colAccent,
	theme.ColorNameSelection:           color.NRGBA{R: 0x16, G: 0x4e, B: 0x63, A: 0xff},
	theme.ColorNameScrollBar:           colBorder,
	theme.ColorNameScrollBarBackground: color.NRGBA{R: 0x11, G: 0x1a, B: 0x2b, A: 0xff},
}

func (t *nebulaTheme) Color(name fyne.ThemeColorName, _ fyne.ThemeVariant) color.Color {
	if c, ok := nebulaPalette[name]; ok {
		return c
	}
	return theme.DefaultTheme().Color(name, theme.VariantDark)
}

func (t *nebulaTheme) Font(style fyne.TextStyle) fyne.Resource {
	return theme.DefaultTheme().Font(style)
}

func (t *nebulaTheme) Icon(name fyne.ThemeIconName) fyne.Resource {
	return theme.DefaultTheme().Icon(name)
}

func (t *nebulaTheme) Size(name fyne.ThemeSizeName) float32 {
	switch name {
	case theme.SizeNamePadding, theme.SizeNameInnerPadding:
		return 4
	case theme.SizeNameLineSpacing:
		return 2
	case theme.SizeNameInlineIcon:
		return 15
	case theme.SizeNameText, theme.SizeNameCaptionText:
		return fontBody
	case theme.SizeNameSubHeadingText, theme.SizeNameHeadingText:
		return fontHeading
	case theme.SizeNameInputRadius, theme.SizeNameSelectionRadius:
		return 5
	case theme.SizeNameInputBorder, theme.SizeNameSeparatorThickness:
		return 1
	case theme.SizeNameScrollBar:
		return 8
	case theme.SizeNameScrollBarSmall:
		return 4
	case theme.SizeNameScrollBarRadius:
		return 4
	}
	return theme.DefaultTheme().Size(name)
}
