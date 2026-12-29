//go:build !windows

package desktop

// LoginStartup is nil where DeskHelm's own user service starts at login.
func LoginStartup(string) *Startup { return nil }
