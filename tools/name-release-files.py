"""Give a release's downloads their version: name-release-files.py STAGE, or --links to update the documentation.

STAGE --for-old-updaters also keeps the two names that managers up to 0.15.2 and apps up to 0.15.0 update from.
"""

from pathlib import Path
import hashlib
import re
import shutil
import sys
import tomllib

OLD_UPDATERS = ("DeskHelm-Setup.exe", "DeskHelm.apk")
ROOT = Path(__file__).resolve().parent.parent
RELEASES = "https://github.com/cuihuir/deskhelm/releases"
DOCUMENTS = ("README.md", "README.zh-CN.md", "docs/guide.md", "docs/guide.zh-CN.md", "docs/product/README.md", "android/README.md")


def names() -> dict[str, str]:
    """Each name the build tools write and the versioned one that people download."""
    version = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    gradle = (ROOT / "android/app/build.gradle").read_text(encoding="utf-8")
    android = re.search(r"""versionName\s*=?\s*['"]([0-9.]+)['"]""", gradle)[1]
    return {
        "DeskHelm-Setup.exe": f"DeskHelm-{version}-windows-x64-setup.exe",
        "DeskHelm-linux-x86_64.tar.gz": f"DeskHelm-{version}-linux-x86_64.tar.gz",
        "DeskHelm-x86_64.AppImage": f"DeskHelm-{version}-linux-x86_64.AppImage",
        "DeskHelm.apk": f"DeskHelm-{android}-android.apk",
    }


def linked(text: str) -> str:
    """The text with every download link and file name at this release."""
    version = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    kinds = {"windows-x64-setup.exe": "DeskHelm-Setup.exe", "linux-x86_64.tar.gz": "DeskHelm-linux-x86_64.tar.gz",
             "linux-x86_64.AppImage": "DeskHelm-x86_64.AppImage", "android.apk": "DeskHelm.apk"}
    current = names()
    for kind, fixed in kinds.items():
        text = text.replace(fixed, current[fixed])
        text = re.sub(r"DeskHelm-[0-9.]+-" + re.escape(kind), current[fixed], text)
    return re.sub(re.escape(RELEASES) + r"/(?:latest/download|download/v[0-9.]+)/(?=DeskHelm-)", f"{RELEASES}/download/v{version}/", text)


def main(argv: list[str]) -> int:
    if argv == ["--links"]:
        for name in DOCUMENTS:
            path = ROOT / name
            path.write_text(linked(path.read_text(encoding="utf-8")), encoding="utf-8")
        return 0
    keep = OLD_UPDATERS if argv[1:] == ["--for-old-updaters"] else ()
    if not argv or len(argv) != 1 + bool(keep):
        print(__doc__, file=sys.stderr)
        return 2
    stage = Path(argv[0])
    for fixed, versioned in names().items():
        if fixed in keep:
            shutil.copyfile(stage / fixed, stage / versioned)
        else:
            (stage / fixed).rename(stage / versioned)
    listed = sorted(path for path in stage.iterdir() if path.name != "SHA256SUMS")
    (stage / "SHA256SUMS").write_text("".join(f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}\n" for path in listed))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
