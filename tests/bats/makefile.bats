#!/usr/bin/env bats
# shellcheck shell=bash
#
# The Makefile's own configuration, asserted from outside: no recipe may
# outlive a failing command.

load helpers/common

readonly EXPECTED_SHELLFLAGS=".SHELLFLAGS := -ec"

@test "the Makefile sets .SHELLFLAGS to -ec" {
  cd "${REPO_ROOT}"
  run bash -c "make --print-data-base --dry-run lint 2>/dev/null | grep -qx '${EXPECTED_SHELLFLAGS}'"
  [ "${status}" -eq 0 ]
}

# Behaviour, not configuration: load the real Makefile's settings (.ONESHELL,
# SHELL, .SHELLFLAGS) plus a throwaway target whose first command fails and
# whose last would print a marker if the recipe ran on. Loading the Makefile only defines rules; nothing runs
# unless named, so this needs no network and builds nothing. On GNU Make 3.81
# each line gets its own shell, so it fails regardless; on 4.x it fails only
# because of -e, which is what makes CI on Linux the real proof.
@test "a recipe stops at its first failing command" {
  throwaway="${BATS_TEST_TMPDIR}/throwaway.mk"
  # The @ keeps make from echoing the recipe lines, so a marker in the output
  # means the echo command ran, not that make printed its text.
  printf 't:\n\t@echo before-marker\n\t@false\n\t@echo after-marker\n' > "${throwaway}"
  run make -f "${REPO_ROOT}/Makefile" -f "${throwaway}" t
  [ "${status}" -ne 0 ]
  # The recipe really ran, so a parse error or missing target cannot pass...
  [[ "${output}" == *before-marker* ]]
  # ...and it stopped at the failure rather than running on.
  [[ "${output}" != *after-marker* ]]
}
