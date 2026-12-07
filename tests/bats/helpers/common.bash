#!/usr/bin/env bash
# shellcheck shell=bash
#
# shellcheck disable=SC2154  # $output and $status are set by bats, not here.
#
# 🧪 Shared setup for the shell test suite.
#
# Every test runs the real script as a subprocess with its collaborators — gh,
# git, curl, tar, install — replaced by stubs on PATH, and with HOME redirected
# into the test's temporary directory. Nothing reaches the network, and an
# installer test cannot scribble on the machine running it.
#
# five-clis is a template, so nothing here hardcodes the application's name:
# BINARY_NAME is read from constants.py, the same source the rest of the
# project uses. A CLI generated from this template inherits the suite working.

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
export REPO_ROOT

# The one place the application names itself.
CONSTANTS="$(find "${REPO_ROOT}/src" -maxdepth 2 -name constants.py | head -1)"
BINARY_NAME="$(sed -n 's/^BINARY_NAME = "\(.*\)"/\1/p' "${CONSTANTS}")"
export BINARY_NAME

common_setup() {
  STUB_BIN="${BATS_TEST_TMPDIR}/bin"
  STUB_LOG="${BATS_TEST_TMPDIR}/calls"
  FAKE_HOME="${BATS_TEST_TMPDIR}/home"
  mkdir -p "${STUB_BIN}" "${STUB_LOG}" "${FAKE_HOME}"

  # Stubs shadow the real tools; the rest of PATH stays, because the scripts
  # legitimately use printf, sed, python3 and friends.
  PATH="${STUB_BIN}:${PATH}"
  HOME="${FAKE_HOME}"

  # 🧼 The tests must not inherit the environment they happen to run in. CI sets
  #    GITHUB_HEAD_REF and GITHUB_REF_NAME, which the release-script tests treat
  #    as the thing under test; inheriting them would make those tests pass on a
  #    laptop and fail on Actions. Tokens go too, so nothing here could
  #    authenticate against real GitHub even if a stub were missed.
  #    XDG_* go too: HOME is redirected here, but an inherited XDG_CONFIG_HOME
  #    still points at the real machine, so a script honouring the XDG spec
  #    would look outside the sandbox. GitHub Actions sets it, which is how
  #    this was found: a test passed locally and failed on CI.
  unset GITHUB_HEAD_REF GITHUB_REF_NAME GITHUB_TOKEN GH_TOKEN GITHUB_ACTIONS CI
  unset XDG_CONFIG_HOME XDG_CACHE_HOME XDG_DATA_HOME

  export PATH HOME STUB_BIN STUB_LOG FAKE_HOME
}

# stub <name> — body read from stdin.
#
# Every stub records its arguments before running the body, so a test can assert
# *what the script asked for* and not merely what it printed. Two logs: a flat
# "$*" line, readable and what most assertions match against, and one argv
# element per line, which keeps argument boundaries so a quoting bug cannot hide.
stub() {
  local name="$1"
  {
    # An absolute shebang, not `/usr/bin/env bash`: a test that reduces PATH to
    # the stub directory alone — the only way to prove a command is genuinely
    # absent — leaves `env` unable to find bash, and the stub then fails to run
    # at all. That fails silently as empty output, which looks like a stub that
    # ran and said nothing.
    printf '#!/bin/bash\n'
    # shellcheck disable=SC2016  # Deliberate: this is the generated stub's own
    # source. "$*" and ${STUB_LOG} must expand when the stub runs, not now.
    printf 'printf "%%s\\n" "$*" >> "${STUB_LOG}/%s.log"\n' "${name}"
    # shellcheck disable=SC2016  # Same again: generated source, not this shell's.
    printf 'printf "%%s\\n" "--" "$@" >> "${STUB_LOG}/%s.argv.log"\n' "${name}"
    cat
  } > "${STUB_BIN}/${name}"
  chmod +x "${STUB_BIN}/${name}"
}

