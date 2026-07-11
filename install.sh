#!/bin/sh

set -eu

PROGRAM="GoodLinksCTL"
DEFAULT_PREFIX="${HOME}/.local"
PREFIX="${GOODLINKSCTL_PREFIX:-$DEFAULT_PREFIX}"
INSTALL_COMPLETIONS=1
STAGE_DIR=""
BACKUP_DIR=""
LIB_DIR=""
BIN_DIR=""
LAUNCHER_MARKER=""
ZSH_COMPLETION=""
BASH_COMPLETION=""
FISH_COMPLETION=""
INSTALL_STARTED=0
COMMITTED=0
LIB_WRITTEN=0
LAUNCHER_WRITTEN=0
MARKER_WRITTEN=0
ZSH_WRITTEN=0
BASH_WRITTEN=0
FISH_WRITTEN=0

usage() {
    cat <<'EOF'
Usage: ./install.sh [--prefix PATH] [--no-completions]

Install GoodLinksCTL without modifying its Keychain credential.

Options:
  --prefix PATH      Installation prefix (default: ~/.local)
  --no-completions   Skip zsh, bash, and fish completion snapshots
  -h, --help         Show this help
EOF
}

die() {
    printf '%s: %s\n' "$PROGRAM installer" "$*" >&2
    exit 1
}

cleanup() {
    cleanup_status=$?
    trap - 0
    if [ "$INSTALL_STARTED" -eq 1 ] && [ "$COMMITTED" -ne 1 ]; then
        if [ -n "$BACKUP_DIR" ] && [ -e "$BACKUP_DIR/library" ]; then
            rm -rf "$LIB_DIR"
            mv "$BACKUP_DIR/library" "$LIB_DIR"
        elif [ "$LIB_WRITTEN" -eq 1 ]; then
            rm -rf "$LIB_DIR"
        fi
        for backup_name in launcher marker zsh bash fish; do
            case "$backup_name" in
                launcher) target=$BIN_DIR/goodlinksctl; written=$LAUNCHER_WRITTEN ;;
                marker) target=$LAUNCHER_MARKER; written=$MARKER_WRITTEN ;;
                zsh) target=$ZSH_COMPLETION; written=$ZSH_WRITTEN ;;
                bash) target=$BASH_COMPLETION; written=$BASH_WRITTEN ;;
                fish) target=$FISH_COMPLETION; written=$FISH_WRITTEN ;;
            esac
            if [ -n "$BACKUP_DIR" ] && [ -e "$BACKUP_DIR/$backup_name" ]; then
                rm -f "$target"
                mkdir -p "$(dirname "$target")"
                mv "$BACKUP_DIR/$backup_name" "$target"
            elif [ "$written" -eq 1 ]; then
                rm -f "$target"
            fi
        done
        printf '%s installer: rolled back incomplete installation.\n' "$PROGRAM" >&2
    fi
    if [ -n "$STAGE_DIR" ] && [ -e "$STAGE_DIR" ]; then
        rm -rf "$STAGE_DIR"
    fi
    if [ -n "$BACKUP_DIR" ] && [ -e "$BACKUP_DIR" ]; then
        rm -rf "$BACKUP_DIR"
    fi
    exit "$cleanup_status"
}

trap cleanup 0
trap 'exit 130' 1 2 3 15

while [ "$#" -gt 0 ]; do
    case "$1" in
        --prefix)
            [ "$#" -ge 2 ] || die "--prefix requires a path"
            PREFIX=$2
            shift 2
            ;;
        --no-completions)
            INSTALL_COMPLETIONS=0
            shift
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        *)
            die "unknown option: $1"
            ;;
    esac
done

case "$PREFIX" in
    ""|/|.) die "refusing unsafe installation prefix: $PREFIX" ;;
esac

mkdir -p "$PREFIX"
PREFIX=$(CDPATH= cd -P "$PREFIX" && pwd)
case "$PREFIX" in
    ""|/) die "refusing unsafe installation prefix: $PREFIX" ;;
