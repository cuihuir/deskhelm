package desktop

import "testing"

func TestCodexLinkIsRemovableAndLeavesAnotherProgramAlone(t *testing.T) {
	entry := &fakeEntry{}
	link := &Codex{proxy: `C:\DeskHelm\deskhelm-codex.exe`, entry: entry}
	check := func(want string) {
		t.Helper()
		if got, err := link.State(); err != nil || got != want {
			t.Fatal(got, err)
		}
	}
	check("off")
	if link.Set(false) != nil || entry.writes != 0 {
		t.Fatal("turning it off wrote something")
	}
	if link.Set(true) != nil || entry.command != link.proxy {
		t.Fatal(entry.command)
	}
	check("on")
	if link.Set(false) != nil || entry.found {
		t.Fatal("the variable stayed")
	}
	entry.command, entry.found = `C:\other\codex.exe`, true
	check("foreign")
	if link.Set(true) == nil || link.Set(false) == nil || entry.command != `C:\other\codex.exe` {
		t.Fatal("changed another program's setting")
	}
}
