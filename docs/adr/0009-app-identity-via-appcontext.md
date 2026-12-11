# 0009. App identity is passed in as an AppContext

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

## Decision

The app builds one frozen dataclass, `fiveclis.context.AppContext`, once, in `cli.py`, and passes it explicitly. Its fields are `app_name`, `binary_name`, `envvar_prefix`, `version` and `update_repo`. Values computed from them, such as the log file name and the release asset URL, are properties of it.

The rules, settled in the [issue 98 discussion](https://github.com/mrsixw/five-clis/issues/98):

1. **Every core function that needs identity takes `app: AppContext` as its first argument:** `get_cache_dir(app)`, `read_cache(app, key, ttl)`, `check_for_update(app, ...)`. Never separate strings such as `app_name`, so adding a field later changes no signature.
2. **The logger is looked up, not created at import.** The module-level `logger = logging.getLogger(APP_NAME)` becomes `get_logger(app)`, which returns `logging.getLogger(app.app_name)`. That removes the last module-level state that depended on identity.
3. **`version` is a plain string, read once in `cli.py`** from the app's own distribution, replacing the `pkg_version(APP_NAME)` calls in `config.py` and `updater.py`.
4. **`update_repo` may be `None`,** which disables update checks and self-update, so an app with no GitHub releases is a supported shape.
5. **The default config template stays where it is.** Its content belongs to the app and will have to be passed in too, which is left to [issue 90](https://github.com/mrsixw/five-clis/issues/90) rather than growing this change. This change only stops `config.py` reading identity from `constants.py`.
6. **`AppContext` travels to subcommands on `Settings`** as `settings.app`. Commands that run before `Settings` exists, such as `update` and `completions`, take it from `ctx.meta`.
7. **No module other than `cli.py` and `constants.py` imports `APP_NAME`, `BINARY_NAME`, `ENVVAR_PREFIX`, `LOG_FILENAME` or `UPDATE_CHECK_REPO`.** A test reads the source with `ast` and enforces it.

`LOG_FILENAME` and `RELEASE_ASSET_URL` are no longer constants: they are derived, so they have one definition (`AppContext.log_filename`, `AppContext.release_asset_url`).

## Evidence

- Nothing outside `cli.py` needs identity from anywhere but its caller. Every function that reads a constant today is reached from a command that could have handed it over.
- Tests that fake identity today patch module attributes such as `get_cache_dir`. With an argument, they build an `AppContext` and drive the public function.

## Alternatives considered

- **A module-level global,** set once at start-up and read by the modules. Rejected: the library cannot work until the app has set it, so a missing call fails at first use and not at import; two apps cannot share one process, which breaks any test that checks two of them against each other and any tool that hosts several CLIs; and tests must set and restore it, so one that forgets leaks into the next.
- **A `contextvars.ContextVar`.** Rejected for the same hidden-input reason: a function's behaviour would depend on something that does not appear in its signature. It fixes the leak between threads and tasks, which this synchronous library does not have ([ADR 0007](0007-no-async-back-end.md)), and it adds a second failure, a `LookupError` when a function is called outside the context that set it.
- **Separate string arguments** (`get_cache_dir(app_name)`). Rejected: each new field, such as a vendor directory or a second environment prefix, would change the signature of every function on the path to it.
- **Subclassing,** with the app overriding class attributes. Rejected: it turns identity into a type, so the app has to be defined before anything can be called, and a test needs a new class for each variation.

## Consequences

- Explicit passing is a longer signature and one more argument at every call site. That is the price of a library function whose inputs are all visible and whose tests need no set-up or tear-down.
- Adding a field to `AppContext` changes no function signature.
- Two apps can run in one process with separate directories, logs and caches, and a test covers it.
- Phase 2 moves the default config template in as another input ([issue 90](https://github.com/mrsixw/five-clis/issues/90)), and the subpackage layout of [ADR 0008](0008-subpackages-in-one-distribution.md) ([issue 100](https://github.com/mrsixw/five-clis/issues/100)) can move `AppContext` without changing the shape of any call.
- `AppContext` is part of the public API from now on. A field added to it needs a default, or every app that builds one breaks.
