// Package ui is the desktop manager's window. It shows backend state and sends
// the user's choices; it holds no connection, grant or pairing rule itself.
package ui

import (
	"errors"
	"net/url"
	"reflect"
	"time"

	"fyne.io/fyne/v2"
	"fyne.io/fyne/v2/container"
	"fyne.io/fyne/v2/dialog"
	"fyne.io/fyne/v2/layout"
	"fyne.io/fyne/v2/theme"
	"fyne.io/fyne/v2/widget"

	"github.com/cuihuir/deskhelm/desktop/internal/control"
)

// Version of the desktop manager itself.
const Version = "0.1.0"

const (
	refreshInterval = 2 * time.Second
	closeNoticeKey  = "close-notice-shown"
)

type page int

const (
	pageOverview page = iota
	pageConnections
	pageSessions
	pageRoots
	pageSettings
)

type Manager struct {
	app      fyne.App
	window   fyne.Window
	backend  control.Backend
	platform string

	// Everything below belongs to the UI goroutine.
	page      page
	state     *control.State
	failure   error
	sessions  *control.Sessions
	autostart string
	pairing   *pairing
	busy      string
	notice    string
	loading   bool
	closing   bool

	nav     []*widget.Button
	content *fyne.Container
	stop    chan struct{}
}

func New(app fyne.App, backend control.Backend, platform string) *Manager {
	m := &Manager{app: app, backend: backend, platform: platform, stop: make(chan struct{})}
	app.Settings().SetTheme(contrasted{theme.DefaultTheme()})
	m.window = app.NewWindow("DeskHelm")
	m.content = container.NewStack()
	m.window.SetContent(m.frame())
	m.window.Resize(fyne.NewSize(900, 640))
	m.window.SetCloseIntercept(m.close)
	m.render()
	return m
}

func (m *Manager) Run() {
	go m.refreshLoop()
	m.window.ShowAndRun()
}

func (m *Manager) frame() fyne.CanvasObject {
	entries := []struct {
		label string
		icon  fyne.Resource
	}{
		{"概览", theme.HomeIcon()},
		{"手机与连接", theme.ComputerIcon()},
		{"会话", theme.ListIcon()},
		{"工作目录", theme.FolderIcon()},
		{"设置", theme.SettingsIcon()},
	}
	rows := container.New(&navLayout{})
	for index, entry := range entries {
		button := widget.NewButtonWithIcon(entry.label, entry.icon, func() { m.open(page(index)) })
		button.Alignment = widget.ButtonAlignLeading
		m.nav = append(m.nav, button)
		rows.Add(button)
	}
	side := container.NewHBox(container.NewPadded(rows), widget.NewSeparator())
	return container.NewBorder(nil, nil, side, nil, m.content)
}

// navLayout stacks the pages at one width.
type navLayout struct{}

func (navLayout) MinSize(objects []fyne.CanvasObject) fyne.Size {
	size := layout.NewVBoxLayout().MinSize(objects)
	return size.Max(fyne.NewSize(150, 0))
}

func (navLayout) Layout(objects []fyne.CanvasObject, size fyne.Size) {
	layout.NewVBoxLayout().Layout(objects, size)
}

func (m *Manager) open(target page) {
	m.endPairing()
	m.page, m.notice = target, ""
	m.render()
	if target == pageSettings {
		m.readAutostart()
	}
	m.refreshSoon()
}

// State --------------------------------------------------------------------

func (m *Manager) refreshLoop() {
	ticker := time.NewTicker(refreshInterval)
	defer ticker.Stop()
	for {
		fyne.DoAndWait(m.refreshSoon)
		select {
		case <-m.stop:
			return
		case <-ticker.C:
		}
	}
}

// refreshSoon reads the state once, unless a read or an action is running.
func (m *Manager) refreshSoon() {
	if m.loading || m.busy != "" || m.platform != "" {
		return
	}
	m.loading = true
	wantSessions := m.page == pageSessions
	go func() {
		state, sessions, err := m.read(wantSessions)
		fyne.Do(func() {
			m.loading = false
			// An action that began meanwhile reads the state when it ends.
			if m.busy == "" {
				m.apply(state, sessions, err)
			}
		})
	}()
}

