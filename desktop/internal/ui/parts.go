package ui

import (
	"image/color"

	"fyne.io/fyne/v2"
	"fyne.io/fyne/v2/container"
	"fyne.io/fyne/v2/layout"
	"fyne.io/fyne/v2/theme"
	"fyne.io/fyne/v2/widget"
)

func heading(text string) *widget.Label {
	label := widget.NewLabel(text)
	label.SizeName = theme.SizeNameHeadingText
	return label
}

func section(text string) *widget.Label {
	label := wrapped(text)
	label.SizeName = theme.SizeNameSubHeadingText
	return label
}

// wrapped breaks anywhere: Chinese text has no spaces to break at.
func wrapped(text string) *widget.Label {
	label := widget.NewLabel(text)
	label.Wrapping = fyne.TextWrapBreak
	return label
}

func muted(text string) fyne.CanvasObject { return soften(wrapped(text)) }

// soften marks secondary text. Fyne draws it in the disabled color, which is
// too faint to read, so only that text gets a clearer gray.
func soften(label *widget.Label) fyne.CanvasObject {
	label.Importance = widget.LowImportance
	return container.NewThemeOverride(label, readable{theme.Current()})
}

// contrasted darkens Fyne's status colors, which are hard to read on white.
type contrasted struct{ fyne.Theme }

func (c contrasted) Color(name fyne.ThemeColorName, variant fyne.ThemeVariant) color.Color {
	if variant == theme.VariantLight {
		switch name {
		case theme.ColorNameSuccess:
			return color.NRGBA{R: 0x1b, G: 0x7a, B: 0x34, A: 0xff}
		case theme.ColorNameWarning:
			return color.NRGBA{R: 0x9a, G: 0x52, B: 0x00, A: 0xff}
		}
	}
	return c.Theme.Color(name, variant)
}

type readable struct{ fyne.Theme }

func (r readable) Color(name fyne.ThemeColorName, variant fyne.ThemeVariant) color.Color {
	if name != theme.ColorNameDisabled {
		return r.Theme.Color(name, variant)
	}
	if variant == theme.VariantLight {
		return color.Gray{Y: 0x5c}
	}
	return color.Gray{Y: 0xa8}
}

func warning(text string) *widget.Label {
	label := wrapped(text)
	label.Importance = widget.WarningImportance
	return label
}

// row shows a name, its state below, and its actions on the right.
func row(name, detail string, importance widget.Importance, actions ...fyne.CanvasObject) fyne.CanvasObject {
	title := wrapped(name)
	text := []fyne.CanvasObject{title}
	if detail != "" {
		status := wrapped(detail)
		if importance == widget.LowImportance {
			text = append(text, soften(status))
		} else {
			status.Importance = importance
			text = append(text, status)
		}
	}
	var right fyne.CanvasObject
	if len(actions) > 0 {
		right = container.NewCenter(container.NewHBox(actions...))
	}
	return container.NewBorder(nil, widget.NewSeparator(), nil, right, container.New(layout.NewCustomPaddedVBoxLayout(-12), text...))
}
