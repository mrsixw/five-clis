#!/usr/bin/env bats
#
# 🍔 install.sh — the published `curl | bash` install path.
#
# install.sh ships mode 644 and is documented as `curl ... | bash`, so the tests
# drive it through `bash` exactly as a user would.
#
# HOME is redirected into the test's temporary directory, so every path the
# installer writes to lands there and nothing touches the developer's machine.

setup() {
  load 'helpers/common'
  common_setup

  # curl serves the binary, the man page and the completions. Unlike some
  # siblings, this installer queries no release API: everything comes from
  # /releases/latest/download.
  stub curl <<'STUB'
url=""; out=""; prev=""
for arg in "$@"; do
  [[ "${prev}" == "-o" ]] && out="${arg}"
  [[ "${arg}" == http* ]] && url="${arg}"
  prev="${arg}"
done

case "${url}" in
  *.1.gz)
    [[ -n "${MAN_FAILS:-}" ]] && exit 22
    printf 'man page\n' > "${out}"; exit 0 ;;
  *.bash|*.fish|*/_*)
    [[ -n "${COMPLETIONS_FAIL:-}" ]] && exit 22
    printf 'completion\n' > "${out}"; exit 0 ;;
  *)
    [[ -n "${BINARY_FAILS:-}" ]] && exit 22
    # A stand-in for the real zipapp: it answers --version, and records how it
    # was invoked so the tests can prove which config command was used.
    {
      printf '#!/usr/bin/env bash\n'
      printf 'printf "%%s\\n" "$*" >> "%s/binary.log"\n' "${STUB_LOG}"
      printf 'if [[ "$1" == "config" && -n "${BINARY_LACKS_CONFIG_CMD:-}" ]]; then exit 2; fi\n'
      printf 'if [[ "$1" == "--version" ]]; then printf "%%s, version 1.2.3\\n" "%s"; fi\n' "${BINARY_NAME}"
      printf 'exit 0\n'
    } > "${out}"
    exit 0 ;;
esac
STUB

  stub_python3
  stub_uname
  stub_man
  stub_manpath
}

binary_calls() { cat "${STUB_LOG}/binary.log" 2>/dev/null || true; }

@test "installs the binary, executable, under ~/.local/bin" {
  run bash "${REPO_ROOT}/install.sh"

  [ "$status" -eq 0 ]
  [ -x "${FAKE_HOME}/.local/bin/${BINARY_NAME}" ]
}

@test "downloads from the latest-release directory" {
  run bash "${REPO_ROOT}/install.sh"

  [ "$status" -eq 0 ]
  assert_called curl "/releases/latest/download/${BINARY_NAME}"
}

@test "reports the installed version" {
  run bash "${REPO_ROOT}/install.sh"

  [ "$status" -eq 0 ]
  assert_output_contains "version 1.2.3"
}

@test "seeds a default config with the modern subcommand" {
  run bash "${REPO_ROOT}/install.sh"

  [ "$status" -eq 0 ]
  printf '%s\n' "$(binary_calls)" | grep -qx "config init"
}

@test "falls back to --init-config for a pre-0.3 binary" {
  # The fallback exists because older releases have no `config` subcommand.
  # Without a test, nothing notices when it stops working.
  export BINARY_LACKS_CONFIG_CMD=1

  run bash "${REPO_ROOT}/install.sh"

  [ "$status" -eq 0 ]
  printf '%s\n' "$(binary_calls)" | grep -qx -- "--init-config"
}

@test "installs the man page and all three completions" {
  run bash "${REPO_ROOT}/install.sh"

  [ "$status" -eq 0 ]
  [ -f "${FAKE_HOME}/.local/share/man/man1/${BINARY_NAME}.1.gz" ]
  [ -f "${FAKE_HOME}/.local/share/bash-completion/completions/${BINARY_NAME}" ]
  [ -f "${FAKE_HOME}/.local/share/zsh/site-functions/_${BINARY_NAME}" ]
  [ -f "${FAKE_HOME}/.config/fish/completions/${BINARY_NAME}.fish" ]
}

@test "fails when the binary download fails" {
  export BINARY_FAILS=1

  run bash "${REPO_ROOT}/install.sh"

  [ "$status" -eq 1 ]
  assert_output_contains "Failed to download binary"
  [ ! -e "${FAKE_HOME}/.local/bin/${BINARY_NAME}" ]
}

