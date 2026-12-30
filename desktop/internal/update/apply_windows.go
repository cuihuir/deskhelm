package update

import (
	"context"
	"os/exec"
	"syscall"

	"github.com/cuihuir/deskhelm/desktop/internal/lang"
)

// Asset is this system's installer. Its name carries the release's version.
const Asset = "DeskHelm-{version}-windows-x64-setup.exe"

// Install fetches the installer and hands over to it. The installer ends this
// program, replaces it and opens it again.
func (s Source) Install(ctx context.Context, release *Release, service bool) error {
	path, err := s.Download(ctx, release)
	if err != nil {
		return err
	}
	arguments := []string{"/S", "/UPDATE"}
	if service {
		arguments = append(arguments, "/SERVICE")
	}
	command := exec.Command(path, arguments...)
	command.SysProcAttr = &syscall.SysProcAttr{CreationFlags: syscall.CREATE_NEW_PROCESS_GROUP}
	if command.Start() != nil {
		return lang.New("无法启动安装程序。")
	}
	return command.Process.Release()
}
