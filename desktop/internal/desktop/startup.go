package desktop

import "github.com/cuihuir/deskhelm/desktop/internal/lang"

// runEntry is the user's one login entry named for DeskHelm.
type runEntry interface {
	Read() (command string, found bool, err error)
	Write(command string) error
	Remove() error
}

// Startup opens the manager in the tray at login. It is off until the user
// turns it on, and an entry that names another command is never changed.
type Startup struct {
	socket  string
	command string
	entry   runEntry
}

// State is on, off, foreign or other_bridge.
func (s *Startup) State() (string, error) {
	if s.socket != "" {
		return "other_bridge", nil
	}
	command, found, err := s.entry.Read()
	switch {
	case err != nil:
		return "", lang.New("无法读取登录启动项。")
	case !found:
		return "off", nil
	case command == s.command:
		return "on", nil
	}
	return "foreign", nil
}

func (s *Startup) Set(enabled bool) error {
	state, err := s.State()
	switch {
	case err != nil:
		return err
	case state == "other_bridge":
		return lang.New("登录自启仅适用于默认 Bridge。")
	case state == "foreign":
		return lang.New("登录启动项 DeskHelm 指向其他程序，这里不会修改它。")
	case enabled && state == "off":
		err = s.entry.Write(s.command)
	case !enabled && state == "on":
		err = s.entry.Remove()
	}
	if err != nil {
		return lang.New("无法更改登录启动项。")
	}
	return nil
}
