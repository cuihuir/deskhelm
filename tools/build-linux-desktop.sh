#!/bin/sh
# Build the Linux desktop manager on an old glibc: build-linux-desktop.sh REVISION OUTPUT.tar.gz
# Needs podman and Go. The same sources make the Windows program.
set -eu
revision=$1 output=$(realpath -m "$2")
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
mkdir "$work/source" "$work/DeskHelm"
git archive "$revision" | tar -x -C "$work/source"
(cd "$work/source/desktop" && go mod download)
podman run --rm --security-opt label=disable -v "$work/source/desktop:/src:ro" -v "$work/DeskHelm:/out" \
    -v "$(go env GOROOT):/go-root:ro" -v "$(go env GOMODCACHE):/mod:ro" -w /src docker.io/library/debian:12 sh -ec '
    apt-get -qq update
    apt-get -qq install -y gcc libc6-dev libgl1-mesa-dev xorg-dev libwayland-dev libxkbcommon-dev
    GOROOT=/go-root GOMODCACHE=/mod GOPROXY=off GOCACHE=/tmp/cache GOTOOLCHAIN=local \
        /go-root/bin/go build -buildvcs=false -trimpath -ldflags "-s -w" -o /out/deskhelm-desktop .' > "$work/log" 2>&1 ||
    { tail -20 "$work/log" >&2; exit 1; }
python3 "$(dirname "$0")/build-windows-installer.py" --licenses-only "$work/source" "$work/DeskHelm/licenses"
tar -C "$work" --owner=0 --group=0 --sort=name -czf "$output" DeskHelm
sha256sum "$output"
