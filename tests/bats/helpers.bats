#!/usr/bin/env bats
#
# 🧪 The test helpers themselves. path_without runs on every machine the suite
# does, and real PATHs differ: Linux lists the same command in several
# directories, macOS barely does. Each test builds its own PATH, so none depends
# on another having run first.
#
# Absence is asserted with `run command -v` and a status check: a bare
# `! command -v x` is exempt from errexit in bats and would pass either way
# unless it were the last line of the test.

setup() {
  load 'helpers/common'
  common_setup
}

make_cmd() { # <dir> <name> <output>
  mkdir -p "$1"
  printf '#!/bin/bash\necho %s\n' "$3" > "$1/$2"
  chmod +x "$1/$2"
}

@test "path_without resolves a name found in two directories to the first" {
  make_cmd "${BATS_TEST_TMPDIR}/first" dupcmd first
  make_cmd "${BATS_TEST_TMPDIR}/second" dupcmd second
  PATH="${BATS_TEST_TMPDIR}/first:${BATS_TEST_TMPDIR}/second:${PATH}"

  path_without nothing-in-particular

  [ "$(dupcmd)" = "first" ]
}

@test "path_without skips a dangling link and finds the real command after it" {
  mkdir -p "${BATS_TEST_TMPDIR}/a"
  ln -s "${BATS_TEST_TMPDIR}/nowhere" "${BATS_TEST_TMPDIR}/a/shadowed"
  make_cmd "${BATS_TEST_TMPDIR}/b" shadowed real
  PATH="${BATS_TEST_TMPDIR}/a:${BATS_TEST_TMPDIR}/b:${PATH}"

  path_without nothing-in-particular

  [ "$(shadowed)" = "real" ]
}

@test "path_without copes with a dangling symlink repeated in two directories" {
  mkdir -p "${BATS_TEST_TMPDIR}/a" "${BATS_TEST_TMPDIR}/b"
  ln -s "${BATS_TEST_TMPDIR}/nowhere" "${BATS_TEST_TMPDIR}/a/broken"
  ln -s "${BATS_TEST_TMPDIR}/nowhere" "${BATS_TEST_TMPDIR}/b/broken"
  PATH="${BATS_TEST_TMPDIR}/a:${BATS_TEST_TMPDIR}/b:${PATH}"

  # Not under `run`: bats only stops on a failing command outside it.
  path_without nothing-in-particular

  run command -v broken
  [ "$status" -ne 0 ]
}

@test "path_without is not shadowed by a directory named like a command" {
  mkdir -p "${BATS_TEST_TMPDIR}/a/shadowed"
  make_cmd "${BATS_TEST_TMPDIR}/b" shadowed real
  PATH="${BATS_TEST_TMPDIR}/a:${BATS_TEST_TMPDIR}/b:${PATH}"

  path_without nothing-in-particular

  [ "$(shadowed)" = "real" ]
}

@test "path_without makes curl genuinely unavailable" {
  stub_silent curl

  path_without curl

  run command -v curl
  [ "$status" -ne 0 ]
}

@test "path_without hides only the commands it is given" {
  make_cmd "${BATS_TEST_TMPDIR}/extra" keepme kept
  make_cmd "${BATS_TEST_TMPDIR}/extra" dropme dropped
  PATH="${BATS_TEST_TMPDIR}/extra:${PATH}"

  path_without dropme

  run command -v dropme
  [ "$status" -ne 0 ]
  [ "$(keepme)" = "kept" ]
  run command -v bash
  [ "$status" -eq 0 ]
}

@test "a second path_without call hides only its own names" {
  # curl and python3 exist on the host too, so a stub that were deleted rather
  # than set aside would let the real binary through on the second call.
  stub curl <<'STUB'
echo stub-curl
STUB
  stub python3 <<'STUB'
echo stub-python3
STUB
  make_cmd "${BATS_TEST_TMPDIR}/extra" one 1
  make_cmd "${BATS_TEST_TMPDIR}/extra" two 2
  PATH="${BATS_TEST_TMPDIR}/extra:${PATH}"

  path_without one curl
  run command -v curl
  [ "$status" -ne 0 ]

  path_without two

  # curl was hidden only by the first call: back again, and it is the stub.
  [ "$(curl)" = "stub-curl" ]
  [ "$(python3)" = "stub-python3" ]
  # one likewise; two is now the hidden one.
  [ "$(one)" = "1" ]
  run command -v two
  [ "$status" -ne 0 ]
}

@test "a stub written after path_without wins over the stash" {
  stub curl <<'STUB'
echo old-stub
STUB
  path_without curl
  stub curl <<'STUB'
echo new-stub
STUB

  path_without nothing-in-particular

  [ "$(curl)" = "new-stub" ]
}

@test "path_without resolves a relative PATH entry instead of linking through it" {
  make_cmd "${BATS_TEST_TMPDIR}/rel" relcmd relative
  cd "${BATS_TEST_TMPDIR}"
  PATH="rel:${PATH}"

  path_without nothing-in-particular

  cd /
  [ "$(relcmd)" = "relative" ]
}
