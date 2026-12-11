#!/usr/bin/env bash
# Exit codes shared by the release scripts and the CI steps that run them.
# Source this file; both sides read the same names. Sourcing it twice is safe:
# each name is defined only if it is not already set, so a script that sources
# it and then runs another that does, in the same shell, cannot trip over
# `readonly` -- even when only some of the names were set beforehand.

# shellcheck disable=SC2034  # Read by the scripts and workflow steps that source this.
[[ -n "${EXIT_OK+set}" ]] || readonly EXIT_OK=0
# shellcheck disable=SC2034
[[ -n "${EXIT_FAILURE+set}" ]] || readonly EXIT_FAILURE=1
# The branch gained a newer commit that will get a release run of its own. The
# run for that commit releases everything this one would have, so this one
# stops.
# shellcheck disable=SC2034
[[ -n "${EXIT_SUPERSEDED+set}" ]] || readonly EXIT_SUPERSEDED=3
