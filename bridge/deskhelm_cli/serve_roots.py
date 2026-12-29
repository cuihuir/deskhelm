"""Local, explicitly confirmed working directories for the connection menu."""

from __future__ import annotations

from collections.abc import Callable
from deskhelm_protocol.language import Later, tr
import json
import os
from pathlib import Path
import stat

from deskhelm_web.directories import Directory, LaunchDirectories
from deskhelm_web.preferences import save_preference, web_port_path

from .features import missing
from .pair import _number

_PAGE = 10
_MAX_BYTES = 128 * 1024
_NAMES = ["work", *(f"work{i}" for i in range(2, 33))]


def _directory(path: Path) -> Directory:
    if not str(path).isprintable() or not path.is_absolute() or path.resolve(strict=True) != path:
        raise ValueError(tr("请选择真实目录，不能使用符号链接。"))
    info = path.stat()
    if not stat.S_ISDIR(info.st_mode):
        raise ValueError(tr("目录已变更，请重新选择。"))
    return Directory(path, info.st_dev, info.st_ino, True)


def _load(path: Path) -> tuple[dict[str, Directory], str]:
    try:
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as handle:
            info = os.fstat(handle.fileno())
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                    or info.st_mode & 0o077 or info.st_size > _MAX_BYTES):
                raise ValueError
            saved = json.loads(handle.read(_MAX_BYTES + 1))
        if not isinstance(saved, dict) or len(saved) > 32:
            raise ValueError
        roots = {}
        for name, record in saved.items():
            if name not in _NAMES or not isinstance(record, list) or len(record) != 3:
                raise ValueError
            location, device, inode = record
            try:
                root = _directory(Path(location))
            except (OSError, RuntimeError, ValueError):
                continue
            if (root.device, root.inode) == (device, inode):
                roots[name] = root
        return roots, "" if len(roots) == len(saved) else Later("已跳过变更或失效的工作目录，请重新授权。")
    except FileNotFoundError:
        return {}, ""
    except (OSError, ValueError, TypeError, RecursionError):
        return {}, Later("无法安全读取已保存的工作目录，未开放目录。")


