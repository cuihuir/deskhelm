package desktop

import (
	"os"
	"os/exec"
	"path/filepath"
	"syscall"
	"time"

	"golang.org/x/sys/windows"
	"golang.org/x/sys/windows/registry"

	"github.com/cuihuir/deskhelm/desktop/internal/lang"
)

const (
	firewallKey = `SYSTEM\CurrentControlSet\Services\SharedAccess\Parameters\FirewallPolicy\FirewallRules`
	// allowLANFlag starts this program elevated for AllowLAN alone.
	allowLANFlag = "--allow-lan"
)

// Firewall is the admission of the installed Python runtime, which listens.
type Firewall struct{ manager, program string }

func LAN() *Firewall {
	manager, err := os.Executable()
	if err != nil {
		return nil
	}
	program := filepath.Join(filepath.Dir(manager), "python", "python.exe")
	if _, err := os.Stat(program); err != nil {
		return nil
	}
	return &Firewall{manager, program}
}

func (f *Firewall) Allowed() bool {
	key, err := registry.OpenKey(registry.LOCAL_MACHINE, firewallKey, registry.QUERY_VALUE)
	if err != nil {
		return true // Unknown: ask for nothing.
	}
	defer key.Close()
	names, err := key.ReadValueNames(-1)
	if err != nil {
		return true
	}
	rules := make([]string, 0, len(names))
	for _, name := range names {
		if rule, _, err := key.GetStringValue(name); err == nil {
			rules = append(rules, rule)
		}
	}
	return lanAllowed(rules, f.program)
}

// Allow has Windows ask the user, then waits for the change.
func (f *Firewall) Allow() error {
	if f.Allowed() {
		return nil
	}
	verb, _ := windows.UTF16PtrFromString("runas")
	file, err := windows.UTF16PtrFromString(f.manager)
	if err != nil {
		return err
	}
	arguments, _ := windows.UTF16PtrFromString(allowLANFlag)
	if err := windows.ShellExecute(0, verb, file, arguments, nil, windows.SW_HIDE); err != nil {
		return lang.New("没有获得管理员许可，手机暂时无法通过局域网连接。")
	}
	for deadline := time.Now().Add(20 * time.Second); time.Now().Before(deadline); time.Sleep(200 * time.Millisecond) {
		if f.Allowed() {
			return nil
		}
	}
	return lang.New("未能更改 Windows 防火墙，可能由管理员策略控制。")
}

// AllowLAN is the elevated part.
func AllowLAN() error {
	firewall := LAN()
	if firewall == nil {
		return lang.New("找不到 DeskHelm 运行时")
	}
	system, err := windows.GetSystemDirectory()
	if err != nil {
		return err
	}
	for index, arguments := range firewallCommands(firewall.program) {
		command := exec.Command(filepath.Join(system, "netsh.exe"), arguments...)
		command.SysProcAttr = &syscall.SysProcAttr{HideWindow: true, CreationFlags: 0x08000000}
		// Deleting fails when there was nothing to delete.
		if err := command.Run(); err != nil && index > 0 {
			return err
		}
	}
	return nil
}
