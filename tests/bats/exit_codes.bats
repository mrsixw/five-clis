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
import re, sys
text = open(sys.argv[1]).read()
print(re.search(r'^\s+OK = (\d+)', text, re.M).group(1),
      re.search(r'^\s+FAILURE = (\d+)', text, re.M).group(1))" \
    "${REPO_ROOT}/src/fiveclis/constants.py"

  [ "$status" -eq 0 ]
  [ "$output" = "${EXIT_OK} ${EXIT_FAILURE}" ]
}

# A bare number hides what it means and lets two files disagree about it.
# Scripts exit with a name from exit_codes.sh, `exit 0` included (EXIT_OK).
@test "no shell script exits with a bare number" {
  run grep -nE '(^|[^[:alnum:]_])exit[[:space:]]+[0-9]' \
    "${REPO_ROOT}/install.sh" "${REPO_ROOT}"/utils/*.sh

  [ "$status" -eq 1 ] || { printf '%s\n' "${output}" >&2; return 1; }
}
