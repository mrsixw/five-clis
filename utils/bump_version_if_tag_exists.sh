#!/usr/bin/env bash
set -euo pipefail

# shellcheck source=SCRIPTDIR/exit_codes.sh
source "$(dirname "$0")/exit_codes.sh"

# A porcelain ref line for a push refused because the remote moved on.
readonly NON_FAST_FORWARD_PATTERN='^!.*\[rejected\] \((fetch first|non-fast-forward)\)'

version="$1"

if git rev-parse -q --verify "refs/tags/v${version}" >/dev/null; then
  branch_name="$(git symbolic-ref --quiet --short HEAD || true)"
  branch_name="${branch_name:-${GITHUB_HEAD_REF:-${GITHUB_REF_NAME:-}}}"

  if [[ -z "${branch_name}" ]]; then
    echo "Unable to determine branch name for release version bump" >&2
    exit "${EXIT_FAILURE}"
  fi

  # Taken before the bump commit: the commit this run's release is built from.
  started_from="$(git rev-parse HEAD)"

  git config user.name "github-actions[bot]"
  git config user.email "github-actions[bot]@users.noreply.github.com"
  git mkver patch >/dev/null
  version=$(python utils/read_version.py)
  uv lock
  git add VERSION uv.lock
  git commit -m "chore: bump version to ${version}" >/dev/null
  # --porcelain gives a stable ref line to read. Its output is the log, so it
  # goes to stderr: stdout is the version string CI captures.
  push_status=0
  push_output="$(git push --porcelain origin "HEAD:${branch_name}" 2>&1)" || push_status=$?
  [[ -z "${push_output}" ]] || printf '%s\n' "${push_output}" >&2
  if [[ "${push_status}" -ne 0 ]]; then
    # Only "someone else got there first" can be the race. A hook or branch
    # protection refusal ("remote rejected") is a real failure.
    if grep -Eq "${NON_FAST_FORWARD_PATTERN}" <<<"${push_output}"; then
      superseded_status=0
      "$(dirname "$0")/release_superseded.sh" "${started_from}" "${branch_name}" ||
        superseded_status=$?
      if [[ "${superseded_status}" -eq "${EXIT_SUPERSEDED}" ]]; then
        echo "${branch_name} gained a newer commit while this run was releasing;" \
          "the run for that commit releases this one's changes too" >&2
        exit "${EXIT_SUPERSEDED}"
      fi
    fi
    echo "git push failed; version bump commit not pushed" >&2
    exit "${EXIT_FAILURE}"
  fi
fi

printf '%s\n' "$version"
