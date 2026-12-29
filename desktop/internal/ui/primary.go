package ui

import (
	"github.com/cuihuir/deskhelm/desktop/internal/control"

	"github.com/cuihuir/deskhelm/desktop/internal/lang"
)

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
func nextStep(state *control.State, failure error, platform lang.Text) next {
	switch {
	case !platform.Empty():
		return next{stepNone, platform.String(), lang.T("这一版只能查看界面，不能启动服务、配对或管理设备。"), ""}
	case failure != nil:
		return next{stepRetry, lang.T("无法读取 DeskHelm 状态"), failure.Error(), lang.T("重试")}
	case state == nil:
		return next{stepNone, lang.T("正在读取状态"), "", ""}
	case state.Service == "stopped":
		return next{stepStart, lang.T("连接服务未运行"), lang.T("启动后，手机和本机 Web 可以查看并操作会话。"), lang.T("启动连接服务")}
	case state.Service != "running" || state.Connections == nil:
		return next{stepRepair, lang.T("连接服务没有回应"), state.Message, lang.T("修复连接")}
	case !state.Bridge:
		return next{stepRepair, lang.T("本机 Bridge 未连接"), lang.T("会话暂时无法查看或操作。"), lang.T("修复连接")}
	case state.Discovery != nil && !*state.Discovery:
		return next{stepRepair, lang.T("会话发现未运行"), lang.T("新打开的会话不会出现在列表中。"), lang.T("修复连接")}
	case state.CodexHost != nil && !*state.CodexHost:
		return next{stepRepair, lang.T("Codex 接入服务未运行"), lang.T("手机暂时看不到 Codex 桌面应用的会话，Codex 本身不受影响。"), lang.T("修复连接")}
	case state.LANBlocked && state.Connections.LAN.Running:
		return next{stepFirewall, lang.T("Windows 防火墙挡住了手机"), lang.T("允许后，同一局域网的手机才能连接。Windows 会请求一次管理员许可。"), lang.T("允许连接")}
	case state.CodexLink == "off":
		return next{stepCodex, lang.T("接入 Codex 桌面应用"), lang.T("接入后，手机可以查看和操作 Codex 里打开的会话。"), lang.T("接入 Codex")}
	case state.Connections.Paused && state.Lacks("terminal"):
		return next{stepResume, lang.T("远程访问已暂停"), lang.T("手机无法连接。本机 Web 和正在运行的会话不受影响。"), lang.T("恢复远程访问")}
	case state.Connections.Paused:
		return next{stepResume, lang.T("远程访问已暂停"), lang.T("手机无法连接。本机 Web、终端和正在运行的会话不受影响。"), lang.T("恢复远程访问")}
	case deviceCount(state.Connections) == 0:
		return next{stepPhone, lang.T("还没有已配对的手机"), lang.T("用 DeskHelm 手机应用扫码配对。"), lang.T("连接手机")}
	case state.Connections.Sessions.Controllable == 0 && state.CodexLink == "on":
		return next{stepOpen, lang.T("还没有打开的 Codex 会话"), lang.T("在 Codex 里打开或新建一个会话。如果刚接入，请先退出并重新打开 Codex。"), lang.T("打开本机 Web")}
	case state.Connections.Sessions.Controllable == 0 && state.Lacks("roots"):
		return next{stepOpen, lang.T("没有可接管的会话"), lang.T("通过 DeskHelm 启动的 Agent 会出现在这里。"), lang.T("打开本机 Web")}
	case state.Connections.Sessions.Controllable == 0 && len(state.Connections.Roots) == 0:
		return next{stepLaunch, lang.T("没有可接管的会话"), lang.T("先选择允许启动会话的文件夹，或在终端里启动 Agent。"), lang.T("启动会话")}
	case state.Connections.Sessions.Controllable == 0:
		return next{stepLaunch, lang.T("没有可接管的会话"), lang.T("在本机 Web 中新建会话，或在终端里启动 Agent。"), lang.T("启动会话")}
	}
	return next{stepOpen, lang.T("可以使用"), lang.T("关闭这个窗口后，手机仍可连接。"), lang.T("打开会话")}
}
