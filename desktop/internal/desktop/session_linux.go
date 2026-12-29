// Package desktop joins the user's desktop session: one manager per Bridge,
// the tray, and the application menu entry.
package desktop

import (
	"context"
	"crypto/sha256"
	"fmt"
	"time"

	"github.com/godbus/dbus/v5"
)

const (
	// ID names the window, the menu entry and the session bus name alike.
	ID = "io.github.cuihuir.deskhelm"

	application = "org.freedesktop.Application"
	watcher     = "org.kde.StatusNotifierWatcher"
	callTimeout = 2 * time.Second
	hostTimeout = 500 * time.Millisecond
)

// Session is this process's place on the session bus. Without a bus it is nil,
// which offers no tray and is never activated.
type Session struct {
	conn      *dbus.Conn
	activated chan struct{}
}

// Join claims the manager of one Bridge socket. When another process has it,
// Join asks that one to show its window and reports true.
func Join(socket string) (*Session, bool, error) {
	conn, err := connect()
	if err != nil {
		return nil, false, nil
	}
	s := &Session{conn: conn, activated: make(chan struct{}, 1)}
	// The object comes first, so whoever sees the name can call it.
	methods := map[string]any{"Activate": s.activate}
	if err := conn.ExportMethodTable(methods, objectPath, application); err != nil {
		conn.Close()
		return nil, false, nil
	}
	name := busName(socket)
	reply, err := conn.RequestName(name, dbus.NameFlagDoNotQueue)
	if err != nil {
		conn.Close()
		return nil, false, nil
	}
	if reply == dbus.RequestNameReplyPrimaryOwner {
		return s, false, nil
	}
	defer conn.Close()
	ctx, cancel := context.WithTimeout(context.Background(), callTimeout)
	defer cancel()
	call := conn.Object(name, objectPath).CallWithContext(ctx, application+".Activate", 0, map[string]dbus.Variant{})
	return nil, true, call.Err
}

const objectPath = dbus.ObjectPath("/io/github/cuihuir/deskhelm")

func connect() (*dbus.Conn, error) {
	// Never start a bus of our own.
	conn, err := dbus.SessionBusPrivateNoAutoStartup()
	if err != nil {
		return nil, err
	}
	if err = conn.Auth(nil); err == nil {
		err = conn.Hello()
	}
	if err != nil {
		conn.Close()
		return nil, err
	}
	return conn, nil
}

func busName(socket string) string {
	if socket == "" {
		return ID
	}
	return fmt.Sprintf("%s.s%x", ID, sha256.Sum256([]byte(socket)))[:len(ID)+18]
}

func (s *Session) activate(map[string]dbus.Variant) *dbus.Error {
	select {
	case s.activated <- struct{}{}:
	default:
	}
	return nil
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

// TrayHost reports whether something shows tray icons right now.
func (s *Session) TrayHost() bool {
	if s == nil {
		return false
	}
	ctx, cancel := context.WithTimeout(context.Background(), hostTimeout)
	defer cancel()
	var value dbus.Variant
	err := s.conn.Object(watcher, "/StatusNotifierWatcher").CallWithContext(ctx,
		"org.freedesktop.DBus.Properties.Get", dbus.FlagNoAutoStart, watcher, "IsStatusNotifierHostRegistered").Store(&value)
	registered, ok := value.Value().(bool)
	return err == nil && ok && registered
}
