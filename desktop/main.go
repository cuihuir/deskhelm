// The DeskHelm desktop manager: connections, pairing and grants without a terminal.
package main

import (
	"flag"
	"fmt"
	"os"
	"path/filepath"

	"fyne.io/fyne/v2/app"

	"github.com/cuihuir/deskhelm/desktop/internal/control"
	"github.com/cuihuir/deskhelm/desktop/internal/desktop"
	"github.com/cuihuir/deskhelm/desktop/internal/ui"
	"github.com/cuihuir/deskhelm/desktop/internal/update"
)

func main() {
	var options control.Options
	flag.StringVar(&options.Socket, "socket", "", "absolute path of another Bridge socket")
	flag.StringVar(&options.Command, "deskhelm", "", "deskhelm command to use as the backend")
	version := flag.Bool("version", false, "print the version")
	install := flag.Bool("install", false, "copy this program to ~/.local/bin and add it to the application menu")
	uninstall := flag.Bool("uninstall", false, "remove what --install added")
	background := flag.Bool("background", false, "start in the tray without a window, where a tray shows icons")
	allowLAN := flag.Bool("allow-lan", false, "admit phones on the local network through Windows Firewall; needs an administrator")
	startService := flag.Bool("start-service", false, "also start the connection service, as after an update")
	flag.Parse()
	if *version {
		fmt.Println(ui.Version)
		return
	}
	if *install {
		program, err := desktop.Install(ui.MenuIcon)
		exitOn(err)
		fmt.Println("已添加到应用菜单：" + program)
		return
	}
	if *uninstall {
		exitOn(desktop.Uninstall())
		fmt.Println("已从应用菜单移除，设置和连接服务未改动。")
		return
	}
	if *allowLAN {
		exitOn(desktop.AllowLAN())
		return
	}
	if options.Socket != "" && !filepath.IsAbs(options.Socket) {
		fmt.Fprintln(os.Stderr, "deskhelm-desktop: --socket must be absolute")
		os.Exit(2)
	}
	session, elsewhere, err := desktop.Join(options.Socket)
	exitOn(err)
	if elsewhere {
		return // The manager already running shows its window.
	}
	backend := control.Open(options)
	if startup := desktop.LoginStartup(options.Socket); startup != nil {
		backend = control.WithStartup(backend, startup)
	}
	if access := desktop.LAN(); access != nil {
		backend = control.WithLANAccess(backend, access)
	}
	if link := desktop.CodexApp(options.Socket); link != nil {
		backend = control.WithCodex(backend, link)
	}
	manager := ui.New(app.NewWithID(desktop.ID), backend, control.PlatformNotice, session)
	manager.UseUpdates(update.GitHub(update.Asset), update.Asset != "")
	if *startService {
		manager.StartService()
	}
	manager.Run(*background)
}

func exitOn(err error) {
	if err != nil {
		fmt.Fprintln(os.Stderr, "deskhelm-desktop:", err)
		os.Exit(1)
	}
}
