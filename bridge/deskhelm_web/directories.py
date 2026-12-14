"""Workstation-only directory grants for the operator launch catalog."""

from __future__ import annotations

import argparse
from collections import OrderedDict
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import re
import stat
from threading import Lock

_PROJECT_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
_PAGE_SIZE = 32
_MAX_ENTRIES = 16384
_MAX_HANDLES = 4096


def launch_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--launch-project", action="append", default=[], metavar="ID=/ABSOLUTE/DIRECTORY",
                        help="allow launching in this directory only (repeatable)")
    parser.add_argument("--launch-root", action="append", default=[], metavar="ID=/ABSOLUTE/DIRECTORY",
                        help="allow browsing and launching in this directory and its subdirectories (repeatable)")


@dataclass(frozen=True, slots=True)
class Directory:
    path: Path
    device: int
    inode: int
    browse: bool
    parent: Directory | None = None
    depth: int = 0

    @contextmanager
    def opened(self) -> Iterator[int]:
        # Pin the selection through chdir. A directory replaced between browsing
        # and launching (including an ancestor swapped for a symlink) is stale.
        chain = [self]
        while chain[-1].parent is not None:
            chain.append(chain[-1].parent)
        fd = None
        try:
            for item in reversed(chain):
                name = item.path if fd is None else item.path.name
                child = os.open(name, os.O_PATH | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
                if fd is not None:
                    os.close(fd)
                fd = child
                info = os.fstat(fd)
                if (info.st_dev, info.st_ino) != (item.device, item.inode):
                    raise OSError("stale directory")
            yield fd
        finally:
            if fd is not None:
                os.close(fd)


class LaunchDirectories:
    def __init__(self, projects: Iterable[str], roots: Iterable[str]) -> None:
        self.grants: dict[str, Directory] = {}
        self._children: OrderedDict[str, Directory] = OrderedDict()
        self._lock = Lock()
        for entries, browse in ((projects, False), (roots, True)):
            for entry in entries:
                name, _, directory = entry.partition("=")
                if not _PROJECT_ID.fullmatch(name) or name in self.grants or len(self.grants) >= _PAGE_SIZE:
                    raise ValueError("use up to 32 unique launch IDs (letters, numbers, _ or -)")
                path = Path(directory)
                if not path.is_absolute() or not path.is_dir():
                    raise ValueError(f"launch directory {name} needs an existing absolute directory")
                path = path.resolve(strict=True)
                info = path.stat()
                self.grants[name] = Directory(path, info.st_dev, info.st_ino, browse)

    def get(self, name: str) -> Directory | None:
        with self._lock:
            return self.grants.get(name) or self._children.get(name)

    def entries(self, name: str, page: int) -> tuple[list[dict], bool]:
        directory = self.get(name)
        if directory is None or not directory.browse:
            raise KeyError(name)
        if directory.depth >= 64:
            raise OverflowError
        children = []
        with directory.opened() as parent:
            fd = os.open(".", os.O_RDONLY | os.O_DIRECTORY, dir_fd=parent)
            try:
                with os.scandir(fd) as entries:
                    for index, entry in enumerate(entries):
                        if index >= _MAX_ENTRIES:
                            raise OverflowError
                        label = entry.name
                        if not label.isprintable() or label.strip() != label:
                            continue
                        try:
                            info = entry.stat(follow_symlinks=False)
                        except FileNotFoundError:
                            continue
                        if stat.S_ISDIR(info.st_mode):
                            children.append((label, info.st_dev, info.st_ino))
            finally:
                os.close(fd)
        children.sort(key=lambda child: (child[0].casefold(), child[0]))
        offset = page * _PAGE_SIZE
        items = []
        with self._lock:
            for label, device, inode in children[offset:offset + _PAGE_SIZE]:
                path = directory.path / label
                # This handle is local to the launch catalog. The host uses
                # its normal cwd.name project ID, including non-ASCII names.
                digest = hashlib.sha256(os.fsencode(path) + f"\0{device}:{inode}".encode()).hexdigest()[:32]
                key = f"d-{digest}"
                if key in self.grants:
                    raise OSError("conflicting directory ID")
                self._children[key] = Directory(path, device, inode, True, directory, directory.depth + 1)
                self._children.move_to_end(key)
                if len(self._children) > _MAX_HANDLES:
                    self._children.popitem(last=False)
                items.append({"id": key, "label": label, "browse": True})
        return items, offset + _PAGE_SIZE < len(children)
