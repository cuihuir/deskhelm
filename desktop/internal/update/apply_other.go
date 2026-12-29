//go:build !windows

package update

import (
	"context"

	"github.com/cuihuir/deskhelm/desktop/internal/lang"
)

// Asset is empty: the install script manages DeskHelm here.
const Asset = ""

func (s Source) Install(context.Context, *Release, bool) error {
	return lang.New("请在发布页下载新版本。")
}
