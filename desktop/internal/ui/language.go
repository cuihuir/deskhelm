package ui

import (
	"encoding/json"
	"slices"

	"fyne.io/fyne/v2"
	toolkit "fyne.io/fyne/v2/lang"
	"fyne.io/fyne/v2/widget"

	"github.com/cuihuir/deskhelm/desktop/internal/lang"
)

const languageKey = "language"

// toolkitTexts are the texts Fyne words itself, by its own keys.
var toolkitTexts = map[string]lang.Text{
	"OK":                lang.New("好"),
	"Cancel":            lang.New("取消"),
	"Open":              lang.New("打开"),
	"File":              lang.New("文件"),
	"Folder":            lang.New("文件夹"),
	"New Folder":        lang.New("新文件夹"),
	"Create Folder":     lang.New("新建文件夹"),
	"file.name":         lang.New("名字"),
	"file.parent":       lang.New("父目录"),
	"Show Hidden Files": lang.New("显示隐藏的文件"),
	"Cut":               lang.New("剪切"),
	"Copy":              lang.New("复制"),
	"Paste":             lang.New("粘贴"),
	"Select all":        lang.New("选择全部"),
	"Undo":              lang.New("撤消"),
	"Redo":              lang.New("重做"),
	"Quit":              lang.New("退出"),
}

// toolkitLocales are the languages Fyne ships. It picks one from the system
// and offers no way to choose, so each of them gets the texts in ours.
var toolkitLocales = []fyne.Locale{"en", "zh-Hans", "cs", "de", "el", "es", "fr", "ja", "pl", "pt", "pt-BR", "ru", "sv", "ta", "uk"}

// useLanguage switches this program and Fyne's own texts.
func useLanguage(choice string) {
	lang.Use(choice)
	texts := map[string]string{}
	for key, text := range toolkitTexts {
		texts[key] = text.String()
	}
	data, err := json.Marshal(texts)
	if err != nil {
		return
	}
	for _, locale := range toolkitLocales {
		if err := toolkit.AddTranslationsForLocale(data, locale); err != nil {
			fyne.LogError("Cannot word the toolkit's texts", err)
		}
	}
}

// setLanguage keeps the choice and shows it at once. The next read brings the
// backend's own words in the new language.
func (m *Manager) setLanguage(choice string) {
	m.app.Preferences().SetString(languageKey, choice)
	useLanguage(choice)
	m.notice = ""
	for _, item := range m.nav {
		item.Refresh()
	}
	m.render()
	m.refreshSoon()
}

func (m *Manager) languageCard() fyne.CanvasObject {
	names := []string{lang.T("跟随系统"), lang.ChineseName, lang.EnglishName}
	values := []string{lang.System, lang.Chinese, lang.English}
	choice := radio(names, max(0, slices.Index(values, m.app.Preferences().String(languageKey))), func(index int) {
		m.setLanguage(values[index])
	})
	choice.Horizontal = true
	return card(choice)
}

// radio reports the position of the choice, so no caller depends on its words.
func radio(options []string, selected int, changed func(int)) *widget.RadioGroup {
	group := widget.NewRadioGroup(options, nil)
	group.Required = true
	group.Selected = options[selected]
	group.OnChanged = func(option string) { changed(slices.Index(options, option)) }
	return group
}
