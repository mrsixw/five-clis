# 0008. Standalone subpackages inside one distribution

## Status

Accepted, 2026-12-06.

## Context

Some of the library's parts are useful without the rest: output rendering, terminal links and the seasonal palettes. They could each be published as their own package.

## Decision

Ship one distribution, `fiveclis`, with internal subpackages:

- `fiveclis.core`: XDG paths, file helpers, logging, cache, updater, config. It does not depend on Click or on `fiveclis.app`.
- `fiveclis.render`, `fiveclis.term` and `fiveclis.seasonal`: standalone. They import nothing from the rest of fiveclis and do not depend on Click.
- `fiveclis.app`: the Click layer, and the only part that imports `click`.

A test enforces that the standalone subpackages stay standalone and that only `fiveclis.app` imports `click`. One of them is split into its own distribution only when something outside the five-clis apps needs it, and then with a [uv workspace](https://docs.astral.sh/uv/concepts/projects/workspaces/) in this repository.

## Evidence

- Each extra package needs its own versioning, CI, PyPI releases and compatibility pins.
- The release pipeline computes one version per repository with `git mkver`, from a single `VERSION` file. Several packages in one repository would need per-package tags.
- No project outside five-clis and its four sibling apps uses any of these parts today.

## Alternatives considered

- **Several packages from the start.** Rejected: the release overhead is paid immediately for a benefit nobody needs yet.
- **One package with no internal boundaries.** Rejected: a later split would mean untangling imports first.

## Consequences

- Splitting a subpackage later is mostly moving a directory, because the boundary test has kept it self-contained.
- Splitting means solving per-package versioning at that point ([issue 94](https://github.com/mrsixw/five-clis/issues/94)).
