# 0001. Publish five-clis as a library plus a Copier template

## Status

Accepted, 2026-12-06. Tracked by the [fiveclis as a library](https://github.com/mrsixw/five-clis/milestone/1) milestone.

## Context

five-clis is a GitHub template. Each CLI made from it ([grind](https://github.com/mrsixw/grind), [jeeves](https://github.com/mrsixw/jeeves)) is a copy, and two older CLIs it was extracted from ([breakfast](https://github.com/mrsixw/breakfast), [gh-snitch](https://github.com/mrsixw/gh-snitch)) carry their own versions of the same modules. A fix to the cache, updater or XDG handling has to be applied by hand to every copy, and some copies never get it.

## Decision

Split five-clis in two:

- **A library, `fiveclis`, published on PyPI.** It holds the runtime code: XDG paths, logging, cache, updater, config, output rendering, terminal links, seasonal palettes and the Click app layer.
- **A Copier template** for everything a package cannot ship: Makefile, CI, release pipeline, installer, shell tests, end-to-end harness and agent instructions. `copier update` carries template changes into existing apps.

The four apps then migrate onto both, one at a time.

## Evidence

A survey on 2026-12-05 compared each app's shared modules with five-clis, line by line after replacing app names:

| Module | breakfast | jeeves | gh-snitch | grind |
| --- | --- | --- | --- | --- |
| `logger` | 85% | 91% | 25% | 100% |
| `xdg` | 74% | 81% | 27% | 93% |
| `updater` | 75% | 73% | 50% | 97% |
| `cache` | 19% | 87% | none | 100% |
| `ui` | 40% | 55% | 2% | 86% |
| `config` | 17% | 32% | 3% | 53% |

It also found:

- Output rendering written four times: breakfast `renderers.py`, jeeves `render.py`, gh-snitch `ui.py` and grind `tables.py`, all on `tabulate`.
- OSC 8 hyperlinks written four times.
- The seasonal calendar code identical in breakfast, grind and five-clis.

## Alternatives considered

- **Stay a template.** Copies keep drifting; this is the problem being solved.
- **A framework that owns `main()`,** where an app only declares commands and a back end. Rejected: the first app that needs something the framework did not anticipate has to fight it. The library is layered instead, so an app can use one module or all of them.
- **Ship the scaffolding inside the package.** A package cannot carry a Makefile, CI workflows or an installer, hence the separate template.

## Consequences

- A published API is a commitment. A breaking change is a major release that every app has to absorb, so the library stays on 0.x until the migrations have shown the API holds steady ([issue 94](https://github.com/mrsixw/five-clis/issues/94)).
- Module identity can no longer come from `constants.py`. App identity must be passed in (see [issue 89](https://github.com/mrsixw/five-clis/issues/89)).
- Each migration must keep the app's existing tests passing unchanged.
