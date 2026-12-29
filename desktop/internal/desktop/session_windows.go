// Package desktop joins the user's desktop session: one manager per Bridge,
// the tray, and the login entry.
package desktop

import (
	"crypto/sha256"
	"fmt"

	"golang.org/x/sys/windows"
)

// ID names the application.
const ID = "io.github.cuihuir.deskhelm"

// Session is this process's place in the user's logon session.
type Session struct {
	activated chan struct{}
}

// Join claims the manager of one Bridge socket. When another process has it,
// Join asks that one to show its window and reports true.
func Join(socket string) (*Session, bool, error) {
	name := `Local\` + ID
	if socket != "" {
		name += fmt.Sprintf(".s%x", sha256.Sum256([]byte(socket)))[:18]
	}
	// The event comes first, so whoever finds the mutex taken can signal it.
	event, err := eventHandle(name + ".activate")
	if err != nil {
		return nil, false, nil
	}
	mutex, err := windows.UTF16PtrFromString(name)
	if err != nil {
		return nil, false, nil
	}
	// The mutex is held until this process ends.
	if _, err = windows.CreateMutex(nil, false, mutex); err == windows.ERROR_ALREADY_EXISTS {
		defer windows.CloseHandle(event)
		return nil, true, windows.SetEvent(event)
	}
	s := &Session{activated: make(chan struct{}, 1)}
	go func() {
		for {
			if result, err := windows.WaitForSingleObject(event, windows.INFINITE); err != nil || result != windows.WAIT_OBJECT_0 {
				return
			}
			select {
			case s.activated <- struct{}{}:
			default:
			}
		}
	}()
	return s, false, nil
}

// eventHandle creates the automatically reset event or opens the existing one.
func eventHandle(name string) (windows.Handle, error) {
	pointer, err := windows.UTF16PtrFromString(name)
	if err != nil {
		return 0, err
	}
	event, err := windows.CreateEvent(nil, 0, 0, pointer)
	if event == 0 {
		return 0, err
	}
	return event, nil
}

// Activated receives when the user opens the manager again.
func (s *Session) Activated() <-chan struct{} {
	if s == nil {
		return nil
	}
	return s.activated
}

// Connected reports whether a tray could appear in this session.
func (s *Session) Connected() bool { return s != nil }

// TrayHost reports whether something shows tray icons: the shell always does.
func (s *Session) TrayHost() bool { return s != nil }
