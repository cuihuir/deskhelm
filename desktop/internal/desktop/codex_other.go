//go:build !windows

package desktop

// CodexApp is nil where the desktop app is not linked this way.
func CodexApp(string) *Codex { return nil }
