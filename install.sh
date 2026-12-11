#!/usr/bin/env bash

set -e

REPO="mrsixw/five-clis"
BINARY_NAME="five-clis"
INSTALL_DIR="${HOME}/.local/bin"
EXECUTABLE_PATH="${INSTALL_DIR}/${BINARY_NAME}"
MAN_DIR="${HOME}/.local/share/man/man1"
BASH_COMPLETION_DIR="${HOME}/.local/share/bash-completion/completions"
ZSH_COMPLETION_DIR="${HOME}/.local/share/zsh/site-functions"
FISH_COMPLETION_DIR="${HOME}/.config/fish/completions"
# Keep in step with requires-python in pyproject.toml; a bats test checks it.
readonly MIN_PYTHON_VERSION="3.11"

# Exit codes. Users run this via `curl | bash`, so there is no sibling file to
# source: these are copies of the names in utils/exit_codes.sh, and a bats test
# (install.bats) fails if the values drift apart.
readonly EXIT_OK=0
readonly EXIT_FAILURE=1

BOLD="\033[1m"
GREEN="\033[32m"
YELLOW="\033[33m"
BLUE="\033[34m"
RED="\033[31m"
RESET="\033[0m"

echo -e "${BOLD}${BLUE}🍔 Firing up five-clis...${RESET}"

# How to get Python, worded for the platform actually running this. A macOS
# user told to run apt-get has been pointed somewhere their machine cannot
# follow, which is worse than offering nothing: it reads like the installer
# knows, and it does not. No version is pinned in the suggestion so the floor
# above stays the single place the requirement is written down.
python_install_hint() {
    case "$(uname -s 2>/dev/null)" in
        Darwin)
            printf 'Install it with: brew install python'
            ;;
        Linux)
            if command -v apt-get >/dev/null 2>&1; then
                printf 'Install it with: sudo apt-get install python3'
            elif command -v dnf >/dev/null 2>&1; then
                printf 'Install it with: sudo dnf install python3'
            elif command -v yum >/dev/null 2>&1; then
                printf 'Install it with: sudo yum install python3'
            else
                printf "Install python3 with your distribution's package manager."
            fi
            ;;
        *)
            printf 'Download Python from https://www.python.org/downloads/'
            ;;
    esac
}

# The binary is a Python zipapp, so python3 must be on PATH at runtime and
# recent enough to run it. Check before downloading: otherwise the install
# reports success, leaves a binary on PATH, and the first sign of trouble is a
# bare "env: python3: No such file or directory" — or, on an old interpreter, a
# SyntaxError from inside the zipapp. Neither names the real problem.
if ! command -v python3 >/dev/null 2>&1; then
    echo -e "${BOLD}${RED}❌ ${BINARY_NAME} needs Python ${MIN_PYTHON_VERSION} or newer, but python3 was not found.${RESET}"
    echo -e "   $(python_install_hint)"
    echo -e "   Then re-run this installer."
    exit "${EXIT_FAILURE}"
fi
if ! python3 -c 'import sys; raise SystemExit(int(sys.argv[2] if sys.version_info >= tuple(map(int, sys.argv[1].split("."))) else sys.argv[3]))' "${MIN_PYTHON_VERSION}" "${EXIT_OK}" "${EXIT_FAILURE}" >/dev/null 2>&1; then
    echo -e "${BOLD}${RED}❌ ${BINARY_NAME} needs Python ${MIN_PYTHON_VERSION} or newer, but found: $(python3 --version 2>&1).${RESET}"
    echo -e "   $(python_install_hint)"
    echo -e "   Then re-run this installer."
    exit "${EXIT_FAILURE}"
fi

echo -e "${YELLOW}Finding the latest version...${RESET}"
RELEASE_BASE_URL="https://github.com/${REPO}/releases/latest/download"

echo -e "${GREEN}Found latest release! Downloading...${RESET}"
mkdir -p "${INSTALL_DIR}"

# -f so a 404 is a failure rather than an error page written to disk. Download
# to a temporary name and move it into place only once it is complete: curl
# opens its output before it knows the request succeeded, so downloading onto
# EXECUTABLE_PATH would leave a junk file on failure, and deleting that junk
# would delete the working copy a failed upgrade is supposed to leave alone.
DOWNLOAD_PATH="${EXECUTABLE_PATH}.tmp.$$"
# set -e would otherwise leave the temporary file behind if chmod or mv fails
# after a successful download. Neutralised once the move has happened.
trap 'rm -f "${DOWNLOAD_PATH}"' EXIT
if ! curl -sfL "${RELEASE_BASE_URL}/${BINARY_NAME}" -o "${DOWNLOAD_PATH}"; then
    rm -f "${DOWNLOAD_PATH}"
    echo -e "${BOLD}${RED}❌ Failed to download binary from ${RELEASE_BASE_URL}/${BINARY_NAME}.${RESET}"
    exit "${EXIT_FAILURE}"
