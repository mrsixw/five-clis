# Contributing to five-clis

## Development setup

```bash
git clone https://github.com/mrsixw/five-clis
cd five-clis
uv sync --extra dev
```

## Before every commit

Run all three in order — no exceptions:

```bash
make format   # auto-fix formatting
make lint     # must exit clean (ruff, black, markdownlint, shellcheck, typos)
make test     # all tests must pass
```

If you touched a shell script, run `make bats` too.

## Testing the shell scripts

`install.sh` is the published `curl | bash` install path, and `utils/` holds the
scripts that cut releases. They are covered by a
[bats](https://github.com/bats-core/bats-core) suite in `tests/bats/`:

```bash
make bats        # the shell test suite
make shellcheck  # static analysis over every shell source
make spell       # the same spell check CI runs
```

Each test runs the **real script as a subprocess** with its collaborators —
`gh`, `git`, `curl`, `tar`, `install` — replaced by stubs on `PATH`, and with
`HOME` redirected into the test's temporary directory. Nothing reaches the
network, and an installer test cannot scribble on the machine running it. The
stubs record their arguments, so a test can assert *what the script asked for*
rather than only what it printed.

`bats` and `shellcheck` are fetched on demand with `npx`, and `typos` with
`uvx` — nothing to install by hand beyond `node`. Because five-clis is a
template, the suite reads `BINARY_NAME` from `constants.py` rather than
hardcoding it, so a CLI generated from this template inherits it working.

## Conventional commits

Use `feat:`, `fix:`, `chore:`, `docs:`, `refactor:`, `test:`, `ci:` prefixes.

### Breaking changes bump the major version

Two things, and only these two, cause a **major** release:

- a `!` after the type — `feat!: drop the old flag`
- `BREAKING CHANGE` anywhere in the commit body

`git mkver` reads them straight out of the commit messages since the last tag,
so the release that follows your merge is decided by how you word the commit.
This is how the sibling breakfast repo went from 0.107.1 to 1.0.0: a commit
removing a deprecated flag was marked breaking, which was accurate and also a
major-version instruction.

Neither marker is a way to say "this change matters". Use one when you intend to
change the first number, and call it out in the pull request when you do.

The `version` CI job prints the version your merge would release on every pull
request. Check it before merging; `utils/report_next_version.sh` is the same
report, runnable locally.

**Careful writing about these markers.** mkver looks for them as a substring on
any line of any commit message since the last tag, so a commit body that
explains "this was committed as `feat!:`" is indistinguishable, to mkver, from
one declaring a breaking change — and releases a major version. Break the string
when you need to refer to it: `feat!` without the trailing colon, or the footer
written with a hyphen.

**`git mkver patch` does not mean "bump the patch number".** It applies the file
patches named in `mkver.conf` (here, writing `VERSION`), and what it writes is
the version mkver computed from the commit messages — which may be a major,
minor or patch increase. The release job calls it through
`utils/bump_version_if_tag_exists.sh` when the tag for the current version
already exists. Do not run it on a feature branch.

**Two merges close together release once.** Before the release job, a
`release-gate` job runs `utils/release_superseded.sh` to ask whether `main` has
already gained a newer commit that will get a release run of its own. If it
has, the older run skips the release, still green, without joining the release
queue. Commits that start no run do not count: the `chore: bump version`
commits the release job pushes, and a head commit marked `[skip ci]`, one of
the other GitHub skip markers, or a `skip-checks: true`
trailer. The release job itself runs one at a time. If `main` moves while it is releasing, its version-bump push is refused as
non-fast-forward, the script asks the same question, and the run stands down
with `EXIT_SUPERSEDED` from `utils/exit_codes.sh`. A push refused for any other
reason, such as a branch protection rule, or a rewritten `main`, fails the run.
The run for the newest merge releases everything.

Where nothing newer will release, the run fails loudly rather than skipping
the release silently. That covers re-running a release job after its own bump
commit was pushed, and a `[skip ci]` or `skip-checks` commit landing ahead of
an in-flight bump push. Neither releases cleanly. Merge or push a new commit,
or bump the version by hand.

## Workflow

- Every branch must reference a GitHub issue
- Branch format: `issue-<N>_short_description`
- One issue = one branch = one PR
- PRs must include `Closes #N` in the body

## Code style

- `ruff` for linting and import sorting
- `black` for formatting (88-char line length)
- No bare `except Exception` — catch specific exception types
- stdout for data output; stderr for progress/warnings/errors