# path_without <name>... — make exactly the named commands absent.
#
# A stub can only say a command exists. To prove a script copes with a command's
# absence, PATH has to stop resolving it. This points PATH at ${STUB_BIN} plus a
# per-test directory of symlinks to every other command the real PATH offers, so
# the named commands are gone and nothing else is. Naming a command with a stub
# also sets that stub aside until the next call; anything stubbed afterwards
# is the only copy.
#
# The farm of symlinks is the slow part, so it is built once per distinct real
# PATH and per test file, then copied (cp -P keeps the links) for each call. The
# first directory to hold a name wins, as it does when the shell resolves it.
path_without() {
  local source_path name farm view key dir entry stash
  local -a dirs
  # Remember the PATH the first call saw, so a second call in the same test
  # filters the real PATH again rather than the already-filtered one.
  if [[ -z "${PATH_WITHOUT_SOURCE:-}" ]]; then
    PATH_WITHOUT_SOURCE="${PATH#"${STUB_BIN}:"}"
    export PATH_WITHOUT_SOURCE
  fi
  source_path="${PATH_WITHOUT_SOURCE}"
  # The helper's own cp and rm must come from the real PATH, not from a view a
  # previous call has already thinned out.
  PATH="${STUB_BIN}:${source_path}"
  # Bring back stubs an earlier call hid, unless a newer stub took their place,
  # so each call hides only the names it is given.
  stash="${BATS_TEST_TMPDIR}/stub_stash"
  mkdir -p "${stash}"
  for entry in "${stash}"/*; do
    [[ -e "${entry}" ]] || continue
    [[ -e "${STUB_BIN}/${entry##*/}" ]] || mv "${entry}" "${STUB_BIN}/${entry##*/}"
    rm -f "${entry}"
  done
  key="$(printf '%s' "${source_path}" | cksum | cut -d' ' -f1)"
  farm="${BATS_FILE_TMPDIR}/farm_${key}"
  if [[ ! -d "${farm}" ]]; then
    mkdir -p "${farm}.building"
    IFS=: read -ra dirs <<< "${source_path}"
    shopt -s nullglob
    for dir in "${dirs[@]}"; do
      # A relative entry (an empty one means the current directory) must be made
      # absolute, or the links built from it would point at themselves.
      [[ -n "${dir}" ]] || dir="."
      [[ "${dir}" == /* ]] || dir="$(cd -P "${dir}" 2>/dev/null && pwd)" || continue
      [[ "${dir}" == "${STUB_BIN}" || ! -d "${dir}" ]] && continue
      for entry in "${dir}"/*; do
        name="${entry##*/}"
        # Only an executable regular file counts (-f and -x follow links), the
        # way the shell skips a dangling link, a directory or a plain file when
        # resolving a command; the first one that counts wins. -L on the farm
        # side, since an existing link may itself be dangling.
        [[ -f "${entry}" && -x "${entry}" ]] || continue
        [[ -L "${farm}.building/${name}" ]] && continue
        ln -s "${entry}" "${farm}.building/${name}"
      done
    done
    shopt -u nullglob
    mv "${farm}.building" "${farm}"
  fi
  view="${BATS_TEST_TMPDIR}/path_view"
  rm -rf "${view}"
  mkdir -p "${view}"
  # One ln for the lot: copying the farm entry by entry is several times slower.
  # nullglob so an empty farm leaves ln with nothing to do rather than a '*'.
  shopt -s nullglob
  local -a links=("${farm}"/*)
  shopt -u nullglob
  [[ "${#links[@]}" -gt 0 ]] && ln -s "${links[@]}" "${view}/"
  for name in "$@"; do
    rm -f "${view:?}/${name}"
    [[ ! -e "${STUB_BIN}/${name}" ]] || mv "${STUB_BIN}/${name}" "${stash}/${name}"
  done
  PATH="${STUB_BIN}:${view}"
  export PATH
}

# stub_python3 — a python3 that reports 3.12 and passes a version check, or
# reports 3.9 and fails it when PYTHON_TOO_OLD is set.
stub_python3() {
  stub python3 <<'STUB'
if [[ "${1:-}" == "--version" ]]; then
  [[ -n "${PYTHON_TOO_OLD:-}" ]] && echo "Python 3.9.6" || echo "Python 3.12.0"
  exit 0
fi
[[ -n "${PYTHON_TOO_OLD:-}" ]] && exit 1
exit 0
STUB
}

# stub_uname — answers `uname -s` with ${FAKE_UNAME:-Linux}.
stub_uname() {
  stub uname <<'STUB'
echo "${FAKE_UNAME:-Linux}"
STUB
}

# stub_manpath — answers `manpath` with ${FAKE_MAN_PATH-/usr/share/man}.
stub_manpath() {
  stub manpath <<'STUB'
echo "${FAKE_MAN_PATH-/usr/share/man}"
STUB
}

# stub_man — answers `man --path` with ${FAKE_MAN_PATH-/usr/share/man}, or,
# when MAN_REJECTS_PATH is set, behaves like macOS man: rejects the flag with a
# message on stderr and prints no paths.
stub_man() {
  stub man <<'STUB'
if [[ -n "${MAN_REJECTS_PATH:-}" ]]; then
  # Usage text goes to both streams, as some mans do: stdout must not leak into
  # the caller's idea of the search path.
  echo "man: illegal option -- -" >&2
  echo "usage: man [-adho] [section] name ..."
  exit 1
fi
echo "${FAKE_MAN_PATH-/usr/share/man}"
STUB
}

# stub_silent <name> [exit_code] — records the call and does nothing else.
stub_silent() {
  local name="$1" code="${2:-0}"
  stub "${name}" <<STUB
exit ${code}
STUB
}

calls() { cat "${STUB_LOG}/$1.log" 2>/dev/null || true; }
call_count() { calls "$1" | grep -c . || true; }

# assert_called <name> <substring> — fail unless the stub was invoked with a
# matching argument string.
assert_called() {
  if ! calls "$1" | grep -qF -- "$2"; then
    printf 'expected %s to be called with: %s\n' "$1" "$2" >&2
    printf 'actual calls:\n%s\n' "$(calls "$1")" >&2
    return 1
  fi
}

# assert_called_arg <name> <exact argument> — fail unless the stub received that
# string as one whole argument. `assert_called` matches the flattened command
# line, so it cannot tell one quoted argument from several unquoted ones.
assert_called_arg() {
  if ! grep -qxF -- "$2" "${STUB_LOG}/$1.argv.log" 2>/dev/null; then
    printf 'expected %s to receive the single argument: %s\n' "$1" "$2" >&2
    printf 'actual arguments:\n%s\n' "$(cat "${STUB_LOG}/$1.argv.log" 2>/dev/null)" >&2
    return 1
  fi
}

# refute_called <name> [substring] — fail if the stub ran at all, or (with a
# substring) if it ran with matching arguments.
refute_called() {
  if [[ $# -eq 1 ]]; then
    if [[ "$(call_count "$1")" != "0" ]]; then
      printf 'expected %s never to be called, but it was:\n%s\n' "$1" "$(calls "$1")" >&2
      return 1
    fi
  elif calls "$1" | grep -qF -- "$2"; then
    printf 'expected %s NOT to be called with: %s\n' "$1" "$2" >&2
    return 1
  fi
}

# The scripts are colourful, so assertions compare against stripped output. 🎨
assert_output_contains() {
  local plain
  plain="$(printf '%s' "${output}" | sed $'s/\033\\[[0-9;]*m//g')"
  if [[ "${plain}" != *"$1"* ]]; then
    printf 'expected output to contain: %s\n' "$1" >&2
    printf 'actual output:\n%s\n' "${plain}" >&2
    return 1
  fi
}

refute_output_contains() {
  local plain
  plain="$(printf '%s' "${output}" | sed $'s/\033\\[[0-9;]*m//g')"
  if [[ "${plain}" == *"$1"* ]]; then
    printf 'expected output NOT to contain: %s\n' "$1" >&2
    printf 'actual output:\n%s\n' "${plain}" >&2
    return 1
  fi
}
