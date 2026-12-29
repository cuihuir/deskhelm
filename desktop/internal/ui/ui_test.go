package ui

import (
	"encoding/json"
	"errors"
	"image/color"
	"os"
	"strings"
	"sync"
	"testing"
	"time"

	"fyne.io/fyne/v2"
	"fyne.io/fyne/v2/test"
	"fyne.io/fyne/v2/widget"
	"rsc.io/qr"

	"github.com/cuihuir/deskhelm/desktop/internal/control"
)

type fakeBackend struct {
	mu      sync.Mutex
	calls   []string
	answers map[string]any
	errors  map[string]error
}

func (f *fakeBackend) Call(method string, params map[string]any, result any) error {
	f.mu.Lock()
	defer f.mu.Unlock()
	data, _ := json.Marshal(params)
	f.calls = append(f.calls, method+" "+string(data))
	if err := f.errors[method]; err != nil {
		return err
	}
	if result == nil || f.answers[method] == nil {
		return nil
	}
	data, _ = json.Marshal(f.answers[method])
	return json.Unmarshal(data, result)
}

func (f *fakeBackend) Close() {}

func (f *fakeBackend) called(prefix string) int {
	f.mu.Lock()
	defer f.mu.Unlock()
	count := 0
	for _, call := range f.calls {
		if strings.HasPrefix(call, prefix) {
			count++
		}
	}
	return count
}

func running() *control.State {
	return &control.State{Service: "running", Bridge: true, Version: "9.9", Connections: &control.Connections{
		Web: control.Listener{Running: true, Address: "127.0.0.1:1"},
		LAN: control.Listener{Running: true, Address: "192.168.1.2:8767", Devices: []string{"phone-one"}},
		Relays: []control.Relay{{Enabled: true, State: "connected", Message: "已连接"},
			{Name: "east", State: "disabled", Message: "已停用"}},
		Roots:    []control.Root{{Name: "work", Path: "/project", Key: "1:2"}},
		Sessions: control.SessionCounts{Controllable: 1},
	}}
}

type fakeDesktop struct{ tray bool }

func (f *fakeDesktop) Activated() <-chan struct{} { return nil }
func (f *fakeDesktop) Connected() bool            { return f.tray }
func (f *fakeDesktop) TrayHost() bool             { return f.tray }

func start(t *testing.T, platform string) (*Manager, *fakeBackend) {
	t.Helper()
	backend := &fakeBackend{answers: map[string]any{"state": running()}, errors: map[string]error{}}
	m := New(test.NewTempApp(t), backend, platform, &fakeDesktop{})
	if platform == "" {
		m.apply(running(), nil, nil)
	}
	return m, backend
}

func eventually(t *testing.T, what string, ready func() bool) {
	t.Helper()
	for deadline := time.Now().Add(5 * time.Second); time.Now().Before(deadline); time.Sleep(10 * time.Millisecond) {
		ok := false
		fyne.DoAndWait(func() { ok = ready() })
		if ok {
			return
		}
	}
	t.Fatal("timed out: ", what)
}

func find(m *Manager, label string) *widget.Button {
	roots := []fyne.CanvasObject{m.content}
	roots = append(roots, m.window.Canvas().Overlays().List()...)
	for index := len(roots) - 1; index >= 0; index-- {
		for _, object := range test.LaidOutObjects(roots[index]) {
			if button, ok := object.(*widget.Button); ok && button.Text == label {
				return button
			}
		}
	}
	return nil
}

func shows(m *Manager, text string) bool {
	for _, object := range test.LaidOutObjects(m.content) {
		if label, ok := object.(*widget.Label); ok && strings.Contains(label.Text, text) {
			return true
		}
	}
	return false
}

func tap(t *testing.T, m *Manager, label string) {
	t.Helper()
	fyne.DoAndWait(func() {
		button := find(m, label)
		if button == nil || button.Disabled() {
			t.Fatal("no usable button: ", label)
		}
		test.Tap(button)
	})
}

