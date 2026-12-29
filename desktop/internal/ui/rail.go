package ui

import (
	"fyne.io/fyne/v2"
	"fyne.io/fyne/v2/canvas"
	"fyne.io/fyne/v2/container"
	"fyne.io/fyne/v2/driver/desktop"
	"fyne.io/fyne/v2/layout"
	"fyne.io/fyne/v2/theme"
	"fyne.io/fyne/v2/widget"

	"github.com/cuihuir/deskhelm/desktop/internal/lang"
)

const (
	railWidth  = 72
	railItem   = 54
	pillWidth  = 48
	pillHeight = 30
	railIcon   = 20
	railText   = 11
)

// navItem is one page in the rail: an icon in a pill with a short label below.
type navItem struct {
	widget.BaseWidget
	label    lang.Text
	icon     fyne.Resource
	tapped   func()
	selected bool
	hovered  bool
	focused  bool
}

var _ desktop.Hoverable = (*navItem)(nil)
var _ fyne.Focusable = (*navItem)(nil)

func newNavItem(label lang.Text, icon fyne.Resource, tapped func()) *navItem {
	item := &navItem{label: label, icon: icon, tapped: tapped}
	item.ExtendBaseWidget(item)
	return item
}

func (n *navItem) set(selected bool) {
	if n.selected != selected {
		n.selected = selected
		n.Refresh()
	}
}

func (n *navItem) Tapped(*fyne.PointEvent)        { n.tapped() }
func (n *navItem) MouseIn(*desktop.MouseEvent)    { n.hovered = true; n.Refresh() }
func (n *navItem) MouseMoved(*desktop.MouseEvent) {}
func (n *navItem) MouseOut()                      { n.hovered = false; n.Refresh() }
func (n *navItem) FocusGained()                   { n.focused = true; n.Refresh() }
func (n *navItem) FocusLost()                     { n.focused = false; n.Refresh() }
func (n *navItem) TypedRune(rune)                 {}
func (n *navItem) TypedKey(event *fyne.KeyEvent) {
	switch event.Name {
	case fyne.KeySpace, fyne.KeyReturn, fyne.KeyEnter:
		n.tapped()
	}
}

func (n *navItem) CreateRenderer() fyne.WidgetRenderer {
	pill := canvas.NewRectangle(nil)
	pill.CornerRadius = pillHeight / 2
	text := canvas.NewText(n.label.String(), nil)
	text.TextSize = railText
	text.Alignment = fyne.TextAlignCenter
	r := &navRenderer{item: n, pill: pill, icon: canvas.NewImageFromResource(n.icon), text: text}
	r.icon.FillMode = canvas.ImageFillContain
	r.Refresh()
	return r
}

type navRenderer struct {
	item *navItem
	pill *canvas.Rectangle
	icon *canvas.Image
	text *canvas.Text
}

func (r *navRenderer) MinSize() fyne.Size { return fyne.NewSize(railWidth, railItem) }

func (r *navRenderer) Layout(size fyne.Size) {
	left := (size.Width - pillWidth) / 2
	r.pill.Move(fyne.NewPos(left, 2))
	r.pill.Resize(fyne.NewSize(pillWidth, pillHeight))
	r.icon.Move(fyne.NewPos((size.Width-railIcon)/2, 2+(pillHeight-railIcon)/2))
	r.icon.Resize(fyne.NewSquareSize(railIcon))
	height := r.text.MinSize().Height
	r.text.Move(fyne.NewPos(0, 2+pillHeight+2))
	r.text.Resize(fyne.NewSize(size.Width, height))
}

func (r *navRenderer) Refresh() {
	th, variant := r.item.Theme(), fyne.CurrentApp().Settings().ThemeVariant()
	r.text.Text = r.item.label.String()
	r.pill.FillColor = nil
	r.pill.StrokeWidth = 0
	r.icon.Resource = theme.NewThemedResource(r.item.icon)
	r.text.Color = th.Color(theme.ColorNameForeground, variant)
	switch {
	case r.item.selected:
		r.pill.FillColor = th.Color(colorPill, variant)
		r.icon.Resource = theme.NewPrimaryThemedResource(r.item.icon)
		r.text.Color = th.Color(theme.ColorNamePrimary, variant)
	case r.item.hovered:
		r.pill.FillColor = th.Color(theme.ColorNameHover, variant)
	}
	if r.item.focused {
		r.pill.StrokeWidth = 2
		r.pill.StrokeColor = th.Color(theme.ColorNamePrimary, variant)
	}
	r.pill.Refresh()
	r.icon.Refresh()
	r.text.Refresh()
}

func (r *navRenderer) Objects() []fyne.CanvasObject {
	return []fyne.CanvasObject{r.pill, r.icon, r.text}
}
func (r *navRenderer) Destroy() {}

// rail stacks the pages, with the last one, settings, at the bottom.
func rail(items []*navItem) fyne.CanvasObject {
	top := container.NewVBox()
	for _, item := range items[:len(items)-1] {
		top.Add(item)
	}
	column := container.NewBorder(top, items[len(items)-1], nil, nil)
	return container.NewHBox(
		container.NewStack(newSurface(colorRail, 0), container.New(layout.NewCustomPaddedLayout(10, 8, 0, 0), column)),
	)
}

// surface is a filled background that follows the theme.
type surface struct {
	widget.BaseWidget
	name   fyne.ThemeColorName
	radius float32
}

func newSurface(name fyne.ThemeColorName, radius float32) *surface {
	s := &surface{name: name, radius: radius}
	s.ExtendBaseWidget(s)
	return s
}

func (s *surface) CreateRenderer() fyne.WidgetRenderer {
	fill := canvas.NewRectangle(nil)
	fill.CornerRadius = s.radius
	r := &surfaceRenderer{WidgetRenderer: widget.NewSimpleRenderer(fill), surface: s, fill: fill}
	r.paint()
	return r
}

type surfaceRenderer struct {
	fyne.WidgetRenderer
	surface *surface
	fill    *canvas.Rectangle
}

func (r *surfaceRenderer) paint() {
	r.fill.FillColor = r.surface.Theme().Color(r.surface.name, fyne.CurrentApp().Settings().ThemeVariant())
}

func (r *surfaceRenderer) Refresh() {
	r.paint()
	r.fill.Refresh()
}
