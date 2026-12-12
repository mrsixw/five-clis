# AppContext

`fiveclis.context.AppContext` says who the app is: its names, its version and where its releases live. You build one, once, and pass it as the first argument to every library function that needs to know.

## What it is for

The library puts files under your app's name (`~/.cache/<app>`, `~/.config/<app>`, a log in the state directory), reads your app's own environment variables and looks for your app's releases. It cannot guess any of that, so you say it.

Do not use it for settings that come from the user, such as a theme or a cache TTL. Those belong to `Settings`, resolved from flags and the config file, and `Settings` carries the `AppContext` as `settings.app`.

## A worked example

```python
from fiveclis.cache import read_cache, write_cache
from fiveclis.context import AppContext
from fiveclis.logger import configure, get_logger
from fiveclis.updater import check_for_update
from fiveclis.xdg import get_cache_dir

app = AppContext(
    app_name="myapp",
    binary_name="my-app",
    envvar_prefix="MY_APP",
    version="0.1.0",
    update_repo=None,  # no releases to check
)

configure(app)  # logs to <state dir>/myapp/myapp.log
get_logger(app).info("starting")

write_cache(app, "greeting", {"text": "hello"})
print(read_cache(app, "greeting", ttl=60))
print(get_cache_dir(app).name, app.log_filename, app.no_colour_envvar)
print(check_for_update(app))
```

Run with `XDG_CACHE_HOME` and `XDG_STATE_HOME` pointing at a scratch directory, it prints:

```text
{'text': 'hello'}
myapp myapp.log MY_APP_NO_COLOUR
None
```

In a real app, build the context in your `cli.py`, read the version from your own distribution, and keep it on your `Settings`. `build_app_context` in `src/fiveclis/cli.py` is the template's version.

## The contract

`AppContext` is a frozen dataclass: build it, do not change it. Two with the same fields compare equal.

| Field | Type | Meaning |
| --- | --- | --- |
| `app_name` | `str` | Directory and config identity. Names the directories under the XDG cache, config and state roots, the `.<app_name>.toml` dotfile and the logger. |
| `binary_name` | `str` | The executable as the user types it. Names the release asset and the shell completion program. |
| `envvar_prefix` | `str` | Prefix of the app's environment variables, such as `FIVE_CLIS`. |
| `version` | `str` | The app's own installed version. Read it from your own distribution, not the library's. |
| `update_repo` | `str` or `None` | `owner/repo` on GitHub that publishes releases. Defaults to `None`. |

Derived properties, computed from those fields:

| Property | Value |
| --- | --- |
| `log_filename` | `<app_name>.log` |
| `no_colour_envvar` | `<envvar_prefix>_NO_COLOUR` |
| `no_update_check_envvar` | `<envvar_prefix>_NO_UPDATE_CHECK` |
| `completion_var` | `_<BINARY_NAME>_COMPLETE`, upper-cased with `-` as `_`: the variable Click checks to enter completion mode. It comes from `binary_name`, not `envvar_prefix`. |
| `latest_release_url` | `https://github.com/<update_repo>/releases/latest` |
| `latest_release_api_url` | `https://api.github.com/repos/<update_repo>/releases/latest` |
| `release_asset_url` | `https://github.com/<update_repo>/releases/latest/download/<binary_name>` |

### When `update_repo` is `None`

The app has no GitHub releases to check. Then:

- the three release properties are `None`;
- `get_latest_version(app)` and `check_for_update(app)` return `None` without making a request;
- `perform_update(app, path)` returns `UpdateStatus.UNKNOWN` without making a request.

An `app.version` that does not parse as a version, such as the `unknown` that `cli.py` falls back to when the app is not installed, also makes `check_for_update` return `None`.

### Where it is accepted

As the first argument, never as separate strings:

- `xdg`: `get_cache_dir`, `get_config_dir`, `get_config_paths`, `get_state_dir`
- `logger`: `get_logger`, `configure`
- `cache`: `read_cache`, `write_cache`, `clear_cache`
- `config`: `load_config`, `show_config`, `update_config`, `write_default_config`
- `updater`: `get_latest_version`, `check_for_update`, `perform_update`
- `ui`: `has_shown_holiday_gift`, `mark_holiday_gift_shown`

## Configuration

`AppContext` has no config keys. It names the environment variables the library reads, from `envvar_prefix`:

| Variable | Effect |
| --- | --- |
| `<PREFIX>_NO_COLOUR` | Any non-empty value turns colour off, like `NO_COLOR`. |
| `<PREFIX>_NO_UPDATE_CHECK` | Any non-empty value skips the update check. |

The directories also honour the standard `XDG_CACHE_HOME`, `XDG_CONFIG_HOME` and `XDG_STATE_HOME`, which must be absolute paths.

Why identity is passed in and not read from a global: [ADR 0009](../adr/0009-app-identity-via-appcontext.md).