func TestPrimaryActionFollowsTheMissingStep(t *testing.T) {
	off := false
	cases := []struct {
		want   step
		change func(*control.State)
	}{
		{stepStart, func(s *control.State) { s.Service, s.Connections = "stopped", nil }},
		{stepRepair, func(s *control.State) { s.Service, s.Connections = "failed", nil }},
		{stepRepair, func(s *control.State) { s.Bridge = false }},
		{stepRepair, func(s *control.State) { s.Discovery = &off }},
		{stepRepair, func(s *control.State) { s.CodexHost, s.CodexLink = &off, "off" }},
		{stepFirewall, func(s *control.State) { s.LANBlocked, s.CodexLink = true, "off" }},
		{stepCodex, func(s *control.State) { s.CodexLink = "off" }},
		{stepResume, func(s *control.State) { s.Connections.Paused, s.Connections.LAN.Devices = true, nil }},
		{stepPhone, func(s *control.State) { s.Connections.LAN.Devices = nil }},
		{stepLaunch, func(s *control.State) { s.Connections.Sessions = control.SessionCounts{Observed: 3} }},
		{stepOpen, func(*control.State) {}},
	}
	for _, c := range cases {
		state := running()
		c.change(state)
		if got := nextStep(state, nil, ""); got.step != c.want {
			t.Errorf("got %v, want %v", got, c.want)
		}
	}
	if nextStep(nil, errors.New("missing"), "").step != stepRetry || nextStep(nil, nil, "Windows 后台尚未支持").step != stepNone {
		t.Error("an unavailable backend offered an action")
	}
}

func TestDestructiveActionsNeedConfirmation(t *testing.T) {
	m, backend := start(t, "")
	fyne.DoAndWait(func() { m.open(pageConnections) })
	eventually(t, "idle", func() bool { return !m.loading })
	tap(t, m, "撤销")
	if backend.called("device_revoke") != 0 {
		t.Fatal("revoked without confirmation")
	}
	tap(t, m, "取消")
	if backend.called("device_revoke") != 0 {
		t.Fatal("revoked after cancel")
	}
	eventually(t, "dialog closed", func() bool { return m.window.Canvas().Overlays().Top() == nil })
	tap(t, m, "撤销")
	fyne.DoAndWait(func() {
		// The dialog's button has the row button's label.
		for _, object := range test.LaidOutObjects(m.window.Canvas().Overlays().Top()) {
			if button, ok := object.(*widget.Button); ok && button.Text == "撤销" {
				test.Tap(button)
				return
			}
		}
	})
	eventually(t, "revoked", func() bool {
		return backend.called(`device_revoke {"device_id":"phone-one","name":"","target":"lan"}`) == 1
	})
}

func TestPairingEndsWhenThePageIsLeft(t *testing.T) {
	m, backend := start(t, "")
	backend.answers["pair_issue"] = control.Pairing{URI: "deskhelm://pair?v=1&code=sample", Address: "192.168.1.2:8767", ExpiresIn: 120}
	backend.answers["pair_status"] = map[string]string{"state": "pending"}
	fyne.DoAndWait(func() { m.open(pageConnections) })
	eventually(t, "idle", func() bool { return !m.loading })
	tap(t, m, "配对手机")
	eventually(t, "code", func() bool { return m.pairing != nil && shows(m, "秒后失效") })
	fyne.DoAndWait(func() { m.open(pageOverview) })
	eventually(t, "cleared", func() bool { return m.pairing == nil && backend.called("pair_clear") == 1 })

	backend.mu.Lock()
	backend.answers["pair_status"] = map[string]string{"state": "used"}
	backend.mu.Unlock()
	fyne.DoAndWait(func() { m.open(pageConnections) })
	eventually(t, "idle", func() bool { return !m.loading })
	tap(t, m, "配对手机")
	eventually(t, "paired", func() bool { return shows(m, "配对成功") })
}

func TestSeveralLANAddressesAreChosenInTheWindow(t *testing.T) {
	m, backend := start(t, "")
	backend.errors["start"] = &control.Error{Code: "choose_lan", Message: "选择", Addresses: []control.Address{
		{Address: "192.168.1.2", Interface: "eth0"}, {Address: "10.0.0.2", Interface: "wlan0"}}}
	fyne.DoAndWait(func() { m.startService(nil) })
	eventually(t, "choice", func() bool { return m.window.Canvas().Overlays().Top() != nil })
	backend.mu.Lock()
	delete(backend.errors, "start")
	backend.mu.Unlock()
	tap(t, m, "启动")
	eventually(t, "started", func() bool { return backend.called(`start {"host":"192.168.1.2"}`) == 1 })
}

