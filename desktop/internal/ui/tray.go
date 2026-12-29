package ui

import (
	"fyne.io/fyne/v2"
	"fyne.io/fyne/v2/dialog"
	"fyne.io/fyne/v2/driver/desktop"
	"fyne.io/systray"
)

const (
	closeNoticeKey = "close-notice-shown"
	trayNoticeKey  = "tray-notice-shown"
)

// Desktop is the user's desktop session.
type Desktop interface {
	// Activated receives when the user opens the manager again.
	Activated() <-chan struct{}
	// Connected reports whether a tray could appear in this session.
	Connected() bool
	// TrayHost reports whether something shows tray icons right now.
	TrayHost() bool
}

// trayStatus is what the tray menu shows; the menu is rebuilt when it changes.
type trayStatus struct {
	text   string
	web    bool
	live   bool
	paused bool
}

func (m *Manager) trayStatus() trayStatus {
	live := m.live()
	switch {
	case m.failure != nil:
		return trayStatus{text: "无法读取状态"}
	case m.state == nil:
		return trayStatus{text: "正在读取状态"}
	case live == nil:
		return trayStatus{text: "连接服务未运行"}
	}
	text := "连接服务运行中"
	if live.Paused {
		text = "远程访问已暂停"
	}
	return trayStatus{text: text, web: live.Web.Running, live: true, paused: live.Paused}
}

func (m *Manager) trayMenu(status trayStatus) *fyne.Menu {
	text := fyne.NewMenuItem(status.text, nil)
	text.Disabled = true
	web := fyne.NewMenuItem("打开本机 Web", m.openWeb)
	web.Disabled = !status.web
	remote := fyne.NewMenuItem(remoteLabel(status.paused), m.toggleRemote)
	remote.Disabled = !status.live
	quit := fyne.NewMenuItem("退出管理器", m.quit)
	quit.IsQuit = true
	return fyne.NewMenu("DeskHelm", text, fyne.NewMenuItemSeparator(),
		fyne.NewMenuItem("打开 DeskHelm", m.show), web, remote, fyne.NewMenuItemSeparator(), quit)
}

func (m *Manager) updateTray() {
	app, ok := m.app.(desktop.App)
	if !ok || !m.desktop.Connected() {
		return
	}
	status := m.trayStatus()
	if m.tray != nil && *m.tray == status {
		return
	}
	if m.tray == nil {
		systray.SetOnTapped(func() { fyne.Do(m.show) })
	}
	m.tray = &status
	app.SetSystemTrayMenu(m.trayMenu(status))
}

func (m *Manager) watchActivation() {
	for {
		select {
		case <-m.stop:
			return
		case <-m.desktop.Activated():
			fyne.Do(m.show)
		}
	}
}

func (m *Manager) show() {
	if m.ended {
		return
	}
	m.hidden = false
	m.window.Show()
	m.window.RequestFocus()
	m.refreshSoon()
}

// surface shows the window when an action from the tray needs the user.
func (m *Manager) surface() {
	if m.hidden {
		m.show()
	}
}

// hide keeps the manager in the tray. A pairing code never outlives its view.
func (m *Manager) hide() {
	if m.ended {
		return
	}
	m.endPairing()
	m.hidden = true
	m.window.Hide()
	m.render()
}

// close hides the window where a tray can bring it back, and otherwise quits.
// The connection service runs on either way, which the first time says.
func (m *Manager) close() {
	if m.closing || m.ended {
		return
	}
	finish, key := m.quit, closeNoticeKey
	title, message := "窗口即将关闭", "手机仍可连接，会话继续运行。\n再次打开 DeskHelm 可以管理或停止连接服务。"
	needed := m.state != nil && m.state.Service == "running"
	if m.desktop.TrayHost() {
		finish, key, needed = m.hide, trayNoticeKey, true
		title, message = "DeskHelm 会留在托盘", "从托盘图标可以重新打开或退出管理器。\n关闭窗口和退出管理器都不会断开手机。"
	}
	if !needed || m.app.Preferences().Bool(key) {
		finish()
		return
	}
	m.closing = true
	notice := dialog.NewInformation(title, message, m.window)
	notice.SetDismissText("知道了")
	notice.SetOnClosed(func() {
		m.closing = false
		m.app.Preferences().SetBool(key, true)
		finish()
	})
	notice.Show()
}

// quit ends the manager and leaves the connection service running.
func (m *Manager) quit() {
	if m.ended {
		return
	}
	m.ended = true
	close(m.stop)
	m.window.SetCloseIntercept(nil)
	m.window.Hide()
	// Ending the backend process also ends a displayed pairing code.
	go func() {
		m.backend.Close()
		fyne.Do(m.app.Quit)
	}()
}
