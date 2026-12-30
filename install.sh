#!/usr/bin/env bash

set -euo pipefail

# The release workflow sets these in the uploaded copy.
release_tag=''
release_commit=''

fail() {
  printf 'deskhelm installer: %s\n' "$*" >&2
  exit 1
}

download() {
  curl --proto '=https' --proto-redir '=https' --fail --silent --show-error \
    --location --retry 2 --connect-timeout 15 --max-time 180 "$1" --output "$2"
}

check_command_path() {
  if [[ -e "$command_path" || -L "$command_path" ]]; then
    [[ -L "$command_path" && $(readlink -- "$command_path") == "$launcher" ]] ||
      fail "$command_path is already in use. Move it aside to install DeskHelm here."
  fi
}

sync_project() {
  local uv_command
  if command -v uv >/dev/null 2>&1; then
    uv_command=$(command -v uv)
  else
    uv_command="$data_dir/bin/uv"
    if [[ ! -x "$uv_command" ]]; then
      download https://astral.sh/uv/0.12.5/install.sh "$scratch/install-uv.sh"
      UV_UNMANAGED_INSTALL="$data_dir/bin" sh "$scratch/install-uv.sh"
    fi
  fi

  env -u VIRTUAL_ENV UV_PROJECT_ENVIRONMENT="$source_dir/.venv" \
    "$uv_command" sync --project "$source_dir" --locked --no-dev --extra pairing --extra images "$@"
}

check_source() {
  [[ -f "$source_dir/pyproject.toml" && -f "$source_dir/uv.lock" &&
     -x "$source_dir/tools/deskhelm-user-launcher" && -f "$source_dir/tools/run-with-pty.py" ]] ||
    fail "DeskHelm source files are missing in $source_dir."
}

install_release() {
  local previous_target=
  local next_target="releases/$release_tag"
  local archive_url="https://codeload.github.com/cuihuir/deskhelm/tar.gz/$release_commit"
  local current="$data_dir/current"
  source_dir="$data_dir/releases/$release_tag"
  launcher="$current/tools/deskhelm-user-launcher"
  check_command_path

  if [[ -e "$current" || -L "$current" ]]; then
    [[ -L "$current" ]] || fail "$current is already in use."
    previous_target=$(readlink -- "$current")
    [[ "$previous_target" =~ ^releases/v[0-9]+\.[0-9]+\.[0-9]+$ ]] ||
      fail "$current does not point to a DeskHelm release."
  fi

  if [[ -e "$source_dir" || -L "$source_dir" ]]; then
    [[ -d "$source_dir" && ! -L "$source_dir" && -f "$source_dir/.deskhelm-release" &&
       ! -L "$source_dir/.deskhelm-release" && $(<"$source_dir/.deskhelm-release") == "$release_commit" ]] ||
      fail "$source_dir is already in use."
    if [[ ! -f "$source_dir/.deskhelm-ready" ]]; then
      rm -rf -- "$source_dir"
    fi
  fi

  if [[ ! -d "$source_dir" ]]; then
    mkdir -p -- "$scratch/source" "$data_dir/releases"
    if [[ -n "${DESKHELM_BUNDLE-}" ]]; then
      # An AppImage brings this release complete with its Python.
      [[ $(<"$DESKHELM_BUNDLE/.deskhelm-release") == "$release_commit" ]] || fail "The bundled release is not $release_tag."
      cp -R --no-preserve=ownership -- "$DESKHELM_BUNDLE/." "$scratch/source/"
      chmod -R u+w -- "$scratch/source"
    else
      download "$archive_url" "$scratch/release.tar.gz"
      tar --extract --gzip --file "$scratch/release.tar.gz" \
        --directory "$scratch/source" --strip-components=1 --no-same-owner --no-same-permissions
      printf '%s\n' "$release_commit" > "$scratch/source/.deskhelm-release"
    fi
    # The editable install and venv both embed absolute paths.
    mv -T --no-clobber -- "$scratch/source" "$source_dir"
    [[ ! -e "$scratch/source" ]] || fail "$source_dir is already in use."
    check_source
    [[ -n "${DESKHELM_BUNDLE-}" ]] || sync_project
  fi

  local installed_version
  installed_version=$("$source_dir/.venv/bin/python" -I -c \
    'from importlib.metadata import version; print(version("deskhelm"))')
  [[ "$installed_version" == "${release_tag#v}" ]] ||
    fail "The downloaded source reports version $installed_version for $release_tag."
  "$source_dir/tools/deskhelm-user-launcher" --help >/dev/null
  touch -- "$source_dir/.deskhelm-ready"

  check_command_path
  if [[ -z "$previous_target" ]]; then
    ln -sT -- "$next_target" "$current"
  elif [[ ! -L "$current" || $(readlink -- "$current") != "$previous_target" ]]; then
    fail "$current changed during installation. Run the installer again."
  elif [[ "$previous_target" != "$next_target" ]]; then
    ln -s -- "$next_target" "$scratch/current"
    mv -Tf -- "$scratch/current" "$current"
  fi
}

