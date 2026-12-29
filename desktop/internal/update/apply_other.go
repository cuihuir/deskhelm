//go:build !windows

package update

import (
	"context"
	"errors"
)

// Asset is empty: the install script manages DeskHelm here.
const Asset = ""

func (s Source) Install(context.Context, *Release, bool) error {
	return errors.New("请在发布页下载新版本。")
}