fi
chmod +x "${DOWNLOAD_PATH}"
mv -f "${DOWNLOAD_PATH}" "${EXECUTABLE_PATH}"
trap - EXIT
echo -e "${BOLD}${GREEN}✅ Installed ${BINARY_NAME} to ${EXECUTABLE_PATH}!${RESET}"

echo -ne "${BLUE}Installed version: ${RESET}"
"${EXECUTABLE_PATH}" --version

echo -e "${YELLOW}Initialising default configuration...${RESET}"
# 'config init' on current releases; fall back for pre-0.3 binaries
"${EXECUTABLE_PATH}" config init 2>/dev/null || "${EXECUTABLE_PATH}" --init-config

echo -e "${YELLOW}Installing man page...${RESET}"
mkdir -p "${MAN_DIR}"
MAN_INSTALLED=0
if curl -sfL "${RELEASE_BASE_URL}/five-clis.1.gz" -o "${MAN_DIR}/five-clis.1.gz"; then
    MAN_INSTALLED=1
    echo -e "${GREEN}📖 Man page installed. Run: ${BOLD}man five-clis${RESET}"
else
    echo -e "${YELLOW}⚠️  Could not install man page (non-fatal).${RESET}"
fi

echo -e "${YELLOW}Installing shell completions...${RESET}"
mkdir -p "${BASH_COMPLETION_DIR}"
if curl -sfL "${RELEASE_BASE_URL}/five-clis.bash" -o "${BASH_COMPLETION_DIR}/five-clis"; then
    echo -e "${GREEN}✅ Bash completion installed.${RESET}"
else
    echo -e "${YELLOW}⚠️  Could not install bash completion (non-fatal).${RESET}"
fi

mkdir -p "${ZSH_COMPLETION_DIR}"
if curl -sfL "${RELEASE_BASE_URL}/_five-clis" -o "${ZSH_COMPLETION_DIR}/_five-clis"; then
    echo -e "${GREEN}✅ Zsh completion installed.${RESET}"
else
    echo -e "${YELLOW}⚠️  Could not install zsh completion (non-fatal).${RESET}"
fi

mkdir -p "${FISH_COMPLETION_DIR}"
if curl -sfL "${RELEASE_BASE_URL}/five-clis.fish" -o "${FISH_COMPLETION_DIR}/five-clis.fish"; then
    echo -e "${GREEN}✅ Fish completion installed.${RESET}"
else
    echo -e "${YELLOW}⚠️  Could not install fish completion (non-fatal).${RESET}"
fi

# Dropping the completion files into place is only half the job — bash and zsh
# both need a line in the user's rc file before they will load them. Print the
# snippet for the shell they are actually using rather than all three.
# Print only: this script is normally run piped through curl, where prompting is
# unreliable, so it never edits rc files on the user's behalf.
echo -e "\n${BOLD}To finish enabling completions:${RESET}"
case "${SHELL##*/}" in
    *bash*)
        echo -e "Add this to your ${BOLD}~/.bashrc${RESET}:"
        echo -e "  ${BOLD}source \"${BASH_COMPLETION_DIR}/${BINARY_NAME}\"${RESET}"
        echo -e "(If you already have the ${BOLD}bash-completion${RESET} package installed, it will be picked up automatically and you can skip this.)"
        echo -e "Then restart your shell."
        ;;
    *zsh*)
        echo -e "Add this to your ${BOLD}~/.zshrc${RESET}, above any existing ${BOLD}compinit${RESET} call:"
        echo -e "  ${BOLD}fpath=(\"${ZSH_COMPLETION_DIR}\" \$fpath)${RESET}"
        echo -e "If you don't already initialise completions (Oh My Zsh and friends do), add this too:"
        echo -e "  ${BOLD}autoload -Uz compinit && compinit${RESET}"
        echo -e "Then restart your shell."
        ;;
    *fish*)
        echo -e "${GREEN}Nothing to do — fish loads completions from ${FISH_COMPLETION_DIR} automatically.${RESET}"
        echo -e "New shells will pick them up."
        ;;
    *)
        echo -e "bash — add to ${BOLD}~/.bashrc${RESET}:"
        echo -e "  ${BOLD}source \"${BASH_COMPLETION_DIR}/${BINARY_NAME}\"${RESET}"
        echo -e "zsh  — add to ${BOLD}~/.zshrc${RESET}, above any existing ${BOLD}compinit${RESET} call:"
        echo -e "  ${BOLD}fpath=(\"${ZSH_COMPLETION_DIR}\" \$fpath)${RESET}"
        echo -e "  ${BOLD}autoload -Uz compinit && compinit${RESET}  ${RESET}# only if you don't already initialise completions"
        echo -e "fish — nothing to do, they load automatically."
        echo -e "Then restart your shell."
        ;;
esac
echo -e "You can also load them ad hoc with ${BOLD}eval \"\$(${BINARY_NAME} completions <shell>)\"${RESET}."

