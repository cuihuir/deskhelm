package ui

import (
	"fmt"

	"fyne.io/fyne/v2"
	"fyne.io/fyne/v2/container"
	"fyne.io/fyne/v2/dialog"
	"fyne.io/fyne/v2/layout"
	"fyne.io/fyne/v2/theme"
	"fyne.io/fyne/v2/widget"

	"github.com/cuihuir/deskhelm/desktop/internal/control"
)

const (
	normal = widget.MediumImportance
	quiet  = widget.LowImportance
	good   = widget.SuccessImportance
	alert  = widget.WarningImportance
)

// live returns the service's state, or nil while it does not run.
func (m *Manager) live() *control.Connections {
	if m.state == nil {
		return nil
	}
	return m.state.Connections
}

func (m *Manager) stopped() []fyne.CanvasObject {
	if m.platform != "" {
		return nil
	}
	if m.state == nil && m.failure == nil {
		return []fyne.CanvasObject{muted("正在读取状态…")}
	}
	if m.failure != nil {
		return []fyne.CanvasObject{warning(m.failure.Error())}
	}
	return []fyne.CanvasObject{
		muted("连接服务未运行，启动后可在这里管理。"),
		container.NewHBox(m.button("启动连接服务", widget.HighImportance, func() { m.startService(nil) })),
	}
}

// Overview -----------------------------------------------------------------

func (m *Manager) overview() []fyne.CanvasObject {
	step := nextStep(m.state, m.failure, m.platform)
	lead := []fyne.CanvasObject{section(step.title)}
	if step.detail != "" {
		lead = append(lead, muted(step.detail))
	}
	var action fyne.CanvasObject
	if step.label != "" {
		action = container.NewCenter(m.button(step.label, widget.HighImportance, func() { m.take(step.step) }))
	}
	text := container.New(layout.NewCustomPaddedVBoxLayout(-8), lead...)
	body := []fyne.CanvasObject{card(container.NewBorder(nil, nil, nil, action, text))}
	if m.state == nil {
		return body
	}
	if release := m.newer(); release != nil {
		body = append(body, card(row("有新版本 "+release.Version, "当前版本 "+m.state.Version, quiet, m.updateAction(release))))
	}
	services, tone := "Bridge 未运行", alert
	if m.state.Bridge {
		services, tone = "Bridge 运行中", good
	}
	if m.state.Discovery != nil {
		if *m.state.Discovery {
			services += "，会话发现运行中"
		} else {
			services, tone = services+"，会话发现未运行", alert
		}
	}
	healthy := tone == good
	local := tile(theme.ComputerIcon(), "本机服务", services, tone, nil, func() { m.explainServices(healthy) })
	live := m.live()
	if live == nil {
		return append(body, tiles(local, layout.NewSpacer()))
	}
	openWeb := m.openWeb
	if !live.Web.Running {
		openWeb = func() {
			m.explainRestart("本机 Web 未运行", live.Web.Message)
		}
	}
	connections := func() { m.open(pageConnections) }
	web := m.button("打开", normal, openWeb)
	connected, enabled := 0, 0
	for _, relay := range live.Relays {
		if relay.Enabled {
			enabled++
		}
		if relay.State == "connected" {
			connected++
		}
	}
	devices := fmt.Sprintf("%d 个，配对不表示在线", deviceCount(live))
	if live.Paused {
		devices = "已暂停，配对会保留"
	}
	gateways, tone := "尚未配置，点此了解如何在外面连接", quiet
	if len(live.Relays) > 0 {
		gateways = fmt.Sprintf("已连接 %d 个，已启用 %d 个，共 %d 个", connected, enabled, len(live.Relays))
		if connected > 0 {
			tone = good
		}
		if connected < enabled {
			tone = alert
		}
		if live.Paused {
			gateways = fmt.Sprintf("已暂停，共 %d 个", len(live.Relays))
		}
	}
	actions := []fyne.CanvasObject{m.button("停止连接服务", normal, m.confirmStop)}
	if !live.Paused { // The card above offers to resume.
		actions = append([]fyne.CanvasObject{m.button(remoteLabel(false), normal, m.toggleRemote)}, actions...)
	}
	webText, webTone := listenerState(live.Web)
	lanText, lanTone := listenerState(live.LAN)
	items := []fyne.CanvasObject{
		local,
		tile(webIcon, "本机 Web", webText, webTone, web, openWeb),
		tile(wifiIcon, "局域网", lanText, lanTone, nil, connections),
	}
	if !m.state.Lacks("relays") {
		items = append(items, tile(theme.StorageIcon(), "公网网关", gateways, tone, nil, m.openGateways))
	}
	sessions := fmt.Sprintf("可接管 %d 个，仅发现 %d 个", live.Sessions.Controllable, live.Sessions.Observed)
	if m.state.Lacks("discovery") && live.Sessions.Observed == 0 {
		sessions = fmt.Sprintf("可接管 %d 个", live.Sessions.Controllable)
	}
	items = append(items,
		tile(theme.ListIcon(), "会话", sessions, quiet, nil, func() { m.open(pageSessions) }),
		tile(phoneIcon, "已配对设备", devices, quiet, nil, connections),
	)
	if len(items)%2 == 1 {
		items = append(items, layout.NewSpacer())
	}
	return append(body, tiles(items...), container.NewHBox(actions...))
}

