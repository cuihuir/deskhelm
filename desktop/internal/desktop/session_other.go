//go:build !linux && !windows

// Package desktop joins the user's desktop session. Linux and Windows have it so far.
package desktop

// ID names the application.
const ID = "io.github.cuihuir.deskhelm"

type Session struct{}

func Join(string) (*Session, bool, error) { return nil, false, nil }

func (s *Session) Activated() <-chan struct{} { return nil }
func (s *Session) Connected() bool            { return false }
func (s *Session) TrayHost() bool             { return false }