if [[ ":$PATH:" != *":${INSTALL_DIR}:"* ]]; then
    echo -e "\n${BOLD}${YELLOW}⚠️  Warning: ${INSTALL_DIR} is not in your PATH.${RESET}"
    echo -e "Add this to your ~/.bashrc or ~/.zshrc:"
    echo -e "  ${BOLD}export PATH=\"${INSTALL_DIR}:\$PATH\"${RESET}"
fi

# Same for the man page: installing it is not the same as man finding it. Only
# worth saying when the page actually landed. Print only, like the rest: this
# script never edits rc files on the user's behalf.
# Print man's search path, one directory per line, or nothing when it cannot be
# found out. `manpath` is the portable query: macOS's man has no --path (it
# rejects the flag and prints nothing) while man-db Linux has both. Never guess:
# empty output means "cannot tell", and the caller must not warn on it.
man_search_dirs() {
    local found=""
    if command -v manpath >/dev/null 2>&1; then
        found="$(manpath 2>/dev/null)" || found=""
    fi
    if [ -z "${found}" ]; then
        found="$(man --path 2>/dev/null)" || found=""
    fi
    printf '%s' "${found}" | tr ':' '\n'
}

MAN_SEARCH_DIRS="$(man_search_dirs)"
if [ "${MAN_INSTALLED}" -eq 1 ] \
    && [ -n "${MAN_SEARCH_DIRS}" ] \
    && ! printf '%s\n' "${MAN_SEARCH_DIRS}" | grep -qxF "${MAN_DIR%/man1}"; then
    echo -e "\n${BOLD}${YELLOW}⚠️  Warning: ${MAN_DIR} is not in your MANPATH.${RESET}"
    echo -e "To use ${BOLD}man ${BINARY_NAME}${RESET}, add this to your ~/.bashrc or ~/.zshrc:"
    echo -e "  ${BOLD}export MANPATH=\"${MAN_DIR%/man1}:\${MANPATH}\"${RESET}"
fi

# Resolve a path to its real location, following symlinked directories, so a
# ~/.local/bin that is itself a symlink does not read as a different install.
# Only the directory is resolved: the binary we install may legitimately be a
# symlink, and replacing the link is what an install is supposed to do.
resolve_path() {
    local target="${1}" dir base
    dir="$(dirname "${target}")"
    base="$(basename "${target}")"
    if [ -d "${dir}" ]; then
        dir="$(cd -P "${dir}" 2>/dev/null && pwd)" || dir="$(dirname "${target}")"
    fi
    printf '%s/%s' "${dir}" "${base}"
}

# Having ${INSTALL_DIR} on PATH is not the same as winning on PATH. A stale copy
# earlier in the search order silently takes every invocation, and the installer
# above has just reported complete success — so the user runs an old binary and
# blames the features that appear to be missing: `completions` reports "No such
# command", `update` rewrites a copy they never invoke. Check what the shell
# would actually resolve, not merely where we put the file.
SHADOW_STATUS=${EXIT_OK}
RESOLVED_PATH="$(command -v "${BINARY_NAME}" 2>/dev/null || true)"
if [ -n "${RESOLVED_PATH}" ] \
    && [ "$(resolve_path "${RESOLVED_PATH}")" != "$(resolve_path "${EXECUTABLE_PATH}")" ]; then
    echo -e "\n${BOLD}${RED}❌ Another ${BINARY_NAME} shadows this install.${RESET}"
    echo -e "   ${BOLD}Installed:${RESET} ${EXECUTABLE_PATH}"
    echo -e "   ${BOLD}Shadowed by:${RESET} ${RESOLVED_PATH}  ${YELLOW}← this is what runs${RESET}"
    echo -e "\nThe rogue copy wins because it comes first in your PATH. Until it is"
    echo -e "removed or your PATH is reordered, ${BINARY_NAME} will keep running the"
    echo -e "old binary — which is how a missing ${BOLD}completions${RESET} command, or"
    echo -e "an ${BOLD}update${RESET} that never seems to take effect usually shows up."
    echo -e "\nRemove it with:"
    echo -e "  ${BOLD}rm \"${RESOLVED_PATH}\"${RESET}"
    echo -e "then re-run this installer to confirm."
    SHADOW_STATUS=${EXIT_FAILURE}
fi

# Suppressed when shadowed: pointing the user at `${BINARY_NAME} --help` directly
# below a warning that `${BINARY_NAME}` runs something else would be telling them
# to invoke the very binary we just said is the wrong one.
if [ "${SHADOW_STATUS}" -eq "${EXIT_OK}" ]; then
    echo -e "\n${BOLD}Try running it now:${RESET}"
    echo -e "  ${BINARY_NAME} --help"
fi

# Non-zero when shadowed: the install did put the binary in place, but the
# command the user is about to type still is not it. Reporting success there is
# the bug this exits for.
exit "${SHADOW_STATUS}"
