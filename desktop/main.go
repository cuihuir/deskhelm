// The DeskHelm desktop manager: connections, pairing and grants without a terminal.
package main

import (
	"flag"
	"fmt"
	"os"
	"path/filepath"

	"fyne.io/fyne/v2/app"

	"github.com/cuihuir/deskhelm/desktop/internal/control"
	"github.com/cuihuir/deskhelm/desktop/internal/ui"
)

func main() {
	var options control.Options
	flag.StringVar(&options.Socket, "socket", "", "absolute path of another Bridge socket")
	flag.StringVar(&options.Command, "deskhelm", "", "deskhelm command to use as the backend")
	version := flag.Bool("version", false, "print the version")
	flag.Parse()
	if *version {
		fmt.Println(ui.Version)
		return
	}
	if options.Socket != "" && !filepath.IsAbs(options.Socket) {
		fmt.Fprintln(os.Stderr, "deskhelm-desktop: --socket must be absolute")
		os.Exit(2)
	}
	ui.New(app.NewWithID("io.github.cuihuir.deskhelm"), control.Open(options), control.PlatformNotice).Run()
}
