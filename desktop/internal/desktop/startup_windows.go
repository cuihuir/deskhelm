package desktop

import (
	"errors"
	"os"

	"golang.org/x/sys/windows/registry"
)

const (
	runKey   = `Software\Microsoft\Windows\CurrentVersion\Run`
	runValue = "DeskHelm"
)

// LoginStartup is this user's Run entry for this very program.
func LoginStartup(socket string) *Startup {
	program, err := os.Executable()
	if err != nil {
		return nil
	}
	return &Startup{socket: socket, command: `"` + program + `" --background`, entry: userValue{runKey, runValue}}
}

// userValue is one string value of this user's registry.
type userValue struct{ key, name string }

func (v userValue) Read() (string, bool, error) {
	key, err := registry.OpenKey(registry.CURRENT_USER, v.key, registry.QUERY_VALUE)
	if errors.Is(err, registry.ErrNotExist) {
		return "", false, nil
	}
	if err != nil {
		return "", false, err
	}
	defer key.Close()
	command, _, err := key.GetStringValue(v.name)
	switch {
	case errors.Is(err, registry.ErrNotExist):
		return "", false, nil
	case errors.Is(err, registry.ErrUnexpectedType):
		return "", true, nil // Someone else's value: found, and never ours.
	}
	return command, err == nil, err
}

func (v userValue) Write(command string) error {
	key, _, err := registry.CreateKey(registry.CURRENT_USER, v.key, registry.SET_VALUE)
	if err != nil {
		return err
	}
	defer key.Close()
	return key.SetStringValue(v.name, command)
}

func (v userValue) Remove() error {
	key, err := registry.OpenKey(registry.CURRENT_USER, v.key, registry.SET_VALUE)
	if err != nil {
		return err
	}
	defer key.Close()
	return key.DeleteValue(v.name)
}
