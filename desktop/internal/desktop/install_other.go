//go:build !linux

package desktop

import "errors"

// Windows gets its menu entry from the installer.
var errUnsupported = errors.New("此平台尚不支持安装到应用菜单")

func Install([]byte) (string, error) { return "", errUnsupported }
func Uninstall() error               { return errUnsupported }
