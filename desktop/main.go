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
	"github.com/cuihuir/deskhelm/desktop/internal/lang"
	"github.com/cuihuir/deskhelm/desktop/internal/ui"
	"github.com/cuihuir/deskhelm/desktop/internal/update"
)

func main() {
	var options control.Options
	flag.StringVar(&options.Socket, "socket", "", lang.T("另一个 Bridge 套接字的绝对路径"))
	flag.StringVar(&options.Command, "deskhelm", "", lang.T("用作后台的 deskhelm 命令"))
	version := flag.Bool("version", false, lang.T("显示版本"))
	install := flag.Bool("install", false, lang.T("将本程序复制到 ~/.local/bin 并添加到应用菜单"))
	uninstall := flag.Bool("uninstall", false, lang.T("移除 --install 添加的内容"))
	background := flag.Bool("background", false, lang.T("有托盘时启动到托盘，不打开窗口"))
	allowLAN := flag.Bool("allow-lan", false, lang.T("让 Windows 防火墙允许局域网内的手机连接，需要管理员许可"))
	startService := flag.Bool("start-service", false, lang.T("同时启动连接服务，用于更新之后"))
	flag.Parse()
	if *version {
		fmt.Println(ui.Version)
		return
	}
	if *install {
		program, err := desktop.Install(ui.MenuIcon)
		exitOn(err)
		fmt.Println(lang.F("已添加到应用菜单：%s", program))
		return
	}
	if *uninstall {
		exitOn(desktop.Uninstall())
		fmt.Println(lang.T("已从应用菜单移除，设置和连接服务未改动。"))
		return
	}
	if *allowLAN {
		exitOn(desktop.AllowLAN())
		return
	}
	if options.Socket != "" && !filepath.IsAbs(options.Socket) {
		fmt.Fprintln(os.Stderr, "deskhelm-desktop:", lang.T("--socket 必须是绝对路径"))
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