@test "treats a missing man page as non-fatal" {
  # The binary is installed by this point; refusing to finish over a man page
  # would leave the user worse off than a warning does.
  export MAN_FAILS=1

  run bash "${REPO_ROOT}/install.sh"

  [ "$status" -eq 0 ]
  assert_output_contains "Could not install man page"
  [ -x "${FAKE_HOME}/.local/bin/${BINARY_NAME}" ]
}

@test "treats missing completions as non-fatal" {
  export COMPLETIONS_FAIL=1

  run bash "${REPO_ROOT}/install.sh"

  [ "$status" -eq 0 ]
  assert_output_contains "Could not install bash completion"
  assert_output_contains "Could not install zsh completion"
  assert_output_contains "Could not install fish completion"
}

@test "prints zsh instructions to a zsh user" {
  SHELL=/bin/zsh run bash "${REPO_ROOT}/install.sh"

  [ "$status" -eq 0 ]
  assert_output_contains "Add this to your ~/.zshrc"
  assert_output_contains "fpath="
  # Not "~/.bashrc": the PATH warning below names both files, so a loose
  # assertion here would pass whichever branch ran.
  refute_output_contains "~/.bashrc:"
}

@test "prints bash instructions to a bash user" {
  SHELL=/bin/bash run bash "${REPO_ROOT}/install.sh"

  [ "$status" -eq 0 ]
  assert_output_contains "Add this to your ~/.bashrc:"
  refute_output_contains "compinit"
}

@test "tells a fish user there is nothing to do" {
  SHELL=/usr/bin/fish run bash "${REPO_ROOT}/install.sh"

  [ "$status" -eq 0 ]
  assert_output_contains "Nothing to do"
}

@test "falls back to all three when the shell is unrecognised" {
  SHELL=/bin/ksh run bash "${REPO_ROOT}/install.sh"

  [ "$status" -eq 0 ]
  # The catch-all branch names all three shells in its own distinctive form.
  assert_output_contains "bash — add to"
  assert_output_contains "zsh  — add to"
  assert_output_contains "fish — nothing to do"
}

@test "warns when the install directory is not on PATH" {
  run bash "${REPO_ROOT}/install.sh"

  [ "$status" -eq 0 ]
  assert_output_contains "is not in your PATH"
}

@test "stays quiet about PATH when the install directory is already on it" {
  PATH="${FAKE_HOME}/.local/bin:${PATH}" run bash "${REPO_ROOT}/install.sh"

  # Assert the run succeeded first: a refute on its own also passes when the
  # script never started.
  [ "$status" -eq 0 ]
  refute_output_contains "is not in your PATH"
}

# --- Interpreter check -------------------------------------------------------

@test "refuses to install when python3 is absent" {
  path_without python3

  run bash "${REPO_ROOT}/install.sh"

  [ "$status" -eq 1 ]
  assert_output_contains "needs Python 3.11 or newer, but python3 was not found"
  assert_output_contains "re-run this installer"
}

@test "refuses to install when python3 is too old" {
  export PYTHON_TOO_OLD=1

  run bash "${REPO_ROOT}/install.sh"

  [ "$status" -eq 1 ]
  assert_output_contains "needs Python 3.11 or newer, but found: Python 3.9.6"
  assert_called python3 "--version"
}

@test "downloads nothing when the interpreter is missing" {
  path_without python3

  run bash "${REPO_ROOT}/install.sh"

  [ "$status" -eq 1 ]
  refute_called curl
  [ ! -e "${FAKE_HOME}/.local/bin/${BINARY_NAME}" ]
}

@test "downloads nothing when the interpreter is too old" {
  export PYTHON_TOO_OLD=1

  run bash "${REPO_ROOT}/install.sh"

  [ "$status" -eq 1 ]
  refute_called curl
}

@test "names brew when the interpreter is missing on macOS" {
  export FAKE_UNAME=Darwin
  path_without python3

  run bash "${REPO_ROOT}/install.sh"

  [ "$status" -eq 1 ]
  assert_called_arg uname "-s"
  assert_output_contains "brew install python"
  refute_output_contains "apt-get"
}

@test "names apt-get on a Debian-like Linux" {
  path_without python3 apt-get dnf yum
  stub_silent apt-get

  run bash "${REPO_ROOT}/install.sh"

  [ "$status" -eq 1 ]
  assert_output_contains "sudo apt-get install python3"
}

@test "names dnf on a Fedora-like Linux with no apt-get" {
  path_without python3 apt-get dnf yum
  stub_silent dnf

  run bash "${REPO_ROOT}/install.sh"

  [ "$status" -eq 1 ]
  assert_output_contains "sudo dnf install python3"
}

