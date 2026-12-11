#!/usr/bin/env bats
#
# utils/exit_codes.sh — the exit code names the release scripts and CI share.

setup() {
  load 'helpers/common'
  common_setup
}

@test "can be sourced twice in one shell under strict mode" {
  run bash -c 'set -euo pipefail
    source "$1/utils/exit_codes.sh"
    source "$1/utils/exit_codes.sh"
    [[ -n "${EXIT_OK}" && -n "${EXIT_FAILURE}" && -n "${EXIT_SUPERSEDED}" ]]' _ "${REPO_ROOT}"

  [ "$status" -eq 0 ]
}

# The shell values must equal the Python ExitCode members, so a script's status
# means the same thing whichever language produced it.
@test "EXIT_OK and EXIT_FAILURE match ExitCode in constants.py" {
  source "${REPO_ROOT}/utils/exit_codes.sh"
  run python3 -c "
import runpy, sys
code = runpy.run_path(sys.argv[1])['ExitCode']
print(int(code.OK), int(code.FAILURE))" \
    "${REPO_ROOT}/src/fiveclis/constants.py"

  [ "$status" -eq 0 ]
  [ "$output" = "${EXIT_OK} ${EXIT_FAILURE}" ]
}

# A bare number hides what it means and lets two files disagree about it.
# Scripts exit with a name from exit_codes.sh, `exit 0` included (EXIT_OK).
@test "no shell script exits with a bare number" {
  # Comment lines are skipped; a quoted number (exit "1") counts as bare.
  local pattern='(^|[^[:alnum:]_])exit[[:space:]]+["'"'"']?[0-9]'
  local hits
  hits="$(grep -nE "${pattern}" "${REPO_ROOT}/install.sh" "${REPO_ROOT}"/utils/*.sh \
    | grep -vE '^[^:]+:[0-9]+:[[:space:]]*#' || true)"

  [ -z "${hits}" ] || { printf '%s\n' "${hits}" >&2; return 1; }
}

@test "sourcing after only some names were set does not hit readonly" {
  run bash -c 'set -euo pipefail
    readonly EXIT_FAILURE=1
    source "$1/utils/exit_codes.sh"
    [[ "${EXIT_OK}" -eq 0 && "${EXIT_FAILURE}" -eq 1 && "${EXIT_SUPERSEDED}" -eq 3 ]]' _ "${REPO_ROOT}"

  [ "$status" -eq 0 ]
}
