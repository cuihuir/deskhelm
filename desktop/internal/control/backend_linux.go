package control

import (
	"os"
	"os/exec"
	"path/filepath"

	"github.com/cuihuir/deskhelm/desktop/internal/lang"
)

// PlatformNotice is empty where the backend is available.
var PlatformNotice lang.Text

// Open uses the installed deskhelm command. It starts nothing until a call.
func Open(options Options) Backend {
	return NewProcess(func() (*exec.Cmd, error) {
		command, err := find(options.Command)
		if err != nil {
			return nil, &Error{Code: "missing", Message: lang.T("找不到 deskhelm 命令，请先安装 DeskHelm。")}
		}
		arguments := []string{"_manager"}
		if options.Socket != "" {
			arguments = append(arguments, "--socket", options.Socket)
		}
		return exec.Command(command, arguments...), nil
	})
}

func find(command string) (string, error) {
	if command != "" {
		return exec.LookPath(command)
	}
	// A session started from the application menu may not have this in PATH.
	if home, err := os.UserHomeDir(); err == nil {
		if path, err := exec.LookPath(filepath.Join(home, ".local", "bin", "deskhelm")); err == nil {
			return path, nil
		}
	}
	return exec.LookPath("deskhelm")
}
