package ui

import (
	_ "embed"

	"fyne.io/fyne/v2"
	"fyne.io/fyne/v2/theme"
)

// MenuIcon is a copy of the web page's icon for the application menu. The window
// and the tray use a picture of it, since Fyne draws this SVG without its round
// corners and full strokes.
//
//go:embed icons/app.svg
var MenuIcon []byte

//go:embed icons/app.png
var appPNG []byte

var appIcon = fyne.NewStaticResource("app.png", appPNG)

// Material icons (Apache-2.0) that Fyne's own set, from the same source, lacks.
var (
	//go:embed icons/phone.svg
	phoneSVG []byte
	//go:embed icons/wifi.svg
	wifiSVG []byte
	//go:embed icons/web.svg
	webSVG []byte

	phoneIcon = theme.NewThemedResource(fyne.NewStaticResource("phone.svg", phoneSVG))
	wifiIcon  = theme.NewThemedResource(fyne.NewStaticResource("wifi.svg", wifiSVG))
	webIcon   = theme.NewThemedResource(fyne.NewStaticResource("web.svg", webSVG))
)
