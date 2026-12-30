#!/bin/bash
# Build the AppImage from a tag: build-appimage.sh TAG MANAGER OUTPUT.AppImage
# MANAGER is the deskhelm-desktop program from build-linux-desktop.sh. Needs podman, uv and curl.
# The AppImage carries the whole release with its own Python, so it installs without a network (ADR 0084).
set -euo pipefail
tag=$1 manager=$(realpath "$2") output=$(realpath -m "$3")
root=$(cd "$(dirname "$0")/.." && pwd)
cache=${XDG_CACHE_HOME:-$HOME/.cache}/deskhelm-appimage
python=cpython-3.13.18+20261215-x86_64-unknown-linux-gnu-install_only_stripped.tar.gz
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
mkdir -p "$cache"

fetch() { # URL SHA256 NAME
  if ! echo "$2  $cache/$3" | sha256sum --check --status 2>/dev/null; then
    curl -fsSL --retry 3 "$1" -o "$cache/$3.new"
    echo "$2  $cache/$3.new" | sha256sum --check --status || { echo "unexpected content: $3" >&2; exit 1; }
    mv "$cache/$3.new" "$cache/$3"
  fi
}
fetch "https://github.com/astral-sh/python-build-standalone/releases/download/20261215/$python" \
  ff74eb4cbfedf13968cb04545b4626bbcd1c05bf976f7dbaa625cb5143ef44b7 python.tar.gz
fetch https://github.com/AppImage/type2-runtime/releases/download/continuous/runtime-x86_64 \
  617aa77314d57c8b8e4fae9c3f0b35af7b30d5529cb69e98f64f92510ed98a46 runtime-x86_64

app=$work/AppDir release=$work/AppDir/release
mkdir -p "$app" "$release"
git -C "$root" archive "$tag" | tar -x -C "$release"
(cd "$root" && uv run --no-project python tools/release-installer.py "$tag") > "$app/install.sh"
sed -n "s/^release_commit='\(.*\)'$/\1/p" "$app/install.sh" > "$release/.deskhelm-release"

# The interpreter takes the place of a virtual environment, so nothing in it names a build path.
mkdir "$release/.venv"
tar -xzf "$cache/python.tar.gz" -C "$release/.venv" --strip-components=1
rm -rf "$release"/.venv/{include,share} "$release"/.venv/lib/{tcl*,tk*,itcl*,thread*,libtcl*,libtk*,pkgconfig} \
  "$release"/.venv/lib/python3.13/{ensurepip,idlelib,tkinter,turtledemo,test,lib-dynload/_tkinter*}
find "$release/.venv/bin" -mindepth 1 ! -name 'python*' -delete
rm -f "$release"/.venv/bin/*-config
site=$release/.venv/lib/python3.13/site-packages
rm -rf "$site"/pip*
(cd "$release" && uv export --quiet --locked --no-dev --no-emit-project --extra pairing --extra images -o "$work/requirements.txt")
uv pip install --quiet --target "$site" --python-version 3.13 --python-platform x86_64-manylinux_2_28 \
  --only-binary :all: --require-hashes -r "$work/requirements.txt"
printf '%s\n' bridge adapters/acp adapters/claude adapters/codex voice | sed 's#^#../../../../#' > "$site/deskhelm.pth"
version=${tag#v}
mkdir "$site/deskhelm-$version.dist-info"
printf 'Metadata-Version: 2.1\nName: deskhelm\nVersion: %s\n' "$version" > "$site/deskhelm-$version.dist-info/METADATA"
cat > "$release/.venv/bin/deskhelm" <<'S'
#!/bin/sh
exec "$(dirname "$(readlink -f "$0")")/python3" -m deskhelm_cli "$@"
S
chmod 755 "$release/.venv/bin/deskhelm"

install -m 755 "$manager" "$app/deskhelm-desktop"
install -m 755 "$release/packaging/linux/AppRun" "$app/AppRun"
install -m 644 "$release/packaging/linux/io.github.cuihuir.deskhelm.desktop" "$app/"
install -m 644 "$release/bridge/deskhelm_web/assets/icon.svg" "$app/io.github.cuihuir.deskhelm.svg"
ln -s io.github.cuihuir.deskhelm.svg "$app/.DirIcon"
python3 "$root/tools/build-windows-installer.py" --licenses-only "$release" "$app/licenses"

podman run --rm --security-opt label=disable -v "$work:/work" docker.io/library/debian:12 sh -ec '
  apt-get -qq update; apt-get -qq install -y squashfs-tools
  /work/AppDir/release/.venv/bin/python3 -m compileall -q /work/AppDir/release/bridge /work/AppDir/release/adapters /work/AppDir/release/.venv/lib || true
  mksquashfs /work/AppDir /work/image -root-owned -noappend -comp zstd -Xcompression-level 19 -quiet -no-progress' > "$work/log" 2>&1 ||
  { tail -20 "$work/log" >&2; exit 1; }
cat "$cache/runtime-x86_64" "$work/image" > "$output"
chmod 755 "$output"
sha256sum "$output"
