package ui

import (
	"strings"

	"fyne.io/fyne/v2"
	"fyne.io/fyne/v2/canvas"
	"fyne.io/fyne/v2/container"
	"fyne.io/fyne/v2/dialog"
	"fyne.io/fyne/v2/driver/desktop"
	"fyne.io/fyne/v2/theme"
	"fyne.io/fyne/v2/widget"

	"github.com/cuihuir/deskhelm/desktop/internal/lang"
)

const invitationPrefix = "deskhelm-relay:"

// tappable makes a whole card a button, for the pointer and the keyboard.
type tappable struct {
	widget.BaseWidget
	content fyne.CanvasObject
	tapped  func()
	hovered bool
	focused bool
}

var _ desktop.Hoverable = (*tappable)(nil)
var _ desktop.Cursorable = (*tappable)(nil)
var _ fyne.Focusable = (*tappable)(nil)

func newTappable(content fyne.CanvasObject, tapped func()) *tappable {
	t := &tappable{content: content, tapped: tapped}
	t.ExtendBaseWidget(t)
	return t
}

func (t *tappable) Tapped(*fyne.PointEvent)        { t.tapped() }
func (t *tappable) Cursor() desktop.Cursor         { return desktop.PointerCursor }
func (t *tappable) MouseIn(*desktop.MouseEvent)    { t.hovered = true; t.Refresh() }
func (t *tappable) MouseMoved(*desktop.MouseEvent) {}
func (t *tappable) MouseOut()                      { t.hovered = false; t.Refresh() }
func (t *tappable) FocusGained()                   { t.focused = true; t.Refresh() }
func (t *tappable) FocusLost()                     { t.focused = false; t.Refresh() }
func (t *tappable) TypedRune(rune)                 {}
func (t *tappable) TypedKey(event *fyne.KeyEvent) {
	switch event.Name {
	case fyne.KeySpace, fyne.KeyReturn, fyne.KeyEnter:
		t.tapped()
	}
}

func (t *tappable) CreateRenderer() fyne.WidgetRenderer {
	cover := canvas.NewRectangle(nil)
	cover.CornerRadius = cardRadius
	r := &tappableRenderer{WidgetRenderer: widget.NewSimpleRenderer(container.NewStack(t.content, cover)), card: t, cover: cover}
	r.paint()
	return r
}

type tappableRenderer struct {
	fyne.WidgetRenderer
	card  *tappable
	cover *canvas.Rectangle
}

func (r *tappableRenderer) paint() {
	th, variant := r.card.Theme(), fyne.CurrentApp().Settings().ThemeVariant()
	r.cover.FillColor, r.cover.StrokeWidth = nil, 0
	if r.card.hovered {
		r.cover.FillColor = th.Color(theme.ColorNameHover, variant)
	}
	if r.card.focused {
		r.cover.StrokeWidth, r.cover.StrokeColor = 2, th.Color(theme.ColorNamePrimary, variant)
	}
}

func (r *tappableRenderer) Refresh() {
	r.paint()
	r.cover.Refresh()
}

// explain says why something cannot happen yet and offers what makes it possible.
func (m *Manager) explain(title, message, action string, fix func()) {
	m.confirm(title, message, action, false, fix)
}

func (m *Manager) openGateways() {
	live := m.live()
	if live != nil && len(live.Relays) > 0 {
		m.open(pageConnections)
		return
	}
	m.guideGateway()
}

