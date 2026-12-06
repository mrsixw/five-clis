# 0005. Stay on Click

## Status

Accepted, 2026-12-06.

## Context

A library is a natural moment to change command framework. [Typer](https://typer.tiangolo.com/) and [Cyclopts](https://github.com/BrianPugh/cyclopts) declare commands from type hints and need less code per command.

## Decision

The library's app layer stays on [Click](https://click.palletsprojects.com/).

## Evidence

- All five CLIs use Click, and their tests drive it through `CliRunner`.
- Shell completions, man page generation (`utils/generate_man_page.py`) and the `Settings` plumbing through `ctx.obj` are all built on Click.
- Typer is itself built on Click, so moving gains the declaration style but keeps the same engine.

## Alternatives considered

- **Typer.** Rejected for now: every command in every app would need rewriting during a migration that is meant to change no behaviour.
- **Cyclopts.** Rejected for the same reason, and it would also replace the completion and man page tooling.

## Consequences

Only `fiveclis.app` depends on Click. The standalone subpackages ([ADR 0008](0008-subpackages-in-one-distribution.md)) must not, so they stay usable from any framework.
