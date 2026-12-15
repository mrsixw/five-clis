# AppContext

One line of set-up tells the library who your app is:

```python
from fiveclis.context import configure

configure("myapp")
```

After that every part of the library that needs your app's name, version or release repository reads it back with `current_app()`. You never pass it around.

## What it is for

The library puts files under your app's name (`~/.cache/<app>`, `~/.config/<app>`, a log in the state directory), reads your app's own environment variables and looks for your app's releases. It cannot guess any of that, so you say it once.

It is built for one short-lived CLI per process. Do not use it for settings that come from the user, such as a theme or a cache TTL: those belong to `Settings`, resolved from flags and the config file.

## A worked example

```python
from fiveclis.cache import read_cache, write_cache
from fiveclis.context import configure, current_app
from fiveclis.logger import configure as start_logging
from fiveclis.logger import get_logger
from fiveclis.updater import check_for_update
from fiveclis.xdg import get_cache_dir

configure("myapp")  # the one line of set-up

start_logging()  # logs to <state dir>/myapp/myapp.log
get_logger().info("starting")

write_cache("greeting", {"text": "hello"})
print(read_cache("greeting", ttl=60))
print(get_cache_dir().name, current_app().log_filename)
print(check_for_update())  # None: no update_repo was given
```

Run with `XDG_CACHE_HOME` and `XDG_STATE_HOME` pointing at a scratch directory, it prints:

```text
{'text': 'hello'}
myapp myapp.log
None
```

In the template app, `src/fiveclis/cli.py` makes the same call once at import time, from `constants.py`, and nothing else in the package names the app.

## A whole Click app