func TestClosingTwiceShowsOneNoticeAndKeepsTheService(t *testing.T) {
	m, backend := start(t, "")
	fyne.DoAndWait(func() { m.close(); m.close() })
	fyne.DoAndWait(func() {
		if count := len(m.window.Canvas().Overlays().List()); count != 1 {
			t.Fatal("notices: ", count)
		}
	})
	tap(t, m, "知道了")
	eventually(t, "closing", func() bool {
		select {
		case <-m.stop:
			return true
		default:
			return false
		}
	})
	if backend.called("stop") != 0 {
		t.Fatal("closing the window stopped the service")
	}
}

func TestRefusalIsShownAndNothingIsRetried(t *testing.T) {
	m, backend := start(t, "")
	backend.errors["root_remove"] = &control.Error{Code: "stale", Message: "目录列表已变更，请重新选择。"}
	fyne.DoAndWait(func() { m.call("移除", "root_remove", nil) })
	eventually(t, "notice", func() bool { return shows(m, "目录列表已变更") })
	if backend.called("root_remove") != 1 {
		t.Fatal("the action was repeated")
	}
}

func TestUnsupportedPlatformShowsEveryPageWithoutUsableActions(t *testing.T) {
	m, backend := start(t, "Windows 后台尚未支持")
	for target := pageOverview; target <= pageSettings; target++ {
		fyne.DoAndWait(func() {
			m.open(target)
			if !shows(m, "Windows 后台尚未支持") {
				t.Errorf("page %d does not say so", target)
			}
			if shows(m, "手机仍可连接") {
				t.Errorf("page %d promises a connection", target)
			}
			for _, object := range test.LaidOutObjects(m.content) {
				if button, ok := object.(*widget.Button); ok && !button.Disabled() {
					t.Errorf("page %d offers %q", target, button.Text)
				}
				if check, ok := object.(*widget.Check); ok && !check.Disabled() {
					t.Errorf("page %d offers %q", target, check.Text)
				}
			}
		})
	}
	if len(backend.calls) != 0 {
		t.Error("called an unsupported backend: ", backend.calls)
	}
}

func TestFeaturesTheSystemLacksAreNotOffered(t *testing.T) {
	m, backend := start(t, "")
	state := running()
	state.Unsupported = []string{"relays", "roots", "discovery", "terminal"}
	state.Connections.Relays, state.Connections.Roots = nil, nil
	state.Connections.Sessions = control.SessionCounts{}
	backend.answers["state"] = state
	backend.answers["sessions"] = control.Sessions{Connected: true}
	backend.answers["autostart"] = map[string]string{"autostart": "foreign", "scope": "manager"}
	fyne.DoAndWait(func() {
		m.apply(state, nil, nil)
		if m.nav[pageRoots].Visible() {
			t.Error("the directory page is offered")
		}
		if step := nextStep(state, nil, ""); step.step != stepOpen || strings.Contains(step.detail, "文件夹") || strings.Contains(step.detail, "终端") {
			t.Error("the next step needs something absent: ", step)
		}
		for _, absent := range []string{"公网网关", "仅发现", "终端"} {
			if shows(m, absent) {
				t.Errorf("the overview mentions %q", absent)
			}
		}
		m.open(pageConnections)
		if shows(m, "公网网关") || shows(m, "deskhelm relay") || find(m, "配对手机") == nil {
			t.Error("the connections page offers a gateway or lost pairing")
		}
		m.open(pageRoots)
		if find(m, "添加文件夹") != nil || !shows(m, "暂不支持") {
			t.Error("the directory page offers a grant")
		}
		m.open(pageSessions)
	})
	eventually(t, "sessions", func() bool { return shows(m, "通过 DeskHelm 启动") })
	fyne.DoAndWait(func() {
		if shows(m, "仅发现") || shows(m, "工作目录") {
			t.Error("the session page mentions discovery or directories")
		}
		m.open(pageSettings)
	})
	eventually(t, "login startup", func() bool { return shows(m, "指向其他程序") })
	fyne.DoAndWait(func() {
		for _, object := range test.LaidOutObjects(m.content) {
			if check, ok := object.(*widget.Check); ok && (!check.Disabled() || !strings.Contains(check.Text, "托盘")) {
				t.Errorf("someone else's login entry can be changed: %q", check.Text)
			}
		}
		if shows(m, "systemd") {
			t.Error("the settings mention systemd")
		}
	})
	if backend.called("relay_") != 0 || backend.called("root_") != 0 {
		t.Error("asked for an absent feature: ", backend.calls)
	}
}

