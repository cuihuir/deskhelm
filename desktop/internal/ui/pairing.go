package ui

import (
	"fmt"
	"image"
	"image/color"
	"time"

	"fyne.io/fyne/v2"
	"fyne.io/fyne/v2/canvas"
	"fyne.io/fyne/v2/container"
	"fyne.io/fyne/v2/widget"
	"rsc.io/qr"

	"github.com/cuihuir/deskhelm/desktop/internal/control"
)

// pairing is one displayed code. Leaving the page ends it.
type pairing struct {
	where, target, name string
	code                control.Pairing
	expires             time.Time
	ended               string
	remaining           *widget.Label
	stop                chan struct{}
}

func (m *Manager) pair(where, target, name string) {
	m.endPairing()
	next := &pairing{where: where, target: target, name: name, stop: make(chan struct{})}
	m.act("正在生成配对码", func() error {
		return m.backend.Call("pair_issue", map[string]any{"target": target, "name": name}, &next.code)
	}, func() {
		if m.page != pageConnections || m.hidden {
			// The user left while the code was being made.
			go func() { _ = m.backend.Call("pair_clear", nil, nil) }()
			return
		}
		next.expires = time.Now().Add(next.code.Lifetime())
		m.pairing = next
		m.render()
		go m.watchPairing(next)
	})
}

func (m *Manager) endPairing() {
	if m.pairing == nil {
		return
	}
	close(m.pairing.stop)
	m.pairing = nil
	go func() { _ = m.backend.Call("pair_clear", nil, nil) }()
}

func (m *Manager) watchPairing(current *pairing) {
	ticker := time.NewTicker(time.Second)
	defer ticker.Stop()
	for {
		select {
		case <-current.stop:
			return
		case <-ticker.C:
		}
		var status struct {
			State string `json:"state"`
		}
		err := m.backend.Call("pair_status", nil, &status)
		done := false
		fyne.DoAndWait(func() {
			if m.pairing != current {
				done = true
				return
			}
			switch {
			case err != nil:
				current.ended = "连接服务已断开，配对码失效"
			case status.State == "used":
				current.ended = "配对成功"
			case status.State == "expired" || time.Now().After(current.expires):
				current.ended = "配对码已过期"
			case status.State != "pending":
				current.ended = "配对码已失效，可能在另一处生成了新的配对码"
			default:
				current.remaining.SetText(current.countdown())
				return
			}
			done = true
			m.render()
		})
		if done {
			return
		}
	}
}

func (p *pairing) countdown() string {
	return fmt.Sprintf("%d 秒后失效", max(0, int(time.Until(p.expires).Round(time.Second).Seconds())))
}

func (p *pairing) view(m *Manager) []fyne.CanvasObject {
	back := m.button("返回", normal, func() { m.endPairing(); m.render(); m.refreshSoon() })
	body := []fyne.CanvasObject{section("配对手机  ·  " + p.where)}
	if p.ended != "" {
		text := section(p.ended)
		text.Importance = alert
		if p.ended == "配对成功" {
			text.Importance = good
			return append(body, text, muted("新设备已出现在列表中，可随时撤销。"), container.NewHBox(back))
		}
		again := m.button("重新生成", widget.HighImportance, func() { m.pair(p.where, p.target, p.name) })
		return append(body, text, container.NewHBox(again, back))
	}
	p.remaining = widget.NewLabel(p.countdown())
	p.remaining.Alignment = fyne.TextAlignCenter
	body = append(body, muted("用 DeskHelm 手机应用扫描。地址 "+p.code.Address))
	if picture, err := qrImage(p.code.URI); err == nil {
		code := canvas.NewImageFromImage(picture)
		code.FillMode = canvas.ImageFillContain
		code.ScaleMode = canvas.ImageScalePixels
		code.SetMinSize(fyne.NewSize(280, 280))
		body = append(body, container.NewCenter(code))
	} else {
		body = append(body, warning("无法显示二维码，请复制配对链接。"))
	}
	duplicate := m.button("复制配对链接", normal, func() { m.app.Clipboard().SetContent(p.code.URI) })
	again := m.button("重新生成", normal, func() { m.pair(p.where, p.target, p.name) })
	return append(body, p.remaining, container.NewCenter(container.NewHBox(duplicate, again, back)),
		muted("离开此页面后配对码立即失效。"))
}

// qrImage draws whole modules with the four-module quiet zone, black on white
// in both themes so that phones can read it.
func qrImage(text string) (image.Image, error) {
	code, err := qr.Encode(text, qr.L)
	if err != nil {
		return nil, err
	}
	const quietZone, scale = 4, 8
	side := (code.Size + 2*quietZone) * scale
	picture := image.NewGray(image.Rect(0, 0, side, side))
	for y := range side {
		for x := range side {
			shade := color.Gray{Y: 255}
			if code.Black(x/scale-quietZone, y/scale-quietZone) {
				shade.Y = 0
			}
			picture.SetGray(x, y, shade)
		}
	}
	return picture, nil
}
