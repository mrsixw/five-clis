# API guide

How to use the `fiveclis` library, written for a person building a CLI with it. Docstrings remain the line-by-line reference; these pages explain what each part is for and how the parts fit together.

**fiveclis is an opinionated layer on top of [Click](https://click.palletsprojects.com/).** The aim is that you write your app with fiveclis alone: its own way of declaring the app, commands, arguments and options, printing results and reporting errors, with caching, config files, XDG directories, logging, self-update, themes and completions already wired in. Click stays underneath ([ADR 0005](../adr/0005-stay-on-click.md)), and you can drop down to it for anything fiveclis does not wrap.

That wrapping is [the app layer](app.md): `fiveclis.app`. [ADR 0010](../adr/0010-wrap-click-in-an-app-layer.md) records why.

The library is being built ([roadmap](../design/library-roadmap.md)), so this guide grows with it. Today everything is a flat module in `fiveclis`. The subpackages described in [ADR 0008](../adr/0008-subpackages-in-one-distribution.md) arrive with [issue 100](https://github.com/mrsixw/five-clis/issues/100), and these pages will then be updated to the new import paths.

## How the pieces fit

Start with one line, before anything else in your app runs:

```python
from fiveclis import app

cli = app.new("myapp")
```

That calls `configure("myapp")`, which stores [`AppContext`](app-context.md): who the app is, once for the process, and then attaches every built-in flag and command ([the app layer](app.md)). A library cannot know the name of the app built on it, so it asks `current_app()` wherever it needs the name, and nothing is passed around.

```text
cli.py calls app.new("fiveclis", ...) once, at import, which calls configure
  └─ current_app() is read by
       ├─ xdg.py      directories and config search paths
       ├─ logger.py   get_logger(), configure()
       ├─ cache.py    read_cache(key, ttl)
       ├─ config.py   load_config(), update_config()
       ├─ updater.py  check_for_update(), perform_update(path)
       └─ ui.py       once-a-year gift state
```

Functions that need no identity, such as `parse_ttl` and the colour helpers in `ui.py`, never touch it. Calling one that does before `configure` raises `AppNotConfiguredError`, with the line to add.

This is one app per process. Tests run as the five-clis app through an autouse fixture, and use `override_app` to run as another.

The default config template names the configured app, but its options are the built-in ones ([issue 90](https://github.com/mrsixw/five-clis/issues/90) tracks letting an app add its own). The values in `constants.py` are what `cli.py` reads to make its `app.new` call.

## What each page covers

Each public part of the library gets one page. Each page has these sections:

1. **What it is for,** and when not to use it.
2. **A worked example:** short, complete and runnable.
3. **The contract:** what you pass in, what you get back, and which errors it raises.
4. **Configuration:** config keys and environment variables, if any.

## Pages

| Page | Covers |
| --- | --- |
| [The app layer](app.md) | `app.new`, commands (also free-standing, to split an app across files), arguments, options, output, errors and the built-in features |
| [AppContext](app-context.md) | `configure`, `current_app`, `override_app` and the app's identity |

## Keeping it current

A pull request that changes a documented part updates its page in the same pull request, and one that creates a new public part adds its page. Its worked example is run once during review, so every example is known to work.
