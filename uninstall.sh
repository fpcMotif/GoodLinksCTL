#!/bin/sh

set -eu

PROGRAM="GoodLinksCTL"
DEFAULT_PREFIX="${HOME}/.local"
PREFIX="${GOODLINKSCTL_PREFIX:-$DEFAULT_PREFIX}"
DRY_RUN=0
PURGE_CREDENTIALS=0

usage() {
    cat <<'EOF'
Usage: ./uninstall.sh [--prefix PATH] [--dry-run] [--purge-credentials]

Remove only GoodLinksCTL-managed files. The API token remains in macOS
Keychain unless --purge-credentials is supplied explicitly.

Options:
  --prefix PATH          Installation prefix (default: ~/.local)
  --dry-run              Print the removal plan without changing anything
  --purge-credentials    Also delete GoodLinksCTL's Keychain item
  -h, --help             Show this help
EOF
}

die() {
    printf '%s: %s\n' "$PROGRAM uninstaller" "$*" >&2
    exit 1
}

say_remove() {
    printf '%s %s\n' "$1" "$2"
}

remove_file() {
    target=$1
    if [ -e "$target" ] || [ -L "$target" ]; then
        if [ "$DRY_RUN" -eq 1 ]; then
            say_remove "Would remove" "$target"
        else
            rm -f "$target"
            say_remove "Removed" "$target"
        fi
    fi
}

while [ "$#" -gt 0 ]; do
    case "$1" in
        --prefix)
            [ "$#" -ge 2 ] || die "--prefix requires a path"
            PREFIX=$2
            shift 2
            ;;
        --dry-run)
            DRY_RUN=1
            shift
            ;;
        --purge-credentials)
            PURGE_CREDENTIALS=1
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
if [ -d "$PREFIX" ]; then
    PREFIX=$(CDPATH= cd -P "$PREFIX" && pwd)
fi
case "$PREFIX" in
    ""|/) die "refusing unsafe installation prefix: $PREFIX" ;;
esac

BIN_DIR="$PREFIX/bin"
SHARE_DIR="$PREFIX/share"
LIB_DIR="$SHARE_DIR/goodlinksctl"
MANAGED_MARKER="$LIB_DIR/.goodlinksctl-managed"
LAUNCHER_MARKER="$BIN_DIR/.goodlinksctl-lib-dir"

package_managed=0
launcher_managed=0
if [ -f "$MANAGED_MARKER" ] && [ ! -L "$MANAGED_MARKER" ]; then
    package_managed=1
fi
if [ -f "$LAUNCHER_MARKER" ] && [ ! -L "$LAUNCHER_MARKER" ]; then
    configured_library=$(sed -n '1p' "$LAUNCHER_MARKER")
    if [ "$configured_library" = "$LIB_DIR" ]; then
        launcher_managed=1
    fi
fi

if [ "$launcher_managed" -eq 1 ]; then
    remove_file "$BIN_DIR/goodlinksctl"
    remove_file "$LAUNCHER_MARKER"
    remove_file "$SHARE_DIR/zsh/site-functions/_goodlinksctl"
    remove_file "$SHARE_DIR/bash-completion/completions/goodlinksctl"
    remove_file "$SHARE_DIR/fish/vendor_completions.d/goodlinksctl.fish"
else
    for unmanaged_path in \
        "$BIN_DIR/goodlinksctl" \
        "$LAUNCHER_MARKER" \
        "$SHARE_DIR/zsh/site-functions/_goodlinksctl" \
        "$SHARE_DIR/bash-completion/completions/goodlinksctl" \
        "$SHARE_DIR/fish/vendor_completions.d/goodlinksctl.fish"; do
        if [ -e "$unmanaged_path" ] || [ -L "$unmanaged_path" ]; then
            printf '%s uninstaller: left unverified file in place: %s\n' "$PROGRAM" "$unmanaged_path" >&2
        fi
    done
fi

if [ -e "$LIB_DIR" ]; then
    if [ "$package_managed" -ne 1 ]; then
        printf '%s uninstaller: left unmanaged directory in place: %s\n' "$PROGRAM" "$LIB_DIR" >&2
    elif [ "$DRY_RUN" -eq 1 ]; then
        say_remove "Would remove" "$LIB_DIR"
    else
        rm -rf "$LIB_DIR"
        say_remove "Removed" "$LIB_DIR"
    fi
fi

if [ "$PURGE_CREDENTIALS" -eq 1 ]; then
    if [ "$DRY_RUN" -eq 1 ]; then
        printf 'Would delete Keychain service net.macstories.goodlinksctl.api-token (account default)\n'
    else
        set +e
        /usr/bin/security delete-generic-password \
            -a default \
            -s net.macstories.goodlinksctl.api-token >/dev/null 2>&1
        security_status=$?
        set -e
        case "$security_status" in
            0) printf 'Deleted GoodLinksCTL Keychain credential.\n' ;;
            44) printf 'No GoodLinksCTL Keychain credential was present.\n' ;;
            *) die "Keychain credential deletion failed (security status $security_status)" ;;
        esac
    fi
else
    printf 'Preserved GoodLinksCTL Keychain credential.\n'
fi

if [ "$DRY_RUN" -eq 0 ]; then
    rmdir "$SHARE_DIR/zsh/site-functions" 2>/dev/null || true
    rmdir "$SHARE_DIR/zsh" 2>/dev/null || true
    rmdir "$SHARE_DIR/bash-completion/completions" 2>/dev/null || true
    rmdir "$SHARE_DIR/bash-completion" 2>/dev/null || true
    rmdir "$SHARE_DIR/fish/vendor_completions.d" 2>/dev/null || true
    rmdir "$SHARE_DIR/fish" 2>/dev/null || true
fi
