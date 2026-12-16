# 0010. Wrap Click in an app layer

## Status

Accepted, 2026-12-15. Extends [ADR 0005](0005-stay-on-click.md).

## Context

[ADR 0005](0005-stay-on-click.md) kept Click as the engine. It did not say how an app author meets it. Before this layer, an app built on the library was a plain Click app that rebuilt the same plumbing by hand: the `--config` option and its errors, the theme, colour and cache flags, `completions`, `update` and `config`, a `Settings` object, and the update notice and debug summary after each command. All of that lived only in five-clis' own `cli.py`, wired to the five-clis app.

## Decision

`fiveclis.app` wraps the Click surface an app normally touches, and an app is written with it alone.

1. **Wrap, do not expose.** `app.new(...)` returns the group, `@cli.command()` hands the function its `Settings` (and the free-standing `app.command()`, added with `cli.add_command`, does the same for an app split across files), and `app.argument`, `app.option`, `app.flag`, the types, `app.echo`, `app.info`, `app.warn` and `app.fail` carry the house opinions. A normal app never imports `click`.
2. **The drop-down guarantee.** The wrapping never traps an author. `App` is a real `click.Group`, so `add_command`, `CliRunner`, Click's shell completion and the man page generator work unchanged. A plain Click command can be added and receives `Settings` as `ctx.obj`. It simply does not get the automatic chores. The layer never catches `ValueError` or `Exception`, so a bug still shows a traceback.
3. **Features are opt-out, and whimsy is opt-in.** Each built-in capability is a `Feature`, on by default and removable. Whimsy, which includes seasonal colours, the recipe easter eggs and the gifts, is the exception and is off unless the app asks ([ADR 0004](0004-whimsy-off-by-default.md)). A disabled feature's options and commands do not appear, its config keys are not read, and its `Settings` fields stay inert. `--no-colour` is not a feature, because an app cannot sensibly refuse it.
4. **End-of-run chores are automatic.** After a command made with `App.command()` returns normally, the update notice, the whimsy and the debug summary run, once, after the outermost command. Authors never call a `finish_run`. Commands feed the debug summary through `Settings`.
5. **Each app is its own identity.** An `App` keeps the `AppContext` that `configure` returned and runs inside it, so two apps in one process do not see each other.
6. **The config template follows the features.** `config init` and `config update` offer only the options of the enabled features, and the layer refuses a user command that would shadow an active built-in, naming the feature to turn off.
7. **Apps add their own global options** with `App.global_option` and `App.global_flag`. Their values land in `Settings.options`, resolved flag, then config file, then default. A value from the config file goes through the option's own type, and a flag must be a real boolean.

## Evidence

- The five-clis demo app, `cli.py`, is rebuilt on the layer with no `import click`, and its unit, end-to-end and shell suites pass with the same assertions.
- The plumbing the layer takes over is the part of the worked example in [AppContext](../api/app-context.md) that every app would otherwise copy.
- [Fries](https://github.com/mrsixw/fries/issues/8), the first real user, needs the same flags and commands under a different name.

## Alternatives considered

- **Expose Click and document the plumbing.** Rejected: every app copies it, and each copy drifts.
- **Hide Click completely.** Rejected: an app that needs a Click feature the layer does not wrap would have no way out. The drop-down guarantee is the price of wrapping.
- **Features opt-in.** Rejected: an app that wants the usual CLI would list eight names. Opting out of one is rarer than wanting all of them.
- **Chores called by hand.** Rejected: five-clis' own `finish_run` was easy to forget, and then the update notice or the debug summary silently went missing.
- **One identity per process only.** Rejected for the app itself: two apps in one test run is ordinary. The process-wide identity remains for library code called outside an app.

## Consequences

- Only `fiveclis.app` depends on Click for its commands, which is the boundary [ADR 0005](0005-stay-on-click.md) drew.
- A command made with a plain Click decorator gets no chores. This is documented as the drop-down path.
- A group made by `App.group()` is a namespace: its function does not receive `Settings`, only its commands do.
- Moving to another framework later would mean re-implementing this one module, not every command.