@test "names yum on an RPM-based Linux with no apt-get or dnf" {
  path_without python3 apt-get dnf yum
  stub_silent yum

  run bash "${REPO_ROOT}/install.sh"

  [ "$status" -eq 1 ]
  assert_output_contains "sudo yum install python3"
}

@test "points at the package manager on a Linux with none it knows" {
  path_without python3 apt-get dnf yum

  run bash "${REPO_ROOT}/install.sh"

  [ "$status" -eq 1 ]
  assert_output_contains "with your distribution's package manager"
}

@test "suggests python.org on a platform it does not recognise" {
  export FAKE_UNAME=FreeBSD
  path_without python3

  run bash "${REPO_ROOT}/install.sh"

  [ "$status" -eq 1 ]
  assert_output_contains "https://www.python.org/downloads/"
}

@test "the too-old interpreter path carries the same guidance" {
  export PYTHON_TOO_OLD=1 FAKE_UNAME=Darwin

  run bash "${REPO_ROOT}/install.sh"

  [ "$status" -eq 1 ]
  assert_output_contains "brew install python"
  assert_output_contains "re-run this installer"
}

@test "the required version matches the one pyproject declares" {
  declared="$(sed -n 's/^requires-python = ">=\(.*\)"/\1/p' "${REPO_ROOT}/pyproject.toml")"
  [ -n "${declared}" ]

  run bash "${REPO_ROOT}/install.sh"

  [ "$status" -eq 0 ]
  # The installer must hand python3 the very version pyproject declares.
  assert_called_arg python3 "${declared}"
}

# --- Failed download ---------------------------------------------------------

@test "leaves no file behind when the binary download fails" {
  # curl -o opens the output before it knows the request failed, so a failed
  # download leaves junk behind. Make the stub do exactly that.
  stub curl <<'STUB'
prev=""; out=""
for arg in "$@"; do
  [[ "${prev}" == "-o" ]] && out="${arg}"
  prev="${arg}"
done
printf 'junk\n' > "${out}"
exit 22
STUB

  run bash "${REPO_ROOT}/install.sh"

  [ "$status" -eq 1 ]
  [ ! -e "${FAKE_HOME}/.local/bin/${BINARY_NAME}" ]
  # No temporary download is left behind either.
  [ -z "$(ls -A "${FAKE_HOME}/.local/bin")" ]
}

@test "a failed upgrade leaves the existing binary untouched" {
  mkdir -p "${FAKE_HOME}/.local/bin"
  printf '#!/bin/sh\necho old\n' > "${FAKE_HOME}/.local/bin/${BINARY_NAME}"
  chmod +x "${FAKE_HOME}/.local/bin/${BINARY_NAME}"
  stub curl <<'STUB'
prev=""; out=""
for arg in "$@"; do
  [[ "${prev}" == "-o" ]] && out="${arg}"
  prev="${arg}"
done
printf 'junk\n' > "${out}"
exit 22
STUB

  run bash "${REPO_ROOT}/install.sh"

  [ "$status" -eq 1 ]
  [ "$("${FAKE_HOME}/.local/bin/${BINARY_NAME}")" = "old" ]
  [ "$(ls -A "${FAKE_HOME}/.local/bin")" = "${BINARY_NAME}" ]
}

@test "names the URL when the binary download fails" {
  export BINARY_FAILS=1

  run bash "${REPO_ROOT}/install.sh"

  [ "$status" -eq 1 ]
  assert_output_contains "Failed to download binary from https://github.com/"
  assert_output_contains "/releases/latest/download/${BINARY_NAME}"
}

@test "does not run a binary it failed to download" {
  export BINARY_FAILS=1

  run bash "${REPO_ROOT}/install.sh"

  [ "$status" -eq 1 ]
  [ -z "$(binary_calls)" ]
}

# --- MANPATH -----------------------------------------------------------------

@test "warns when the man directory is not on MANPATH" {
  run bash "${REPO_ROOT}/install.sh"

  [ "$status" -eq 0 ]
  assert_called manpath ""
  assert_output_contains "${FAKE_HOME}/.local/share/man/man1 is not in your MANPATH"
  assert_output_contains "export MANPATH=\"${FAKE_HOME}/.local/share/man:\${MANPATH}\""
}

@test "stays quiet about MANPATH when man already knows the directory" {
  export FAKE_MAN_PATH="/usr/share/man:${FAKE_HOME}/.local/share/man"

  run bash "${REPO_ROOT}/install.sh"

  [ "$status" -eq 0 ]
  refute_output_contains "is not in your MANPATH"
}

