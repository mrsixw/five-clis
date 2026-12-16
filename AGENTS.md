# Agent Instructions

## Project Overview
- **five-clis** is a batteries-included Python CLI template (named after Five Guys: burgers, shakes & fries → five CLI essentials).
- Built with Python and Click. Full infrastructure: themes, seasonal colours, caching, config files, XDG dirs, shell completions, auto-update checks, CI, release pipeline.
- Package structure: code in `src/fiveclis/`, tests in `tests/`.
- Use this as a GitHub template to scaffold new CLI apps.

## Project Structure
- `src/fiveclis/` — package source code
  - `app.py` — the app layer wrapping Click: `app.new()`, `@cli.command()` and free-standing `app.command()`/`app.group()` added with `cli.add_command()` (handed `Settings`), `argument`/`option`/`flag`, types, `echo`/`info`/`warn`/`fail`, `Feature`s, and the built-in flags and commands. See `docs/api/app.md`
  - `cli.py` — the demo app, written on `app.py` with no `import click` (replace `greet` with your own commands)
  - `context.py` — `AppContext`: app identity (names, version, update repo), configured once in `cli.py` through `app.new(...)` (which calls `configure`) and read back with `current_app()`. Only `cli.py` and `constants.py` may read `APP_NAME`, `BINARY_NAME`, `ENVVAR_PREFIX` or `UPDATE_CHECK_REPO`
  - `settings.py` — `Settings` dataclass resolved from flags + config file, handed to commands made with `@cli.command()` as their first argument
  - `ui.py` — Terminal themes, seasonal colour system (SEASONAL_PALETTES, PRIDE_RAINBOW, HOLI_RAINBOW, THEMES registry)
  - `config.py` — TOML configuration loader
  - `cache.py` — Generic TTL disk cache
  - `updater.py` — GitHub release update checker
  - `logger.py` — File logging setup
  - `xdg.py` — XDG base directory support
- `tests/` — pytest suite mirroring src modules
- `pyproject.toml` — project metadata, dependencies, tool config
- `VERSION` — static file containing the current version string
- `Makefile` — build, test, lint, format targets
- `utils/` — helper scripts for release management

## Environment
- Python >= 3.11
- Package manager: **uv** (not pip). Use `uv sync`, `uv run`, etc.

## Common Commands
- `make test` — run tests (`uv run pytest -v`)
- `make bats` — run the shell script tests (`npx --yes bats tests/bats`)
- `make lint` — check linting and formatting (includes `shellcheck` and `spell`)
- `make shellcheck` — static analysis for every shell source, the same pinned
  `shellcheck` version CI runs
- `make spell` — spell check, the same `typos` version CI runs
- `make format` — auto-fix lint and formatting
- `make build` — build a shiv executable
- `make e2e` — build, then run the end-to-end suite against the built binary

## Module API contract
- A leading `_` means "internal to this module". Anything a sibling module
  imports must not have one, and must appear in that module's `__all__`.
- Every module in `src/fiveclis/` declares `__all__`. Add new public names to it.
- Reach other modules through their public names only. If you need something a
  module keeps private, widen that module's API deliberately — rename it and add
  it to `__all__` — rather than reaching past the underscore. A private name you
  had to import was never really private.
- The same applies to third-party libraries: depend on their documented API, not
  on internals that can change in a patch release.
- `tests/test_public_api.py` enforces the first two. Tests may still reach into
  the internals of the module they test — that boundary is not policed.

## Decisions and API docs
- Read [`docs/adr/`](docs/adr/) and [`docs/design/library-roadmap.md`](docs/design/library-roadmap.md) before planning a change to the library's shape.
- **A pull request that makes a design decision adds an ADR** in `docs/adr/`: a hard-to-reverse choice, a surprising constraint, or a material trade-off. Most pull requests need none. Never rewrite an accepted ADR; supersede it with a new one, as [`docs/adr/README.md`](docs/adr/README.md) describes.
- **A pull request that changes a part of the library documented in [`docs/api/`](docs/api/) updates that part's page** in the same pull request, keeping its worked example runnable. A pull request that creates a new public part of the library adds its page. Pages start with `AppContext` in [issue 98](https://github.com/mrsixw/five-clis/issues/98); fixes to the CLI template before then need none.

## Agent Instruction Files
`AGENTS.md` is the single source of truth. `CLAUDE.md`, `GEMINI.md` and
`.github/copilot-instructions.md` are symlinks to it, so there is one file to
edit and drift between them is impossible.

- `AGENTS.md` — canonical. Read natively by Codex and most other agents
- `CLAUDE.md` → symlink — Claude Code
- `GEMINI.md` → symlink — Gemini
- `.github/copilot-instructions.md` → symlink — GitHub Copilot

