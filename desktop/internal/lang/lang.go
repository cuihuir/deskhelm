// Package lang words every user-visible text in Simplified Chinese or English
// (ADR 0082). The Chinese text in the source is the key of the English table.
package lang

import (
	"fmt"
	"os"
	"strings"
	"sync/atomic"
)

// What the user can choose. System follows the computer.
const (
	System  = "system"
	Chinese = "zh"
	English = "en"
)

// The names of the languages are the same in both.
const (
	ChineseName = "简体中文"
	EnglishName = "English"
)

// Variable names the language of DeskHelm's processes on this computer.
const Variable = "DESKHELM_LANGUAGE"

var current atomic.Value

func init() { Use(System) }

// Use switches the language. Anything but Chinese or English means System.
func Use(choice string) {
	if choice != Chinese && choice != English {
		choice = system(os.Getenv(Variable), locale())
	}
	current.Store(choice)
}

// Current is Chinese or English.
func Current() string { return current.Load().(string) }

func system(own, locale string) string {
	if own == Chinese || own == English {
		return own
	}
	language, _, _ := strings.Cut(strings.NewReplacer("_", "-", ".", "-", "@", "-").Replace(locale), "-")
	if strings.EqualFold(language, Chinese) {
		return Chinese
	}
	return English
}

// heading ends the key of a heading that Chinese words like a button.
const heading = "#heading"

// In words a text in one particular language.
func In(language, source string) string {
	if language == English {
		if text, ok := english[source]; ok {
			return text
		}
	}
	return strings.TrimSuffix(source, heading)
}

// T words a text.
func T(source string) string { return In(Current(), source) }

// F words a text with values. The first one, when it is a count of one,
// selects the English singular.
func F(source string, values ...any) string {
	language := Current()
	format := In(language, source)
	if one, ok := singular[source]; ok && language == English && len(values) > 0 && values[0] == any(1) {
		format = one
	}
	return fmt.Sprintf(format, values...)
}

// Text is worded each time it is shown, so it follows a change of language.
// It is an error too. The zero Text is empty.
type Text struct {
	source string
	values []any
}

func New(source string, values ...any) Text { return Text{source, values} }

func (t Text) Empty() bool { return t.source == "" }

func (t Text) String() string {
	if len(t.values) == 0 {
		return T(t.source)
	}
	return F(t.source, t.values...)
}

func (t Text) Error() string { return t.String() }
