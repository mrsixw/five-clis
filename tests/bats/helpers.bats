#!/usr/bin/env bats
#
# 🧪 The test helpers themselves. path_without runs on every machine the suite
# does, and real PATHs differ: Linux lists the same command in several
# directories, macOS barely does.

setup() {
  load 'helpers/common'
  common_setup
}

make_cmd() { # <dir> <name> <output>
  mkdir -p "$1"
  printf '#!/bin/bash\necho %s\n' "$3" > "$1/$2"
  chmod +x "$1/$2"
}

@test "path_without copes with one command in two PATH directories" {
  make_cmd "${BATS_TEST_TMPDIR}/first" dupcmd first
  make_cmd "${BATS_TEST_TMPDIR}/second" dupcmd second
  PATH="${BATS_TEST_TMPDIR}/first:${BATS_TEST_TMPDIR}/second:${PATH}"

  path_without python3

  [ "$(dupcmd)" = "first" ]
}

@test "path_without copes with a dangling symlink repeated in two directories" {
  mkdir -p "${BATS_TEST_TMPDIR}/a" "${BATS_TEST_TMPDIR}/b"
  ln -s "${BATS_TEST_TMPDIR}/nowhere" "${BATS_TEST_TMPDIR}/a/broken"
  ln -s "${BATS_TEST_TMPDIR}/nowhere" "${BATS_TEST_TMPDIR}/b/broken"
  PATH="${BATS_TEST_TMPDIR}/a:${BATS_TEST_TMPDIR}/b:${PATH}"

  run path_without python3

  [ "$status" -eq 0 ]
}