func remoteLabel(paused bool) string {
	if paused {
		return "恢复远程访问"
	}
	return "暂停远程访问"
}

// toggleRemote needs no confirmation: the same button undoes it.
func (m *Manager) toggleRemote() {
	live := m.live()
	switch {
	case live == nil:
	case live.Paused:
		m.call("正在恢复远程访问", "remote_resume", nil)
	default:
		m.endPairing()
		m.call("正在暂停远程访问", "remote_pause", nil)
	}
}

func (m *Manager) take(step step) {
	switch step {
	case stepRetry:
		m.act("正在读取状态", func() error { return nil }, nil)
	case stepStart, stepRepair:
		m.startService(nil)
	case stepResume:
		m.toggleRemote()
	case stepFirewall:
		m.call("正在等待 Windows 许可", "lan_allow", nil)
	case stepCodex:
		m.linkCodex(true)
	case stepPhone:
		m.open(pageConnections)
	case stepLaunch:
		if live := m.live(); live != nil && len(live.Roots) == 0 {
			m.open(pageRoots)
			return
		}
		m.openWeb()
	case stepOpen:
		m.openWeb()
	}
}

func (m *Manager) confirmStop() {
	m.confirm("停止连接服务？", "手机和本机 Web 将断开。配对记录和正在运行的 Agent 会话不受影响。", "停止", true, func() {
		m.call("正在停止连接服务", "stop", nil)
	})
}

func listenerState(listener control.Listener) (string, widget.Importance) {
	switch {
	case !listener.Running:
		return listener.Message, alert
	case listener.Message != "":
		return "运行中  " + listener.Address + "\n" + listener.Message, alert
	}
	return "运行中  " + listener.Address, good
}

func listenerRow(name string, listener control.Listener, actions ...fyne.CanvasObject) fyne.CanvasObject {
	text, tone := listenerState(listener)
	return row(name, text, tone, actions...)
}

// Phones and connections ---------------------------------------------------

func (m *Manager) connections() []fyne.CanvasObject {
	live := m.live()
	if live == nil {
		return m.stopped()
	}
	if m.pairing != nil {
		return m.pairing.view(m)
	}
	pair := m.button("配对手机", normal, func() {
		switch {
		case live.Paused:
			m.explainPaused()
		case !live.LAN.Running:
			m.explainRestart("局域网入口未运行", live.LAN.Message)
		default:
			m.pair("局域网", "lan", "")
		}
	})
	lan := append([]fyne.CanvasObject{listenerRow("同一 Wi-Fi 或有线网络", live.LAN, pair)}, m.devices("局域网", "lan", "", live.LAN.Devices)...)
	var body []fyne.CanvasObject
	if live.Paused {
		resume := m.button(remoteLabel(true), widget.HighImportance, m.toggleRemote)
		body = append(body, card(row("远程访问已暂停", "手机无法连接。恢复后可配对和管理设备，已配对的手机无需重新扫码。", alert, resume)))
	}
	body = append(body, section("局域网"), card(lan...))
	if m.state.Lacks("relays") {
		return body
	}
	body = append(body, section("公网网关"))
	invites := !m.state.Lacks("invites")
	if invites {
		body = append(body, container.NewHBox(m.button("粘贴邀请", normal, m.guideGateway)))
	}
	if live.RelaysNotice != "" {
		body = append(body, warning(live.RelaysNotice))
	}
	if len(live.Relays) == 0 && invites {
		body = append(body, muted("连接自己的网关后，手机不在同一网络也能使用。点「粘贴邀请」查看步骤。"))
	} else if len(live.Relays) == 0 {
		body = append(body, muted("连接自己的网关后，手机不在同一网络也能使用。"), container.NewHBox(m.button("查看步骤", normal, m.guideGateway)))
	}
	for _, relay := range live.Relays {
		rows := append([]fyne.CanvasObject{m.relayRow(relay)}, m.devices(relayName(relay.Name), "relay", relay.Name, relay.Devices)...)
		body = append(body, card(rows...))
	}
	return body
}