`AGENTS.md` is the canonical file because Codex, Copilot and others read that
name natively, and it is the emerging cross-tool convention. The three tools
that insist on their own filename get a symlink instead of a copy.

On Windows, git checks symlinks out as plain text files containing the target
path unless `core.symlinks=true` and Developer Mode are both enabled.

## Testing
Three layers. Choose by what is under test, not by what is easiest to write.

| Layer | Covers | Location | Command |
| --- | --- | --- | --- |
| Unit | Python code, in process | `tests/test_*.py` | `make test` |
| End-to-end | The built binary, seen from outside | `tests/e2e/` | `make e2e` |
| Shell | Every shell script | `tests/bats/` | `make bats` |

### Unit tests — pytest
- Drive the code through its public boundary — the Click command through `CliRunner`, or a module's public functions — and fake only what lies beyond it: HTTP (`requests-mock`), the clock (`freezegun`), the filesystem (`tmp_path`), the environment (`monkeypatch.setenv`). Never mock the package's own modules, config loader or private functions. This is the `boundary-testing` skill's rule.
- Assert on what a caller can observe: exit code, output, files written, requests sent.
- **If it fakes any part of the system under test, it is a unit test** and belongs here, not in `tests/e2e/`.

### End-to-end tests — behavioural
- Gherkin `.feature` scenarios that describe what a user sees. Each runs the **built binary as a subprocess** with real arguments, real config files and real XDG paths, and fakes nothing — integration tests with real data.
- Add a scenario only for what the real binary alone can prove: exit codes, stdout-versus-stderr, packaging, files on disk. Everything else is a unit test in `tests/test_cli.py`.
- Offline by design: the harness disables the update check. A CLI that needs live calls adds a `live` marker gated on a token.
- The harness reads `APP_NAME`, `BINARY_NAME` and `ENVVAR_PREFIX` from `constants.py`. Rewrite the `.feature` files for your CLI; leave `conftest.py` and `steps/` alone.
- Full detail: [docs/design/testing.md](docs/design/testing.md).

### Shell script tests — bats
- Anything that is a shell script is tested with bats: `install.sh` and everything in `utils/`. A new script gets its `.bats` file in the same change.
- Each test runs the real script as a subprocess with `gh`, `git`, `curl`, `tar` and `install` stubbed on `PATH` and `HOME` redirected into a temporary directory. Offline, and safe to run anywhere.
- The helper reads `BINARY_NAME` from `constants.py`, so a CLI generated from this template inherits the suite working. Adapt the assertions in `install.bats` to your installer's messages; leave `helpers/common.bash` alone.
- Stubs record their arguments: assert *what the script asked for*, not only what it printed. `assert_called_arg` matches a whole argument, so a quoting bug cannot hide behind a flattened command line.

## Commit Messages
- Use Conventional Commits (`feat:`, `fix:`, `chore:`, `docs:`, `refactor:`, `test:`, `ci:`).
- **A `!` after the type, or `BREAKING CHANGE` anywhere in the body, releases a
  new MAJOR version.** `feat!: drop the old flag` is what took the sibling
  breakfast repo from 0.107.1 to 1.0.0. These are the *only* things that cause a
  major bump, so neither is a decoration for "this is important" — use one when
  you mean to change the first number, and say so in the PR description when you
  do.
- The version a merge will release is computed from these messages by
  `git mkver`, not chosen by hand. The `version` CI job prints it on every pull
  request, so check it before merging rather than discovering it afterwards.
- **Mentioning either marker in a commit body counts as using it.** mkver scans
  every line of every commit message since the last tag for the marker as a
  substring, so a body explaining that a commit "was marked `feat!:`" reads to
  mkver exactly like a declaration, and releases a major version. When you need
  to write about them, break the string: `feat!` without the colon, or spell the
  footer with a hyphen.
- `git mkver patch` does not mean "bump the patch number" — it writes whatever
  version mkver computed into `VERSION`. Never run it on a feature branch.

## Spelling
- **British English, wherever we choose the words:** prose, comments, docstrings,
  help text, commit messages, PR text and our own identifiers (`colour`,
  `behaviour`, `honour`, `initialise`, `artefact`). It is part of the project's
  character, along with the burgers.
- **Names someone else chose keep their spelling:** the `NO_COLOR` variable and
  the `--no-color` alias from no-color.org, Click's `color=` argument, the HTTP
  `Authorization` header. Where both spellings are offered, the British one is
  primary: `--no-colour` is the flag, `--no-color` its alias.
- `make spell` enforces this: `typos` runs with `locale = "en-gb"` in
  `pyproject.toml`. A new name that someone else chose goes in its
  `extend-ignore-re` list, with a comment saying whose name it is.

## Code Quality
- **Before every commit:** `make format && make lint && make test`
- stdout for data; stderr for progress/warnings/errors
- No bare `except Exception` — catch specific types
