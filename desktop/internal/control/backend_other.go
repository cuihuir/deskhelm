//go:build !linux && !windows

package control

import "runtime"

// PlatformNotice says why nothing can be managed here.
var PlatformNotice = platformName() + " 后台尚未支持"

func platformName() string {
	switch runtime.GOOS {
	case "windows":
		return "Windows"
	case "darwin":
		return "macOS"
	}
	return "此平台的"
}

type unsupported struct{}

func Open(Options) Backend { return unsupported{} }

func (unsupported) Call(string, map[string]any, any) error { return ErrUnsupported }
func (unsupported) Close()                                 {}
