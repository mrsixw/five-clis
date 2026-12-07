#!/usr/bin/env bash
# Exit codes shared by the release scripts and the CI steps that run them.
# Source this file; both sides read the same names. Sourcing it twice is safe:
# a script that sources it and then runs another that does, in the same shell,
# would otherwise trip over `readonly`.

if [[ -n "${EXIT_CODES_LOADED:-}" ]]; then
  return 0
fi
# shellcheck disable=SC2034  # Read by the guard above on the next source.
readonly EXIT_CODES_LOADED=1

# shellcheck disable=SC2034  # Read by the scripts and workflow steps that source this.
readonly EXIT_FAILURE=1
# The branch gained a newer commit that will get a release run of its own. The
# run for that commit releases everything this one would have, so this one
# stops.
# shellcheck disable=SC2034
readonly EXIT_SUPERSEDED=3
