#!/usr/bin/env bats
#
# 🧪 The test helpers themselves. path_without runs on every machine the suite
# does, and real PATHs differ: Linux lists the same command in several
# directories, macOS barely does. Each test builds its own PATH, so none depends
# on another having run first.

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

@test "path_without copes with a dangling symlink repeated in two directories" {
  mkdir -p "${BATS_TEST_TMPDIR}/a" "${BATS_TEST_TMPDIR}/b"
  ln -s "${BATS_TEST_TMPDIR}/nowhere" "${BATS_TEST_TMPDIR}/a/broken"
  ln -s "${BATS_TEST_TMPDIR}/nowhere" "${BATS_TEST_TMPDIR}/b/broken"
  PATH="${BATS_TEST_TMPDIR}/a:${BATS_TEST_TMPDIR}/b:${PATH}"

  # Not under `run`: bats only stops on a failing command outside it.
  path_without nothing-in-particular

  # The link is there, so the loop really did meet both copies.
  [ -L "${BATS_TEST_TMPDIR}/path_view/broken" ]
}

@test "path_without makes curl genuinely unavailable" {
  stub_silent curl

  path_without curl

  ! command -v curl
}

@test "path_without hides only the commands it is given" {
  make_cmd "${BATS_TEST_TMPDIR}/extra" keepme kept
  make_cmd "${BATS_TEST_TMPDIR}/extra" dropme dropped
  PATH="${BATS_TEST_TMPDIR}/extra:${PATH}"

  path_without dropme

  ! command -v dropme
  [ "$(keepme)" = "kept" ]
  command -v bash
}

@test "path_without can be called twice in one test" {
  make_cmd "${BATS_TEST_TMPDIR}/extra" one 1
  make_cmd "${BATS_TEST_TMPDIR}/extra" two 2
  PATH="${BATS_TEST_TMPDIR}/extra:${PATH}"

  path_without one
  path_without two

  # The second call filters the real PATH, not the result of the first.
  [ "$(one)" = "1" ]
  ! command -v two
}
