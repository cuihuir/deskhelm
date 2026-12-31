package ui

import (
	"context"
	"errors"
	"net/url"
	"time"

	"fyne.io/fyne/v2"
	"fyne.io/fyne/v2/container"
	"fyne.io/fyne/v2/dialog"
	"fyne.io/fyne/v2/widget"

	"github.com/cuihuir/deskhelm/desktop/internal/lang"
	"github.com/cuihuir/deskhelm/desktop/internal/update"
)

const (
	manualUpdatesKey = "manual-updates"
	updateInterval   = 12 * time.Hour
	updatePoll       = 10 * time.Minute
)

// Updates finds and installs releases.
type Updates interface {
	Check(ctx context.Context) (*update.Release, error)
	// Install ends this program when it succeeds.
	Install(ctx context.Context, release *update.Release, service bool) error
}

// UseUpdates turns on release checks. installs says whether Install works here.
func (m *Manager) UseUpdates(updates Updates, installs bool) {
	m.updates, m.installs = updates, installs
	m.render()
}

func (m *Manager) updateLoop() {
	ticker := time.NewTicker(updatePoll)
	defer ticker.Stop()
	for {
		doAndWait(func() {
			if m.updates != nil && !m.app.Preferences().Bool(manualUpdatesKey) && time.Since(m.updateChecked) >= updateInterval {
				m.checkUpdate(false)
			}
		})
		select {
		case <-m.stop:
			return
		case <-ticker.C:
		}
	}
}

// checkUpdate asks GitHub once. It never downloads. A requested check shows
// what a new version changes, an automatic one only marks it in the window.
func (m *Manager) checkUpdate(requested bool) {
	if m.checking {
		return
	}
	m.checking, m.updateChecked = true, time.Now()
	m.render()
	go func() {
		release, err := m.updates.Check(context.Background())
		do(func() {
			m.checking, m.updateError = false, err
			if err == nil {
				m.release = release
			}
			m.render()
			if release := m.newer(); requested && err == nil && release != nil {
				m.offerUpdate(release)
			}
		})
	}()
}

// newer is the release to offer, or nil.
func (m *Manager) newer() *update.Release {
	if m.state == nil || m.release == nil || !update.Newer(m.release.Version, m.state.Version) {
		return nil
	}
	return m.release
}

func (m *Manager) updateAction(release *update.Release) fyne.CanvasObject {
	return m.button(lang.T("查看更新"), widget.HighImportance, func() { m.offerUpdate(release) })
}

// offerUpdate shows what a release changes. Only its button downloads.
func (m *Manager) offerUpdate(release *update.Release) {
	const width, tallest = 480, 320
	list := container.NewVBox()
	for _, note := range release.Notes() {
		list.Add(container.NewBorder(nil, nil, container.NewVBox(widget.NewLabel("•")), nil, wrapped(note)))
	}
	if len(list.Objects) == 0 {
		list.Add(wrapped(lang.T("这个版本没有附带更新日志。")))
	}
	action := lang.T("打开发布页")
	if m.installs {
		action = lang.T("更新")
		list.Add(muted(lang.T("DeskHelm 会下载并校验安装包，然后自动重新打开。手机会短暂断开，配对会保留，Codex 不受影响。")))
	}
	// The height of wrapped text is known only at its final width.
	list.Resize(fyne.NewSize(width, 1))
	size := fyne.NewSize(width, min(list.MinSize().Height, tallest))
	dialog.ShowCustomConfirm(lang.F("有新版本 %s", release.Version), action, lang.T("以后再说"), container.NewGridWrap(size, container.NewVScroll(list)), func(ok bool) {
		switch {
		case !ok:
		case m.installs:
			service := m.state != nil && m.state.Service == "running"
			m.act(lang.New("正在下载并安装更新"), func() error {
				return m.updates.Install(context.Background(), release, service)
			}, nil)
		default:
			if page, err := url.Parse(release.Page); err == nil {
				_ = m.app.OpenURL(page)
			}
		}
	}, m.window)
}

func (m *Manager) updateCard() fyne.CanvasObject {
	text, tone := lang.T("尚未检查"), quiet
	var action fyne.CanvasObject = m.button(lang.T("检查更新"), normal, func() { m.checkUpdate(true) })
	release := m.newer()
	switch {
	case m.checking:
		text = lang.T("正在检查…")
	case m.updateError != nil:
		text, tone = m.updateError.Error(), alert
		if errors.As(m.updateError, new(update.Limited)) {
			tone = quiet
		}
	case release != nil:
		text, tone, action = lang.F("有新版本 %s", release.Version), good, m.updateAction(release)
	case m.release != nil:
		text = lang.T("已是最新版本")
	}
	automatic := widget.NewCheck(lang.T("自动检查更新"), nil)
	automatic.SetChecked(!m.app.Preferences().Bool(manualUpdatesKey))
	automatic.OnChanged = func(on bool) { m.app.Preferences().SetBool(manualUpdatesKey, !on) }
	page, _ := url.Parse(update.Page)
	link := container.NewHBox(widget.NewHyperlink(lang.T("在 GitHub 查看最新版本"), page))
	return card(row(lang.T("DeskHelm 更新"), text, tone, action), container.NewVBox(automatic, muted(lang.T("每 12 小时向 GitHub 查询一次，只提示，不会自行下载或安装。")), link))
}
