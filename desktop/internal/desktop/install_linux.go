package desktop

import (
	"errors"
	"io/fs"
	"os"
	"path/filepath"
	"strings"
	"time"

	"github.com/cuihuir/deskhelm/desktop/internal/lang"
)

// marker tells an entry this program wrote from anyone else's.
const marker = "X-DeskHelm-Manager=true"

type places struct{ program, entry, icon, theme string }

func locate() (places, error) {
	home, err := os.UserHomeDir()
	if err != nil {
		return places{}, err
	}
	data := os.Getenv("XDG_DATA_HOME")
	if !filepath.IsAbs(data) {
		data = filepath.Join(home, ".local", "share")
	}
	theme := filepath.Join(data, "icons", "hicolor")
	return places{
		program: filepath.Join(home, ".local", "bin", "deskhelm-desktop"),
		entry:   filepath.Join(data, "applications", ID+".desktop"),
		icon:    filepath.Join(theme, "scalable", "apps", ID+".svg"),
		theme:   theme,
	}, nil
}

// Install copies this program and adds it to the user's application menu.
// Repeating it upgrades an earlier copy.
func Install(icon []byte) (string, error) {
	to, err := locate()
	if err != nil {
		return "", err
	}
	mine, err := owned(to.entry)
	if err != nil {
		return "", err
	}
	if !mine {
		for _, path := range []string{to.program, to.icon} {
			if _, err := os.Lstat(path); !errors.Is(err, fs.ErrNotExist) {
				return "", lang.New("%s 已存在，且不是由本程序安装，未做更改", path)
			}
		}
	}
	self, err := os.Executable()
	if err != nil {
		return "", err
	}
	program, err := os.ReadFile(self)
	if err != nil {
		return "", err
	}
	// The entry comes first: it is what lets a repeated install finish.
	if err := replace(to.entry, []byte(entry(to.program)), 0o644); err != nil {
		return "", err
	}
	if err := replace(to.icon, icon, 0o644); err != nil {
		return "", err
	}
	if err := replace(to.program, program, 0o755); err != nil {
		return "", err
	}
	refresh(to.theme)
	return to.program, nil
}

// Uninstall removes only what Install wrote.
func Uninstall() error {
	from, err := locate()
	if err != nil {
		return err
	}
	mine, err := owned(from.entry)
	if err != nil {
		return err
	}
	if !mine {
		return lang.New("尚未安装到应用菜单")
	}
	for _, path := range []string{from.program, from.icon, from.entry} {
		if err := os.Remove(path); err != nil && !errors.Is(err, fs.ErrNotExist) {
			return err
		}
	}
	refresh(from.theme)
	return nil
}

// owned reports whether the entry is ours, and refuses one that is not.
func owned(path string) (bool, error) {
	data, err := os.ReadFile(path)
	if errors.Is(err, fs.ErrNotExist) {
		return false, nil
	}
	if err != nil {
		return false, err
	}
	for line := range strings.Lines(string(data)) {
		if strings.TrimSpace(line) == marker {
			return true, nil
		}
	}
	return false, lang.New("%s 不是由本程序安装，未做更改", path)
}

func entry(program string) string {
	return strings.Join([]string{
		"[Desktop Entry]",
		"Type=Application",
		"Name=DeskHelm",
		"Comment=" + lang.In(lang.English, "管理手机与电脑上编程助手的连接"),
		// Every Chinese locale matches the bare language.
		"Comment[zh]=" + lang.In(lang.Chinese, "管理手机与电脑上编程助手的连接"),
		"Exec=" + quote(program),
		"Icon=" + ID,
		"Terminal=false",
		"Categories=Development;",
		"StartupWMClass=" + ID,
		marker,
		"",
	}, "\n")
}

// quote writes one Exec argument: quoted, then escaped again as a string value.
func quote(path string) string {
	inner := strings.NewReplacer(`\`, `\\`, `"`, `\"`, "`", "\\`", `$`, `\$`, `%`, `%%`).Replace(path)
	return `"` + strings.ReplaceAll(inner, `\`, `\\`) + `"`
}

// replace swaps the file in one step, so a running copy keeps working.
func replace(path string, data []byte, mode os.FileMode) error {
	if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
		return err
	}
	file, err := os.CreateTemp(filepath.Dir(path), ".deskhelm-*")
	if err != nil {
		return err
	}
	defer os.Remove(file.Name())
	_, err = file.Write(data)
	if err == nil {
		err = file.Chmod(mode)
	}
	if closed := file.Close(); err == nil {
		err = closed
	}
	if err != nil {
		return err
	}
	return os.Rename(file.Name(), path)
}

// refresh makes desktops with an icon cache look again.
func refresh(theme string) {
	now := time.Now()
	_ = os.Chtimes(theme, now, now)
}
