package main

import (
	"image/color"

	"fyne.io/fyne/v2"
	"fyne.io/fyne/v2/theme"
)

// nebulaTheme is a dark navy/cyan theme inspired by the NML GUI variant 1.
type nebulaTheme struct{}

var nebulaPalette = map[fyne.ThemeColorName]color.Color{
	theme.ColorNameBackground:          color.NRGBA{R: 0x0b, G: 0x12, B: 0x20, A: 0xff},
	theme.ColorNameForeground:          color.NRGBA{R: 0xe2, G: 0xe8, B: 0xf0, A: 0xff},
	theme.ColorNameButton:              color.NRGBA{R: 0x1e, G: 0x29, B: 0x3b, A: 0xff},
	theme.ColorNameDisabledButton:      color.NRGBA{R: 0x13, G: 0x1c, B: 0x2c, A: 0xff},
	theme.ColorNameDisabled:            color.NRGBA{R: 0x64, G: 0x74, B: 0x8b, A: 0xff},
	theme.ColorNamePlaceHolder:         color.NRGBA{R: 0x64, G: 0x74, B: 0x8b, A: 0xff},
	theme.ColorNamePrimary:             color.NRGBA{R: 0x22, G: 0xd3, B: 0xee, A: 0xff},
	theme.ColorNameForegroundOnPrimary: color.NRGBA{R: 0x08, G: 0x2f, B: 0x49, A: 0xff},
	theme.ColorNameHover:               color.NRGBA{R: 0x1e, G: 0x3a, B: 0x5f, A: 0xff},
	theme.ColorNameFocus:               color.NRGBA{R: 0x22, G: 0xd3, B: 0xee, A: 0x80},
	theme.ColorNameInputBackground:     color.NRGBA{R: 0x12, G: 0x1c, B: 0x2e, A: 0xff},
	theme.ColorNameInputBorder:         color.NRGBA{R: 0x33, G: 0x41, B: 0x55, A: 0xff},
	theme.ColorNameSeparator:           color.NRGBA{R: 0x1e, G: 0x29, B: 0x3b, A: 0xff},
	theme.ColorNameOverlayBackground:   color.NRGBA{R: 0x0f, G: 0x17, B: 0x2a, A: 0xff},
	theme.ColorNameMenuBackground:      color.NRGBA{R: 0x11, G: 0x1a, B: 0x2b, A: 0xff},
	theme.ColorNameHeaderBackground:    color.NRGBA{R: 0x11, G: 0x1a, B: 0x2b, A: 0xff},
	theme.ColorNameSuccess:             color.NRGBA{R: 0x22, G: 0xc5, B: 0x5e, A: 0xff},
	theme.ColorNameWarning:             color.NRGBA{R: 0xf5, G: 0x9e, B: 0x0b, A: 0xff},
	theme.ColorNameError:               color.NRGBA{R: 0xef, G: 0x44, B: 0x44, A: 0xff},
	theme.ColorNameHyperlink:           color.NRGBA{R: 0x22, G: 0xd3, B: 0xee, A: 0xff},
	theme.ColorNameSelection:           color.NRGBA{R: 0x16, G: 0x4e, B: 0x63, A: 0xff},
	theme.ColorNameScrollBar:           color.NRGBA{R: 0x33, G: 0x41, B: 0x55, A: 0xff},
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
	case theme.SizeNamePadding:
		return 4
	case theme.SizeNameInnerPadding:
		return 4
	case theme.SizeNameLineSpacing:
		return 2
	case theme.SizeNameInlineIcon:
		return 16
	case theme.SizeNameText:
		return 12
	case theme.SizeNameCaptionText:
		return 10
	case theme.SizeNameSubHeadingText:
		return 14
	case theme.SizeNameHeadingText:
		return 18
	}
	return theme.DefaultTheme().Size(name)
}