esac

SCRIPT_DIR=$(CDPATH= cd -P "$(dirname "$0")" && pwd)
PYTHON=${PYTHON:-python3}
command -v "$PYTHON" >/dev/null 2>&1 || die "python3 is required"
"$PYTHON" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)' \
    || die "Python 3.11 or later is required"

SOURCE_PACKAGE="$SCRIPT_DIR/src/goodlinksctl"
SOURCE_LAUNCHER="$SCRIPT_DIR/bin/goodlinksctl"
SOURCE_COMPLETIONS="$SCRIPT_DIR/completions"
[ -f "$SOURCE_PACKAGE/__init__.py" ] || die "source package is missing"
[ -f "$SOURCE_LAUNCHER" ] || die "launcher is missing"
[ -f "$SCRIPT_DIR/VERSION" ] || die "VERSION is missing"
SOURCE_VERSION=$(sed -n '1p' "$SCRIPT_DIR/VERSION")
[ -n "$SOURCE_VERSION" ] || die "VERSION is missing or empty"
if [ "$INSTALL_COMPLETIONS" -eq 1 ]; then
    for completion in _goodlinksctl goodlinksctl.bash goodlinksctl.fish; do
        [ -f "$SOURCE_COMPLETIONS/$completion" ] || die "completion snapshot is missing: $completion"
    done
fi

BIN_DIR="$PREFIX/bin"
SHARE_DIR="$PREFIX/share"
LIB_DIR="$SHARE_DIR/goodlinksctl"
MANAGED_MARKER="$LIB_DIR/.goodlinksctl-managed"
LAUNCHER_MARKER="$BIN_DIR/.goodlinksctl-lib-dir"
ZSH_COMPLETION="$SHARE_DIR/zsh/site-functions/_goodlinksctl"
BASH_COMPLETION="$SHARE_DIR/bash-completion/completions/goodlinksctl"
FISH_COMPLETION="$SHARE_DIR/fish/vendor_completions.d/goodlinksctl.fish"

if [ -e "$LIB_DIR" ] && [ ! -f "$MANAGED_MARKER" ]; then
    die "refusing to replace unmanaged directory: $LIB_DIR"
fi

launcher_managed=0
if [ -e "$LAUNCHER_MARKER" ] || [ -L "$LAUNCHER_MARKER" ]; then
    [ -f "$LAUNCHER_MARKER" ] && [ ! -L "$LAUNCHER_MARKER" ] \
        || die "refusing to replace unmanaged launcher marker: $LAUNCHER_MARKER"
    configured_library=$(sed -n '1p' "$LAUNCHER_MARKER")
    [ "$configured_library" = "$LIB_DIR" ] \
        || die "refusing to replace unmanaged launcher marker: $LAUNCHER_MARKER"
    launcher_managed=1
fi
if [ -e "$BIN_DIR/goodlinksctl" ] || [ -L "$BIN_DIR/goodlinksctl" ]; then
    [ "$launcher_managed" -eq 1 ] \
        || die "refusing to replace unmanaged launcher: $BIN_DIR/goodlinksctl"
    [ -f "$BIN_DIR/goodlinksctl" ] && [ ! -L "$BIN_DIR/goodlinksctl" ] \
        || die "refusing to replace unsafe launcher: $BIN_DIR/goodlinksctl"
fi
if [ "$INSTALL_COMPLETIONS" -eq 1 ]; then
    for target in "$ZSH_COMPLETION" "$BASH_COMPLETION" "$FISH_COMPLETION"; do
        if [ -e "$target" ] || [ -L "$target" ]; then
            [ "$launcher_managed" -eq 1 ] \
                || die "refusing to replace unmanaged completion: $target"
            [ -f "$target" ] && [ ! -L "$target" ] \
                || die "refusing to replace unsafe completion: $target"
        fi
    done
fi

