# The app layer

`fiveclis.app` is the layer you write your CLI with. One call says who the app is and brings every built-in flag and command. Commands are plain functions that are handed the resolved settings, and you never import `click`.

```python
from fiveclis import app

cli = app.new("fries", help="Burger places near you.")
```

## What it is for

A CLI built on fiveclis needs the same plumbing every time: `--config`, `--theme`, `--no-colour`, caching flags, `completions`, `update`, `config show|init|update`, a `Settings` object resolved from flags and the config file, and a few chores after the command finishes. `app.new` attaches all of it, so what you write is the commands.

Do not use it for something that is not a command-line app. The standalone parts of the library (cache, config, XDG, the updater) work without it.

## A worked example

A small app with two commands, an argument, options and a global flag of its own:

```python
import json

from fiveclis import app

cli = app.new("fries", help="Burger places near you.")
cli.global_flag("--json", help="Print results as JSON.")

# name: open now?
PLACES = {
    "leeds": {"Burger Shack": True, "Patty Palace": False},
    "york": {"Fry Lab": True},
}


@cli.command()
@app.argument("place")
@app.option("--radius", default="1km", help="How far to look.")
@app.option("--limit", type=int, default=5, help="Most places to list.")
@app.flag("--open-now", help="Only places that are open.")
def near(settings, place, radius, limit, open_now):
    """List burger places near PLACE."""
    found = PLACES.get(place.lower())
    if found is None:
        app.fail(f"no places known near {place!r}")
    app.info(f"Looking within {radius}...")
    names = [name for name, is_open in found.items() if is_open or not open_now]
    names = names[:limit]
    if settings.options["json"]:
        app.echo(json.dumps(names))
    else:
        for name in names:
            app.echo(name)
    settings.items_processed = len(names)


@cli.command()
@app.option("--ttl", type=app.TTL, default="1h", help="How long to keep answers.")
def keep(settings, ttl):
    """Say how long answers are kept."""
    app.echo(f"{ttl} seconds")


if __name__ == "__main__":
    cli()
```

Run as written (with `NO_COLOR` set, so the output has no escapes. It was run as `python fries.py`, so Click showed `fries.py` as the program name; it is written `fries` below):

```text
$ fries near Leeds
Looking within 1km...
Burger Shack
Patty Palace
$ fries near Leeds --radius 5km --limit 1
Looking within 5km...
Burger Shack
$ fries near Leeds --open-now
Looking within 1km...
Burger Shack
$ fries --json near Leeds
Looking within 1km...
["Burger Shack", "Patty Palace"]
$ fries near Hull
Error: no places known near 'Hull'
$ fries keep --ttl 0
Usage: fries keep [OPTIONS]
Try 'fries keep --help' for help.

Error: Invalid value for '--ttl': TTL must be positive, got '0'
$ fries keep --ttl 5m
300 seconds
$ fries --debug-summary near York
Looking within 1km...
Fry Lab
🐛 Debug summary
  Total elapsed:   0.00s
  Items processed: 1
  Cache:           disabled
$ fries near --help
Usage: fries near [OPTIONS] PLACE

  List burger places near PLACE.

Options:
  --radius TEXT    How far to look.  [default: 1km]
  --limit INTEGER  Most places to list.  [default: 5]
  --open-now       Only places that are open.
  -h, --help       Show this message and exit.
```

`Looking within...` went to stderr and the places to stdout. `near Hull` exited 1 and `keep --ttl 0` exited 2. With `json = true` in `~/.config/fries/config.toml`, `fries near York` prints `["Fry Lab"]` without the flag: a global option falls back to the config file.

Here `cli` is the `App` that `app.new()` returns, and its `.command()` and `.group()` register commands on it.

## Splitting an app across files

When one file is too many, write each command with the free-standing `app.command()` and `app.group()`, and add them to the app in one place. Three files:

```python
# main.py
from fiveclis import app

import near
import show

cli = app.new("fries", help="Burger places near you.")
cli.add_command(near.near)
cli.add_command(show.show, default=True)

if __name__ == "__main__":
    cli()
```

```python
# near.py
from fiveclis import app

PLACES = {"leeds": ["Burger Shack", "Patty Palace"], "york": ["Fry Lab"]}


@app.command()
@app.argument("place")
@app.option("--limit", type=int, default=5, help="Most places to list.")
def near(settings, place, limit):
    """List burger places near PLACE."""
    found = PLACES.get(place.lower())
    if found is None:
        app.fail(f"no places known near {place!r}")
    for name in found[:limit]:
        app.echo(name)
    settings.items_processed = len(found[:limit])
```

```python
# show.py
from fiveclis import app

TOWNS = ["Leeds", "York"]


@app.command()
def show(settings):
    """List every town fries knows."""
    for town in TOWNS:
        app.echo(town)
```

Run as written, with `NO_COLOR` set, as `python main.py`:

```text
$ fries
Leeds
York
$ fries show
Leeds
York
$ fries near Leeds --limit 1
Burger Shack
$ fries --debug-summary near York
Fry Lab
🐛 Debug summary
  Total elapsed:   0.00s
  Items processed: 1
  Cache:           disabled
$ fries near Hull
Error: no places known near 'Hull'
```

The command modules import `fiveclis` and nothing of yours, so imports point one way: `main.py` imports the commands, and they never import it back. Registration is explicit, in one place, instead of a side effect of importing a module. A command is never tied to one app, even after it is added: the app is found when the command runs, so the same one can be added to two apps and each runs it with its own features and identity.

## The contract

### `app.new`

```python
new(app_name, *, help=None, binary_name=None, envvar_prefix=None,
    version=None, update_repo=None, features=DEFAULT_FEATURES) -> App
```

Calls [`configure`](app-context.md) with the identity arguments, then returns an `App`. `help` is the text at the top of `--help`. `features` chooses the built-ins. `Feature.UPDATES` is dropped automatically when there is no `update_repo`.

`App` is a `click.Group`, named after the binary. Every run of it happens inside its own identity, so two apps built in one process each see their own `current_app()`.

The group callback resolves `Settings` once from flags, the config file and defaults. `completions` and `update` run before that, so a broken config file cannot block them. `--version` prints `<binary>, version <version>`. `-h` works as well as `--help`.

### Features

`app.Feature` is a `StrEnum`. `app.DEFAULT_FEATURES` is every member except `WHIMSY`.

| Feature | Brings |
| --- | --- |
| `CONFIG` | `--config`, `config show/init/update`, and reading the config file |
| `THEMES` | `--theme` |
| `CACHE` | `--cache/--no-cache`, `--cache-ttl`, and the Cache row of the debug summary |
| `UPDATES` | `update`, the end-of-run update notice, `--no-update-check`, `--update-summary`. Dropped when `update_repo` is `None`. |
| `COMPLETIONS` | `completions SHELL` |
| `DEBUG_SUMMARY` | `--debug-summary` |
| `WHIMSY` | `--seasonal-colours`, `--seasonal-calendar`, hidden `--burger`/`--cake`, and the once-a-year gifts |

`--no-colour`, `--no-color`, `NO_COLOR` and `<PREFIX>_NO_COLOUR` are always there. They are not a feature.

Whimsy is off unless you ask for it ([ADR 0004](../adr/0004-whimsy-off-by-default.md)), and seasonal colours count as whimsy. five-clis opts in with `features=app.DEFAULT_FEATURES | {app.Feature.WHIMSY}`.

A disabled feature's options and commands do not appear, and its config keys are not read (they stay in `settings.cfg`). Its `Settings` fields are inert: `update_check` is `False` without `UPDATES`, `seasonal_colours` and `whimsy` are `False` without `WHIMSY`, `cache_enabled` is `False` without `CACHE`. With `CONFIG` off no file is read and `cfg` is `{}`.

