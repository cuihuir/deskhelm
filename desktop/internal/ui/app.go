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
	"github.com/cuihuir/deskhelm/desktop/internal/update"
)

// Version of the desktop manager itself.
const Version = "0.2.0"

const (
	refreshInterval = 2 * time.Second
	// hiddenRefresh is how many intervals pass between reads for the tray alone.
	hiddenRefresh = 5
)

// How other goroutines reach the UI. Tests replace them.
var do, doAndWait = fyne.Do, fyne.DoAndWait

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
	desktop  Desktop

	// Everything below belongs to the UI goroutine.
	page      page
	state     *control.State
	failure   error
	sessions  *control.Sessions
	autostart string
	// startupScope is "manager" where login startup opens this program.
	startupScope string
	pairing      *pairing
	busy         string
	notice       string
	loading      bool
	closing      bool
	hidden       bool
	ended        bool
	tray         *trayStatus

	starting      bool
	updates       Updates
	installs      bool
	release       *update.Release
	checking      bool
	updateChecked time.Time
	updateError   string

	nav     []*navItem
	content *fyne.Container
	stop    chan struct{}
}

func New(app fyne.App, backend control.Backend, platform string, desktop Desktop) *Manager {
	m := &Manager{app: app, backend: backend, platform: platform, desktop: desktop, stop: make(chan struct{})}
	app.Settings().SetTheme(palette{theme.DefaultTheme(), app.Preferences().String(appearanceKey)})
	app.SetIcon(appIcon)
	m.window = app.NewWindow("DeskHelm")
	m.content = container.NewStack()
	m.window.SetPadded(false)
	m.window.SetContent(m.frame())
	m.window.Resize(fyne.NewSize(900, 640))
	m.window.SetCloseIntercept(m.close)
	m.render()
	return m
}

// StartService brings the connection service back after an update.
func (m *Manager) StartService() { m.starting = true }

// Run shows the window, or with background only the tray where one shows icons.
func (m *Manager) Run(background bool) {
	go m.refreshLoop()
	go m.watchActivation()
	go m.updateLoop()
	if m.starting {
		go do(func() { m.startService(nil) })
	}
	if background && m.desktop.TrayHost() {
		m.hidden = true
		m.app.Run()
		return
	}
	m.window.ShowAndRun()
}

func (m *Manager) frame() fyne.CanvasObject {
	entries := []struct {
		label string
		icon  fyne.Resource
	}{
		{"概览", theme.HomeIcon()},
		{"连接", phoneIcon},
		{"会话", theme.ListIcon()},
		{"目录", theme.FolderIcon()},
		{"设置", theme.SettingsIcon()},
	}
	for index, entry := range entries {
		m.nav = append(m.nav, newNavItem(entry.label, entry.icon, func() { m.open(page(index)) }))
	}
	return container.NewBorder(nil, nil, rail(m.nav), nil, m.content)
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
	for count := 0; ; count++ {
		doAndWait(func() {
			if !m.hidden || count%hiddenRefresh == 0 {
				m.refreshSoon()
			}
		})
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
		do(func() {
			m.loading = false
			// An action that began meanwhile reads the state when it ends.
			if m.busy == "" {
				m.apply(state, sessions, err)
			}
			if m.page == pageSessions && !wantSessions {
				m.refreshSoon() // The page was opened during this read.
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
		do(func() {
			m.busy = ""
			m.state, m.sessions, m.failure = state, sessions, readErr
			var refused *control.Error
			chooseLAN := errors.As(err, &refused) && refused.Code == "choose_lan"
			if err != nil && !chooseLAN {
				m.notice = err.Error()
				m.surface()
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
	m.updateTray()
	for index, item := range m.nav {
		item.set(page(index) == m.page)
	}
	// A page for something this system lacks is not offered.
	if roots := m.nav[pageRoots]; m.state.Lacks("roots") {
		roots.Hide()
	} else if m.state != nil {
		roots.Show()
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
	scroll := container.NewVScroll(container.New(layout.NewCustomPaddedLayout(0, 16, 16, 16), container.New(layout.NewCustomPaddedVBoxLayout(cardGap), body...)))
	if len(m.content.Objects) == 1 && m.scrollPage() == m.page {
		scroll.Offset = m.content.Objects[0].(*pageView).scroll.Offset
	}
	view := newPageView(m.page, container.NewBorder(container.New(layout.NewCustomPaddedLayout(10, 4, 12, 16), container.NewVBox(heading...)), nil, nil, nil, scroll), scroll)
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
	blocked := m.state != nil && m.state.LANBlocked
	m.act("正在启动连接服务", func() error {
		if blocked {
			// Before the listener opens, or Windows asks its own question. The
			// overview offers this again after a refusal.
			_ = m.backend.Call("lan_allow", nil, nil)
		}
		return m.backend.Call("start", params, nil)
	}, nil)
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
			if m.state.Lacks("terminal") {
				m.notice = "无法打开浏览器。"
			}
			m.surface()
			m.render()
		}
	})
}