fiveclis is meant to be an opinionated layer that wraps Click, so you write your app with fiveclis alone and drop down to Click only when you need to. That layer is [issue 110](https://github.com/mrsixw/five-clis/issues/110). Until it lands, a real CLI is a plain [Click](https://click.palletsprojects.com/) app with `configure` at the top, which calls the library's functions.

This one has a global `--config` option and two commands, one of them taking an argument and two options:

```python
import click

from fiveclis.cache import clear_cache, parse_ttl, read_cache, write_cache
from fiveclis.config import load_config
from fiveclis.context import configure
from fiveclis.logger import configure as start_logging
from fiveclis.logger import get_logger

configure("myapp")  # before any command runs

DEFAULT_TTL = "1h"


def cache_key(word):
    """The cache key for WORD, refusing anything but letters."""
    if not word.isalpha():
        raise click.BadParameter("letters only", param_hint="WORD")
    return f"word-{word}"


@click.group()
@click.option(
    "--config",
    "config_path",
    type=click.Path(exists=True, dir_okay=False),
    help="A TOML config file.",
)
@click.pass_context
def main(ctx, config_path):
    """Look words up, remembering the answers."""
    start_logging()
    try:
        ctx.obj = load_config(config_path)  # {} when there is no config file
    except ValueError as err:
        raise click.ClickException(str(err)) from err


@main.command()
@click.argument("word")
@click.option("--ttl", default=None, help="How long an answer is kept, such as 5m.")
@click.option("--shout", is_flag=True, help="Print the answer in capitals.")
@click.pass_obj
def lookup(cfg, word, ttl, shout):
    """Look WORD up, from the cache if it is fresh."""
    key = cache_key(word)
    try:
        seconds = parse_ttl(ttl if ttl is not None else cfg.get("ttl", DEFAULT_TTL))
    except ValueError as err:
        if ttl is not None:
            raise click.BadParameter(str(err), param_hint="--ttl") from err
        raise click.ClickException(f"ttl in the config file: {err}") from err

    entry = read_cache(key, ttl=seconds)
    if entry is None:
        get_logger().info("looking up %s", word)
        entry = {"word": word, "letters": len(word)}
        write_cache(key, entry)
        click.echo("(fetched)", err=True)

    text = f"{entry['word']} has {entry['letters']} letters"
    click.echo(text.upper() if shout else text)


@main.command()
@click.argument("word")
def forget(word):
    """Drop WORD from the cache."""
    click.echo("forgotten" if clear_cache(cache_key(word)) else "nothing to forget")


if __name__ == "__main__":
    main()
```

```text
$ myapp lookup chips
(fetched)
chips has 5 letters
$ myapp lookup chips --shout
CHIPS HAS 5 LETTERS
$ myapp lookup chips --ttl 0
Error: Invalid value for --ttl: TTL must be positive, got '0'
$ myapp lookup ../chips
Error: Invalid value for WORD: letters only
$ myapp forget chips
forgotten
```

`(fetched)` goes to stderr and the answer to stdout. A `ttl = "5m"` line in the config file sets the default, and `--ttl` beats it.

`cache_key` is there because the cache does not yet make keys safe, so a key built from user input could reach outside the cache directory ([issue 111](https://github.com/mrsixw/five-clis/issues/111)).

Most of this is plumbing that issue 110 moves into the library: the `--config` option and its errors, logging set-up, turning `ValueError` into a Click error, and the flags and commands five-clis' own [`cli.py`](../../src/fiveclis/cli.py) already has, such as `--theme`, `--no-colour`, `completions`, `update` and `config`. After it, the two commands are what you write.

## The contract

### `configure`

```python
configure(app_name, *, binary_name=None, envvar_prefix=None,
          version=None, update_repo=None) -> AppContext
```

Builds the context, stores it as the process-wide identity and returns it. A second call replaces the first: the last call wins. A blank `app_name`, or a blank `binary_name`, `envvar_prefix` or `version` that is given, raises `ValueError`: an empty string is a mistake, not a request for the default. So does an `update_repo` that is blank (pass `None` to turn updates off) or is not exactly `owner/repo`.

| Parameter | Meaning | Default when left out |
| --- | --- | --- |
| `app_name` | Directory and config identity. Names the directories under the XDG cache, config and state roots, the `.<app_name>.toml` dotfile and the logger. Required. | none |
| `binary_name` | The executable as the user types it. Names the release asset and the shell completion program. | `app_name` |
| `envvar_prefix` | Prefix of the app's environment variables. | `binary_name` upper-cased, `-` as `_`: `my-tool` gives `MY_TOOL` |
| `version` | The app's own installed version. | The installed version of the distribution named `app_name`, or `unknown` if there is none |
| `update_repo` | `owner/repo` on GitHub that publishes releases. | `None`, which turns update checks off |

### `current_app`

`current_app() -> AppContext` returns the stored context. Before `configure` has been called it raises `AppNotConfiguredError`:

```text
call fiveclis.context.configure("<your app name>") once at start-up, before using the library
```

### `AppContext`

A frozen dataclass with the five fields above. Two with the same fields compare equal. Derived properties:

| Property | Value |
| --- | --- |
| `log_filename` | `<app_name>.log` |
| `no_colour_envvar` | `<envvar_prefix>_NO_COLOUR` |
| `no_update_check_envvar` | `<envvar_prefix>_NO_UPDATE_CHECK` |
| `completion_var` | `_<BINARY_NAME>_COMPLETE`, upper-cased with `-` as `_`: the variable Click checks to enter completion mode. It comes from `binary_name`, not `envvar_prefix`. |
| `latest_release_url` | `https://github.com/<update_repo>/releases/latest` |
| `latest_release_api_url` | `https://api.github.com/repos/<update_repo>/releases/latest` |
| `release_asset_url` | `https://github.com/<update_repo>/releases/latest/download/<binary_name>` |

The three release properties are `None` when `update_repo` is `None`.

### When `update_repo` is `None`

The app has no GitHub releases to check. Then `get_latest_version()` and `check_for_update()` return `None`, and `perform_update(path)` returns `UpdateStatus.UNKNOWN`, all without making a request. The template's `update` command says the app has no release repository.

A `version` that does not parse as a version, such as the `unknown` used when the app is not installed as a distribution, makes `check_for_update()` return `None` and `perform_update(path)` return `UpdateStatus.ERROR`, again without a request.

### `override_app`

`override_app(app)` is a context manager for tests: it sets `app` as the identity inside the block and restores the previous one afterwards, including "not configured", even if the block raises. `override_app(None)` means "not configured", for testing the error.

```python
from dataclasses import replace
from fiveclis.context import current_app, override_app

with override_app(replace(current_app(), update_repo=None)):
    ...  # the library sees an app with no release repository
```

```python
with override_app(None):
    with pytest.raises(AppNotConfiguredError):
        current_app()
```

## Testing your app

Tests that import a helper module without importing `cli.py` would never see your `configure(...)` call, and would hit `AppNotConfiguredError`. Give the suite an identity with an autouse fixture in `tests/conftest.py`:

```python
@pytest.fixture(autouse=True)
def _app_identity():
    with override_app(AppContext("myapp", "myapp", "MYAPP", "1.0.0")):
        yield
```

Keep the real `configure(...)` call in your `cli.py`, not in a package `__init__`: in five-clis the package is also the library, so configuring there would make importing the library set an app identity. The template's own `tests/conftest.py` does exactly this, as the five-clis app.

## Configuration

`AppContext` has no config keys. It names the environment variables the library reads, from `envvar_prefix`:

| Variable | Effect |
| --- | --- |
| `<PREFIX>_NO_COLOUR` | Any non-empty value turns colour off, like `NO_COLOR`. |
| `<PREFIX>_NO_UPDATE_CHECK` | Any non-empty value skips the update check. |

The directories also honour the standard `XDG_CACHE_HOME`, `XDG_CONFIG_HOME` and `XDG_STATE_HOME`, which must be absolute paths.

Why identity is configured once, process-wide, and not passed to every function: [ADR 0009](../adr/0009-app-identity-via-appcontext.md).
