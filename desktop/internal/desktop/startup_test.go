package desktop

import (
	"errors"
	"testing"
)

type fakeEntry struct {
	command string
	found   bool
	writes  int
	err     error
}

func (f *fakeEntry) Read() (string, bool, error) { return f.command, f.found, f.err }
func (f *fakeEntry) Write(command string) error {
	f.command, f.found, f.writes = command, true, f.writes+1
	return nil
}
func (f *fakeEntry) Remove() error {
	f.command, f.found, f.writes = "", false, f.writes+1
	return nil
}

func state(t *testing.T, s *Startup) string {
	t.Helper()
	value, err := s.State()
	if err != nil {
		t.Fatal(err)
	}
	return value
}

func TestLoginStartupIsOffUntilTurnedOnAndRemovesOnlyItsOwnEntry(t *testing.T) {
	entry := &fakeEntry{}
	s := &Startup{command: `"C:\DeskHelm\deskhelm-desktop.exe" --background`, entry: entry}
	if state(t, s) != "off" || s.Set(false) != nil || entry.writes != 0 {
		t.Fatal("not off at first, or turning it off wrote something")
	}
	if s.Set(true) != nil || state(t, s) != "on" || entry.command != s.command {
		t.Fatal("did not turn on")
	}
	if s.Set(true) != nil || entry.writes != 1 {
		t.Fatal("wrote an unchanged entry again")
	}
	if s.Set(false) != nil || state(t, s) != "off" || entry.found {
		t.Fatal("did not turn off")
	}
}

func TestAnEntryForAnotherCommandIsReportedAndPreserved(t *testing.T) {
	entry := &fakeEntry{command: `C:\Other\deskhelm.exe`, found: true}
	s := &Startup{command: `"C:\DeskHelm\deskhelm-desktop.exe" --background`, entry: entry}
	if state(t, s) != "foreign" {
		t.Fatal("not reported")
	}
	if s.Set(true) == nil || s.Set(false) == nil || entry.writes != 0 || entry.command != `C:\Other\deskhelm.exe` {
		t.Fatal("changed someone else's entry")
	}
}

func TestAnotherBridgeAndAnUnreadableEntryChangeNothing(t *testing.T) {
	entry := &fakeEntry{}
	other := &Startup{socket: `C:\bridge.sock`, command: "x", entry: entry}
	if state(t, other) != "other_bridge" || other.Set(true) == nil {
		t.Fatal("offered login startup for another Bridge")
	}
	entry.err = errors.New("denied")
	unreadable := &Startup{command: "x", entry: entry}
	if _, err := unreadable.State(); err == nil || unreadable.Set(true) == nil || entry.writes != 0 {
		t.Fatal("wrote after a failed read")
	}
}