func (m *Manager) explainPaused() {
	m.explain("远程访问已暂停", "恢复后才能连接手机或网关。已配对的手机无需重新扫码。", "恢复远程访问", m.toggleRemote)
}

func relayName(name string) string {
	if name == "" {
		return "默认网关"
	}
	return name
}

func (m *Manager) relayRow(relay control.Relay) fyne.CanvasObject {
	name := relayName(relay.Name)
	params := map[string]any{"name": relay.Name}
	connect := func() { m.call("正在连接"+name, "relay_connect", params) }
	tone := quiet
	var actions []fyne.CanvasObject
	switch relay.State {
	case "connected":
		tone = good
		actions = append(actions, m.button("配对手机", normal, func() { m.pair(name, "relay", relay.Name) }))
	case "error", "connecting":
		tone = alert
		actions = append(actions, m.button("重试", normal, connect))
	case "idle":
		actions = append(actions, m.button("连接", normal, connect))
	}
	if relay.Enabled {
		actions = append(actions, m.button("停用", normal, func() {
			m.confirm("停用"+name+"？", "经此网关连接的手机会断开。配对会保留，重新启用后无需再次扫码。", "停用", false, func() {
				m.call("正在停用"+name, "relay_disable", params)
			})
		}))
	} else {
		enable := connect
		if m.live().Paused {
			enable = m.explainPaused
		}
		actions = append(actions, m.button("启用", normal, enable))
	}
	if !m.state.Lacks("invites") {
		actions = append(actions, m.button("移除", normal, func() {
			m.confirm("移除"+name+"？", "经此网关连接的手机会断开，这台电脑保存的密钥会删除。以后需要重新粘贴邀请。", "移除", true, func() {
				m.call("正在移除"+name, "relay_remove", params)
			})
		}))
	}
	title := name
	if relay.Address != "" {
		title += "  " + relay.Address
	}
	return row(title, relay.Message, tone, actions...)
}

func (m *Manager) devices(where, target, name string, devices []string) []fyne.CanvasObject {
	var rows []fyne.CanvasObject
	for _, device := range devices {
		rows = append(rows, row("已配对设备  "+device, "", quiet, m.button("撤销", normal, func() {
			m.confirm("撤销这台设备？", "设备 "+device+" 将无法再经"+where+"连接，正在使用的连接会立即断开。再次使用需要重新扫码。", "撤销", true, func() {
				m.call("正在撤销设备", "device_revoke", map[string]any{"target": target, "name": name, "device_id": device})
			})
		})))
	}
	return rows
}

// Sessions -----------------------------------------------------------------

func (m *Manager) sessionList() []fyne.CanvasObject {
	if m.live() == nil {
		return m.stopped()
	}
	if m.sessions == nil {
		return []fyne.CanvasObject{muted("正在读取会话…")}
	}
	var controllable, observed []fyne.CanvasObject
	for _, session := range m.sessions.Sessions {
		detail := session.Project + "  ·  " + session.Activity
		if session.Controllable {
			controllable = append(controllable, row(session.Label, detail, quiet))
		} else {
			hint := observedHint("")
			if !m.state.Lacks("terminal") {
				hint = observedHint(session.AgentID)
			}
			observed = append(observed, row(session.Label, session.Project+"\n"+hint, quiet))
		}
	}
	body := []fyne.CanvasObject{section("可接管"), muted("可以在手机或本机 Web 中查看和操作。")}
	if len(controllable) == 0 {
		controllable = []fyne.CanvasObject{muted("暂无。在工作目录中授权文件夹后，可从手机或 Web 新建会话。")}
		if m.state.Lacks("roots") {
			controllable = []fyne.CanvasObject{muted("暂无。通过 DeskHelm 启动的 Agent 会出现在这里。")}
		}
	}
	body = append(body, card(controllable...))
	// Without native discovery nothing is merely observed, unless a host says so.
	if !m.state.Lacks("discovery") || len(observed) > 0 {
		body = append(body, section("仅发现"), muted("只确认会话存在，不能查看内容或操作。"))
		if len(observed) == 0 {
			observed = []fyne.CanvasObject{muted("暂无。")}
		}
		body = append(body, card(observed...))
	}
	if hidden := m.sessions.Total - len(m.sessions.Sessions); hidden > 0 {
		body = append(body, muted(fmt.Sprintf("另有 %d 个会话未显示。", hidden)))
	}
	return body
}