class RootMenu:
    def __init__(self, socket: Path, projects: list[str], roots: list[str],
                 apply: Callable[[dict[str, Directory]], None]) -> None:
        self.path = web_port_path(socket).with_name("serve-roots.json")
        self.apply = apply
        self.explicit = bool(projects or roots)
        self.notice = ""
        if self.explicit:
            self.roots = LaunchDirectories(projects, roots).grants
        elif "roots" in missing():
            self.roots = {}
        else:
            self.roots, self.notice = _load(self.path)
        self.home = Path.home().resolve()
        self.quick = self.home / "project"
        self.reset()

    def reset(self) -> None:
        self.folder: Path | None = None
        self.page = 0
        self.saved_page = 0
        self.entries: list[Path] = []
        self.pending: tuple[str, Directory] | None = None

    def _browse(self, folder: Path, page: int = 0) -> None:
        _directory(folder)
        entries = []
        with os.scandir(folder) as listing:
            for index, item in enumerate(listing):
                if index >= 16384:
                    raise ValueError(tr("目录条目过多，请使用 --launch-root 指定目录。"))
                if item.name.isprintable() and item.is_dir(follow_symlinks=False):
                    entries.append(Path(item.path))
        self.folder = folder
        self.entries = sorted(entries, key=lambda p: (p.name.startswith("."), p.name.casefold(), p.name))
        self.page = min(max(0, page), max(0, len(entries) - 1) // _PAGE)

    def show(self) -> None:
        print("\033[2J\033[H" + tr("DeskHelm  ·  新建会话的工作目录\n"))
        if self.pending:
            name, root = self.pending
            print(f"{name}  {root.path}\n")
            if name in self.roots:
                print(tr("  1  确认移除授权，已启动的 Agent 继续运行"))
            else:
                print(tr("保存后，本次及以后启用的 Web、局域网和公网中继的已认证用户"))
                print(tr("都可浏览此目录及其子目录，并在其中启动 Agent。"))
                print(tr("完全访问的 Codex 或受管 Claude 可免审批执行命令、修改目录外的文件。\n"))
                print(tr("  1  确认授权并保存"))
        elif self.folder is not None:
            print(f"{self.folder}\n")
            print(tr("  1  选择当前目录及其子目录"))
            if self.folder.parent != self.folder:
                print(tr("  2  上一级"))
            if self.page:
                print(tr("  3  上一页"))
            start = self.page * _PAGE
            if start + _PAGE < len(self.entries):
                print(tr("  4  下一页"))
            for number, entry in enumerate(self.entries[start:start + _PAGE], 10):
                print(f" {number}  {entry.name}")
        else:
            if self.explicit:
                print(tr("本次由启动参数指定。输入 q 停止后，可用 deskhelm 管理常用目录。"))
            else:
                if self.quick.is_dir() and not self.quick.is_symlink():
                    print(tr("  1  添加 ~/project"))
                print(tr("  2  浏览电脑，选择其他目录"))
                print(tr("\n已授权，输入编号可移除") if self.roots else tr("\n尚未授权目录。"))
            start = self.saved_page * _PAGE
            if start:
                print(tr("  3  上一页"))
            if start + _PAGE < len(self.roots):
                print(tr("  4  下一页"))
            for number, (name, root) in enumerate(list(self.roots.items())[start:start + _PAGE], 10):
                index = "  " if self.explicit else str(number)
                path = str(root.path)
                print(f" {index}  {name}  {path if path.isprintable() else repr(path)}")
        print(tr("  0  返回\n  q  停止服务"))

    def add(self, folder: Path) -> None:
        """Grant a directory the user has already confirmed elsewhere."""
        self._editable()
        self._save(*self._new(folder))

    def remove(self, name: str, root: Directory) -> None:
        self._editable()
        if self.roots.get(name) != root:
            raise ValueError(tr("目录已变更，请重新选择。"))
        self._save(name, root)

    def _editable(self) -> None:
        if self.explicit:
            raise ValueError(tr("工作目录由启动参数指定，本次不能修改。"))

    def _new(self, folder: Path) -> tuple[str, Directory]:
        root = _directory(folder)
        if root in self.roots.values():
            raise ValueError(tr("该目录已授权。"))
        if len(self.roots) >= len(_NAMES):
            raise ValueError(tr("最多保存 32 个工作目录。"))
        return next(name for name in _NAMES if name not in self.roots), root

    def _save(self, name: str, root: Directory) -> None:
        roots = dict(self.roots)
        if name in roots:
            del roots[name]
        else:
            if _directory(root.path) != root:
                raise ValueError(tr("目录已变更，请重新选择。"))
            roots[name] = root
        value = json.dumps({key: [str(d.path), d.device, d.inode] for key, d in roots.items()})
        if len(value) >= _MAX_BYTES:
            raise ValueError(tr("工作目录配置过长。"))
        save_preference(self.path, value)
        self.apply(roots)
        self.roots, self.notice = roots, ""

    def finished(self, command: str) -> bool:
        if command in ("", "0"):
            if self.pending:
                self.pending = None
            elif self.folder:
                self.reset()
            else:
                return True
        elif self.pending:
            if command == "1":
                self._save(*self.pending)
                self.reset()
                return True
        elif self.folder is not None:
            offset = self.page * _PAGE
            if command == "1":
                self.pending = self._new(self.folder)
            elif command == "2":
                self._browse(self.folder.parent)
            elif command in ("3", "4"):
                self._browse(self.folder, self.page + (1 if command == "4" else -1))
            elif _number(command, 19) and 10 <= int(command) < 10 + len(self.entries) - offset:
                self._browse(self.entries[offset + int(command) - 10])
        elif command in ("3", "4"):
            self.saved_page = min(max(0, len(self.roots) - 1) // _PAGE,
                                  max(0, self.saved_page + (1 if command == "4" else -1)))
        elif self.explicit:
            return True
        elif command == "1" and self.quick.is_dir():
            self.pending = self._new(self.quick)
        elif command == "2":
            self._browse(self.home)
        elif _number(command, 19) and int(command) >= 10:
            index = self.saved_page * _PAGE + int(command) - 10
            if index < len(self.roots):
                self.pending = list(self.roots.items())[index]
        self.show()
        return False
