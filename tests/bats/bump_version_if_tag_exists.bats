#!/usr/bin/env bats
#
# 🔖 utils/bump_version_if_tag_exists.sh — the release sanity check that bumps
#    the version when the tag it is about to cut already exists.
#
# It pushes commits, so the interesting question is not only "does it bump?" but
# "does it stay completely still when it should?".

setup() {
  load 'helpers/common'
  common_setup

  source "${REPO_ROOT}/utils/exit_codes.sh"

  # A git stub with knobs: whether the tag exists, what branch HEAD is on, and
  # how the push goes. GIT_PUSH_OUTPUT is what `git push --porcelain` prints;
  # GIT_PUSH_FAILS makes it exit non-zero after printing it. The supersede
  # question is answered by the real release_superseded.sh, whose fetch this
  # stub always fails, so the stubbed tests can only reach "cannot tell".
  stub git <<'STUB'
case "$1" in
  rev-parse)
    case "$2" in
      HEAD) printf 'started\n' ;;
      *) [[ -n "${GIT_TAG_EXISTS:-}" ]] && exit 0
         exit 1 ;;
    esac ;;
  fetch)
    exit 1 ;;
  symbolic-ref)
    if [[ -n "${GIT_BRANCH:-}" ]]; then printf '%s\n' "${GIT_BRANCH}"; exit 0; fi
    exit 1 ;;
  push)
    [[ -n "${GIT_PUSH_OUTPUT:-}" ]] && printf '%s\n' "${GIT_PUSH_OUTPUT}"
    [[ -n "${GIT_PUSH_FAILS:-}" ]] && exit 1
    exit 0 ;;
  *) exit 0 ;;
esac
STUB
  stub python <<'STUB'
printf '%s\n' "${BUMPED_VERSION:-9.9.9}"
STUB
  stub_silent uv
}

@test "prints the version untouched when the tag does not yet exist" {
  run "${REPO_ROOT}/utils/bump_version_if_tag_exists.sh" 1.2.3

  [ "$status" -eq 0 ]
  [ "$output" = "1.2.3" ]
}

@test "changes nothing at all when the tag does not exist" {
  # The whole point of the guard: a normal release must not acquire a stray
  # commit or a pushed branch.
  run "${REPO_ROOT}/utils/bump_version_if_tag_exists.sh" 1.2.3

  [ "$status" -eq 0 ]
  refute_called git "commit"
  refute_called git "push"
  refute_called git "mkver"
  refute_called uv
}

@test "checks for the tag under its v prefix" {
  run "${REPO_ROOT}/utils/bump_version_if_tag_exists.sh" 1.2.3

  assert_called git "refs/tags/v1.2.3"
}

@test "bumps, commits and pushes when the tag already exists" {
  export GIT_TAG_EXISTS=1 GIT_BRANCH=main BUMPED_VERSION=1.2.4

  run "${REPO_ROOT}/utils/bump_version_if_tag_exists.sh" 1.2.3

  [ "$status" -eq 0 ]
  assert_called git "mkver patch"
  assert_called git "add VERSION uv.lock"
  assert_called git "commit -m chore: bump version to 1.2.4"
  assert_called git "push --porcelain origin HEAD:main"
  assert_called uv "lock"
}

@test "prints the bumped version, not the one it was given" {
  # Everything downstream tags and names the release from this stdout.
  export GIT_TAG_EXISTS=1 GIT_BRANCH=main BUMPED_VERSION=1.2.4

  run "${REPO_ROOT}/utils/bump_version_if_tag_exists.sh" 1.2.3

  [ "$output" = "1.2.4" ]
}

@test "commits as the actions bot rather than whoever ran it" {
  export GIT_TAG_EXISTS=1 GIT_BRANCH=main

  run "${REPO_ROOT}/utils/bump_version_if_tag_exists.sh" 1.2.3

  assert_called git "config user.name github-actions[bot]"
}

@test "falls back to GITHUB_HEAD_REF on a detached CI checkout" {
  # Actions checks out a detached HEAD, so symbolic-ref finds nothing.
  export GIT_TAG_EXISTS=1 GITHUB_HEAD_REF=feature-branch

  run "${REPO_ROOT}/utils/bump_version_if_tag_exists.sh" 1.2.3

  [ "$status" -eq 0 ]
  assert_called git "push --porcelain origin HEAD:feature-branch"
}