### Commands and groups

```python
@cli.command(default=False)
@app.argument("place")
def near(settings, place): ...
```

`app.command()` makes a command, free of any app, and `App.command()` does the same and adds it to that app. Either way the function is handed the resolved `Settings` as its first argument. It works with or without brackets, and takes Click's own keywords such as a name.

- **`cli.add_command(cmd, name=None, *, default=False)`** adds a command made with `app.command()` or `app.group()`, and takes `default` like `@cli.command(default=True)` does. Settings and the chores come from the app the command is running under, found when it runs. A fiveclis command run under a plain `click.Group` raises `RuntimeError`, naming `app.new()`. The free decorators take no `default=`, because a default belongs to the group a command is added to: `@app.command(default=True)` raises a `TypeError` that points to `cli.add_command(cmd, default=True)` and `@cli.command(default=True)`. A default is remembered by the name it was added under, so adding another command under that name replaces it as the default.
- **`default=True`** runs that command when the app is invoked with no subcommand. At most one command is the default, and a second raises `ValueError` when it is defined. A default command that has a required argument or option with no default also raises `ValueError`, because it could never run bare. The check runs again before the default runs, in case a decorator stacked above `@cli.command()` added a parameter.
- **Names.** A command or group named `config`, `completions` or `update` raises `ValueError` when it is defined, while that built-in's feature is on. The message names the feature to turn off. `cli.add_command(...)` is held to the same rule.
- **With no default**, a bare invocation prints the help and exits 0.
- **`app.group()` and `App.group()`** make a group, a namespace for commands. Its own function takes no `settings` (a zero-argument function is right). The commands inside it are handed `Settings` just as top-level ones are, and one of them may be `default=True` for the group. A group has the same `command()`, `group()` and `add_command()` as the app, nested to any depth. A group cannot itself be the default command.
- **End-of-run chores** run after a command made with `command()` returns normally: the update notice, the whimsy, and the debug summary. They run once per invocation, after the outermost command, however commands chain with `ctx.invoke`. They do not run after a failure, a group callback or a built-in (`config *`, `completions`, `update`).

Commands feed the debug summary through `Settings`: set `settings.items_processed` and add labelled rows to `settings.summary_rows`.

### The app's own global options

```python
cli.global_option("--region", default="eu", help="Where to look.")
cli.global_flag("--json", help="Print results as JSON.")
```

`App.global_option(*param_decls, config_key=None, **kwargs)` adds an option before the subcommand, next to the built-ins. `App.global_flag` is the same for an on/off flag. A global option cannot be `required` or `expose_value=False`, because it must be able to come from the config file and `completions` and `update` run without it, and its name and config key must not collide with an active built-in's. The value ends up in `settings.options`, keyed by the Click parameter name (`settings.options["region"]`), resolved flag, then config file, then default. A config-file value is read exactly as if it had been typed on the command line: a string or number goes through the option's type and callback, a list only for an option that takes several, a flag needs a real TOML boolean, and a boolean, table or date for anything else is an error. A bad value stops the run with `<key> in the config file: ...`. The config-file key is `config_key`, or the long option's name without its dashes (`region`, `json`).

### Arguments, options and types

| Name | Is |
| --- | --- |
| `app.argument(...)` | `click.argument`, same parameters |
| `app.option(...)` | `click.option`, same parameters. Shows the default in `--help` for an option that has a plain default, unless you pass `show_default`. Flags, counts and options without a default show none. |
| `app.flag(*decls, help=None, **kwargs)` | An on/off flag, off unless given. `app.flag("-n", "--dry-run", help="...")`; other Click keywords such as `hidden=True` pass through. |
| `app.TTL` | A cache lifetime such as `300`, `5m`, `2h`. Gives an `int` of seconds. A bad value is a usage error naming the option. |
| `app.ExistingFile` | A path that exists and is not a directory. Gives a `str`. |
| `app.ExistingDir` | A path that exists and is a directory. Gives a `str`. |
| `app.Path` | Any path. Gives a `pathlib.Path`. |
| `app.Choice(choices)` | One of a list of strings, or of a `StrEnum` class's values, in any case. Gives the `str` as the list spells it. |

