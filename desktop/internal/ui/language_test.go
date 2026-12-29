package ui

import (
	"errors"
	"regexp"
	"strings"
	"testing"

	"fyne.io/fyne/v2"
	"fyne.io/fyne/v2/canvas"
	toolkit "fyne.io/fyne/v2/lang"
	"fyne.io/fyne/v2/test"
	"fyne.io/fyne/v2/widget"

	"github.com/cuihuir/deskhelm/desktop/internal/control"
	"github.com/cuihuir/deskhelm/desktop/internal/lang"
)

var han = regexp.MustCompile(`\p{Han}`)

// texts returns every word an object shows.
func texts(root fyne.CanvasObject) (found []string) {
	for _, object := range test.LaidOutObjects(root) {
		switch shown := object.(type) {
		case *widget.Label:
			found = append(found, shown.Text)
		case *widget.Button:
			found = append(found, shown.Text)
		case *widget.Check:
			found = append(found, shown.Text)
		case *widget.Entry:
			found = append(found, shown.PlaceHolder)
		case *widget.RadioGroup:
			found = append(found, shown.Options...)
		case *canvas.Text:
			found = append(found, shown.Text)
		}
	}
	return found
}

func chineseIn(root fyne.CanvasObject) (found []string) {
	for _, text := range texts(root) {
		if han.MatchString(text) && text != lang.ChineseName {
			found = append(found, text)
		}
	}
	return found
}

// chooseLanguage uses the control on the settings page, as a user does.
func chooseLanguage(t *testing.T, m *Manager, name string) {
	t.Helper()
	m.open(pageSettings)
	for _, object := range test.LaidOutObjects(m.content) {
		if group, ok := object.(*widget.RadioGroup); ok && group.Options[1] == lang.ChineseName {
			group.SetSelected(name)
			return
		}
	}
	t.Fatal("no language choice")
}

func TestTheChosenLanguageReachesEveryPageTheRailAndTheTrayAtOnce(t *testing.T) {
	m, backend := start(t, lang.Text{})
	state := running()
	state.CodexLink = "off"
	for index := range state.Connections.Relays {
		state.Connections.Relays[index].Message = "backend"
	}
	backend.answers["state"] = state
	backend.answers["autostart"] = map[string]string{"autostart": "off"}
	backend.answers["sessions"] = control.Sessions{Connected: true, Total: 3, Sessions: []control.Session{
		{AgentID: "codex", Label: "Codex", Project: "a"}, {AgentID: "claude", Label: "Claude", Project: "b", Activity: "idle", Controllable: true}}}
	doAndWait(func() {
		m.UseUpdates(&fakeUpdates{}, true)
		m.updateError = lang.New("无法连接 GitHub，请稍后再试。")
		before := m.trayStatus()
		chooseLanguage(t, m, lang.EnglishName)
		if !shows(m, "Appearance") || !shows(m, "Cannot reach GitHub") || m.nav[pageOverview].label.String() != "Overview" {
			t.Error("the settings page or the rail did not change at once")
		}
		if m.trayStatus() == before {
			t.Error("the tray menu would not be built again")
		}
		for _, item := range m.trayMenu(m.trayStatus()).Items {
			if han.MatchString(item.Label) {
				t.Error("the tray says ", item.Label)
			}
		}
	})
	for target := pageOverview; target <= pageSettings; target++ {
		doAndWait(func() { m.open(target) })
		eventually(t, "the page's own read", func() bool {
			return !m.loading && (target != pageSessions || m.sessions != nil)
		})
		doAndWait(func() {
			if left := append(chineseIn(m.content), chineseIn(rail(m.nav))...); len(left) != 0 {
				t.Errorf("page %d still says %q", target, left)
			}
		})
	}
	doAndWait(func() {
		if again := New(m.app, m.backend, lang.Text{}, &fakeDesktop{}); again.nav[pageSettings].label.String() != "Settings" {
			t.Error("the choice was forgotten")
		}
		chooseLanguage(t, m, lang.ChineseName)
		if !shows(m, "外观") || shows(m, "Appearance") {
			t.Error("the page did not change back")
		}
	})
}

