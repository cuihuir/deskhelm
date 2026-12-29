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
	return &Startup{socket: socket, command: `"` + program + `" --background`, entry: runRegistry{}}
}

type runRegistry struct{}

func (runRegistry) Read() (string, bool, error) {
	key, err := registry.OpenKey(registry.CURRENT_USER, runKey, registry.QUERY_VALUE)
	if errors.Is(err, registry.ErrNotExist) {
		return "", false, nil
	}
	if err != nil {
		return "", false, err
	}
	defer key.Close()
	command, _, err := key.GetStringValue(runValue)
	switch {
	case errors.Is(err, registry.ErrNotExist):
		return "", false, nil
	case errors.Is(err, registry.ErrUnexpectedType):
		return "", true, nil // Someone else's value: found, and never ours.
	}
	return command, err == nil, err
}

func (runRegistry) Write(command string) error {
	key, _, err := registry.CreateKey(registry.CURRENT_USER, runKey, registry.SET_VALUE)
	if err != nil {
		return err
	}
	defer key.Close()
	return key.SetStringValue(runValue, command)
}

func (runRegistry) Remove() error {
	key, err := registry.OpenKey(registry.CURRENT_USER, runKey, registry.SET_VALUE)
	if err != nil {
		return err
	}
	defer key.Close()
	return key.DeleteValue(runValue)
}