func TestLoginStartupShowsTheStateTheChangeLeft(t *testing.T) {
	m, backend := start(t, "")
	backend.answers["autostart"] = map[string]string{"autostart": "off"}
	fyne.DoAndWait(func() { m.open(pageSettings) })
	toggle := func() *widget.Check {
		for _, object := range test.LaidOutObjects(m.content) {
			if check, ok := object.(*widget.Check); ok {
				return check
			}
		}
		return nil
	}
	eventually(t, "a usable toggle", func() bool { return toggle() != nil && !toggle().Disabled() })
	backend.mu.Lock()
	backend.answers["autostart"] = map[string]string{"autostart": "on"}
	backend.mu.Unlock()
	fyne.DoAndWait(func() { toggle().SetChecked(true) })
	eventually(t, "the toggle on", func() bool { return m.busy == "" && m.autostart == "on" && toggle().Checked })
	if backend.called(`autostart {"enabled":true}`) != 1 {
		t.Error("the change was not sent once: ", backend.calls)
	}
}

func TestQRKeepsItsQuietZoneAndModules(t *testing.T) {
	const text = "deskhelm://pair?v=1&host=192.168.1.2&port=8767&pin=ab&code=cd"
	picture, err := qrImage(text)
	if err != nil {
		t.Fatal(err)
	}
	code, _ := qr.Encode(text, qr.L)
	if picture.Bounds().Dx() != (code.Size+8)*8 {
		t.Fatal(picture.Bounds())
	}
	for y := -4; y < code.Size+4; y++ {
		for x := -4; x < code.Size+4; x++ {
			black := picture.At((x+4)*8, (y+4)*8).(color.Gray).Y == 0
			if black != code.Black(x, y) {
				t.Fatal("module differs at", x, y)
			}
		}
	}
}

func TestRailIsNarrowAndOpensPagesByPointerAndKeyboard(t *testing.T) {
	m, _ := start(t, "")
	fyne.DoAndWait(func() {
		if width := rail(m.nav).MinSize().Width; width != railWidth {
			t.Error("rail width: ", width)
		}
		test.Tap(m.nav[pageRoots])
		if m.page != pageRoots || !m.nav[pageRoots].selected || m.nav[pageOverview].selected {
			t.Error("tap did not open the page")
		}
		m.nav[pageSettings].TypedKey(&fyne.KeyEvent{Name: fyne.KeyReturn})
		if m.page != pageSettings || !m.nav[pageSettings].selected {
			t.Error("the keyboard did not open the page")
		}
	})
}

func TestClosingWithATrayHidesAndEndsThePairingCode(t *testing.T) {
	m, backend := start(t, "")
	m.desktop = &fakeDesktop{tray: true}
	backend.answers["pair_issue"] = control.Pairing{URI: "deskhelm://pair?v=1&code=sample", Address: "192.168.1.2:8767", ExpiresIn: 120}
	backend.answers["pair_status"] = map[string]string{"state": "pending"}
	fyne.DoAndWait(func() { m.open(pageConnections) })
	eventually(t, "idle", func() bool { return !m.loading })
	tap(t, m, "配对手机")
	eventually(t, "code", func() bool { return m.pairing != nil })
	fyne.DoAndWait(func() { m.close(); m.close() })
	tap(t, m, "知道了")
	eventually(t, "hidden", func() bool { return m.hidden && m.pairing == nil && backend.called("pair_clear") == 1 })
	fyne.DoAndWait(m.show)
	fyne.DoAndWait(func() {
		if m.hidden || m.ended || shows(m, "秒后失效") {
			t.Error("the window did not come back clean")
		}
		m.close()
		if !m.hidden || m.window.Canvas().Overlays().Top() != nil {
			t.Error("the notice came twice")
		}
		m.quit()
		m.quit()
		m.show()
		if !m.ended || backend.called("stop") != 0 {
			t.Error("quitting touched the service")
		}
	})
}