func (m *Manager) read(wantSessions bool) (*control.State, *control.Sessions, error) {
	state := &control.State{}
	if err := m.backend.Call("state", nil, state); err != nil {
		return nil, nil, err
	}
	if !wantSessions || state.Service != "running" {
		return state, nil, nil
	}
	sessions := &control.Sessions{}
	if err := m.backend.Call("sessions", nil, sessions); err != nil {
		return state, nil, nil
	}
	return state, sessions, nil
}

// apply redraws only on a change, so focus and scrolling survive polling.
func (m *Manager) apply(state *control.State, sessions *control.Sessions, err error) {
	same := reflect.DeepEqual(state, m.state) && reflect.DeepEqual(sessions, m.sessions) &&
		errorText(err) == errorText(m.failure)
	m.state, m.sessions, m.failure = state, sessions, err
	if !same {
		m.render()
	}
}

func errorText(err error) string {
	if err == nil {
		return ""
	}
	return err.Error()
}

// act runs one backend action at a time and then shows the state it left.
func (m *Manager) act(label string, work func() error, done func()) {
	if m.busy != "" {
		return
	}
	m.busy, m.notice = label, ""
	m.render()
	wantSessions := m.page == pageSessions
	go func() {
		err := work()
		state, sessions, readErr := m.read(wantSessions)
		fyne.Do(func() {
			m.busy = ""
			m.state, m.sessions, m.failure = state, sessions, readErr
			var refused *control.Error
			chooseLAN := errors.As(err, &refused) && refused.Code == "choose_lan"
			if err != nil && !chooseLAN {
				m.notice = err.Error()
			}
			m.render()
			if chooseLAN {
				m.chooseLAN(refused.Addresses)
			} else if err == nil && done != nil {
				done()
			}
		})
	}()
}

func (m *Manager) call(label, method string, params map[string]any) {
	m.act(label, func() error { return m.backend.Call(method, params, nil) }, nil)
}

// Rendering ----------------------------------------------------------------

func (m *Manager) render() {
	for index, button := range m.nav {
		importance := widget.LowImportance
		if page(index) == m.page {
			importance = widget.MediumImportance
		}
		if button.Importance != importance {
			button.Importance = importance
			button.Refresh()
		}
	}
	var title string
	var body []fyne.CanvasObject
	switch m.page {
	case pageOverview:
		title, body = "概览", m.overview()
	case pageConnections:
		title, body = "手机与连接", m.connections()
	case pageSessions:
		title, body = "会话", m.sessionList()
	case pageRoots:
		title, body = "工作目录", m.roots()
	case pageSettings:
		title, body = "设置", m.settings()
	}
	heading := []fyne.CanvasObject{heading(title)}
	if m.platform != "" && m.page != pageOverview {
		heading = append(heading, warning(m.platform))
	}
	if m.busy != "" {
		heading = append(heading, muted(m.busy+"…"), widget.NewProgressBarInfinite())
	}
	if m.notice != "" {
		dismiss := widget.NewButtonWithIcon("", theme.CancelIcon(), func() { m.notice = ""; m.render() })
		dismiss.Importance = widget.LowImportance
		heading = append(heading, container.NewBorder(nil, nil, nil, dismiss, warning(m.notice)))
	}
	scroll := container.NewVScroll(container.New(layout.NewCustomPaddedLayout(4, 12, 4, 16), container.NewVBox(body...)))
	if len(m.content.Objects) == 1 && m.scrollPage() == m.page {
		scroll.Offset = m.content.Objects[0].(*pageView).scroll.Offset
	}
	view := newPageView(m.page, container.NewBorder(container.NewPadded(container.NewVBox(heading...)), nil, nil, nil, scroll), scroll)
	m.content.Objects = []fyne.CanvasObject{view}
	m.content.Refresh()
}

