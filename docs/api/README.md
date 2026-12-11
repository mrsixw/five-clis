# API guide

How to use the `fiveclis` library, written for a person building a CLI with it. Docstrings remain the line-by-line reference; these pages explain what each part is for and how the parts fit together.

The library is being built ([roadmap](../design/library-roadmap.md)), so this guide grows with it. Today everything is a flat module in `fiveclis`. The subpackages described in [ADR 0008](../adr/0008-subpackages-in-one-distribution.md) arrive with [issue 100](https://github.com/mrsixw/five-clis/issues/100), and these pages will then be updated to the new import paths.

## How the pieces fit

Start from [`AppContext`](app-context.md): one frozen object saying who the app is, built once and passed to everything that needs it. A library cannot know the name of the app built on it, so nothing in the library reads the app's name from a global.

```text
cli.py builds an AppContext (names, version, update repo)
  └─ carried to subcommands on Settings, as settings.app
       ├─ xdg.py      directories and config search paths   <- app
       ├─ logger.py   get_logger(app), configure(app)       <- app
       ├─ cache.py    read_cache(app, key, ttl)             <- app
       ├─ config.py   load_config(app, ...)                 <- app
       ├─ updater.py  check_for_update(app, ...)            <- app
       └─ ui.py       once-a-year gift state, per app       <- app
```

Every function that needs identity takes `app` as its first argument. Functions that need none, such as `parse_ttl` and the colour helpers in `ui.py`, do not.

Two things are not passed in yet: the default config template, which is still written into `config.py` ([issue 90](https://github.com/mrsixw/five-clis/issues/90)), and the values in `constants.py`, which `cli.py` reads to build the `AppContext`.

## What each page covers

Each public part of the library gets one page. Each page has these sections:

1. **What it is for,** and when not to use it.
2. **A worked example:** short, complete and runnable.
3. **The contract:** what you pass in, what you get back, and which errors it raises.
4. **Configuration:** config keys and environment variables, if any.

## Pages

| Page | Covers |
| --- | --- |
| [AppContext](app-context.md) | Who the app is, passed to everything that needs it |

## Keeping it current

A pull request that changes a documented part updates its page in the same pull request, and one that creates a new public part adds its page. Its worked example is run once during review, so every example is known to work.
