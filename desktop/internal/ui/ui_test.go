package ui

import (
	"context"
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
	"fyne.io/fyne/v2/theme"
	"fyne.io/fyne/v2/widget"
	"rsc.io/qr"

	"github.com/cuihuir/deskhelm/desktop/internal/control"
	"github.com/cuihuir/deskhelm/desktop/internal/lang"
	"github.com/cuihuir/deskhelm/desktop/internal/update"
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

// Fyne's test driver runs what other goroutines hand to the UI at once, beside
// the test itself. The app's own driver queues it, as this lock does.
func init() {
	var ui sync.Mutex
	queue := func(work func()) {
		ui.Lock()
		defer ui.Unlock()
		work()
	}
	do, doAndWait = queue, queue
}

type fakeDesktop struct{ tray bool }

func (f *fakeDesktop) Activated() <-chan struct{} { return nil }
func (f *fakeDesktop) Connected() bool            { return f.tray }
func (f *fakeDesktop) TrayHost() bool             { return f.tray }

func start(t *testing.T, platform lang.Text) (*Manager, *fakeBackend) {
	t.Helper()
	backend := &fakeBackend{answers: map[string]any{"state": running()}, errors: map[string]error{}}
	app := test.NewTempApp(t)
	app.Preferences().SetString(languageKey, lang.Chinese)
	m := New(app, backend, platform, &fakeDesktop{})
	// A read that outlives its test would draw on the next test's app.
	t.Cleanup(func() {
		eventually(t, "the last read", func() bool { return !m.loading && m.busy.Empty() && !m.checking })
	})
	if platform.Empty() {
		doAndWait(func() { m.apply(running(), nil, nil) })
	}
	return m, backend
}

func eventually(t *testing.T, what string, ready func() bool) {
	t.Helper()
	for deadline := time.Now().Add(5 * time.Second); time.Now().Before(deadline); time.Sleep(10 * time.Millisecond) {
		ok := false
		doAndWait(func() { ok = ready() })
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
	doAndWait(func() {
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
		if got := nextStep(state, nil, lang.Text{}); got.step != c.want {
			t.Errorf("got %v, want %v", got, c.want)
		}
	}
	if nextStep(nil, errors.New("missing"), lang.Text{}).step != stepRetry || nextStep(nil, nil, lang.New("%s 后台尚未支持", "Windows")).step != stepNone {
		t.Error("an unavailable backend offered an action")
	}
}

func TestDestructiveActionsNeedConfirmation(t *testing.T) {
	m, backend := start(t, lang.Text{})
	doAndWait(func() { m.open(pageConnections) })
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
	doAndWait(func() {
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
	m, backend := start(t, lang.Text{})
	backend.answers["pair_issue"] = control.Pairing{URI: "deskhelm://pair?v=1&code=sample", Address: "192.168.1.2:8767", ExpiresIn: 120}
	backend.answers["pair_status"] = map[string]string{"state": "pending"}
	doAndWait(func() { m.open(pageConnections) })
	eventually(t, "idle", func() bool { return !m.loading })
	tap(t, m, "配对手机")
	eventually(t, "code", func() bool { return m.pairing != nil && shows(m, "秒后失效") })
	doAndWait(func() { m.open(pageOverview) })
	eventually(t, "cleared", func() bool { return m.pairing == nil && backend.called("pair_clear") == 1 })

	backend.mu.Lock()
	backend.answers["pair_status"] = map[string]string{"state": "used"}
	backend.mu.Unlock()
	doAndWait(func() { m.open(pageConnections) })
	eventually(t, "idle", func() bool { return !m.loading })
	tap(t, m, "配对手机")
	eventually(t, "paired", func() bool { return shows(m, "配对成功") })
}

func TestSeveralLANAddressesAreChosenInTheWindow(t *testing.T) {
	m, backend := start(t, lang.Text{})
	backend.errors["start"] = &control.Error{Code: "choose_lan", Message: "选择", Addresses: []control.Address{
		{Address: "192.168.1.2", Interface: "eth0"}, {Address: "10.0.0.2", Interface: "wlan0"}}}
	doAndWait(func() { m.startService(nil) })
	eventually(t, "choice", func() bool { return m.window.Canvas().Overlays().Top() != nil })
	backend.mu.Lock()
	delete(backend.errors, "start")
	backend.mu.Unlock()
	tap(t, m, "启动")
	eventually(t, "started", func() bool { return backend.called(`start {"host":"192.168.1.2"}`) == 1 })
}

func TestClosingTwiceShowsOneNoticeAndKeepsTheService(t *testing.T) {
	m, backend := start(t, lang.Text{})
	doAndWait(func() { m.close(); m.close() })
	doAndWait(func() {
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
	m, backend := start(t, lang.Text{})
	backend.errors["root_remove"] = &control.Error{Code: "stale", Message: "目录列表已变更，请重新选择。"}
	doAndWait(func() { m.call(lang.New("正在移除文件夹"), "root_remove", nil) })
	eventually(t, "notice", func() bool { return shows(m, "目录列表已变更") })
	if backend.called("root_remove") != 1 {
		t.Fatal("the action was repeated")
	}
}

func TestUnsupportedPlatformShowsEveryPageWithoutUsableActions(t *testing.T) {
	m, backend := start(t, lang.New("%s 后台尚未支持", "Windows"))
	for target := pageOverview; target <= pageSettings; target++ {
		doAndWait(func() {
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
	m, backend := start(t, lang.Text{})
	state := running()
	state.Unsupported = []string{"relays", "roots", "discovery", "terminal"}
	state.Connections.Relays, state.Connections.Roots = nil, nil
	state.Connections.Sessions = control.SessionCounts{}
	backend.answers["state"] = state
	backend.answers["sessions"] = control.Sessions{Connected: true}
	backend.answers["autostart"] = map[string]string{"autostart": "foreign", "scope": "manager"}
	doAndWait(func() {
		m.apply(state, nil, nil)
		if m.nav[pageRoots].Visible() {
			t.Error("the directory page is offered")
		}
		if step := nextStep(state, nil, lang.Text{}); step.step != stepOpen || strings.Contains(step.detail, "文件夹") || strings.Contains(step.detail, "终端") {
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
	doAndWait(func() {
		if shows(m, "仅发现") || shows(m, "工作目录") {
			t.Error("the session page mentions discovery or directories")
		}
		m.open(pageSettings)
	})
	eventually(t, "login startup", func() bool { return shows(m, "指向其他程序") })
	doAndWait(func() {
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
	m, backend := start(t, lang.Text{})
	backend.answers["autostart"] = map[string]string{"autostart": "off"}
	doAndWait(func() { m.open(pageSettings) })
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
	doAndWait(func() { toggle().SetChecked(true) })
	eventually(t, "the toggle on", func() bool { return m.busy.Empty() && m.autostart == "on" && toggle().Checked })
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
	m, _ := start(t, lang.Text{})
	doAndWait(func() {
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
	m, backend := start(t, lang.Text{})
	m.desktop = &fakeDesktop{tray: true}
	backend.answers["pair_issue"] = control.Pairing{URI: "deskhelm://pair?v=1&code=sample", Address: "192.168.1.2:8767", ExpiresIn: 120}
	backend.answers["pair_status"] = map[string]string{"state": "pending"}
	doAndWait(func() { m.open(pageConnections) })
	eventually(t, "idle", func() bool { return !m.loading })
	tap(t, m, "配对手机")
	eventually(t, "code", func() bool { return m.pairing != nil })
	doAndWait(func() { m.close(); m.close() })
	tap(t, m, "知道了")
	eventually(t, "hidden", func() bool { return m.hidden && m.pairing == nil && backend.called("pair_clear") == 1 })
	doAndWait(m.show)
	doAndWait(func() {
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
	m, backend := start(t, lang.Text{})
	backend.errors["web_sign_in"] = errors.New("连接服务已断开")
	doAndWait(func() {
		items := m.trayMenu(m.trayStatus()).Items
		if !strings.Contains(items[0].Label, "运行中") || items[3].Disabled || !items[len(items)-1].IsQuit {
			t.Error("unexpected menu for a running service")
		}
		m.hide()
		items[3].Action()
	})
	eventually(t, "the refusal in the window", func() bool { return !m.hidden && shows(m, "连接服务已断开") })
	doAndWait(func() {
		m.apply(&control.State{Service: "stopped"}, nil, nil)
		if items := m.trayMenu(m.trayStatus()).Items; !items[3].Disabled || !strings.Contains(items[0].Label, "未运行") {
			t.Error("offered Web without a service")
		}
	})
}

func TestRemoteAccessIsPausedFromTheTrayAndResumedInTheWindow(t *testing.T) {
	m, backend := start(t, lang.Text{})
	doAndWait(func() {
		m.hide()
		m.trayMenu(m.trayStatus()).Items[4].Action()
	})
	eventually(t, "paused", func() bool { return m.busy.Empty() && backend.called("remote_pause") == 1 })
	doAndWait(func() {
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
	doAndWait(func() {
		state := running()
		state.Connections.Paused = true
		m.apply(state, nil, nil)
		test.Tap(find(m, "启用"))
		if backend.called("relay_connect") != 0 || find(m, "恢复远程访问") == nil {
			t.Error("enabling while paused is not explained")
		}
	})
	tap(t, m, "恢复远程访问")
	eventually(t, "resumed", func() bool { return backend.called("remote_resume") == 1 })
}

func TestARefusedFirewallChangeStillStartsTheService(t *testing.T) {
	m, backend := start(t, lang.Text{})
	backend.errors["lan_allow"] = errors.New("refused")
	doAndWait(func() {
		m.apply(&control.State{Service: "stopped", LANBlocked: true}, nil, nil)
		m.startService(nil)
	})
	eventually(t, "started", func() bool { return backend.called("lan_allow") == 1 && backend.called("start") == 1 })
}

func TestCodexIsLinkedOnceAndTheUserIsToldToReopenIt(t *testing.T) {
	m, backend := start(t, lang.Text{})
	link := func(value string) {
		state := running()
		state.CodexLink = value
		m.apply(state, nil, nil)
	}
	doAndWait(func() { link("off") })
	tap(t, m, "接入 Codex")
	eventually(t, "told to reopen", func() bool {
		return backend.called(`codex_link {"enabled":true}`) == 1 && m.window.Canvas().Overlays().Top() != nil
	})
	doAndWait(func() {
		link("foreign")
		m.page = pageSettings
		m.render()
		if !shows(m, "已指向其他程序") {
			t.Error("another program's setting is not explained")
		}
	})
}

type fakeUpdates struct {
	latest    string
	installed []bool
}

func (f *fakeUpdates) Check(context.Context) (*update.Release, error) {
	return &update.Release{Version: f.latest, Body: "## 简体中文\n\n- **修复**一个问题"}, nil
}
func (f *fakeUpdates) Install(_ context.Context, _ *update.Release, service bool) error {
	f.installed = append(f.installed, service)
	return errors.New("安装包校验不一致")
}

func TestAnUpdateIsOfferedAndInstalledOnlyOnConfirmation(t *testing.T) {
	m, _ := start(t, lang.Text{})
	updates := &fakeUpdates{latest: "9.9.0"}
	state := running()
	state.Version = "9.9.0"
	doAndWait(func() {
		m.UseUpdates(updates, true)
		m.apply(state, nil, nil)
		m.checkUpdate(false)
	})
	eventually(t, "checked", func() bool { return !m.checking && m.release != nil })
	doAndWait(func() {
		if m.newer() != nil {
			t.Error("offered the installed version")
		}
		updates.latest = "9.10.0"
		m.checkUpdate(false)
	})
	eventually(t, "offered", func() bool { return shows(m, "有新版本 9.10.0") })
	doAndWait(func() {
		if m.window.Canvas().Overlays().Top() != nil {
			t.Error("an automatic check opened a dialog")
		}
		m.checkUpdate(true)
	})
	eventually(t, "its changes", func() bool { return m.window.Canvas().Overlays().Top() != nil })
	doAndWait(func() {
		changes := false
		for _, object := range test.LaidOutObjects(m.window.Canvas().Overlays().Top()) {
			if label, ok := object.(*widget.Label); ok && label.Text == "修复一个问题" {
				changes = true
			}
		}
		if !changes {
			t.Error("offered without saying what changed")
		}
		if len(updates.installed) != 0 {
			t.Fatal("installed without confirmation")
		}
		for _, object := range test.LaidOutObjects(m.window.Canvas().Overlays().Top()) {
			if button, ok := object.(*widget.Button); ok && button.Text == "更新" {
				test.Tap(button)
				return
			}
		}
	})
	eventually(t, "a failure in the window", func() bool { return shows(m, "校验不一致") })
	if len(updates.installed) != 1 || !updates.installed[0] {
		t.Error("the running service would not come back: ", updates.installed)
	}
}

func TestEveryOverviewCardLeadsSomewhere(t *testing.T) {
	m, backend := start(t, lang.Text{})
	state := running()
	state.Connections.Relays = nil
	state.Connections.Web.Running, state.Connections.LAN.Running = false, false
	doAndWait(func() {
		m.app.Clipboard().SetContent("deskhelm-relay:1:copied")
		cards := func() (found []*tappable) {
			m.open(pageOverview)
			m.apply(state, nil, nil)
			for _, object := range test.LaidOutObjects(m.content) {
				if card, ok := object.(*tappable); ok {
					found = append(found, card)
				}
			}
			return found
		}
		if len(cards()) != 6 {
			t.Fatal("cards: ", len(cards()))
		}
		for index := range 6 {
			test.Tap(cards()[index])
			overlay := m.window.Canvas().Overlays().Top()
			if m.page == pageOverview && overlay == nil {
				t.Errorf("card %d does nothing", index)
			}
			if index == 3 {
				filled := false
				for _, object := range test.LaidOutObjects(overlay) {
					entry, ok := object.(*widget.Entry)
					filled = filled || ok && entry.Text == "deskhelm-relay:1:copied"
				}
				if !filled {
					t.Error("the gateway guide did not take the copied invitation")
				}
			}
			for overlay != nil {
				m.window.Canvas().Overlays().Remove(overlay)
				overlay = m.window.Canvas().Overlays().Top()
			}
		}
		m.open(pageConnections)
		m.apply(state, nil, nil)
		test.Tap(find(m, "配对手机"))
		if m.window.Canvas().Overlays().Top() == nil || backend.called("pair_issue") != 0 {
			t.Error("pairing without a LAN listener is not explained")
		}
	})
}

func TestAPastedInvitationIsSentOnceAndItsGatewayCanBeRemoved(t *testing.T) {
	m, backend := start(t, lang.Text{})
	doAndWait(func() { m.open(pageConnections) })
	eventually(t, "idle", func() bool { return !m.loading })
	tap(t, m, "粘贴邀请")
	doAndWait(func() {
		for _, object := range test.LaidOutObjects(m.window.Canvas().Overlays().Top()) {
			if entry, ok := object.(*widget.Entry); ok {
				entry.SetText("deskhelm-relay:1:sample")
			}
		}
	})
	tap(t, m, "连接")
	eventually(t, "added", func() bool {
		return m.busy.Empty() && backend.called(`relay_add {"invitation":"deskhelm-relay:1:sample"}`) == 1
	})
	tap(t, m, "移除")
	if backend.called("relay_remove") != 0 {
		t.Fatal("removed without confirmation")
	}
	doAndWait(func() {
		state := running()
		state.Unsupported = []string{"invites"}
		m.apply(state, nil, nil)
		if find(m, "粘贴邀请") != nil {
			t.Error("offered an invitation where launchers are used")
		}
	})
}

func TestTheChosenAppearanceOverridesTheSystemAndIsKept(t *testing.T) {
	m, _ := start(t, lang.Text{})
	choose := func(name string) {
		m.page = pageSettings
		m.render()
		for _, object := range test.LaidOutObjects(m.content) {
			if group, ok := object.(*widget.RadioGroup); ok {
				group.SetSelected(name)
				return
			}
		}
		t.Fatal("no appearance choice")
	}
	doAndWait(func() {
		for name, want := range map[string]color.Color{"亮色": lightColors[colorCard], "暗色": darkColors[colorCard]} {
			choose(name)
			for _, system := range []fyne.ThemeVariant{theme.VariantLight, theme.VariantDark} {
				if got := m.app.Settings().Theme().Color(colorCard, system); got != want {
					t.Errorf("%s with system %v: %v", name, system, got)
				}
			}
		}
		choose("暗色")
		again := New(m.app, m.backend, lang.Text{}, &fakeDesktop{})
		if again.app.Settings().Theme().Color(colorCard, theme.VariantLight) != darkColors[colorCard] {
			t.Error("the choice was forgotten")
		}
		choose("跟随系统")
		if m.app.Settings().Theme().Color(colorCard, theme.VariantLight) != lightColors[colorCard] {
			t.Error("the system is not followed")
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
