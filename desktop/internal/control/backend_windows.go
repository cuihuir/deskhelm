package control

import (
	"os"
	"os/exec"
	"path/filepath"
	"syscall"

	"github.com/cuihuir/deskhelm/desktop/internal/lang"
)

// PlatformNotice is empty where the backend is available.
var PlatformNotice lang.Text

// runtimeVariable names another Python runtime, for tests and development.
const runtimeVariable = "DESKHELM_PYTHON"

const createNoWindow = 0x08000000

// Open uses the Python runtime installed beside this program. It starts
// nothing until a call, and never opens a console window.
func Open(options Options) Backend {
	return NewProcess(func() (*exec.Cmd, error) {
		python, err := find(options.Command)
		if err != nil {
			return nil, &Error{Code: "missing", Message: lang.T("找不到 DeskHelm 运行时，请重新安装 DeskHelm。")}
		}
		// The module path comes from the runtime's own path file, never from
		// the environment or the working directory.
		arguments := []string{"-P", "-m", "deskhelm_cli", "_manager"}
		if options.Socket != "" {
			arguments = append(arguments, "--socket", options.Socket)
		}
		command := exec.Command(python, arguments...)
		command.SysProcAttr = &syscall.SysProcAttr{HideWindow: true, CreationFlags: createNoWindow}
		return command, nil
	})
}

func find(command string) (string, error) {
	if command == "" {
		command = os.Getenv(runtimeVariable)
	}
	if command == "" {
		program, err := os.Executable()
		if err != nil {
			return "", err
		}
		command = filepath.Join(filepath.Dir(program), "python", "python.exe")
	}
	if _, err := os.Stat(command); err != nil {
		return "", err
	}
	return command, nil
}
