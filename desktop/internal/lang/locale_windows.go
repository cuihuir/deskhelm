package lang

import "golang.org/x/sys/windows"

// locale is the language Windows shows its own windows in, which may differ
// from the format chosen for dates and numbers.
func locale() string {
	languages, err := windows.GetUserPreferredUILanguages(windows.MUI_LANGUAGE_NAME)
	if err != nil || len(languages) == 0 {
		return ""
	}
	return languages[0]
}