@test "stays quiet about MANPATH when the man page was not installed" {
  export MAN_FAILS=1

  run bash "${REPO_ROOT}/install.sh"

  [ "$status" -eq 0 ]
  refute_output_contains "is not in your MANPATH"
}

@test "asks manpath, not man, when manpath exists" {
  run bash "${REPO_ROOT}/install.sh"

  [ "$status" -eq 0 ]
  refute_called man
}

@test "falls back to man --path when there is no manpath" {
  path_without manpath

  run bash "${REPO_ROOT}/install.sh"

  [ "$status" -eq 0 ]
  assert_called_arg man "--path"
  assert_output_contains "is not in your MANPATH"
}

@test "the man --path fallback stays quiet when man knows the directory" {
  export FAKE_MAN_PATH="${FAKE_HOME}/.local/share/man"
  path_without manpath

  run bash "${REPO_ROOT}/install.sh"

  [ "$status" -eq 0 ]
  refute_output_contains "is not in your MANPATH"
}

@test "does not warn when neither manpath nor man --path can answer" {
  # macOS man rejects --path and prints nothing; with no manpath either there
  # is no way to tell, and guessing wrong nags every user.
  export MAN_REJECTS_PATH=1
  path_without manpath

  run bash "${REPO_ROOT}/install.sh"

  [ "$status" -eq 0 ]
  refute_output_contains "is not in your MANPATH"
}

@test "does not warn when manpath is empty and man rejects --path" {
  export MAN_REJECTS_PATH=1 FAKE_MAN_PATH=""

  run bash "${REPO_ROOT}/install.sh"

  [ "$status" -eq 0 ]
  refute_output_contains "is not in your MANPATH"
}

# --- The real version check --------------------------------------------------
# stub_python3 never evaluates the check expression, so these run it for real.

use_real_python3() {
  local real
  real="$(PATH="${PATH#"${STUB_BIN}:"}" command -v python3 || true)"
  [[ -n "${real}" ]] || skip "needs a real python3 on this machine"
  stub python3 <<STUB
exec "${real}" "\$@"
STUB
}

@test "the real version check passes against the real python3" {
  use_real_python3
  "${STUB_BIN}/python3" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)' \
    || skip "needs a python3 of at least 3.11 on this machine"

  run bash "${REPO_ROOT}/install.sh"

  [ "$status" -eq 0 ]
  refute_output_contains "needs Python"
}

@test "the real version check fails when the minimum is impossibly high" {
  use_real_python3
  sed 's/^readonly MIN_PYTHON_VERSION=.*/readonly MIN_PYTHON_VERSION="99.0"/' \
    "${REPO_ROOT}/install.sh" > "${BATS_TEST_TMPDIR}/install.sh"
  grep -q '"99.0"' "${BATS_TEST_TMPDIR}/install.sh"

  run bash "${BATS_TEST_TMPDIR}/install.sh"

  [ "$status" -eq 1 ]
  assert_output_contains "needs Python 99.0 or newer, but found: Python"
  refute_called curl
}

@test "removes the temporary download when moving it into place fails" {
  mkdir -p "${FAKE_HOME}/.local/bin"
  printf '#!/bin/sh\necho old\n' > "${FAKE_HOME}/.local/bin/${BINARY_NAME}"
  chmod +x "${FAKE_HOME}/.local/bin/${BINARY_NAME}"
  stub_silent mv 1

  run bash "${REPO_ROOT}/install.sh"

  [ "$status" -ne 0 ]
  assert_called_arg mv "-f"
  [ "$(ls -A "${FAKE_HOME}/.local/bin")" = "${BINARY_NAME}" ]
  [ "$("${FAKE_HOME}/.local/bin/${BINARY_NAME}")" = "old" ]
}

# install.sh runs via `curl | bash` and cannot source utils/exit_codes.sh, so it
# carries its own copies. This is what stops them drifting.
@test "install.sh exit codes match utils/exit_codes.sh" {
  run bash -c '
    source "$1/utils/exit_codes.sh"
    ok="$(sed -n "s/^readonly EXIT_OK=//p" "$1/install.sh")"
    failure="$(sed -n "s/^readonly EXIT_FAILURE=//p" "$1/install.sh")"
    [[ "${ok} ${failure}" == "${EXIT_OK} ${EXIT_FAILURE}" ]]' _ "${REPO_ROOT}"

  [ "$status" -eq 0 ]
}
