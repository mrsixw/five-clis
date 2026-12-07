# 0003. Keep our own XDG module rather than `platformdirs`

## Status

Accepted, 2026-12-06.

## Context

`src/fiveclis/xdg.py` resolves config, cache and state directories from the XDG Base Directory variables, falling back to `~/.config`, `~/.cache` and `~/.local/state` on every platform. As a library, fiveclis could instead depend on [platformdirs](https://github.com/tox-dev/platformdirs).

## Decision

Keep our own module. Make it library-ready by having it receive the app's identity from its caller instead of importing `APP_NAME` from `constants.py`. How identity is passed is settled in [issue 98](https://github.com/mrsixw/five-clis/issues/98).

## Evidence

- On macOS, `platformdirs` puts config and state under `~/Library/Application Support` and caches under `~/Library/Caches`.
- All five CLIs, and the users who already have config files, use the XDG paths on macOS too.
- The module is 62 lines, so maintaining it costs little.

## Alternatives considered

- **`platformdirs` everywhere.** Rejected: on macOS it would move every existing user's config and cache.
- **`platformdirs` with its XDG-on-macOS behaviour forced.** Rejected: more configuration than the code it replaces.

## Consequences

Windows paths remain whatever the XDG fallbacks produce. If Windows support becomes a goal, revisit this with a new ADR.