func observedHint(agent string) string {
	switch agent {
	case "codex":
		return "保持 DeskHelm 运行，在终端重新启动 Codex 后可接管。"
	case "claude":
		return "保持 DeskHelm 运行，在终端重新启动 Claude 后可接管。"
	case "grok":
		return "在终端运行 deskhelm agent grok 启动后可接管。"
	}
	return "在电脑上通过 DeskHelm 启动后可接管。"
}

// Working directories ------------------------------------------------------

func (m *Manager) roots() []fyne.CanvasObject {
	if m.state.Lacks("roots") {
		return []fyne.CanvasObject{muted("这个系统上的 DeskHelm 暂不支持从手机或 Web 新建会话，因此没有可授权的文件夹。")}
	}
	live := m.live()
	if live == nil {
		return m.stopped()
	}
	body := []fyne.CanvasObject{muted("已配对的手机和本机 Web 可以在这些文件夹及其子文件夹中新建会话。")}
	if live.RootsNotice != "" {
		body = append(body, warning(live.RootsNotice))
	}
	if live.RootsLocked {
		body = append(body, warning("本次由启动参数指定，不能在这里修改。停止后重新启动连接服务可管理常用文件夹。"))
	} else {
		body = append(body, container.NewHBox(m.button("添加文件夹", widget.HighImportance, m.pickRoot)))
	}
	if len(live.Roots) == 0 {
		body = append(body, muted("尚未授权文件夹。"))
	}
	var rows []fyne.CanvasObject
	for _, root := range live.Roots {
		remove := m.button("移除", normal, func() {
			if live.RootsLocked {
				dialog.ShowInformation("本次不能移除", "这些文件夹由启动参数指定。停止后重新启动连接服务，就可以在这里管理。", m.window)
				return
			}
			m.confirm("移除授权？", root.Path+"\n\n以后不能在这里新建会话，已启动的 Agent 继续运行。", "移除", true, func() {
				m.call("正在移除文件夹", "root_remove", map[string]any{"name": root.Name, "key": root.Key})
			})
		})
		rows = append(rows, row(root.Path, root.Name, quiet, remove))
	}
	if len(rows) > 0 {
		body = append(body, card(rows...))
	}
	return body
}

func (m *Manager) pickRoot() {
	picker := dialog.NewFolderOpen(func(folder fyne.ListableURI, err error) {
		if err != nil {
			m.notice = "无法打开这个文件夹。"
			m.render()
		} else if folder != nil {
			m.confirmRoot(folder.Path())
		}
	}, m.window)
	picker.SetTitleText("选择允许启动会话的文件夹")
	picker.SetConfirmText("选择")
	picker.SetDismissText("取消")
	picker.Resize(fyne.NewSize(780, 540))
	picker.Show()
}

func (m *Manager) confirmRoot(path string) {
	m.confirm("授权这个文件夹？", path+"\n\n本机 Web、局域网和公网网关的已认证用户都可浏览此文件夹及其子文件夹，并在其中启动 Agent。"+
		"完全访问的 Codex 或受管 Claude 可免审批执行命令、修改文件夹外的文件。", "授权", false, func() {
		m.call("正在添加文件夹", "root_add", map[string]any{"path": path})
	})
}

// Settings -----------------------------------------------------------------

func (m *Manager) readAutostart() {
	if m.platform != "" {
		return
	}
	go func() {
		var result struct {
			Autostart string `json:"autostart"`
			Scope     string `json:"scope"`
		}
		err := m.backend.Call("autostart", nil, &result)
		do(func() {
			if err != nil {
				result.Autostart = "unavailable"
			}
			if m.autostart != result.Autostart || m.startupScope != result.Scope {
				m.autostart, m.startupScope = result.Autostart, result.Scope
				m.render()
			}
		})
	}()
}

func (m *Manager) explainServices(healthy bool) {
	const what = "Bridge 在本机保存会话状态，并把手机的操作交给 Agent。它不需要单独管理。"
	if healthy {
		dialog.ShowInformation("本机服务运行正常", what, m.window)
		return
	}
	m.explain("本机服务需要修复", what+"\n\n启动会补上缺少的部分，不影响正在运行的会话。", "启动", func() { m.startService(nil) })
}

