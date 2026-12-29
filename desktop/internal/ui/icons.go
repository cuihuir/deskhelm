package ui

import (
	_ "embed"

	"fyne.io/fyne/v2"
	"fyne.io/fyne/v2/theme"
)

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
