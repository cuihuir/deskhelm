//go:build !linux

// Package desktop joins the user's desktop session. Only Linux has it so far.
package desktop

import "errors"

// ID names the application.
const ID = "io.github.cuihuir.deskhelm"

type Session struct{}

func Join(string) (*Session, bool, error) { return nil, false, nil }

func (s *Session) Activated() <-chan struct{} { return nil }
func (s *Session) Connected() bool            { return false }
func (s *Session) TrayHost() bool             { return false }

var errUnsupported = errors.New("此平台尚不支持安装到应用菜单")

func Install([]byte) (string, error) { return "", errUnsupported }
func Uninstall() error               { return errUnsupported }