@test "falls back to GITHUB_REF_NAME when there is no head ref either" {
  export GIT_TAG_EXISTS=1 GITHUB_REF_NAME=main

  run "${REPO_ROOT}/utils/bump_version_if_tag_exists.sh" 1.2.3

  [ "$status" -eq 0 ]
  assert_called git "push --porcelain origin HEAD:main"
}

@test "refuses to guess when no branch can be determined" {
  export GIT_TAG_EXISTS=1

  run "${REPO_ROOT}/utils/bump_version_if_tag_exists.sh" 1.2.3

  [ "$status" -eq "${EXIT_FAILURE}" ]
  assert_output_contains "Unable to determine branch name"
  refute_called git "commit"
}

@test "takes the commit it started from before it commits the bump" {
  export GIT_TAG_EXISTS=1 GIT_BRANCH=main

  run "${REPO_ROOT}/utils/bump_version_if_tag_exists.sh" 1.2.3

  local head_line commit_line
  head_line="$(calls git | grep -nxF 'rev-parse HEAD' | head -1 | cut -d: -f1)"
  commit_line="$(calls git | grep -n '^commit ' | head -1 | cut -d: -f1)"
  [ -n "${head_line}" ]
  [ "${head_line}" -lt "${commit_line}" ]
}

@test "keeps the push output off stdout, which is the version CI captures" {
  bats_require_minimum_version 1.5.0
  export GIT_TAG_EXISTS=1 GIT_BRANCH=main BUMPED_VERSION=1.2.4 \
    GIT_PUSH_OUTPUT="To origin
=	HEAD:refs/heads/main	[up to date]
Done"

  run --separate-stderr "${REPO_ROOT}/utils/bump_version_if_tag_exists.sh" 1.2.3

  [ "$status" -eq 0 ]
  [ "$output" = "1.2.4" ]
  [[ "$stderr" == *"Done"* ]]
}

@test "fails loudly when the push is rejected" {
  # A silent failure here leaves the tag and the VERSION file disagreeing on
  # the remote, which is precisely the state this script exists to prevent.
  export GIT_TAG_EXISTS=1 GIT_BRANCH=main GIT_PUSH_FAILS=1

  run "${REPO_ROOT}/utils/bump_version_if_tag_exists.sh" 1.2.3

  [ "$status" -eq "${EXIT_FAILURE}" ]
  assert_output_contains "git push failed"
}

@test "does not ask whether it was superseded when the remote refused the push" {
  # A hook or branch protection refusal is not the race, even if the branch
  # has also moved on.
  export GIT_TAG_EXISTS=1 GIT_BRANCH=main GIT_PUSH_FAILS=1 \
    GIT_PUSH_OUTPUT="!	HEAD:refs/heads/main	[remote rejected] (protected branch hook declined)"

  run "${REPO_ROOT}/utils/bump_version_if_tag_exists.sh" 1.2.3

  [ "$status" -eq "${EXIT_FAILURE}" ]
  assert_output_contains "git push failed"
  refute_called git "fetch"
}

@test "asks whether it was superseded after a non-fast-forward rejection" {
  export GIT_TAG_EXISTS=1 GIT_BRANCH=main GIT_PUSH_FAILS=1 \
    GIT_PUSH_OUTPUT="!	HEAD:refs/heads/main	[rejected] (fetch first)"

  run "${REPO_ROOT}/utils/bump_version_if_tag_exists.sh" 1.2.3

  # The stub's fetch fails, so the shared check cannot tell: a failure.
  [ "$status" -eq "${EXIT_FAILURE}" ]
  assert_called git "fetch --quiet --no-tags origin refs/heads/main"
}

