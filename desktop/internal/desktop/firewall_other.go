//go:build !windows

package desktop

import "github.com/cuihuir/deskhelm/desktop/internal/lang"

// LAN is nil where DeskHelm does not manage a firewall.
func LAN() *Firewall { return nil }

// Firewall is this program's admission to the local network.
type Firewall struct{}

func (f *Firewall) Allowed() bool { return true }
func (f *Firewall) Allow() error  { return nil }

// AllowLAN runs elevated, on Windows only.
func AllowLAN() error { return lang.New("此平台不需要这个操作") }