// linkCodex needs no confirmation: the same setting undoes it.
func (m *Manager) linkCodex(on bool) {
	message := "请完全退出 Codex 再重新打开。之后在 Codex 里打开的会话会出现在手机上。"
	if !on {
		message = "请完全退出 Codex 再重新打开，它会恢复原来的启动方式。"
	}
	m.act("正在更改 Codex 接入", func() error {
		return m.backend.Call("codex_link", map[string]any{"enabled": on}, nil)
	}, func() {
		dialog.ShowInformation("重新打开 Codex 后生效", message, m.window)
	})
}

func (m *Manager) codexCard() fyne.CanvasObject {
	detail := "让 Codex 经 DeskHelm 启动，手机和电脑可以同时使用同一会话。只设置当前用户的 CODEX_CLI_PATH，不改动 Codex。"
	toggle := widget.NewCheck("接入 Codex 桌面应用", nil)
	toggle.SetChecked(m.state.CodexLink == "on")
	toggle.OnChanged = m.linkCodex
	if m.state.CodexLink == "foreign" {
		return card(muted("不能接入 Codex 桌面应用：环境变量 CODEX_CLI_PATH 已指向其他程序，这里不会修改它。"))
	}
	if m.busy != "" {
		toggle.Disable()
	}
	return card(container.NewVBox(toggle, muted(detail)))
}

func (m *Manager) appearanceCard() fyne.CanvasObject {
	names := []string{"跟随系统", "亮色", "暗色"}
	values := []string{appearanceSystem, appearanceLight, appearanceDark}
	choice := widget.NewRadioGroup(names, nil)
	choice.Horizontal, choice.Required = true, true
	choice.Selected = names[0]
	for index, value := range values {
		if value == m.app.Preferences().String(appearanceKey) {
			choice.Selected = names[index]
		}
	}
	choice.OnChanged = func(name string) {
		for index := range names {
			if names[index] == name {
				m.app.Preferences().SetString(appearanceKey, values[index])
				m.app.Settings().SetTheme(palette{theme.DefaultTheme(), values[index]})
				m.render()
			}
		}
	}
	return card(choice)
}

func (m *Manager) settings() []fyne.CanvasObject {
	label, detail := "登录后启动本机服务", "只启动 Bridge 和会话发现。手机连接仍需打开 DeskHelm 启动连接服务。"
	if m.startupScope == "manager" {
		label, detail = "登录后在托盘启动 DeskHelm", "只打开这个管理器。手机连接仍需在这里启动连接服务。"
	}
	toggle := widget.NewCheck(label, nil)
	toggle.SetChecked(m.autostart == "on")
	toggle.OnChanged = func(on bool) {
		// The state is read once the change has ended, never beside it.
		var result struct {
			Autostart string `json:"autostart"`
		}
		m.act("正在更改登录自启", func() error {
			return m.backend.Call("autostart", map[string]any{"enabled": on}, &result)
		}, func() {
			m.autostart = result.Autostart
			m.render()
		})
	}
	usable := m.autostart == "on" || m.autostart == "off"
	switch {
	case m.platform != "":
		detail = m.platform + "，不能设置登录自启。"
	case m.autostart == "other_bridge":
		detail = "登录自启仅适用于默认 Bridge，当前窗口管理的是另一个 Bridge。"
	case m.autostart == "foreign":
		detail = "登录启动项 DeskHelm 指向其他程序，这里不会修改它。"
	case m.autostart == "unavailable" && m.state.Lacks("discovery"):
		detail = "暂时无法读取登录启动项。"
	case m.autostart == "unavailable":
		detail = "当前环境没有可用的 systemd 用户服务。"
	}
	if m.busy != "" {
		toggle.Disable()
	}
	startup := card(container.NewVBox(toggle, muted(detail)))
	if !usable || m.platform != "" {
		startup = card(muted(label + "：" + detail))
	}
	backend := "未知"
	if m.platform != "" {
		backend = m.platform
	} else if m.state != nil && m.state.Version != "" {
		backend = m.state.Version
	}
	body := []fyne.CanvasObject{section("外观"), m.appearanceCard()}
	if m.state != nil && m.state.CodexLink != "" {
		body = append(body, section("Codex"), m.codexCard())
	}
	body = append(body, section("启动"), startup)
	if m.platform == "" {
		body = append(body, section("关闭窗口"),
			card(muted("关闭窗口后管理器留在托盘，没有托盘时退出。两种情况下手机都仍可连接。要断开手机，请在概览中停止连接服务。")))
	}
	if m.updates != nil {
		body = append(body, section("更新"), m.updateCard())
	}
	return append(body, section("版本"), card(row("桌面管理器", Version, quiet), row("DeskHelm", backend, quiet)))
}
