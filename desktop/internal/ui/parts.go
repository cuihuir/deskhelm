package ui

import (
	"image/color"

	"fyne.io/fyne/v2"
	"fyne.io/fyne/v2/container"
	"fyne.io/fyne/v2/layout"
	"fyne.io/fyne/v2/theme"
	"fyne.io/fyne/v2/widget"

	"github.com/cuihuir/deskhelm/desktop/internal/lang"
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

// wrapped breaks anywhere in Chinese, which has no spaces to break at.
func wrapped(text string) *widget.Label {
	label := widget.NewLabel(text)
	label.Wrapping = fyne.TextWrapBreak
	if lang.Current() == lang.English {
		label.Wrapping = fyne.TextWrapWord
	}
	return label
}

func muted(text string) fyne.CanvasObject { return soften(wrapped(text)) }

// soften marks secondary text. Fyne draws it in the disabled color, which is
// too faint to read, so only that text gets a clearer gray.
func soften(label *widget.Label) fyne.CanvasObject {
	label.Importance = widget.LowImportance
	return container.NewThemeOverride(label, readable{theme.Current()})
}

type readable struct{ fyne.Theme }

func (r readable) Color(name fyne.ThemeColorName, variant fyne.ThemeVariant) color.Color {
	if name != theme.ColorNameDisabled {
		return r.Theme.Color(name, variant)
	}
	if own, ok := r.Theme.(palette); ok {
		variant = own.variant(variant)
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
	return container.NewBorder(nil, nil, nil, right, container.New(layout.NewCustomPaddedVBoxLayout(-12), text...))
}

const (
	cardRadius = 14
	cardGap    = 10
)

// card groups rows on one rounded surface, divided by hairlines.
func card(rows ...fyne.CanvasObject) fyne.CanvasObject {
	list := container.NewVBox()
	for index, entry := range rows {
		if index > 0 {
			list.Add(widget.NewSeparator())
		}
		list.Add(entry)
	}
	return container.NewStack(newSurface(colorCard, cardRadius), container.New(layout.NewCustomPaddedLayout(6, 6, 8, 12), list))
}

// tile is a small card on the overview: an icon and a name, then the state.
func tile(icon fyne.Resource, name, detail string, importance widget.Importance, action fyne.CanvasObject, tapped func()) fyne.CanvasObject {
	status := wrapped(detail)
	var state fyne.CanvasObject = status
	if importance == quiet {
		state = soften(status)
	} else {
		status.Importance = importance
	}
	title := widget.NewLabel(name)
	title.Truncation = fyne.TextTruncateEllipsis
	head := container.NewBorder(nil, nil, container.New(layout.NewCustomPaddedLayout(0, 0, 8, 0), widget.NewIcon(icon)), action, title)
	return newTappable(container.NewStack(newSurface(colorCard, cardRadius),
		container.New(layout.NewCustomPaddedLayout(8, 8, 6, 8), container.New(layout.NewCustomPaddedVBoxLayout(-6), head, state))), tapped)
}

// tiles lays them out in two equal columns.
func tiles(items ...fyne.CanvasObject) fyne.CanvasObject {
	return container.New(pairLayout{}, items...)
}

type pairLayout struct{}

func (pairLayout) cell(objects []fyne.CanvasObject) (cell fyne.Size) {
	for _, object := range objects {
		cell = cell.Max(object.MinSize())
	}
	return cell
}

func (l pairLayout) MinSize(objects []fyne.CanvasObject) fyne.Size {
	cell, rows := l.cell(objects), float32((len(objects)+1)/2)
	return fyne.NewSize(2*cell.Width+cardGap, rows*cell.Height+(rows-1)*cardGap)
}

func (l pairLayout) Layout(objects []fyne.CanvasObject, size fyne.Size) {
	width := (size.Width - cardGap) / 2
	for _, object := range objects {
		// Wrapped text knows its height only at its final width.
		object.Resize(fyne.NewSize(width, object.Size().Height))
	}
	height := l.cell(objects).Height
	for index, object := range objects {
		object.Move(fyne.NewPos(float32(index%2)*(width+cardGap), float32(index/2)*(height+cardGap)))
		object.Resize(fyne.NewSize(width, height))
	}
}
