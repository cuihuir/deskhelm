"""Build the per-user Windows installer from committed sources (ADR 0079)."""

import argparse
import hashlib
import io
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
import tomllib
import zipfile

PYTHON_ZIP = "python-3.13.15-embed-amd64.zip"
PYTHON_SHA256 = "d1f04d990aee1253d8569e8e5104e30fa9f5fa830899f14843448872d936a2cf"
COMMANDS = {"deskhelm-desktop.exe": ".", "deskhelm-codex.exe": "./cmd/deskhelm-codex", "deskhelm-cert.exe": "./cmd/deskhelm-cert",
            "deskhelm-tunnel.exe": "./cmd/deskhelm-tunnel"}
# Linux terminal, voice and dashboard parts have no use on Windows.
LEFT_OUT = {"deskhelm_acp_adapter", "deskhelm_claude_adapter", "deskhelm_dashboard", "deskhelm_voice", "deskhelm_voice_host"}


def build_go(source: Path, output: Path) -> None:
    for name, package in COMMANDS.items():
        window = name == "deskhelm-desktop.exe"
        env = {**os.environ, "GOOS": "windows", "GOARCH": "amd64", "CGO_ENABLED": "1" if window else "0"}
        if window:
            env["CC"] = "x86_64-w64-mingw32-gcc"
        flags = "-s -w" + (" -H=windowsgui" if window else "")
        subprocess.run(["go", "build", "-trimpath", "-ldflags", flags, "-o", str(output / name), package],
                       cwd=source / "desktop", env=env, check=True)


def copy_licenses(source: Path, target: Path, system: str = "windows") -> None:
    """Every Go module that the programs link, and Python's own notice."""
    target.mkdir()
    shutil.copy(source / "LICENSE", target / "DeskHelm.txt")
    shutil.copy(source / "THIRD_PARTY_NOTICES.md", target / "third-party-notices.txt")
    env = {**os.environ, "GOOS": system, "GOARCH": "amd64", "CGO_ENABLED": "1"}
    listed = subprocess.check_output(
        ["go", "list", "-deps", "-f", "{{with .Module}}{{if not .Main}}{{.Path}}\t{{.Dir}}{{end}}{{end}}", *COMMANDS.values()],
        cwd=source / "desktop", env=env, text=True)
    for line in sorted(set(filter(None, listed.splitlines()))):
        module, _, directory = line.partition("\t")
        found = [path for path in sorted(Path(directory).iterdir())
                 if path.is_file() and path.name.upper().startswith(("LICENSE", "LICENCE", "COPYING", "NOTICE"))]
        if not found:
            raise SystemExit(f"no license file in {module}")
        text = "\n\n".join(path.read_text(encoding="utf-8", errors="replace") for path in found)
        (target / (module.replace("/", "_") + ".txt")).write_text(text, encoding="utf-8")
    root = Path(subprocess.check_output(["go", "env", "GOROOT"], text=True).strip())
    license_file = next((path for path in (root / "LICENSE", Path("/usr/share/licenses/golang/LICENSE")) if path.is_file()), None)
    if license_file is None:
        raise SystemExit("the Go license was not found")
    shutil.copy(license_file, target / "Go.txt")


def main() -> None:
    if sys.argv[1:2] == ["--licenses-only"]:
        copy_licenses(Path(sys.argv[2]), Path(sys.argv[3]), "linux")
        return
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="installer to write, for example DeskHelm-Setup.exe")
    parser.add_argument("--revision", default="HEAD", help="commit or tag to build")
    parser.add_argument("--python", type=Path, required=True, help=f"{PYTHON_ZIP} from python.org")
    parser.add_argument("--makensis", default="makensis")
    args = parser.parse_args()
    runtime = args.python.read_bytes()
    if hashlib.sha256(runtime).hexdigest() != PYTHON_SHA256:
        parser.error(f"{args.python} is not the pinned {PYTHON_ZIP}")
    archive = subprocess.check_output(["git", "archive", args.revision])
    with TemporaryDirectory() as name:
        source, stage = Path(name) / "source", Path(name) / "stage"
        files = stage / "files"
        files.mkdir(parents=True)
        with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
            tar.extractall(source, filter="data")
        project = tomllib.loads((source / "pyproject.toml").read_text())
        version = project["project"]["version"]
        build_go(source, files)
        copy_licenses(source, files / "licenses")
        with zipfile.ZipFile(io.BytesIO(runtime)) as bundle:
            bundle.extractall(files / "python")
        # The listed paths replace PYTHONPATH, the registry and the working directory.
        (files / "python" / "python313._pth").write_text("python313.zip\n.\n..\\app\n", encoding="ascii")
        packages = project["tool"]["setuptools"]["package-dir"]
        for package, directory in packages.items():
            if package not in LEFT_OUT:
                shutil.copytree(source / directory, files / "app" / package)
        # What importlib.metadata reads the product version from.
        info = files / "app" / f"deskhelm-{version}.dist-info"
        info.mkdir()
        (info / "METADATA").write_text(f"Metadata-Version: 2.1\nName: deskhelm\nVersion: {version}\n", encoding="ascii")
        subprocess.run(["magick", "-background", "none", "-density", "768", str(source / "bridge/deskhelm_web/assets/icon.svg"),
                        "-define", "icon:auto-resize=256,64,48,32,16", str(stage / "deskhelm.ico")], check=True)
        size = sum(path.stat().st_size for path in files.rglob("*") if path.is_file()) // 1024
        output = args.output.resolve()
        subprocess.run([args.makensis, "-V2", "-WX", "-INPUTCHARSET", "UTF8", f"-DVERSION={version}", f"-DSTAGE={stage}",
                        f"-DOUTPUT={output}", f"-DSIZE_KB={size}", str(source / "packaging/windows/deskhelm.nsi")], check=True)
    print(f"{hashlib.sha256(output.read_bytes()).hexdigest()}  {output.name}", file=sys.stdout)


if __name__ == "__main__":
    main()