main() {
  if [[ ${1-} == --help || ${1-} == -h ]]; then
    printf 'Install DeskHelm for the current Linux user.\n'
    printf 'Run the installer from a checked-out source tree or use the GitHub release asset.\n'
    return
  fi
  [[ $# == 0 ]] || fail "Unexpected argument. Run the installer with --help."
  [[ $(uname -s) == Linux ]] || fail "This installer requires Linux."
  [[ ${HOME-} == /* ]] || fail "Set HOME to an absolute path."
  if [[ -n "$release_tag" || -n "$release_commit" ]]; then
    [[ "$release_tag" =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]] || fail "Invalid release tag."
    [[ "$release_commit" =~ ^[0-9a-f]{40}$ ]] || fail "Invalid release commit."
  elif [[ ! -f ${BASH_SOURCE[0]-} ]]; then
    fail "Use the install.sh asset from a published DeskHelm release."
  fi

  local data_home=${XDG_DATA_HOME-}
  [[ "$data_home" == /* ]] || data_home="$HOME/.local/share"
  data_dir="$data_home/deskhelm"
  local bin_dir="$HOME/.local/bin"
  command_path="$bin_dir/deskhelm"
  mkdir -p -- "$data_dir" "$bin_dir"
  data_dir=$(cd -- "$data_dir" && pwd -P)
  exec 9>>"$data_dir/.install.lock"
  flock 9
  scratch=$(mktemp -d -- "$data_dir/.install.XXXXXXXX")
  trap 'rm -rf -- "$scratch"' EXIT
  trap 'exit 130' INT
  trap 'exit 143' TERM

  if [[ -n "$release_tag" ]]; then
    install_release
  else
    source_dir=$(dirname -- "$(readlink -f -- "${BASH_SOURCE[0]}")")
    launcher="$source_dir/tools/deskhelm-user-launcher"
    check_command_path
    check_source
    sync_project --inexact
    "$launcher" --help >/dev/null
  fi

  check_command_path
  if [[ ! -L "$command_path" ]]; then
    ln -sT -- "$launcher" "$command_path"
  fi
  printf 'Installed DeskHelm at %s\n' "$command_path"
  local user_shell=${SHELL-}
  user_shell=${user_shell##*/}
  if [[ -n "${DESKHELM_NO_SHELL_INIT-}" ]]; then
    printf 'Shell integration skipped. Enable it with "%s" shell-init --install bash (or zsh).\n' "$command_path"
  elif [[ "$user_shell" == bash || "$user_shell" == zsh ]]; then
    # An installation without the integration still works; only plain codex stays unjoined.
    "$command_path" shell-init --install "$user_shell" </dev/null ||
      printf 'Enable the integration later with "%s" shell-init --install %s.\n' "$command_path" "$user_shell"
  else
    printf 'Start Codex with "%s" codex. Bash and Zsh can also join a plain codex.\n' "$command_path"
  fi
  printf 'Then run codex in a project, and deskhelm to connect your phone or browser.\n'
}

main "$@"
