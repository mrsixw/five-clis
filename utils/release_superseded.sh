#!/usr/bin/env bash
#
# release_superseded.sh <started_from_sha> <branch>
#
# Whether <branch> on origin has gained a newer commit that will get a release
# run of its own, so that run releases everything the one that started from
# <started_from_sha> would have. Two merges close together do that.
#
# Exit status:
#   0                 not superseded: carry on releasing
#   EXIT_SUPERSEDED   superseded: stand down
#   EXIT_FAILURE      cannot tell (fetch failed) or the branch was rewritten

set -euo pipefail

# shellcheck source=SCRIPTDIR/exit_codes.sh
source "$(dirname "$0")/exit_codes.sh"

# The subject prefix of the commits the release job itself pushes. Their push
# starts no release run (the job skips them), so they never count as newer.
readonly BUMP_SUBJECT_PREFIX="chore: bump version"
# GitHub does not start workflow runs for a push whose head commit message
# carries one of these.
readonly SKIP_MARKER_PATTERN='\[(skip ci|ci skip|no ci|skip actions|actions skip)\]'
# GitHub also skips a push whose head commit message ends with this trailer.
readonly SKIP_CHECKS_TRAILER_PATTERN='^[[:space:]]*skip-checks:[[:space:]]*true[[:space:]]*$'

started_from="$1"
branch="$2"

git fetch --quiet --no-tags origin "refs/heads/${branch}" || exit "${EXIT_FAILURE}"
tip="$(git rev-parse FETCH_HEAD)" || exit "${EXIT_FAILURE}"

if [[ "${tip}" == "$(git rev-parse "${started_from}^{commit}")" ]]; then
  exit "${EXIT_OK}"
fi

# A rewritten branch is a real problem, not a newer merge.
if ! git merge-base --is-ancestor "${started_from}" "${tip}"; then
  echo "${branch} no longer contains ${started_from}; it was rewritten" >&2
  exit "${EXIT_FAILURE}"
fi

# Newest first. Only the newest commit that is not a bump commit matters: its
# own run releases everything beneath it, and a skip marker on it means that
# run never starts.
while read -r commit; do
  subject="$(git log -1 --format=%s "${commit}")"
  [[ "${subject}" == "${BUMP_SUBJECT_PREFIX}"* ]] && continue
  # Captured first: grep -q exits early, and under pipefail the writer's
  # SIGPIPE on a long message would read as "no marker".
  message="$(git log -1 --format=%B "${commit}")"
  if grep -Eiq "${SKIP_MARKER_PATTERN}" <<<"${message}" ||
    grep -Eiq "${SKIP_CHECKS_TRAILER_PATTERN}" <<<"${message}"; then
    exit "${EXIT_OK}"
  fi
  exit "${EXIT_SUPERSEDED}"
done < <(git rev-list "${started_from}..${tip}")

# Nothing but bump commits on top: nothing newer to release.
exit "${EXIT_OK}"
