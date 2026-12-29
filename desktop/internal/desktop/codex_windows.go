package desktop

import (
	"os"
	"path/filepath"
	"syscall"
	"unsafe"
)

// CodexApp links the app to the proxy installed beside this program. The
// proxy serves the default Bridge only.
func CodexApp(socket string) *Codex {
	program, err := os.Executable()
	if err != nil || socket != "" {
		return nil
	}
	proxy := filepath.Join(filepath.Dir(program), "deskhelm-codex.exe")
	if _, err := os.Stat(proxy); err != nil {
		return nil
	}
	return &Codex{proxy: proxy, entry: userVariable{userValue{"Environment", "CODEX_CLI_PATH"}}}
}

// userVariable also tells running programs, so apps opened next see the change.
type userVariable struct{ userValue }

func (v userVariable) Write(path string) error {
	err := v.userValue.Write(path)
	announceEnvironment()
	return err
}

func (v userVariable) Remove() error {
	err := v.userValue.Remove()
	announceEnvironment()
	return err
}

func announceEnvironment() {
	const broadcast, settingChange, abortIfHung = 0xffff, 0x001a, 0x0002
	name, err := syscall.UTF16PtrFromString("Environment")
	if err != nil {
		return
	}
	syscall.NewLazyDLL("user32.dll").NewProc("SendMessageTimeoutW").Call(
		broadcast, settingChange, 0, uintptr(unsafe.Pointer(name)), abortIfHung, 2000, 0)
}
