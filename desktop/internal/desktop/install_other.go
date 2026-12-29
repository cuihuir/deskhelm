//go:build !linux

package desktop

import "github.com/cuihuir/deskhelm/desktop/internal/lang"

// Windows gets its menu entry from the installer.
var errUnsupported = lang.New("此平台尚不支持安装到应用菜单")

func Install([]byte) (string, error) { return "", errUnsupported }
func Uninstall() error               { return errUnsupported }