mkdir -p "$BIN_DIR" "$SHARE_DIR"
STAGE_DIR="$SHARE_DIR/.goodlinksctl-stage.$$"
BACKUP_DIR="$SHARE_DIR/.goodlinksctl-backup.$$"
rm -rf "$STAGE_DIR" "$BACKUP_DIR"
mkdir -p "$STAGE_DIR" "$BACKUP_DIR"
cp -R "$SOURCE_PACKAGE" "$STAGE_DIR/goodlinksctl"
find "$STAGE_DIR" -type d -name __pycache__ -prune -exec rm -rf '{}' '+'
find "$STAGE_DIR" -type f -name '*.pyc' -delete
printf 'GoodLinksCTL managed installation\n' > "$STAGE_DIR/.goodlinksctl-managed"

INSTALL_STARTED=1
if [ -e "$LIB_DIR" ]; then
    mv "$LIB_DIR" "$BACKUP_DIR/library"
fi
if [ -e "$BIN_DIR/goodlinksctl" ]; then
    mv "$BIN_DIR/goodlinksctl" "$BACKUP_DIR/launcher"
fi
if [ -e "$LAUNCHER_MARKER" ]; then
    mv "$LAUNCHER_MARKER" "$BACKUP_DIR/marker"
fi
if [ "$INSTALL_COMPLETIONS" -eq 1 ]; then
    [ ! -e "$ZSH_COMPLETION" ] || mv "$ZSH_COMPLETION" "$BACKUP_DIR/zsh"
    [ ! -e "$BASH_COMPLETION" ] || mv "$BASH_COMPLETION" "$BACKUP_DIR/bash"
    [ ! -e "$FISH_COMPLETION" ] || mv "$FISH_COMPLETION" "$BACKUP_DIR/fish"
fi

LIB_WRITTEN=1
mv "$STAGE_DIR" "$LIB_DIR" || die "could not install package at $LIB_DIR"
LAUNCHER_WRITTEN=1
install -m 755 "$SOURCE_LAUNCHER" "$BIN_DIR/goodlinksctl"
MARKER_WRITTEN=1
printf '%s\n' "$LIB_DIR" > "$LAUNCHER_MARKER"
chmod 600 "$LAUNCHER_MARKER"

if [ "$INSTALL_COMPLETIONS" -eq 1 ]; then
    mkdir -p \
        "$SHARE_DIR/zsh/site-functions" \
        "$SHARE_DIR/bash-completion/completions" \
        "$SHARE_DIR/fish/vendor_completions.d"
    ZSH_WRITTEN=1
    install -m 644 "$SOURCE_COMPLETIONS/_goodlinksctl" "$ZSH_COMPLETION"
    BASH_WRITTEN=1
    install -m 644 "$SOURCE_COMPLETIONS/goodlinksctl.bash" "$BASH_COMPLETION"
    FISH_WRITTEN=1
    install -m 644 "$SOURCE_COMPLETIONS/goodlinksctl.fish" "$FISH_COMPLETION"
fi

INSTALLED_VERSION=$(GOODLINKSCTL_LIB_DIR="$LIB_DIR" "$BIN_DIR/goodlinksctl" version) \
    || die "installed launcher verification failed"
[ "$INSTALLED_VERSION" = "GoodLinksCTL $SOURCE_VERSION" ] \
    || die "installed version mismatch: expected GoodLinksCTL $SOURCE_VERSION"
COMMITTED=1
rm -rf "$BACKUP_DIR"
BACKUP_DIR=""
STAGE_DIR=""
printf 'Installed %s at %s\n' "$INSTALLED_VERSION" "$BIN_DIR/goodlinksctl"
if [ "$INSTALL_COMPLETIONS" -eq 1 ]; then
    printf 'Installed zsh, bash, and fish completions under %s\n' "$SHARE_DIR"
fi
case ":${PATH}:" in
    *":$BIN_DIR:"*) ;;
    *) printf 'Add %s to PATH to run goodlinksctl directly.\n' "$BIN_DIR" ;;
esac