func (m *Manager) scrollPage() page { return m.content.Objects[0].(*pageView).page }

// pageView remembers which page its scroll position belongs to.
type pageView struct {
	widget.BaseWidget
	page   page
	body   fyne.CanvasObject
	scroll *container.Scroll
}

func newPageView(page page, body fyne.CanvasObject, scroll *container.Scroll) *pageView {
	view := &pageView{page: page, body: body, scroll: scroll}
	view.ExtendBaseWidget(view)
	return view
}

func (v *pageView) CreateRenderer() fyne.WidgetRenderer { return widget.NewSimpleRenderer(v.body) }

// button is disabled while an action runs or without a backend.
func (m *Manager) button(label string, importance widget.Importance, tapped func()) *widget.Button {
	button := widget.NewButton(label, tapped)
	button.Importance = importance
	if m.busy != "" || m.platform != "" {
		button.Disable()
	}
	return button
}

func (m *Manager) confirm(title, message, action string, danger bool, confirmed func()) {
	const width = 440
	text := wrapped(message)
	// The height of wrapped text is known only at its final width.
	text.Resize(fyne.NewSize(width, 1))
	view := dialog.NewCustomConfirm(title, action, "取消", container.NewGridWrap(fyne.NewSize(width, text.MinSize().Height), text), func(ok bool) {
		if ok {
			confirmed()
		}
	}, m.window)
	if danger {
		view.SetConfirmImportance(widget.DangerImportance)
	}
	view.Show()
}

// Shared actions -----------------------------------------------------------

func (m *Manager) startService(params map[string]any) {
	m.call("正在启动连接服务", "start", params)
}

func (m *Manager) chooseLAN(addresses []control.Address) {
	const skip = "跳过局域网"
	options, byLabel := []string{}, map[string]string{}
	for _, address := range addresses {
		label := address.Address + "（" + address.Interface + "）"
		options = append(options, label)
		byLabel[label] = address.Address
	}
	choice := widget.NewRadioGroup(append(options, skip), nil)
	choice.Required = true
	choice.SetSelected(options[0])
	dialog.ShowCustomConfirm("选择与手机同一网络的地址", "启动", "取消", choice, func(ok bool) {
		switch {
		case !ok:
		case choice.Selected == skip:
			m.startService(map[string]any{"skip_lan": true})
		default:
			m.startService(map[string]any{"host": byLabel[choice.Selected]})
		}
	}, m.window)
}

// openWeb signs the browser in with a one-time link, never the lasting token.
func (m *Manager) openWeb() {
	var link struct {
		URL string `json:"url"`
	}
	m.act("正在打开本机 Web", func() error { return m.backend.Call("web_sign_in", nil, &link) }, func() {
		target, err := url.Parse(link.URL)
		if err == nil {
			err = m.app.OpenURL(target)
		}
		if err != nil {
			m.notice = "无法打开浏览器。可在终端运行 deskhelm 查看登录链接。"
			m.render()
		}
	})
}

// close leaves the connection service running, and says so the first time.
func (m *Manager) close() {
	if m.closing {
		return
	}
	m.closing = true
	finish := func() {
		close(m.stop)
		m.window.SetCloseIntercept(nil)
		m.window.Hide()
		// Ending the backend process also ends a displayed pairing code.
		go func() {
			m.backend.Close()
			fyne.Do(m.app.Quit)
		}()
	}
	running := m.state != nil && m.state.Service == "running"
	if !running || m.app.Preferences().Bool(closeNoticeKey) {
		finish()
		return
	}
	notice := dialog.NewInformation("窗口即将关闭", "手机仍可连接，会话继续运行。\n再次打开 DeskHelm 可以管理或停止连接服务。", m.window)
	notice.SetDismissText("知道了")
	notice.SetOnClosed(func() {
		m.app.Preferences().SetBool(closeNoticeKey, true)
		finish()
	})
	notice.Show()
}
