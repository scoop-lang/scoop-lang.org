#!/bin/sh
# Bootstrap scoop-install, then pass toolchain installation options unchanged.
set -eu

scoop_error() { printf 'Error: %s\n' "$*" >&2; exit 1; }

scoop_quote() {
    printf "'"
    printf '%s' "$1" | sed "s/'/'\\\\''/g"
    printf "'"
}

scoop_add_path() {
    mkdir -p "$(dirname "$1")"
    if [ ! -f "$1" ] || ! grep -Fqx "$2" "$1"; then
        printf '\n# Scoop programming language\n%s\n' "$2" >> "$1"
        printf 'Updated %s\n' "$1"
    fi
}

# Read the schema 1 records emitted by scoop-install's installer_manifest.py.
scoop_installer_info() {
    LC_ALL=C awk -F '[[:space:]]*=[[:space:]]*' -v host="$scoop_host" '
        BEGIN { wanted = "[installers.\"" host "\"]" }
        { sub(/#.*/, ""); sub(/^[[:space:]]+/, ""); sub(/[[:space:]]+$/, "") }
        /^\[/ { section = $0; if (section == wanted) found++; next }
        (section == "" && $1 ~ /^(schema|version)$/) ||
        (section == wanted && $1 ~ /^(path|size|sha256)$/) {
            if (NF != 2 || $1 in field) bad = 1
            field[$1] = $2
        }
        END {
            v = field["version"]
            sha = field["sha256"]
            if (bad || found != 1 || field["schema"] !~ /^1$/ ||
                v !~ /^"[0-9]+\.[0-9]+\.[0-9]+([+-][0-9A-Za-z.+-]+)?"$/ ||
                field["size"] !~ /^[1-9][0-9]*$/ || length(sha) != 66 ||
                sha !~ /^"[[:xdigit:]]+"$/) exit 1
            v = substr(v, 2, length(v) - 2)
            path = v "/scoop-install-" host
            if (field["path"] != "\"" path "\"") exit 1
            print v, path, field["size"], tolower(substr(sha, 2, 64))
        }
    ' "$1"
}

scoop_sha256() {
    if command -v sha256sum >/dev/null 2>&1; then
        sha256sum
    elif command -v shasum >/dev/null 2>&1; then
        shasum -a 256
    else
        scoop_error 'sha256sum or shasum is required'
    fi
}

scoop_install() {
    scoop_install_root=${SCOOP_HOME:-${HOME:?HOME must be set}/.scoop}
    scoop_server=${SCOOP_DIST_SERVER:-https://release.scoop-lang.org}
    scoop_option=
    for scoop_arg do
        case "$scoop_option" in
            --home) scoop_install_root=$scoop_arg; scoop_option=; continue ;;
            --dist-server) scoop_server=$scoop_arg; scoop_option=; continue ;;
        esac
        case "$scoop_arg" in
            --home|--dist-server) scoop_option=$scoop_arg ;;
            --home=*) scoop_install_root=${scoop_arg#--home=} ;;
            --dist-server=*) scoop_server=${scoop_arg#--dist-server=} ;;
            -h|--help)
                printf '%s\n' \
                    'Usage: sh install.sh [VERSION] [--target TARGET] [--component NAME[,NAME...]] [--skip-docs] [--home DIR] [--dist-server URL]' \
                    'Bootstrap scoop-install and install a toolchain (latest and the native target by default).' \
                    'All arguments are passed to: scoop-install toolchain install' \
                    'Set SCOOP_NO_MODIFY_PATH=1 to leave shell configuration unchanged.'
                return 0
                ;;
        esac
    done
    [ -z "$scoop_option" ] || scoop_error "$scoop_option requires a value"
    [ -n "$scoop_install_root" ] || scoop_error '--home requires a directory'
    [ -n "$scoop_server" ] || scoop_error '--dist-server requires a URL'
    for scoop_command in curl mktemp; do
        command -v "$scoop_command" >/dev/null 2>&1 || scoop_error "$scoop_command is required"
    done
    scoop_system=$(uname -s)
    scoop_machine=$(uname -m)
    case "$scoop_system/$scoop_machine" in
        Darwin/arm64|Darwin/aarch64) scoop_host=aarch64-apple-darwin ;;
        Darwin/x86_64)
            [ "$(sysctl -n hw.optional.arm64 2>/dev/null || true)" = 1 ] || \
                scoop_error 'the macOS release requires Apple Silicon'
            scoop_host=aarch64-apple-darwin
            ;;
        Linux/aarch64|Linux/arm64) scoop_host=aarch64-unknown-linux-gnu ;;
        Linux/x86_64|Linux/amd64) scoop_host=x86_64-unknown-linux-gnu ;;
        MINGW*|MSYS*|CYGWIN*) scoop_error 'on Windows run: irm https://scoop-lang.org/install.ps1 | iex' ;;
        *) scoop_error "unsupported host: $scoop_system/$scoop_machine" ;;
    esac
    case "$scoop_install_root" in /*) ;; *) scoop_install_root=$PWD/$scoop_install_root ;; esac
    mkdir -p "$scoop_install_root/tmp"
    scoop_install_root=$(CDPATH= cd "$scoop_install_root" && pwd -P)
    scoop_download_dir=$(mktemp -d "$scoop_install_root/tmp/bootstrap.XXXXXX")
    trap 'rm -rf "$scoop_download_dir"' 0
    trap 'exit 129' HUP
    trap 'exit 130' INT
    trap 'exit 143' TERM
    scoop_manager=$scoop_download_dir/scoop-install
    scoop_url=${SCOOP_INSTALL_URL:-}
    if [ -z "$scoop_url" ]; then
        scoop_base=${scoop_server%/}/installers
        curl -fsSL --retry 3 "$scoop_base/latest.toml" -o "$scoop_download_dir/latest.toml"
        scoop_info=$(scoop_installer_info "$scoop_download_dir/latest.toml") ||
            scoop_error "invalid installers/latest.toml or missing installer for $scoop_host"
        read -r scoop_version scoop_path scoop_size scoop_sha <<EOF
$scoop_info
EOF
        scoop_url=$scoop_base/$scoop_path
    fi
    printf 'Downloading scoop-install for %s...\n' "$scoop_host"
    curl -fSL --retry 3 "$scoop_url" -o "$scoop_manager"
    if [ -z "${SCOOP_INSTALL_URL:-}" ]; then
        [ "$(wc -c < "$scoop_manager")" -eq "$scoop_size" ] || scoop_error 'installer size mismatch'
        scoop_hash=$(scoop_sha256 < "$scoop_manager")
        [ "${scoop_hash%% *}" = "$scoop_sha" ] || scoop_error 'installer SHA-256 mismatch'
    fi
    chmod +x "$scoop_manager"
    if [ -z "${SCOOP_INSTALL_URL:-}" ]; then
        scoop_reported=$("$scoop_manager" --version) || scoop_error 'could not run the installer'
        [ "$scoop_reported" = "scoop-install $scoop_version" ] ||
            scoop_error 'installer version mismatch'
    fi
    SCOOP_HOME=$scoop_install_root "$scoop_manager" toolchain install "$@"

    scoop_bin=$scoop_install_root/bin
    # The installer only seeds bin/scoop-install on the first install.
    mv -f "$scoop_manager" "$scoop_bin/scoop-install"
    mkdir -p "$scoop_install_root/commands"
    scoop_install_command=$scoop_install_root/commands/scoop-install
    if [ ! -e "$scoop_install_command" ] && [ ! -L "$scoop_install_command" ]; then
        ln -s ../bin/scoop-install "$scoop_install_command" || [ -e "$scoop_install_command" ]
    fi
    scoop_quoted=$(scoop_quote "$scoop_bin")
    scoop_path_line="case \":\$PATH:\" in *\":\"${scoop_quoted}\":\"*) ;; *) export PATH=${scoop_quoted}:\"\$PATH\" ;; esac"
    if [ "${SCOOP_NO_MODIFY_PATH:-0}" != 1 ]; then
        scoop_shell=${SHELL:-sh}
        case "${scoop_shell##*/}" in
            zsh) scoop_add_path "${ZDOTDIR:-$HOME}/.zshrc" "$scoop_path_line" ;;
            bash)
                scoop_add_path "$HOME/.bashrc" "$scoop_path_line"
                if [ -f "$HOME/.bash_profile" ]; then scoop_login_rc=$HOME/.bash_profile
                elif [ -f "$HOME/.bash_login" ]; then scoop_login_rc=$HOME/.bash_login
                else scoop_login_rc=$HOME/.profile; fi
                scoop_add_path "$scoop_login_rc" "$scoop_path_line"
                ;;
            fish) scoop_add_path "${XDG_CONFIG_HOME:-$HOME/.config}/fish/config.fish" "fish_add_path --path $scoop_quoted" ;;
            *) scoop_add_path "$HOME/.profile" "$scoop_path_line" ;;
        esac
    fi
    printf '\nScoop is installed in %s.\n' "$scoop_install_root"
    printf 'For this shell (sh, bash or zsh):\n  export PATH=%s:"$PATH"\n' "$scoop_quoted"
    printf 'Use scoop-install update to update while retaining your selected targets and components.\n'
}

# Keep execution last so curl | sh reads the entire script before downloading.
scoop_install "$@"