### Output and errors

| Name | Does |
| --- | --- |
| `app.echo(text="", *, nl=True)` | Data to stdout. Colour escapes are stripped when stdout is piped, or with `--no-colour`. |
| `app.info(text, *, nl=True)` | A progress message to stderr, in cyan. |
| `app.warn(text, *, nl=True)` | A warning to stderr, in the theme's warn colour. |
| `app.fail(message, *, code=None, param=None)` | Stops the run. Prints `Error: <message>` to stderr and exits with `code`, or `ExitCode.FAILURE`. With `param="--ttl"` it is a usage error naming the parameter and exits 2, unless `code` is given. |

`info` and `warn` follow the resolved colour setting. In a command with no `Settings` (such as `update`), they use the flag and environment decision. Outside any command they honour `NO_COLOR`, and `<PREFIX>_NO_COLOUR` when an app has been configured, and then Click's own detection.

`app.ExitCode` is the library's `ExitCode` (`OK`, `FAILURE`), also importable from `fiveclis.constants`.

`fail` is the only error path the layer provides. It does not catch `ValueError` or any other exception, so an unexpected error shows its traceback.

## Configuration

The built-in options take their config keys from their names: `theme`, `no-colour`, `cache`, `cache-ttl`, `no-update-check`, `update-summary`, `debug-summary`, and with `WHIMSY` `seasonal-colours` and `seasonal-calendar`. `config init` writes a template that names your app and its environment variables, with only the options and section headings of the features you kept, and `config update` adds any of those that are missing from an existing file. Neither writes your own global options, so document those yourself. A misplaced-key warning (an option written below a `[table]`) covers the same keys plus your global options.

| Variable | Effect |
| --- | --- |
| `NO_COLOR` | Any non-empty value turns colour off. |
| `<PREFIX>_NO_COLOUR` | The same, for this app. |
| `<PREFIX>_NO_UPDATE_CHECK` | Any non-empty value skips the update check (with `UPDATES`). |

The prefix comes from `envvar_prefix` ([AppContext](app-context.md)). An option written below a `[table]` in the config file is read as part of the table, so the run warns and names it.

## Dropping down to Click

Nothing the layer builds hides Click:

- `App` is a `click.Group`, and `app.option` and the rest return Click's own objects. Click's shell completion, `CliRunner` and `utils/generate_man_page.py` work unchanged.
- A plain Click command can be added with `cli.add_command(...)`. It runs, and receives the resolved `Settings` as `ctx.obj` the Click way (with `@click.pass_obj`). It does not get the end-of-run chores, because only commands made with `App.command()` do.

```python
import click

@click.command()
@click.pass_obj
def plain(settings):
    """A command written with Click alone."""
    click.echo(settings.theme_name)

cli.add_command(plain)
```

- Click's exceptions work too: `app.fail` raises `click.ClickException` and `click.BadParameter`, and raising them yourself behaves the same.
- A command that does not need Settings can still use `app.echo` and the rest. They read the current Click context when there is one.

## Testing your app

Drive it with `CliRunner`, which is Click's own, and fake only what lies beyond it, such as HTTP and the environment:

```python
from click.testing import CliRunner

result = CliRunner().invoke(cli, ["--no-colour", "near", "Leeds"])
assert result.stdout == "Burger Shack\nPatty Palace\n"
```

Each app runs as its own identity, so a test can build several. `app.new` also sets the process-wide identity, as `configure` does, so a suite that builds apps in tests should put the previous identity back afterwards with `override_app`.
