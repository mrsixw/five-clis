# 0002. The template lives in its own repo, mrsixw/fries

## Status

Accepted, 2026-12-06.

## Context

Once five-clis becomes a library ([ADR 0001](0001-library-plus-copier-template.md)), the scaffolding it carries as a GitHub template needs a new home, and the library needs a demo app that shows it in use.

## Decision

The Copier template lives in its own repository, [mrsixw/fries](https://github.com/mrsixw/fries). With its default answers it renders **fries**, a real app that shows opening times for burger places near a location, using OpenStreetMap data. The template's CI renders the defaults and runs the generated app's tests.

## Evidence

- Copier versions a template by its repository's git tags, and `copier update` moves an app between those tags.
- In the five-clis repository those tags would be library releases. Template-only changes would then force a library release, and library releases would look like template updates.

## Alternatives considered

- **A `template/` directory inside five-clis.** Rejected because the library and the template would share one version stream (see Evidence).
- **A separate, unnamed template plus a separate demo repo.** Rejected: two repos to keep in step, and the demo would not prove the template works.

## Consequences

- fries is both a template and an app. Its own code must stay generic enough that the template's other answers render a sensible starting point.
- Other apps ([paper](https://github.com/mrsixw/paper), [cricket](https://github.com/mrsixw/cricket), [chip-paper](https://github.com/mrsixw/chip-paper)) are generated from fries, so they exercise the template as a user would.
- five-clis stops being a GitHub template once the move is complete.
