package ui

import (
	"image/color"

	"fyne.io/fyne/v2"
	"fyne.io/fyne/v2/theme"
)

const (
	colorRail fyne.ThemeColorName = "deskhelm-rail"
	colorCard fyne.ThemeColorName = "deskhelm-card"
	colorPill fyne.ThemeColorName = "deskhelm-pill"
)

// palette carries the colors of the DeskHelm web page, with rounder controls.
type palette struct {
	fyne.Theme
	appearance string
}

const (
	appearanceKey    = "appearance"
	appearanceSystem = "system"
	appearanceLight  = "light"
	appearanceDark   = "dark"
)

// variant is the user's choice, or the system's where they made none.
func (p palette) variant(system fyne.ThemeVariant) fyne.ThemeVariant {
	switch p.appearance {
	case appearanceLight:
		return theme.VariantLight
	case appearanceDark:
		return theme.VariantDark
	}
	return system
}

func rgb(value uint32) color.Color {
	return color.NRGBA{R: uint8(value >> 16), G: uint8(value >> 8), B: uint8(value), A: 0xff}
}

var lightColors = map[fyne.ThemeColorName]color.Color{
	theme.ColorNameBackground:        rgb(0xf4f5f8),
	theme.ColorNameOverlayBackground: rgb(0xffffff),
	theme.ColorNameButton:            rgb(0xe9ecf3),
	theme.ColorNameForeground:        rgb(0x16181d),
	theme.ColorNamePrimary:           rgb(0x2f62f0),
	theme.ColorNameSeparator:         rgb(0xe4e6ea),
	// Fyne's own are hard to read on white.
	theme.ColorNameSuccess:  rgb(0x1b7a34),
	theme.ColorNameWarning:  rgb(0x9a5200),
	theme.ColorNameError:    rgb(0xd13f3a),
	theme.ColorNameDisabled: rgb(0x8b919d),
	colorRail:               rgb(0xffffff),
	colorCard:               rgb(0xffffff),
	colorPill:               rgb(0xdde6fd),
}

var darkColors = map[fyne.ThemeColorName]color.Color{
	theme.ColorNameBackground:          rgb(0x0e0f12),
	theme.ColorNameOverlayBackground:   rgb(0x1b1e23),
	theme.ColorNameButton:              rgb(0x2a2f38),
	theme.ColorNameForeground:          rgb(0xe9ebf0),
	theme.ColorNamePrimary:             rgb(0x7da2ff),
	theme.ColorNameForegroundOnPrimary: rgb(0x0b1b45),
	theme.ColorNameSeparator:           rgb(0x2a2e36),
	theme.ColorNameSuccess:             rgb(0x4fc483),
	theme.ColorNameWarning:             rgb(0xe6b450),
	theme.ColorNameError:               rgb(0xf2706a),
	theme.ColorNameDisabled:            rgb(0x767c89),
	colorRail:                          rgb(0x14161a),
	colorCard:                          rgb(0x1a1d22),
	colorPill:                          rgb(0x26345a),
}

func (p palette) Color(name fyne.ThemeColorName, variant fyne.ThemeVariant) color.Color {
	variant = p.variant(variant)
	colors := darkColors
	if variant == theme.VariantLight {
		colors = lightColors
	}
	if found, ok := colors[name]; ok {
		return found
	}
	return p.Theme.Color(name, variant)
}

func (p palette) Size(name fyne.ThemeSizeName) float32 {
	switch name {
	case theme.SizeNameInputRadius, theme.SizeNameSelectionRadius, theme.SizeNameButtonRadius, theme.SizeNameDialogRadius:
		return 10
	case theme.SizeNameHeadingText:
		return 21
	case theme.SizeNameSubHeadingText:
		return 15
	}
	return p.Theme.Size(name)
}
