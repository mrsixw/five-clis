# 0004. Whimsy is off by default in the library

## Status

Accepted, 2026-12-06.

## Context

five-clis, breakfast and grind ship seasonal colours, holiday gifts and recipe easter eggs, and they are on by default. That suits the owner's own apps, but a library's defaults are read as its recommended behaviour by anyone else who adopts it.

## Decision

In the library, every whimsical feature is off unless the app turns it on. An app enables whimsy with one setting, and users can still switch it off through config, flags and environment variables as today.

## Evidence

- The seasonal calendar code is identical in five-clis, breakfast and grind (see the survey in [ADR 0001](0001-library-plus-copier-template.md)).
- The holiday gifts and recipe easter eggs live in the `ui.py` of five-clis, breakfast and grind.
- These features reflect the owner's taste rather than a convention that users of other CLIs would expect.

## Alternatives considered

- **On by default, as today.** Rejected: a surprising default for other adopters.
- **A separate whimsy package.** Deferred: [ADR 0008](0008-subpackages-in-one-distribution.md) keeps `fiveclis.seasonal` splittable if that is ever wanted.

## Consequences

Each existing app that uses whimsy must enable it when it migrates, or its behaviour changes. The migration issue ([issue 93](https://github.com/mrsixw/five-clis/issues/93)) checks for this.