# The supersede cases are about what the remote holds, so they run real git
# against a local bare repo, with only the tools that would reach beyond it
# (git-mkver, uv, python) stubbed.
real_git_setup() {
  rm -f "${STUB_BIN}/git"
  export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_SYSTEM=/dev/null
  export GIT_AUTHOR_NAME=Test GIT_AUTHOR_EMAIL=test@example.com
  export GIT_COMMITTER_NAME=Test GIT_COMMITTER_EMAIL=test@example.com
  export GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=init.defaultBranch GIT_CONFIG_VALUE_0=main

  ORIGIN="${BATS_TEST_TMPDIR}/origin.git"
  WORK="${BATS_TEST_TMPDIR}/work"
  OTHER="${BATS_TEST_TMPDIR}/other"
  git init --quiet --bare "${ORIGIN}"
  git clone --quiet "${ORIGIN}" "${WORK}" 2>/dev/null
  printf '1.2.3\n' > "${WORK}/VERSION"
  : > "${WORK}/uv.lock"
  git -C "${WORK}" add VERSION uv.lock
  git -C "${WORK}" commit --quiet -m "feat: first"
  git -C "${WORK}" tag v1.2.3
  git -C "${WORK}" push --quiet origin main
  git clone --quiet "${ORIGIN}" "${OTHER}" 2>/dev/null

  # git finds a stub named git-mkver as the `git mkver` subcommand.
  stub git-mkver <<'STUB'
printf '1.2.4\n' > VERSION
STUB
  export BUMPED_VERSION=1.2.4
}

land() {
  git -C "${OTHER}" commit --quiet --allow-empty -m "$1"
  git -C "${OTHER}" push --quiet origin main
}

release() {
  cd "${WORK}"
  run "${REPO_ROOT}/utils/bump_version_if_tag_exists.sh" 1.2.3
}

@test "real git: releases when nothing else reached the branch" {
  real_git_setup

  release

  [ "$status" -eq 0 ]
  [ "${output##*$'\n'}" = "1.2.4" ]
  [ "$(git -C "${ORIGIN}" log -1 --format=%s main)" = "chore: bump version to 1.2.4" ]
}

@test "real git: stands down when a newer merge beat the push" {
  real_git_setup
  land "Merge pull request #2 from someone/branch"

  release

  [ "$status" -eq "${EXIT_SUPERSEDED}" ]
  assert_output_contains "gained a newer commit"
}

@test "real git: stands down on a non-fast-forward rejection too" {
  # With the newer commit already fetched, git reports non-fast-forward
  # rather than fetch first. Both are the race.
  real_git_setup
  land "Merge pull request #2 from someone/branch"
  git -C "${WORK}" fetch --quiet origin

  release

  [ "$status" -eq "${EXIT_SUPERSEDED}" ]
  assert_output_contains "(non-fast-forward)"
  refute_output_contains "(fetch first)"
}

@test "real git: fails, not stands down, when the only commit on top is a bump" {
  # A re-run of a job that already pushed its bump: no newer run is coming.
  real_git_setup
  land "chore: bump version to 1.2.4"

  release

  [ "$status" -eq "${EXIT_FAILURE}" ]
  assert_output_contains "git push failed"
}

@test "real git: fails when a newer commit is marked [skip ci]" {
  real_git_setup
  land "docs: tweak [skip ci]"

  release

  [ "$status" -eq "${EXIT_FAILURE}" ]
}

@test "real git: fails when the branch was rewritten" {
  real_git_setup
  git -C "${OTHER}" commit --quiet --amend --allow-empty -m "feat: a different first"
  git -C "${OTHER}" push --quiet --force origin main

  release

  [ "$status" -eq "${EXIT_FAILURE}" ]
}

@test "real git: fails when a hook refuses the push, though a newer merge is there" {
  real_git_setup
  land "Merge pull request #2 from someone/branch"
  printf '#!/bin/sh\necho "declined by hook" >&2\nexit 1\n' > "${ORIGIN}/hooks/pre-receive"
  chmod +x "${ORIGIN}/hooks/pre-receive"
  git -C "${WORK}" fetch --quiet origin
  git -C "${WORK}" merge --quiet --ff-only origin/main
  git -C "${WORK}" tag -f v1.2.3 >/dev/null

  release

  [ "$status" -eq "${EXIT_FAILURE}" ]
  assert_output_contains "remote rejected"
}
