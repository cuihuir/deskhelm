package lang

import (
	"go/ast"
	"go/parser"
	"go/token"
	"io/fs"
	"path/filepath"
	"regexp"
	"slices"
	"strconv"
	"strings"
	"testing"
)

var (
	// Chinese characters and the punctuation that only Chinese text uses.
	chinese = regexp.MustCompile(`[\x{3000}-\x{303f}\x{3400}-\x{9fff}\x{ff00}-\x{ffef}]`)
	verbs   = regexp.MustCompile(`%[^%\s]*?[a-zA-Z%]`)
)

// sourceAt is the position of the source text among each function's arguments.
var sourceAt = map[string]int{"T": 0, "F": 0, "New": 0, "In": 1}

// sources reads every text this module words, on every platform.
func sources(t *testing.T) map[string]string {
	t.Helper()
	found := map[string]string{}
	set := token.NewFileSet()
	err := filepath.WalkDir("../..", func(path string, entry fs.DirEntry, err error) error {
		if err != nil || entry.IsDir() || !strings.HasSuffix(path, ".go") || strings.HasSuffix(path, "_test.go") ||
			filepath.Base(filepath.Dir(path)) == "lang" {
			return err
		}
		file, err := parser.ParseFile(set, path, nil, 0)
		if err != nil {
			return err
		}
		worded := map[*ast.BasicLit]bool{}
		ast.Inspect(file, func(node ast.Node) bool {
			call, ok := node.(*ast.CallExpr)
			if !ok {
				return true
			}
			function, ok := call.Fun.(*ast.SelectorExpr)
			if !ok {
				return true
			}
			from, ok := function.X.(*ast.Ident)
			at, known := sourceAt[function.Sel.Name]
			if !ok || from.Name != "lang" || !known {
				return true
			}
			where := set.Position(call.Pos()).String()
			literal, ok := call.Args[at].(*ast.BasicLit)
			if !ok || literal.Kind != token.STRING {
				t.Errorf("%s: the source text is not a literal", where)
				return true
			}
			source, _ := strconv.Unquote(literal.Value)
			worded[literal], found[source] = true, where
			values := len(call.Args) - at - 1
			if function.Sel.Name != "T" && function.Sel.Name != "In" && values != len(verbs.FindAllString(source, -1)) {
				t.Errorf("%s: %q does not take %d values", where, source, values)
			}
			return true
		})
		ast.Inspect(file, func(node ast.Node) bool {
			if literal, ok := node.(*ast.BasicLit); ok && literal.Kind == token.STRING && !worded[literal] && chinese.MatchString(literal.Value) {
				t.Errorf("%s: %s has no translation", set.Position(literal.Pos()), literal.Value)
			}
			return true
		})
		return nil
	})
	if err != nil {
		t.Fatal(err)
	}
	return found
}

func TestEveryTextHasBothLanguagesWithTheSameValues(t *testing.T) {
	used := sources(t)
	if len(used) < 100 {
		t.Fatal("found too few texts: ", len(used))
	}
	for source, where := range used {
		if english[source] == "" {
			t.Errorf("%s: %q has no English", where, source)
		}
	}
	for _, table := range []map[string]string{english, singular} {
		for source, text := range table {
			if used[source] == "" {
				t.Errorf("%q is not used", source)
			}
			if chinese.MatchString(text) {
				t.Errorf("%q is not English", text)
			}
			if !slices.Equal(verbs.FindAllString(source, -1), verbs.FindAllString(text, -1)) {
				t.Errorf("%q and %q take different values", source, text)
			}
		}
	}
}

func TestTheSystemShowsChineseOnlyForAChineseLocale(t *testing.T) {
	for locale, want := range map[string]string{
		"zh_CN.UTF-8": Chinese, "zh-Hans-CN": Chinese, "zh_TW": Chinese, "zh": Chinese, "ZH-HK": Chinese,
		"en_US.UTF-8": English, "de-DE": English, "C.UTF-8": English, "POSIX": English, "": English, "zha_CN": English,
	} {
		if got := system("", locale); got != want {
			t.Errorf("%q shows %s", locale, got)
		}
	}
	if system(English, "zh_CN") != English || system(Chinese, "de") != Chinese || system("fr", "zh_CN") != Chinese {
		t.Error("the computer's own language is not honoured")
	}
}

func TestATextFollowsTheLanguageAndCounts(t *testing.T) {
	defer Use(System)
	message := New("有新版本 %s", "1.2.3")
	Use(Chinese)
	if message.Error() != "有新版本 1.2.3" || F("%d 秒后失效", 1) != "1 秒后失效" {
		t.Error("wrong Chinese")
	}
	Use(English)
	if message.Error() != "Version 1.2.3 is available" || F("%d 秒后失效", 1) != "Expires in 1 second" || F("%d 秒后失效", 2) != "Expires in 2 seconds" {
		t.Error("wrong English")
	}
	if T("not in the catalog") != "not in the catalog" || !(Text{}).Empty() || message.Empty() {
		t.Error("wrong fallback")
	}
}