func TestTrayMenuFollowsTheService(t *testing.T) {
	m, backend := start(t, "")
	backend.errors["web_sign_in"] = errors.New("连接服务已断开")
	fyne.DoAndWait(func() {
		items := m.trayMenu(m.trayStatus()).Items
		if !strings.Contains(items[0].Label, "运行中") || items[3].Disabled || !items[len(items)-1].IsQuit {
			t.Error("unexpected menu for a running service")
		}
		m.hide()
		items[3].Action()
	})
	eventually(t, "the refusal in the window", func() bool { return !m.hidden && shows(m, "连接服务已断开") })
	fyne.DoAndWait(func() {
		m.apply(&control.State{Service: "stopped"}, nil, nil)
		if items := m.trayMenu(m.trayStatus()).Items; !items[3].Disabled || !strings.Contains(items[0].Label, "未运行") {
			t.Error("offered Web without a service")
		}
	})
}

func TestRemoteAccessIsPausedFromTheTrayAndResumedInTheWindow(t *testing.T) {
	m, backend := start(t, "")
	fyne.DoAndWait(func() {
		m.hide()
		m.trayMenu(m.trayStatus()).Items[4].Action()
	})
	eventually(t, "paused", func() bool { return m.busy == "" && backend.called("remote_pause") == 1 })
	fyne.DoAndWait(func() {
		if !m.hidden {
			t.Error("pausing opened the window")
		}
		state := running()
		state.Connections.Paused = true
		m.apply(state, nil, nil)
		if items := m.trayMenu(m.trayStatus()).Items; items[4].Label != "恢复远程访问" || !strings.Contains(items[0].Label, "已暂停") {
			t.Error("the tray does not offer to resume")
		}
		m.show()
		m.open(pageConnections)
	})
	eventually(t, "idle", func() bool { return !m.loading })
	fyne.DoAndWait(func() {
		state := running()
		state.Connections.Paused = true
		m.apply(state, nil, nil)
		if button := find(m, "启用"); button == nil || !button.Disabled() {
			t.Error("a gateway can be enabled while paused")
		}
	})
	tap(t, m, "恢复远程访问")
	eventually(t, "resumed", func() bool { return backend.called("remote_resume") == 1 })
}

func TestARefusedFirewallChangeStillStartsTheService(t *testing.T) {
	m, backend := start(t, "")
	backend.errors["lan_allow"] = errors.New("refused")
	fyne.DoAndWait(func() {
		m.apply(&control.State{Service: "stopped", LANBlocked: true}, nil, nil)
		m.startService(nil)
	})
	eventually(t, "started", func() bool { return backend.called("lan_allow") == 1 && backend.called("start") == 1 })
}

func TestCodexIsLinkedOnceAndTheUserIsToldToReopenIt(t *testing.T) {
	m, backend := start(t, "")
	link := func(value string) {
		state := running()
		state.CodexLink = value
		m.apply(state, nil, nil)
	}
	fyne.DoAndWait(func() { link("off") })
	tap(t, m, "接入 Codex")
	eventually(t, "told to reopen", func() bool {
		return backend.called(`codex_link {"enabled":true}`) == 1 && m.window.Canvas().Overlays().Top() != nil
	})
	fyne.DoAndWait(func() {
		link("foreign")
		m.page = pageSettings
		m.render()
		if !shows(m, "已指向其他程序") {
			t.Error("another program's setting is not explained")
		}
	})
}

func TestMenuIconMatchesTheWebPage(t *testing.T) {
	source, err := os.ReadFile("../../../bridge/deskhelm_web/assets/icon.svg")
	if err != nil {
		t.Fatal(err)
	}
	if string(source) != string(MenuIcon) {
		t.Error("icons/app.svg differs from the web page's icon")
	}
}
