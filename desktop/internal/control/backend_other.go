//go:build !linux && !windows

package control

import (
	"runtime"

	"github.com/cuihuir/deskhelm/desktop/internal/lang"
)

// PlatformNotice says why nothing can be managed here.
var PlatformNotice = platformNotice()

func platformNotice() lang.Text {
	switch runtime.GOOS {
	case "windows":
		return lang.New("%s 后台尚未支持", "Windows")
	case "darwin":
		return lang.New("%s 后台尚未支持", "macOS")
	}
	return lang.New("此平台的 后台尚未支持")
}

type unsupported struct{}

func Open(Options) Backend { return unsupported{} }

func (unsupported) Call(string, map[string]any, any) error { return ErrUnsupported }
func (unsupported) Close()                                 {}
