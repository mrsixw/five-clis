#!/usr/bin/env bats
#
# utils/release_superseded.sh — has the branch gained a newer commit that will
# get a release run of its own?
#
# The logic is about commit graphs, so these tests build real ones: a bare repo
# stands in for origin and a working clone makes real commits. git is local and
# fast; a stub would only restate the script.

setup() {
  load 'helpers/common'
  common_setup

  source "${REPO_ROOT}/utils/exit_codes.sh"

  # Hermetic: nothing from the machine's git configuration leaks in.
  export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_SYSTEM=/dev/null
  export GIT_AUTHOR_NAME=Test GIT_AUTHOR_EMAIL=test@example.com
  export GIT_COMMITTER_NAME=Test GIT_COMMITTER_EMAIL=test@example.com
  export GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=init.defaultBranch GIT_CONFIG_VALUE_0=main

  ORIGIN="${BATS_TEST_TMPDIR}/origin.git"
  WORK="${BATS_TEST_TMPDIR}/work"
  OTHER="${BATS_TEST_TMPDIR}/other"
  git init --quiet --bare "${ORIGIN}"
  git clone --quiet "${ORIGIN}" "${WORK}" 2>/dev/null
  commit_in "${WORK}" "feat: first"
  git -C "${WORK}" push --quiet origin main
  STARTED="$(git -C "${WORK}" rev-parse HEAD)"
  # A second clone plays whoever else pushes to main.
  git clone --quiet "${ORIGIN}" "${OTHER}" 2>/dev/null
}

# commit_in <clone> <message> — an empty commit. Messages are real commit
# messages, so markers are tested as git sees them.
commit_in() {
  git -C "$1" commit --quiet --allow-empty -m "$2"
}

# land <message> — a commit arrives on origin's main from the other clone.
land() {
  commit_in "${OTHER}" "$1"
  git -C "${OTHER}" push --quiet origin main
}

# check — run the script from the working clone, as the release job would.
check() {
  cd "${WORK}"
  run "${REPO_ROOT}/utils/release_superseded.sh" "${STARTED}" main
}

@test "is not superseded when the branch has not moved" {
  check

  [ "$status" -eq 0 ]
}

@test "is superseded when a newer merge reached the branch" {
  land "Merge pull request #2 from someone/branch"

  check

  [ "$status" -eq "${EXIT_SUPERSEDED}" ]
}

@test "is not superseded when only its own bump commit is on top" {
  # The re-run case: the run pushed its bump, then failed. Standing down here
  # would leave nothing released.
  land "chore: bump version to 1.2.4"

  check

  [ "$status" -eq 0 ]
}

@test "is superseded when a newer merge and its bump commit are on top" {
  land "Merge pull request #2 from someone/branch"
  land "chore: bump version to 1.2.4"

  check

  [ "$status" -eq "${EXIT_SUPERSEDED}" ]
}

@test "is not superseded when the newest merge is marked [skip ci]" {
  # That merge starts no run, so nobody else would release.
  land "docs: tweak [skip ci]"

  check

  [ "$status" -eq 0 ]
}

@test "recognises the other skip markers, in any case" {
  local marker
  for marker in "[ci skip]" "[NO CI]" "[Skip Actions]" "[actions skip]"; do
    land "docs: tweak ${marker}"
    check
    [ "$status" -eq 0 ] || {
      printf 'marker not recognised: %s\n' "${marker}" >&2
      return 1
    }
  done
}

@test "finds a marker in the body of the message, not only the subject" {
  land "$(printf 'docs: tweak\n\nNothing to release. [skip ci]')"

  check

  [ "$status" -eq 0 ]
}

@test "recognises a skip-checks trailer, in either spelling" {
  local trailer
  for trailer in "skip-checks: true" "Skip-Checks:true"; do
    land "$(printf 'docs: tweak\n\n\n%s' "${trailer}")"
    check
    [ "$status" -eq 0 ] || {
      printf 'trailer not recognised: %s\n' "${trailer}" >&2
      return 1
    }
  done
}

@test "finds the marker in the subject of a message over 64 KiB" {
  # grep -q stops reading early; a pipe from git would then die of SIGPIPE.
  local body_bytes=70000
  land "$(printf 'docs: tweak [skip ci]\n\n'; head -c "${body_bytes}" /dev/zero | tr '\0' 'x')"

  check

  [ "$status" -eq 0 ]
}

@test "is superseded when an older commit has the marker but the newest does not" {
  land "docs: tweak [skip ci]"
  land "feat: a real change"

  check

  [ "$status" -eq "${EXIT_SUPERSEDED}" ]
}

@test "looks past a bump commit to the newest merge for the marker" {
  land "docs: tweak [skip ci]"
  land "chore: bump version to 1.2.4"

  check

  [ "$status" -eq 0 ]
}

@test "fails when the branch was rewritten and no longer holds the start" {
  git -C "${OTHER}" commit --quiet --amend --allow-empty -m "feat: a different first"
  git -C "${OTHER}" push --quiet --force origin main

  check

  [ "$status" -eq "${EXIT_FAILURE}" ]
}

@test "fails when it cannot fetch the branch" {
  git -C "${WORK}" remote set-url origin "${BATS_TEST_TMPDIR}/gone.git"

  check

  [ "$status" -eq "${EXIT_FAILURE}" ]
}

@test "fails when the branch does not exist on the remote" {
  cd "${WORK}"
  run "${REPO_ROOT}/utils/release_superseded.sh" "${STARTED}" no-such-branch

  [ "$status" -eq "${EXIT_FAILURE}" ]
}
