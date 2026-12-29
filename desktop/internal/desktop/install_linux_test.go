package desktop

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func isolate(t *testing.T) places {
	t.Helper()
	home := t.TempDir()
	t.Setenv("HOME", home)
	t.Setenv("XDG_DATA_HOME", filepath.Join(home, "data"))
	to, err := locate()
	if err != nil {
		t.Fatal(err)
	}
	return to
}

func write(t *testing.T, path, text string) {
	t.Helper()
	if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(path, []byte(text), 0o644); err != nil {
		t.Fatal(err)
	}
}

func TestInstallRepeatsAndUninstallLeavesNothing(t *testing.T) {
	to := isolate(t)
	for range 2 {
		if program, err := Install([]byte("<svg/>")); err != nil || program != to.program {
			t.Fatal(program, err)
		}
	}
	info, err := os.Stat(to.program)
	if err != nil || info.Mode().Perm() != 0o755 {
		t.Fatal(info, err)
	}
	if err := Uninstall(); err != nil {
		t.Fatal(err)
	}
	for _, path := range []string{to.program, to.entry, to.icon} {
		if _, err := os.Lstat(path); !os.IsNotExist(err) {
			t.Error("left behind: ", path)
		}
	}
	if Uninstall() == nil {
		t.Error("uninstalled twice")
	}
}

func TestForeignFilesAreKept(t *testing.T) {
	for _, pick := range []func(places) string{
		func(p places) string { return p.program },
		func(p places) string { return p.entry },
		func(p places) string { return p.icon },
	} {
		to := isolate(t)
		path := pick(to)
		write(t, path, "mine")
		if _, err := Install([]byte("<svg/>")); err == nil {
			t.Error("replaced ", path)
		}
		if Uninstall() == nil {
			t.Error("uninstalled beside ", path)
		}
		if data, _ := os.ReadFile(path); string(data) != "mine" {
			t.Error("changed ", path)
		}
	}
}

func TestExecQuotesUnusualPaths(t *testing.T) {
	if got := quote(`/home/a b/100%/$x`); got != `"/home/a b/100%%/\\$x"` {
		t.Error(got)
	}
	if !strings.Contains(entry("/x"), "StartupWMClass="+ID+"\n") {
		t.Error("the window would not match its entry")
	}
	for _, line := range []string{"Comment=Manage phone connections to this computer's coding agents\n", "Comment[zh]=管理手机与电脑上编程助手的连接\n"} {
		if !strings.Contains(entry("/x"), line) {
			t.Error("missing: ", line)
		}
	}
}

func TestEachBridgeHasItsOwnName(t *testing.T) {
	if busName("") != ID || busName("/a") == busName("/b") || !strings.HasPrefix(busName("/a"), ID+".s") {
		t.Error(busName(""), busName("/a"), busName("/b"))
	}
}