func TestTheStateIsReadAgainInTheNewLanguage(t *testing.T) {
	m, backend := start(t, lang.Text{})
	doAndWait(func() { m.open(pageSettings) })
	eventually(t, "idle", func() bool { return !m.loading })
	before := backend.called("state")
	doAndWait(func() { chooseLanguage(t, m, lang.EnglishName) })
	eventually(t, "another read", func() bool { return !m.loading && backend.called("state") > before })
}

func TestDialogsSpeakTheChosenLanguage(t *testing.T) {
	// The folder picker lists the home directory, whose names are the user's.
	home := t.TempDir()
	t.Setenv("HOME", home)
	t.Setenv("XDG_CONFIG_HOME", home)
	m, _ := start(t, lang.Text{})
	state := running()
	state.Connections.Relays = nil
	dialogs := map[string]func(){
		"stop":         m.confirmStop,
		"gateway":      m.guideGateway,
		"services":     func() { m.explainServices(true) },
		"repair":       func() { m.explainServices(false) },
		"paused":       m.explainPaused,
		"folder":       func() { m.confirmRoot("/work") },
		"pick folder":  m.pickRoot,
		"restart":      func() { m.explainRestart(lang.T("局域网入口未运行"), "") },
		"several LANs": func() { m.chooseLAN([]control.Address{{Address: "10.0.0.2", Interface: "eth0"}}) },
		"close":        m.close,
	}
	doAndWait(func() {
		m.apply(state, nil, nil)
		for _, language := range []string{lang.EnglishName, lang.ChineseName} {
			chooseLanguage(t, m, language)
			for name, open := range dialogs {
				open()
				overlay := m.window.Canvas().Overlays().Top()
				if overlay == nil {
					t.Fatal("no dialog: ", name)
				}
				if left := chineseIn(overlay); language == lang.EnglishName && len(left) != 0 {
					t.Errorf("%s still says %q", name, left)
				}
				if words := strings.Join(texts(overlay), "\n"); language == lang.ChineseName && (strings.Contains(words, "Cancel") || strings.Contains(words, "OK") || !han.MatchString(words)) {
					t.Errorf("%s is not Chinese: %q", name, words)
				}
				m.window.Canvas().Overlays().Remove(overlay)
			}
			m.closing = false
		}
	})
}

func TestTheToolkitsTextsFollowWhateverTheSystemSpeaks(t *testing.T) {
	defer useLanguage(lang.Chinese)
	for _, system := range []string{"en_US.UTF-8", "zh_CN.UTF-8", "zh_TW.UTF-8", "de_DE.UTF-8", "pt_BR.UTF-8", "ja_JP.UTF-8", "C.UTF-8"} {
		t.Setenv("LANGUAGE", "")
		t.Setenv("LC_ALL", system)
		for language, want := range map[string]string{lang.English: "Cancel OK Name", lang.Chinese: "取消 好 名字"} {
			useLanguage(language)
			if got := toolkit.L("Cancel") + " " + toolkit.L("OK") + " " + toolkit.X("file.name", "?"); got != want {
				t.Errorf("on %s: %q, want %q", system, got, want)
			}
		}
	}
}

func TestLabelsFitTheRailInBothLanguages(t *testing.T) {
	m, _ := start(t, lang.Text{})
	doAndWait(func() {
		for _, language := range []string{lang.Chinese, lang.English} {
			lang.Use(language)
			for _, item := range m.nav {
				text := canvas.NewText(item.label.String(), nil)
				text.TextSize = railText
				if width := text.MinSize().Width; width > railWidth-4 {
					t.Errorf("%q is %v wide", text.Text, width)
				}
			}
		}
	})
}

func TestAFailureThatIsReadAgainRedrawsOnlyWhenItDiffers(t *testing.T) {
	m, _ := start(t, lang.Text{})
	doAndWait(func() {
		m.apply(nil, nil, &control.Error{Code: "missing", Message: "a"})
		shown := m.content.Objects[0]
		if m.apply(nil, nil, &control.Error{Code: "missing", Message: "a"}); m.content.Objects[0] != shown {
			t.Error("redrew an unchanged failure")
		}
		if m.apply(nil, nil, errors.New("b")); m.content.Objects[0] == shown {
			t.Error("kept an earlier failure")
		}
	})
}
