package desktop

import (
	"strings"

	"github.com/cuihuir/deskhelm/desktop/internal/lang"
)

// Codex makes the Codex desktop app start DeskHelm's proxy, through the
// user's CODEX_CLI_PATH. A value that names another program is never changed.
type Codex struct {
	proxy string
	entry runEntry
}

// State is on, off or foreign.
func (c *Codex) State() (string, error) {
	path, found, err := c.entry.Read()
	switch {
	case err != nil:
		return "", lang.New("无法读取 Codex 的启动设置。")
	case !found:
		return "off", nil
	case strings.EqualFold(path, c.proxy):
		return "on", nil
	}
	return "foreign", nil
}

func (c *Codex) Set(enabled bool) error {
	state, err := c.State()
	switch {
	case err != nil:
		return err
	case state == "foreign":
		return lang.New("环境变量 CODEX_CLI_PATH 已指向其他程序，这里不会修改它。")
	case enabled && state == "off":
		err = c.entry.Write(c.proxy)
	case !enabled && state == "on":
		err = c.entry.Remove()
	}
	if err != nil {
		return lang.New("无法更改 Codex 的启动设置。")
	}
	return nil
}
