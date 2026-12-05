#!/usr/bin/env bash
# SPDX-License-Identifier: LicenseRef-KLLM-Proprietary
#
# KLLM installer. Installs for the current user only (no root needed):
#
#   curl -fsSL https://raw.githubusercontent.com/MarleyS439/kllm/main/install.sh | bash
#
# Or, from a checkout:  ./install.sh [options]
#
#   --dry-run       show what would be done and change nothing
#   -y, --yes       do not ask for confirmation
#   --uninstall     remove KLLM (your chats and settings are kept)
#   --venv          if Python packages are missing, put them in a private
#                   virtual environment instead of asking for system packages
#   --prefix DIR    install under DIR instead of ~/.local
#   -h, --help      show this help
#
# This script never runs sudo. When system packages are missing it prints the
# exact command for your distribution and stops.
set -euo pipefail

KLLM_TMPDIR=""

main() {
    local REPO="MarleyS439/kllm"
    local BRANCH="${KLLM_BRANCH:-main}"
    local TARBALL_URL="${KLLM_TARBALL_URL:-https://github.com/$REPO/archive/refs/heads/$BRANCH.tar.gz}"
    local APP_ID="io.github.marleys439.kllm"
    local MARKER="# Installed by the KLLM installer"

    local dry_run=0 assume_yes=0 uninstall=0 use_venv=0
    local prefix="${KLLM_PREFIX:-$HOME/.local}"

    while [ $# -gt 0 ]; do
        case "$1" in
            --dry-run) dry_run=1 ;;
            -y|--yes) assume_yes=1 ;;
            --uninstall) uninstall=1 ;;
            --venv) use_venv=1 ;;
            --prefix)
                [ $# -ge 2 ] || die "--prefix needs a directory"
                prefix="$2"; shift ;;
            --prefix=*) prefix="${1#--prefix=}" ;;
            -h|--help) usage; return 0 ;;
            *) die "unknown option: $1 (see --help)" ;;
        esac
        shift
    done
    case "$prefix" in /*) ;; *) prefix="$PWD/$prefix" ;; esac

    local libdir="$prefix/lib/kllm"
    local bindir="$prefix/bin"
    local launcher="$bindir/kllm"
    local appsdir="$prefix/share/applications"
    local desktop="$appsdir/$APP_ID.desktop"
    local icondir="$prefix/share/icons/hicolor/scalable/apps"
    local icon="$icondir/$APP_ID.svg"
    local metainfo="$prefix/share/metainfo/$APP_ID.metainfo.xml"
    local data_home="${XDG_DATA_HOME:-$HOME/.local/share}"
    local config_home="${XDG_CONFIG_HOME:-$HOME/.config}"

    if [ "$uninstall" = 1 ]; then
        do_uninstall
        return 0
    fi

    # ---------------------------------------------------------------- source
    local src=""
    local self="${BASH_SOURCE[0]:-}"
    if [ -n "$self" ] && [ -f "$self" ]; then
        local here
        here="$(cd "$(dirname "$self")" && pwd)"
        if [ -f "$here/kllm/__init__.py" ] && [ -f "$here/main.py" ]; then
            src="$here"
        fi
    fi

    say "KLLM installer"
    if [ -n "$src" ]; then
        say "  Source:      $src (local checkout)"
    elif [ "$dry_run" = 1 ]; then
        say "  Source:      would download $TARBALL_URL"
    else
        KLLM_TMPDIR="$(mktemp -d "${TMPDIR:-/tmp}/kllm-install.XXXXXX")"
        trap 'rm -rf "$KLLM_TMPDIR"' EXIT
        say "  Downloading  $TARBALL_URL"
        download "$TARBALL_URL" "$KLLM_TMPDIR/kllm.tar.gz"
        mkdir -p "$KLLM_TMPDIR/src"
        tar -xzf "$KLLM_TMPDIR/kllm.tar.gz" -C "$KLLM_TMPDIR/src" --strip-components=1
        [ -f "$KLLM_TMPDIR/src/kllm/__init__.py" ] || die "the download does not look like KLLM"
        src="$KLLM_TMPDIR/src"
        say "  Source:      $TARBALL_URL"
    fi
    if [ -n "$src" ]; then
        local version
        version="$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$src/kllm/__init__.py")"
        say "  Version:     ${version:-unknown}"
    fi
    say "  Prefix:      $prefix"
    say ""

    # ---------------------------------------------------------- dependencies
    local python="" missing_pkgs=() missing_mods=()
    python="$(command -v python3 || true)"
    if [ -z "$python" ]; then
        missing_mods=(python3 PySide6 requests pygments)
    elif ! "$python" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' 2>/dev/null; then
        die "KLLM needs Python 3.10 or newer; found $("$python" --version 2>&1)"
    else
        local mod
        for mod in PySide6 requests pygments; do
            local probe="$mod"
            [ "$mod" = PySide6 ] && probe="PySide6.QtWidgets"
            "$python" -c "import $probe" 2>/dev/null || missing_mods+=("$mod")
        done
    fi

    local distro
    distro="$(detect_distro)"
    local pkg_cmd=""
    if [ ${#missing_mods[@]} -gt 0 ]; then
        local m
        for m in "${missing_mods[@]}"; do missing_pkgs+=("$(package_name "$distro" "$m")"); done
        pkg_cmd="$(install_command "$distro" "${missing_pkgs[@]}")"
        say "Missing: ${missing_mods[*]}"
        if [ -n "$pkg_cmd" ]; then
            say "Install them with:"
            say ""
            say "    $pkg_cmd"
            say ""
        else
            say "Install Python 3.10+, PySide6, requests and Pygments with your package manager."
        fi
        if [ -z "$python" ]; then
            [ "$dry_run" = 1 ] && { say "(dry run) The installation would stop here."; return 0; }
            die "Python 3 is required. Install it, then run this installer again."
        fi
        if [ "$use_venv" = 0 ]; then
            say "Then run this installer again. (Or rerun it with --venv to put the missing"
            say "Python packages in a private environment under $libdir/venv.)"
            [ "$dry_run" = 1 ] && { say "(dry run) The installation would stop here."; return 0; }
            return 1
        fi
        if printf '%s\n' "${missing_mods[@]}" | grep -qx PySide6; then
            say "Note: PySide6 from PyPI brings its own Qt, so KLLM may not use the Breeze"
            say "style. The system package ($(package_name "$distro" PySide6)) is recommended."
        fi
    else
        say "Dependencies: Python $("$python" -c 'import sys; print("%d.%d" % sys.version_info[:2])'), PySide6, requests and Pygments found."
    fi

    # ------------------------------------------------------------------ plan
    local venv=""
    if [ "$use_venv" = 1 ] && [ ${#missing_mods[@]} -gt 0 ]; then
        venv="$libdir/venv"
    elif [ -x "$libdir/venv/bin/python3" ]; then
        venv="$libdir/venv"  # keep a venv made by an earlier --venv install
    fi

    local legacy_desktop="$appsdir/kllm.desktop"
    if ! { [ -f "$legacy_desktop" ] && grep -q '^Name=KLLM' "$legacy_desktop" 2>/dev/null; }; then
        legacy_desktop=""
    fi

    say ""
    say "This will:"
    say "  - copy the app to          $libdir"
    [ -n "$venv" ] && [ ${#missing_mods[@]} -gt 0 ] && \
        say "  - create a private venv    $venv (pip install ${missing_mods[*]})"
    say "  - compile translations to  $libdir/kllm/locale"
    say "  - create the launcher      $launcher"
    say "  - add the menu entry       $desktop"
    say "  - add the icon             $icon"
    say "  - add AppStream metadata   $metainfo"
    [ -n "$legacy_desktop" ] && say "  - remove the old menu entry $legacy_desktop"
    say "Your chats ($data_home/kllm) and settings ($config_home/kllm) are not touched."
    if [ -f "$data_home/kllm/main.py" ]; then
        say "Note: an older copy of KLLM's code is in $data_home/kllm (main.py, core/, ui/)."
        say "It will no longer be used. It is left in place because your chats live in"
        say "the same folder; you can delete those code files yourself."
    fi
    say ""

    if [ -e "$launcher" ] && ! launcher_is_ours "$launcher"; then
        die "$launcher exists and was not created by KLLM; move it away first"
    fi

    if [ "$dry_run" = 1 ]; then
        ollama_hint
        say "(dry run) Nothing was changed."
        return 0
    fi
    confirm "Install KLLM now?" || { say "Cancelled."; return 1; }

    # --------------------------------------------------------------- install
    local stage="$libdir.new.$$"
    rm -rf "$stage"
    mkdir -p "$stage/data"
    (cd "$src" && tar --exclude='__pycache__' --exclude='*.pyc' --exclude='kllm/locale' -cf - kllm main.py LICENSE THIRD-PARTY-NOTICES.md) \
        | tar -xf - -C "$stage"
    cp "$src/data/$APP_ID.svg" "$stage/data/"
    "$python" "$src/tools/i18n.py" compile "$stage/kllm/locale" >/dev/null

    if [ -d "$libdir/venv" ]; then
        mv "$libdir/venv" "$stage/venv"
    fi
    rm -rf "$libdir"
    mkdir -p "$(dirname "$libdir")"
    mv "$stage" "$libdir"

    local run_python="$python"
    if [ -n "$venv" ]; then
        if [ ! -x "$venv/bin/python3" ]; then
            "$python" -m venv --system-site-packages "$venv" \
                || die "could not create the venv (on Debian/Ubuntu: sudo apt install python3-venv)"
        fi
        if [ ${#missing_mods[@]} -gt 0 ]; then
            local pip_pkgs=() m
            for m in "${missing_mods[@]}"; do
                case "$m" in pygments) pip_pkgs+=(Pygments) ;; *) pip_pkgs+=("$m") ;; esac
            done
            "$venv/bin/python3" -m pip install --quiet --disable-pip-version-check "${pip_pkgs[@]}"
        fi
        run_python="$venv/bin/python3"
    fi

    mkdir -p "$bindir" "$appsdir" "$icondir" "$(dirname "$metainfo")"
    cat > "$launcher" <<EOF
#!/bin/sh
$MARKER. Remove with: install.sh --uninstall
exec "$run_python" "$libdir/main.py" "\$@"
EOF
    chmod 755 "$launcher"

    sed -e "s|^Exec=.*|Exec=$launcher|" -e "/^Exec=/a TryExec=$launcher" \
        "$src/data/$APP_ID.desktop" > "$desktop"
    cp "$src/data/$APP_ID.svg" "$icon"
    cp "$src/data/$APP_ID.metainfo.xml" "$metainfo"
    [ -n "$legacy_desktop" ] && rm -f "$legacy_desktop"
    refresh_caches

    say "KLLM installed. Open it from the application menu, or run: kllm"
    case ":$PATH:" in
        *":$bindir:"*) ;;
        *) say "Note: $bindir is not in your PATH; the menu entry works anyway." ;;
    esac
    ollama_hint
}

do_uninstall() {
    say "This will remove:"
    local f
    for f in "$libdir" "$launcher" "$desktop" "$icon" "$metainfo"; do
        [ -e "$f" ] && say "  $f"
    done
    say "Your chats and settings are kept:"
    say "  $data_home/kllm"
    say "  $config_home/kllm"
    if [ -e "$launcher" ] && ! launcher_is_ours "$launcher"; then
        say "($launcher was not created by KLLM and will be left alone.)"
    fi
    if [ "$dry_run" = 1 ]; then
        say "(dry run) Nothing was changed."
        return 0
    fi
    confirm "Uninstall KLLM?" || { say "Cancelled."; return 1; }
    rm -rf "$libdir"
    if [ -e "$launcher" ] && launcher_is_ours "$launcher"; then
        rm -f "$launcher"
    fi
    rm -f "$desktop" "$icon" "$metainfo"
    refresh_caches
    say "KLLM was removed. To delete your chats and settings too, run:"
    say "  rm -r \"$data_home/kllm\" \"$config_home/kllm\""
}

# -------------------------------------------------------------------- helpers
say() { printf '%s\n' "$*"; }
die() { printf 'kllm install: %s\n' "$*" >&2; exit 1; }
usage() {
    cat <<'EOF'
KLLM installer (current user only, never runs sudo)

  curl -fsSL https://raw.githubusercontent.com/MarleyS439/kllm/main/install.sh | bash
  curl -fsSL https://raw.githubusercontent.com/MarleyS439/kllm/main/install.sh | bash -s -- [options]
  ./install.sh [options]

Options:
  --dry-run       show what would be done and change nothing
  -y, --yes       do not ask for confirmation
  --uninstall     remove KLLM (your chats and settings are kept)
  --venv          if Python packages are missing, put them in a private
                  virtual environment instead of asking for system packages
  --prefix DIR    install under DIR instead of ~/.local
  -h, --help      show this help
EOF
}

# Our launcher, or the small launcher of an older manual KLLM install.
launcher_is_ours() {
    grep -qF "$MARKER" "$1" 2>/dev/null && return 0
    [ "$(wc -c < "$1")" -lt 1024 ] && grep -q 'kllm/main\.py' "$1" 2>/dev/null
}

confirm() {
    [ "$assume_yes" = 1 ] && return 0
    local answer=""
    if [ -r /dev/tty ] && { : < /dev/tty; } 2>/dev/null; then
        printf '%s [y/N] ' "$1" > /dev/tty
        read -r answer < /dev/tty || answer=""
    else
        die "no terminal to ask for confirmation; rerun with --yes"
    fi
    case "$answer" in y|Y|yes|YES|s|S|sim|SIM) return 0 ;; *) return 1 ;; esac
}

download() {
    if command -v curl >/dev/null 2>&1; then
        curl -fsSL "$1" -o "$2"
    elif command -v wget >/dev/null 2>&1; then
        wget -qO "$2" "$1"
    else
        die "curl or wget is needed to download KLLM"
    fi
}

detect_distro() {
    local id="" like="" osr="${KLLM_OS_RELEASE:-/etc/os-release}"
    if [ -r "$osr" ]; then
        # shellcheck source=/dev/null
        id="$(. "$osr" && printf '%s' "${ID:-}")"
        # shellcheck source=/dev/null
        like="$(. "$osr" && printf '%s' "${ID_LIKE:-}")"
    fi
    case " $id $like " in
        *" arch "*|*" archlinux "*) echo arch ;;
        *" debian "*|*" ubuntu "*) echo debian ;;
        *" fedora "*|*" rhel "*|*" centos "*) echo fedora ;;
        *opensuse*|*" suse "*|*" sles "*) echo opensuse ;;
        *) echo unknown ;;
    esac
}

package_name() {
    case "$1:$2" in
        arch:python3) echo python ;;
        arch:PySide6) echo pyside6 ;;
        arch:requests) echo python-requests ;;
        arch:pygments) echo python-pygments ;;
        debian:python3) echo python3 ;;
        debian:PySide6) echo "python3-pyside6.qtwidgets" ;;
        debian:requests) echo python3-requests ;;
        debian:pygments) echo python3-pygments ;;
        fedora:python3) echo python3 ;;
        fedora:PySide6) echo python3-pyside6 ;;
        fedora:requests) echo python3-requests ;;
        fedora:pygments) echo python3-pygments ;;
        opensuse:python3) echo python3 ;;
        opensuse:PySide6) echo python3-pyside6 ;;
        opensuse:requests) echo python3-requests ;;
        opensuse:pygments) echo python3-Pygments ;;
        *) echo "$2" ;;
    esac
}

install_command() {
    local distro="$1"; shift
    case "$distro" in
        arch) echo "sudo pacman -S --needed $*" ;;
        debian) echo "sudo apt install $*" ;;
        fedora) echo "sudo dnf install $*" ;;
        opensuse) echo "sudo zypper install $*" ;;
        *) echo "" ;;
    esac
}

refresh_caches() {
    command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database -q "$appsdir" 2>/dev/null || true
    command -v gtk-update-icon-cache >/dev/null 2>&1 && gtk-update-icon-cache -q -t "$prefix/share/icons/hicolor" 2>/dev/null || true
    command -v kbuildsycoca6 >/dev/null 2>&1 && kbuildsycoca6 >/dev/null 2>&1 || true
}

ollama_hint() {
    if command -v ollama >/dev/null 2>&1 \
        || { command -v curl >/dev/null 2>&1 && curl -fs -m 2 http://127.0.0.1:11434/api/tags >/dev/null 2>&1; }; then
        return 0
    fi
    say ""
    say "KLLM talks to a local model server: Ollama (recommended) or a llamafile."
    say "Ollama was not found. To install it:"
    case "$(detect_distro)" in
        arch) say "    sudo pacman -S ollama && sudo systemctl enable --now ollama" ;;
        *) say "    see https://ollama.com/download" ;;
    esac
    say "Then download a model, for example:  ollama pull qwen2.5:3b-instruct"
    say "Llamafiles: https://github.com/Mozilla-Ocho/llamafile (KLLM finds *.llamafile in your home and Downloads folders)."
}

main "$@"
