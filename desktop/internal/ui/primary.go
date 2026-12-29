package ui

import "github.com/cuihuir/deskhelm/desktop/internal/control"

type step int

const (
	stepNone step = iota
	stepRetry
	stepStart
	stepRepair
	stepResume
	stepCodex
	stepFirewall
	stepPhone
	stepLaunch
	stepOpen
)

// next is the one highlighted action on the overview.
type next struct {
	step                 step
	title, detail, label string
}

func deviceCount(c *control.Connections) int {
	if c == nil {
		return 0
	}
	count := len(c.LAN.Devices)
	for _, relay := range c.Relays {
		count += len(relay.Devices)
	}
	return count
}

// nextStep follows the design's order: repair, pair, start a session, open.
func nextStep(state *control.State, failure error, platform string) next {
	switch {
	case platform != "":
		return next{stepNone, platform, "这一版只能查看界面，不能启动服务、配对或管理设备。", ""}
	case failure != nil:
		return next{stepRetry, "无法读取 DeskHelm 状态", failure.Error(), "重试"}
	case state == nil:
		return next{stepNone, "正在读取状态", "", ""}
	case state.Service == "stopped":
		return next{stepStart, "连接服务未运行", "启动后，手机和本机 Web 可以查看并操作会话。", "启动连接服务"}
	case state.Service != "running" || state.Connections == nil:
		return next{stepRepair, "连接服务没有回应", state.Message, "修复连接"}
	case !state.Bridge:
		return next{stepRepair, "本机 Bridge 未连接", "会话暂时无法查看或操作。", "修复连接"}
	case state.Discovery != nil && !*state.Discovery:
		return next{stepRepair, "会话发现未运行", "新打开的会话不会出现在列表中。", "修复连接"}
	case state.CodexHost != nil && !*state.CodexHost:
		return next{stepRepair, "Codex 接入服务未运行", "手机暂时看不到 Codex 桌面应用的会话，Codex 本身不受影响。", "修复连接"}
	case state.LANBlocked && state.Connections.LAN.Running:
		return next{stepFirewall, "Windows 防火墙挡住了手机", "允许后，同一局域网的手机才能连接。Windows 会请求一次管理员许可。", "允许连接"}
	case state.CodexLink == "off":
		return next{stepCodex, "接入 Codex 桌面应用", "接入后，手机可以查看和操作 Codex 里打开的会话。", "接入 Codex"}
	case state.Connections.Paused && state.Lacks("terminal"):
		return next{stepResume, "远程访问已暂停", "手机无法连接。本机 Web 和正在运行的会话不受影响。", "恢复远程访问"}
	case state.Connections.Paused:
		return next{stepResume, "远程访问已暂停", "手机无法连接。本机 Web、终端和正在运行的会话不受影响。", "恢复远程访问"}
	case deviceCount(state.Connections) == 0:
		return next{stepPhone, "还没有已配对的手机", "用 DeskHelm 手机应用扫码配对。", "连接手机"}
	case state.Connections.Sessions.Controllable == 0 && state.CodexLink == "on":
		return next{stepOpen, "还没有打开的 Codex 会话", "在 Codex 里打开或新建一个会话。如果刚接入，请先退出并重新打开 Codex。", "打开本机 Web"}
	case state.Connections.Sessions.Controllable == 0 && state.Lacks("roots"):
		return next{stepOpen, "没有可接管的会话", "通过 DeskHelm 启动的 Agent 会出现在这里。", "打开本机 Web"}
	case state.Connections.Sessions.Controllable == 0 && len(state.Connections.Roots) == 0:
		return next{stepLaunch, "没有可接管的会话", "先选择允许启动会话的文件夹，或在终端里启动 Agent。", "启动会话"}
	case state.Connections.Sessions.Controllable == 0:
		return next{stepLaunch, "没有可接管的会话", "在本机 Web 中新建会话，或在终端里启动 Agent。", "启动会话"}
	}
	return next{stepOpen, "可以使用", "关闭这个窗口后，手机仍可连接。", "打开会话"}
}