// guideGateway explains a gateway and, where invitations work, takes one.
func (m *Manager) guideGateway() {
	node := func(icon fyne.Resource, name string) fyne.CanvasObject {
		return container.NewVBox(container.NewCenter(container.NewGridWrap(fyne.NewSquareSize(28), widget.NewIcon(icon))),
			widget.NewLabelWithStyle(name, fyne.TextAlignCenter, fyne.TextStyle{}))
	}
	arrow := func(text string) fyne.CanvasObject {
		return widget.NewLabelWithStyle(text, fyne.TextAlignCenter, fyne.TextStyle{})
	}
	picture := container.NewCenter(container.NewHBox(node(phoneIcon, lang.T("手机")), arrow(lang.T("加密 →")),
		node(theme.StorageIcon(), lang.T("你的网关")), arrow(lang.T("← 加密")), node(theme.ComputerIcon(), lang.T("这台电脑"))))
	command := func(text string) fyne.CanvasObject {
		label := wrapped(text)
		duplicate := widget.NewButtonWithIcon(lang.T("复制"), theme.ContentCopyIcon(), func() { m.app.Clipboard().SetContent(text) })
		return container.NewBorder(nil, nil, nil, container.NewCenter(duplicate), label)
	}
	body := []fyne.CanvasObject{
		card(picture),
		muted(lang.T("不在同一个网络时，手机和电脑都连到你自己的公网服务器，由它转发。内容全程加密，服务器看不到会话。")),
	}
	title, setupCommand := lang.T("在外面也能连接这台电脑"), lang.T("deskhelm relay setup 用户名@服务器IP")
	if m.state.Lacks("invites") {
		body = append(body,
			section(lang.T("1. 准备网关")), muted(lang.T("需要一台有公网 IP 的 Linux 服务器。在这台电脑的终端运行：")), command(setupCommand),
			section(lang.T("2. 重新启动连接服务")), muted(lang.T("部署成功后，在概览停止并重新启动连接服务，网关会出现在「连接」页。")),
			section(lang.T("3. 配对手机")), muted(lang.T("在「连接」页选择网关，用手机扫码。")))
		m.showGuide(dialog.NewCustom(title, lang.T("知道了"), container.NewVScroll(container.NewVBox(body...)), m.window))
		return
	}
	entry := widget.NewMultiLineEntry()
	entry.Wrapping = fyne.TextWrapBreak
	entry.SetPlaceHolder(lang.F("粘贴 %s 开头的整段文字", invitationPrefix))
	entry.SetMinRowsVisible(3)
	if text := strings.TrimSpace(m.app.Clipboard().Content()); strings.Contains(text, invitationPrefix) {
		entry.SetText(text)
	}
	body = append(body, section(lang.T("粘贴邀请")), entry,
		muted(lang.T("邀请等同于密码，只给一台电脑使用。连接成功后，在「连接」页用手机扫码。")),
		section(lang.T("还没有邀请？")),
		muted(lang.T("1. 准备一台有公网 IP 的 Linux 服务器，在另一台装有 DeskHelm 的 Linux 电脑上运行：")), command(setupCommand),
		muted(lang.T("2. 在同一台 Linux 电脑上生成邀请。每台电脑用不同的端口，并在服务器防火墙放行：")), command(lang.T("deskhelm relay invite 用户名@服务器IP --port 28769")),
		muted(lang.T("3. 把输出的整段文字粘贴到上面。")))
	view := dialog.NewCustomConfirm(title, lang.T("连接"), lang.T("取消"), container.NewVScroll(container.NewVBox(body...)), func(ok bool) {
		switch {
		case !ok:
		case strings.TrimSpace(entry.Text) == "":
			m.explain(lang.T("还没有粘贴邀请"), lang.T("先按步骤生成邀请，再把整段文字粘贴到输入框。"), lang.T("返回粘贴"), m.guideGateway)
		default:
			m.open(pageConnections)
			m.call(lang.New("正在添加网关"), "relay_add", map[string]any{"invitation": entry.Text})
		}
	}, m.window)
	m.showGuide(view)
}

func (m *Manager) showGuide(view dialog.Dialog) {
	size := m.window.Canvas().Size()
	view.Resize(fyne.NewSize(min(620, size.Width-40), min(600, size.Height-40)))
	view.Show()
}

func (m *Manager) explainRestart(title, message string) {
	m.explain(title, message+"\n\n"+lang.T("可以重新启动连接服务再试。手机会短暂断开，会话不受影响。"), lang.T("重新启动"), func() {
		m.act(lang.New("正在重新启动连接服务"), func() error {
			if err := m.backend.Call("stop", nil, nil); err != nil {
				return err
			}
			return m.backend.Call("start", nil, nil)
		}, nil)
	})
}
