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
    [[ -n "${EXIT_FAILURE}" && -n "${EXIT_SUPERSEDED}" ]]' _ "${REPO_ROOT}"

  [ "$status" -eq 0 ]
}
