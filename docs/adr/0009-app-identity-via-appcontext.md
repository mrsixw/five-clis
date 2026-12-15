# 0009. App identity is configured once, as a process-wide AppContext

## Status

Accepted, 2026-12-11.

## Context

[ADR 0001](0001-library-plus-copier-template.md) makes `fiveclis` a library that other apps build on. A library cannot know the name of the app built on it, yet five modules read it from `constants.py`:

- `xdg.py` builds every directory and the dotfile name from `APP_NAME`.
- `logger.py` names its logger with `APP_NAME` and its file with `LOG_FILENAME`.
- `updater.py` uses `APP_NAME` for the installed version and `UPDATE_CHECK_REPO` and `RELEASE_ASSET_URL` for releases.
- `config.py` also reads the installed version from `APP_NAME`.
- `cache.py` and `ui.py` reach their directories through `xdg.py`, so they depend on it indirectly.

`pkg_version(APP_NAME)` is also wrong once the library and the app are different distributions: it asks for the version of the app's own package, which the library has no way to name.

The library should be simple to bootstrap and stay out of the way for whoever builds an app on it, whether the owner or an AI agent: one line of set-up, derived defaults, and an error that says exactly what to call when set-up is missing. It is built for one short-lived CLI per process, so identity is set once at start-up and only read after that.

## Decision

The app says who it is with one call, and the library reads it back:

```python
from fiveclis.context import configure

configure("myapp")
```

1. **`fiveclis.context.configure(app_name, *, binary_name=None, envvar_prefix=None, version=None, update_repo=None)`** builds a frozen `AppContext`, stores it in a module-level variable and returns it. Only `app_name` is required. The rest are derived: `binary_name` is `app_name`; `envvar_prefix` is `binary_name` upper-cased with `-` as `_`; `version` is the installed version of the distribution named `app_name`, or `unknown` when there is none; `update_repo` is `None`. A blank `app_name`, a given but blank `binary_name`, `envvar_prefix` or `version`, and an `update_repo` that is blank or not `owner/repo` raise `ValueError`.
2. **`current_app()`** returns the stored context. Called before `configure`, it raises `AppNotConfiguredError`, whose message says what to call: `call fiveclis.context.configure("<your app name>") once at start-up, before using the library`.
3. **Library functions take no identity argument.** `get_cache_dir()`, `read_cache(key, ttl)`, `check_for_update(show_summary=...)` and `get_logger()` call `current_app()` themselves, which keeps their signatures as they were before this change. `get_logger()` returns `logging.getLogger(current_app().app_name)`.
4. **`cli.py` calls `configure` once, at import time,** from `constants.py`. It is the only module, with `constants.py` itself, that reads `APP_NAME`, `BINARY_NAME`, `ENVVAR_PREFIX`, `LOG_FILENAME` or `UPDATE_CHECK_REPO`. A test reads the source with `ast` and enforces it. Commands that need identity call `current_app()`.
5. **Last call wins.** A second `configure` replaces the first.
6. **`override_app(app)`** is a context manager for tests. It sets a context (`None` means "not configured") and restores the previous one, including "not configured", on exit, even when the block raises. An autouse fixture in `tests/conftest.py` runs every test as the five-clis identity.
7. **`update_repo` may be `None`,** which disables update checks and self-update: no request is made and `update` says the app has no release repository. A `version` that cannot be compared with a release, such as `unknown`, is also refused.
8. **The default config template stays where it is.** Its content belongs to the app and will have to be passed in too, which is left to [issue 90](https://github.com/mrsixw/five-clis/issues/90). This change only stops `config.py` reading identity from `constants.py`.

`LOG_FILENAME` and `RELEASE_ASSET_URL` are no longer constants: they are derived (`AppContext.log_filename`, `AppContext.release_asset_url`), so each has one definition.

## Evidence

- Every function that reads identity today is reached from a command that runs once per process and exits.
- An earlier version of this change passed an `AppContext` as the first argument of every function. It worked, but every caller had to thread it, and each wrapper function in an app had to carry it as well. That plumbing is the cost of starting a new app on the library, paid before anything works.
- Tests that fake identity today patch module attributes such as `get_cache_dir`. With `override_app` they substitute one value and drive the public function.

## Alternatives considered

- **An explicit `app` argument on every function.** The cleanest for a library hosting several apps, and rejected for that reason alone: it is plumbing every caller must thread, which makes a new app harder to bootstrap, to buy a capability nobody needs. Several apps in one process is not a goal.
- **A `contextvars.ContextVar`.** Rejected: per-thread and per-task values are not needed, because identity is set once and read-only. That holds even with the bounded thread pool of [ADR 0007](0007-no-async-back-end.md), whose workers only read it. A `ContextVar` set in the main thread is also invisible in a new thread, which would make the thread-pool case worse, not better.
- **Zero-config detection** from `sys.argv[0]` or `__main__`. Rejected for now: it is magic that guesses wrong, such as under `python -m`, a symlinked binary or a test runner. It could be added later as the default for `app_name`, without changing anything above.
- **Subclassing,** with the app overriding class attributes. Rejected: it turns identity into a type, so the app has to be defined before anything can be called.

## Consequences

- One app per process. Using the library for two apps at once is explicitly unsupported, and `configure` does not detect it: the last call simply wins.
- A missing `configure` fails with `AppNotConfiguredError` at first use, not at import, and the message names the fix.
- The identity is process-wide state, so tests must isolate it. `override_app` and the autouse fixture do that.
- Adding a field to `AppContext` changes no function signature. A field added to it needs a default, or every app that builds one directly breaks.
- Phase 2 moves the default config template in as another input ([issue 90](https://github.com/mrsixw/five-clis/issues/90)), and the subpackage layout of [ADR 0008](0008-subpackages-in-one-distribution.md) ([issue 100](https://github.com/mrsixw/five-clis/issues/100)) can move `context.py` without changing any call.
