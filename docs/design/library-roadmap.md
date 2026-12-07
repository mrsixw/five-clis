# Library roadmap

How five-clis becomes the `fiveclis` library and a Copier template, and how the existing apps move onto them. The work is tracked in the [fiveclis as a library](https://github.com/mrsixw/five-clis/milestone/1) milestone, and the decisions behind it are in [`docs/adr/`](../adr/).

## Goal

- `fiveclis` is published on PyPI and holds the runtime code (see [ADR 0001](../adr/0001-library-plus-copier-template.md)).
- [mrsixw/fries](https://github.com/mrsixw/fries) is the Copier template for the scaffolding. Its default answers render the fries demo app (see [ADR 0002](../adr/0002-separate-template-repo-fries.md)).
- [grind](https://github.com/mrsixw/grind), [jeeves](https://github.com/mrsixw/jeeves), [breakfast](https://github.com/mrsixw/breakfast) and [gh-snitch](https://github.com/mrsixw/gh-snitch) run on both, each with its existing tests passing unchanged.

## Phases

| Phase | Issue | Outcome |
| --- | --- | --- |
| 0 | [Issue 88](https://github.com/mrsixw/five-clis/issues/88) | Decisions recorded as ADRs, a pending trusted publisher configured on PyPI (the name is only claimed by the first upload, in Phase 3), and the fixes that must land before the move. |
| 1 | [Issue 89](https://github.com/mrsixw/five-clis/issues/89) | Modules take app identity from an `AppContext` instead of `constants.py`. Subpackages with enforced boundaries ([ADR 0008](../adr/0008-subpackages-in-one-distribution.md)). |
| 2 | [Issue 90](https://github.com/mrsixw/five-clis/issues/90) | The code the apps duplicate comes in: renderers, terminal links, providers, a concurrency helper ([ADR 0007](../adr/0007-no-async-back-end.md)), schema-driven config and a pytest plugin for the end-to-end harness. |
| 3 | [Issue 91](https://github.com/mrsixw/five-clis/issues/91) | `fiveclis` 0.1 on PyPI ([ADR 0006](../adr/0006-package-name-fiveclis.md)). |
| 4 | [Issue 92](https://github.com/mrsixw/five-clis/issues/92) | The fries template complete: it depends on `fiveclis` from PyPI rather than this repository's `main`, its CI renders it and runs the generated app's tests, and the four demo apps work towards their own `v0.1` milestones. The template's scaffolding starts much earlier, in wave 2 below. |
| 5 | [Issue 93](https://github.com/mrsixw/five-clis/issues/93) | The four apps migrated, in the order grind, jeeves, breakfast, gh-snitch. |
| 6 | [Issue 94](https://github.com/mrsixw/five-clis/issues/94) | 1.0, once the API has held steady across the migrations. |

Each phase issue lists the other open issues folded into it.

## The apps built on the template

| App | Theme | Data source | When |
| --- | --- | --- | --- |
| [fries](https://github.com/mrsixw/fries) | Burger places and their opening times | OpenStreetMap through Overpass and Nominatim | Starts with Phase 0; moves onto the library after Phase 1 |
| [paper](https://github.com/mrsixw/paper) | Books | Open Library | After Phase 2 |
| [cricket](https://github.com/mrsixw/cricket) | Is it cricket weather? | Open-Meteo | After Phase 2 |
| [chip-paper](https://github.com/mrsixw/chip-paper) | News | RSS and Atom feeds the user chooses | After Phase 2 |

OpenStreetMap, Open Library and Open-Meteo are free and need no API key. chip-paper's sources are whatever feeds the user configures, so they have whatever access rules those feeds set. paper, cricket and chip-paper wait for Phase 2 so that they use the shared renderers instead of writing their own.

## Order of work

Work runs in waves. Within a wave, changes that touch different files run in parallel. These four waves cover Phases 0 and 1 and get fries running on the library; the waves for Phases 2 to 6 will be planned when Phase 1 is done.

1. **Wave 1:** the Phase 0 fixes ([issue 74](https://github.com/mrsixw/five-clis/issues/74), [issue 75](https://github.com/mrsixw/five-clis/issues/75), [issue 77](https://github.com/mrsixw/five-clis/issues/77), [issue 86](https://github.com/mrsixw/five-clis/issues/86)) and the fries domain code.
2. **Wave 2:** magic numbers ([issue 73](https://github.com/mrsixw/five-clis/issues/73)), which touches almost every file, alongside the fries template scaffolding.
3. **Wave 3:** Phase 1 as a stack of three pull requests: `AppContext`, then no Click in the leaf modules, then subpackages and the boundary test. Each changes no behaviour.
4. **Wave 4:** fries moves onto the library, depending on this repository's `main` until 0.1 is published.

## How a change is made

1. **Spec.** Each change starts from an issue with acceptance criteria.
2. **Implement.** The change is made on a branch named `issue-<N>_<short_desc>`, with `make format && make lint && make test` passing, plus `make bats` and `make e2e` where they apply. In the same pull request, a change that makes a design decision adds an ADR, and a change to a documented part of the API updates its page in [`docs/api/`](../api/).
3. **Review.** It is reviewed against AGENTS.md, then by a model from a different family.
4. **Merge.** The owner does the final review and merges, one pull request at a time. Every merge to `main` cuts a release, and merges that land close together can break the release job ([issue 84](https://github.com/mrsixw/five-clis/issues/84)).
