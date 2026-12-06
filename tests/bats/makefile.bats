#!/usr/bin/env bats
# shellcheck shell=bash
#
# The Makefile's own configuration, asserted from outside: no recipe may
# outlive a failing command.

load helpers/common

readonly EXPECTED_SHELLFLAGS=".SHELLFLAGS := -ec"

@test "recipes stop at the first failing command" {
  cd "${REPO_ROOT}"
  run bash -c "make --print-data-base --dry-run lint 2>/dev/null | grep -qx '${EXPECTED_SHELLFLAGS}'"
  [ "${status}" -eq 0 ]
}
