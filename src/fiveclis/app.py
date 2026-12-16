"""The app layer: an opinionated wrapper around Click.

An app author writes the whole CLI with this module alone::

    from fiveclis import app

    cli = app.new("fries", help="Burger places near you.")

    @cli.command()
    @app.argument("place")
    @app.option("--radius", default="1km", help="How far to look.")
    def near(settings, place, radius):
        app.echo(settings.paint(f"burgers near {place}"))

:func:`new` says who the app is (see ``context.configure``), attaches every
built-in option and command for the enabled :class:`Feature` values, and
resolves one :class:`~fiveclis.settings.Settings` for the run. Commands made
with :meth:`App.command` are handed it as their first argument, and the
end-of-run chores (update notice, whimsy, debug summary) follow them
automatically.

Click stays underneath: :class:`App` is a real ``click.Group``, so plain Click
commands can be added to it, and ``CliRunner``, shell completion and the man
page generator work unchanged. See ``docs/api/app.md``.
"""

import datetime
import functools
import os
import pathlib
import shutil
import sys
import time
from collections.abc import Callable, Iterable
from enum import StrEnum, auto
from typing import Any, NoReturn

import click
from click.core import ParameterSource

from .cache import parse_ttl
from .config import (
    load_config,
    misplaced_settings,
    show_config,
    update_config,
    write_default_config,
)
from .constants import DEFAULT_CACHE_TTL, NO_COLOUR_ENVVAR, ExitCode
from .context import (
    AppContext,
    AppNotConfiguredError,
    configure,
    current_app,
    override_app,
)
from .logger import configure as configure_logging
from .settings import Settings
from .ui import (
    CALENDAR_NAMES,
    THEME_NAMES,
    Theme,
    get_random_burger_recipe,
    get_random_cake_recipe,
    get_theme,
    has_shown_holiday_gift,
    is_birthday,
    is_christmas,
    mark_holiday_gift_shown,
    render_burger_recipe,
    render_cake_recipe,
)
from .updater import UpdateStatus, check_for_update, perform_update

__all__ = [
    "App",
    "CONFIG_FREE_COMMANDS",
    "Choice",
    "DEFAULT_FEATURES",
    "ExistingDir",
    "ExistingFile",
    "ExitCode",
    "Feature",
    "Path",
    "Shell",
    "TTL",
    "argument",
    "command",
    "echo",
    "env_flag_is_set",
    "fail",
    "flag",
    "group",
    "info",
    "new",
    "option",
    "resolve_option",
    "warn",
]

HELP_OPTION_NAMES = ["-h", "--help"]

#: ctx.meta key carrying the flag/env colour decision to commands that run
#: without Settings, such as ``update``.
COLOUR_META_KEY = "fiveclis.colour"

#: ctx.meta key set while a fiveclis command is running, so the end-of-run
#: chores happen once, after the outermost command, however commands chain.
RUNNING_META_KEY = "fiveclis.running"

#: Built-in subcommands that must run before, and independently of, config
#: resolution. The shell runs the completion script on every tab-press, so a
#: config error there would spew into the user's prompt; and if a bad config
#: could block update, there would be no way to install the release that fixes
#: it.
CONFIG_FREE_COMMANDS = frozenset({"completions", "update"})

#: Name of the built-in ``config`` command group.
CONFIG_GROUP_NAME = "config"

#: How the progress line, update notice and debug summary headline are styled.
NOTICE_COLOUR = "cyan"

#: How a successful update is styled.
SUCCESS_COLOUR = "green"

#: How the debug summary prints elapsed seconds.
ELAPSED_FORMAT = ".2f"

#: Where a flag's value came from, when it beats the config file.
EXPLICIT_SOURCES = frozenset({ParameterSource.COMMANDLINE, ParameterSource.ENVIRONMENT})

#: Prefix of a long option, stripped to make its config-file key.
LONG_OPTION_PREFIX = "--"
#: Separator of an on/off pair such as ``--cache/--no-cache``.
SECONDARY_SEPARATOR = "/"

#: A path that must exist and must not be a directory. Gives a ``str``.
ExistingFile = click.Path(exists=True, dir_okay=False)

#: A path that must exist and must be a directory. Gives a ``str``.
ExistingDir = click.Path(exists=True, file_okay=False)

#: Any path, which need not exist. Gives a ``pathlib.Path``.
Path = click.Path(path_type=pathlib.Path)


class Feature(StrEnum):
    """A built-in capability an app can have, and turn off.

    A disabled feature's options and commands do not appear at all, its config
    file keys are not read, and the :class:`~fiveclis.settings.Settings`
    fields it fills stay inert.

    ``--no-colour``, ``NO_COLOR`` and ``<PREFIX>_NO_COLOUR`` are not a
    feature: they are always there.
    """

    CONFIG = auto()
    THEMES = auto()
    CACHE = auto()
    UPDATES = auto()
    COMPLETIONS = auto()
    DEBUG_SUMMARY = auto()
    WHIMSY = auto()


#: Everything except whimsy: ADR 0004, whimsy is off unless the app opts in.
#: Seasonal colours, the recipe easter eggs and the gifts count as whimsy.
DEFAULT_FEATURES = frozenset(Feature) - {Feature.WHIMSY}

#: The built-in commands, and the feature each belongs to.
BUILT_IN_COMMANDS = {
    "config": Feature.CONFIG,
    "completions": Feature.COMPLETIONS,
    "update": Feature.UPDATES,
}

#: Config-file options every app has, and those each feature brings. They
#: decide what ``config init`` writes and which misplaced keys are reported.
ALWAYS_CONFIG_KEYS = frozenset({"no-colour"})
FEATURE_CONFIG_KEYS = {
    Feature.THEMES: frozenset({"theme"}),
    Feature.WHIMSY: frozenset({"seasonal-colours", "seasonal-calendar"}),
    Feature.CACHE: frozenset({"cache", "cache-ttl"}),
    Feature.UPDATES: frozenset({"no-update-check", "update-summary"}),
    Feature.DEBUG_SUMMARY: frozenset({"debug-summary"}),
}


# ── Small helpers ──────────────────────────────────────────────────────────


def env_flag_is_set(name: str) -> bool:
    """Report whether an environment variable is set to any non-empty value.

    This is the no-color.org convention: presence is the signal and the value
    is deliberately ignored, so ``NO_COLOR=0`` and ``FIVE_CLIS_NO_COLOUR=0``
    disable colour just as ``=1`` does.

    Click's ``envvar=`` on a boolean flag cannot express this. It routes the
    value through the BOOL converter, so ``=false`` reads as "leave it on" —
    the opposite of the spec — and an unrecognised value aborts the run
    outright. A typo in a shell profile should be ignored, not fatal.
    """
    return bool(os.environ.get(name))


def resolve_option(flag_value, cfg: dict, key: str, default):
    """Resolve an option: CLI flag beats config file beats *default*."""
    if flag_value is not None:
        return flag_value
    return cfg.get(key, default)


def _current_settings() -> Settings | None:
    """The run's Settings, or None outside a command or before they exist."""
    ctx = click.get_current_context(silent=True)
    if ctx is not None and isinstance(ctx.obj, Settings):
        return ctx.obj
    return None


def _colour_on() -> bool:
    """Whether colour is wanted: Settings, else the flag/env decision, else yes."""
    settings = _current_settings()
    if settings is not None:
        return settings.colour
    ctx = click.get_current_context(silent=True)
    decided = None if ctx is None else ctx.meta.get(COLOUR_META_KEY)
    if decided is None:
        return not _environment_asks_for_plain_output()
    return decided


def _environment_asks_for_plain_output() -> bool:
    """Whether ``NO_COLOR``, or the app's own switch when there is one, is set."""
    if env_flag_is_set(NO_COLOUR_ENVVAR):
        return True
    try:
        return env_flag_is_set(current_app().no_colour_envvar)
    except AppNotConfiguredError:
        return False


def _stdout_colour() -> bool | None:
    """Click's ``color=`` for data: None lets Click strip escapes when piped."""
    return None if _colour_on() else False


def _stderr_colour() -> bool | None:
    """Click's ``color=`` for diagnostics, as the Settings say when they exist.

    With Settings, their colour decision is passed as it is, so colour on is
    kept even when stderr is piped. Without them, the flag/env decision keeps
    Click's own detection when on and strips escapes when off.
    """
    settings = _current_settings()
    if settings is not None:
        return settings.colour
    return None if _colour_on() else False


# ── Output and errors ──────────────────────────────────────────────────────


def echo(text: str = "", *, nl: bool = True) -> None:
    """Print *text* to stdout: the command's data, and nothing else."""
    click.echo(text, nl=nl, color=_stdout_colour())


def info(text: str, *, nl: bool = True) -> None:
    """Print a progress message to stderr, in cyan."""
    styled = click.style(text, fg=NOTICE_COLOUR)
    click.echo(styled, err=True, nl=nl, color=_stderr_colour())


def warn(text: str, *, nl: bool = True) -> None:
    """Print a warning to stderr, in the theme's warn role."""
    settings = _current_settings()
    theme = Theme() if settings is None else settings.theme
    click.echo(theme.apply(text, role="warn"), err=True, nl=nl, color=_stderr_colour())


class _AppError(click.ClickException):
    """A failure with a message and a chosen exit code."""

    def __init__(self, message: str, code: int) -> None:
        super().__init__(message)
        self.exit_code = code


def fail(
    message: str, *, code: int | None = None, param: str | None = None
) -> NoReturn:
    """Stop the run with *message* on stderr.

    Prints ``Error: <message>`` and exits with *code*, or
    :attr:`ExitCode.FAILURE` when none is given. With *param*, such as
    ``"--ttl"``, it is a usage error that names the parameter instead
    (``Invalid value for --ttl: <message>``), exiting with Click's usage code
    unless *code* is given. Unexpected exceptions are left alone, so they
    still show a traceback.
    """
    if param is not None:
        error = click.BadParameter(
            message, ctx=click.get_current_context(silent=True), param_hint=param
        )
        if code is not None:
            error.exit_code = code
        raise error
    raise _AppError(message, ExitCode.FAILURE if code is None else code)


# ── Arguments, options and types ───────────────────────────────────────────


def argument(*param_decls: str, **attrs: Any) -> Callable:
    """Declare a positional argument. Same parameters as ``click.argument``."""
    return click.argument(*param_decls, **attrs)


def _default_of(param: click.Parameter) -> Any:
    """The parameter's default, or None when it has none.

    Read from Click's own description of the parameter, since
    ``param.default`` holds a sentinel, not None, in newer Click releases.
    """
    return param.to_info_dict()["default"]


class _AppOption(click.Option):
    """A Click option that shows a plain default in ``--help``.

    House opinion, applied when the option is built so it holds wherever the
    decorator sits: an option with a default that is not a flag or a count
    shows it, unless the caller passed ``show_default`` themselves.
    """

    def __init__(self, *args: Any, **attrs: Any) -> None:
        super().__init__(*args, **attrs)
        if "show_default" in attrs or self.is_flag or self.count:
            return
        if _default_of(self) is not None:
            self.show_default = True


def option(*param_decls: str, **attrs: Any) -> Callable:
    """Declare an option. Same parameters as ``click.option``.

    An option with a plain default shows it in ``--help``, unless the caller
    passes ``show_default`` themselves.
    """
    attrs.setdefault("cls", _AppOption)
    return click.option(*param_decls, **attrs)


def flag(*param_decls: str, help: str | None = None, **attrs: Any) -> Callable:
    """Declare an on/off flag, off unless given.

    ``app.flag("-n", "--dry-run", help="...")``; other Click option keywords,
    such as ``hidden=True``, pass through.
    """
    attrs.setdefault("default", False)
    return click.option(*param_decls, is_flag=True, help=help, **attrs)


class _TTLType(click.ParamType):
    """A cache lifetime such as ``300``, ``5m`` or ``2h``, converted to seconds."""

    name = "ttl"

    def convert(self, value, param, ctx):
        try:
            return parse_ttl(value)
        except ValueError as exc:
            self.fail(str(exc), param, ctx)


#: A cache TTL, parsed with :func:`fiveclis.cache.parse_ttl`. Gives an ``int``
#: of seconds. A bad value is a usage error naming the option.
TTL = _TTLType()


class Choice(click.Choice):
    """One of a fixed set of strings, matched without regard to case.

    Takes a list of strings, or a ``StrEnum`` class, whose member values are
    the choices. Gives the ``str`` as it is spelled in the list.
    """

    def __init__(self, choices: "Iterable[str] | type[StrEnum]") -> None:
        if isinstance(choices, type):
            if not issubclass(choices, StrEnum):
                raise TypeError(f"{choices.__name__} is not a StrEnum class")
            choices = [member.value for member in choices]
        super().__init__(list(choices), case_sensitive=False)


# ── Built-in options ───────────────────────────────────────────────────────


def _print_version(ctx: click.Context, _param: click.Parameter, value: bool) -> None:
    if not value or ctx.resilient_parsing:
        return
    identity = current_app()
    click.echo(f"{identity.binary_name}, version {identity.version}")
    ctx.exit()


def _builtin_options(
    features: frozenset[Feature], identity: AppContext
) -> list[click.Parameter]:
    """The global options the enabled *features* bring, in help order."""
    options: list[click.Parameter] = [
        click.Option(
            ["--version"],
            is_flag=True,
            expose_value=False,
            is_eager=True,
            callback=_print_version,
            help="Show the version and exit.",
        ),
    ]
    if Feature.CONFIG in features:
        options.append(
            click.Option(
                ["--config", "config_path"],
                default=None,
                metavar="PATH",
                help="Path to a TOML config file.",
            )
        )
    if Feature.THEMES in features:
        options.append(
            click.Option(
                ["--theme"],
                type=Choice(THEME_NAMES),
                default=None,
                help=f"Colour theme. Choices: {', '.join(THEME_NAMES)}.",
            )
        )
    if Feature.WHIMSY in features:
        options += [
            click.Option(
                ["--seasonal-colours/--no-seasonal-colours"],
                default=None,
                help="Apply seasonal ANSI colours based on the current date.",
            ),
            click.Option(
                ["--seasonal-calendar"],
                type=Choice(CALENDAR_NAMES),
                default=None,
                help="Which cultural calendar drives seasonal colours"
                " (default: western).",
            ),
        ]
    # No envvar= on --no-colour: Click would route NO_COLOR through its BOOL
    # converter, so unrecognised values abort the run. Resolved by presence in
    # the callback instead, see env_flag_is_set.
    options.append(
        click.Option(
            ["--no-colour", "--no-color", "no_colour"],
            is_flag=True,
            default=False,
            help=(
                "Disable all ANSI colour output."
                f" Also honoured via {NO_COLOUR_ENVVAR} or"
                f" {identity.no_colour_envvar}, set to any non-empty value."
            ),
        )
    )
    if Feature.CACHE in features:
        options += [
            click.Option(
                ["--cache/--no-cache", "cache_enabled"],
                default=None,
                help="Enable disk caching of results (off by default).",
            ),
            click.Option(
                ["--cache-ttl"],
                default=None,
                metavar="TTL",
                help=(
                    f"Cache TTL: seconds ({DEFAULT_CACHE_TTL}), or suffixed"
                    f" (5m, 2h). Default: {DEFAULT_CACHE_TTL}."
                ),
            ),
        ]
    if Feature.UPDATES in features:
        options += [
            click.Option(
                ["--no-update-check"],
                is_flag=True,
                default=False,
                help=(
                    "Disable the automatic update check."
                    f" Also honoured via {identity.no_update_check_envvar}, set"
                    " to any non-empty value."
                ),
            ),
            click.Option(
                ["--update-summary/--no-update-summary"],
                default=None,
                help="Include release highlights in the update notice.",
            ),
        ]
    if Feature.DEBUG_SUMMARY in features:
        options.append(
            click.Option(
                ["--debug-summary/--no-debug-summary"],
                default=None,
                help="Print a run summary (timing, work done) to stderr when"
                " finished.",
            )
        )
    if Feature.WHIMSY in features:
        options += [
            click.Option(
                ["--burger"],
                is_flag=True,
                default=False,
                hidden=True,
                help="Secret burger recipe easter egg.",
            ),
            click.Option(
                ["--cake"],
                is_flag=True,
                default=False,
                hidden=True,
                help="Secret cake recipe easter egg.",
            ),
        ]
    return options


def _config_key_for(param_decls: tuple[str, ...]) -> str:
    """The config-file key for an option: its long name, without the dashes."""
    for decl in param_decls:
        if decl.startswith(LONG_OPTION_PREFIX):
            return decl.split(SECONDARY_SEPARATOR)[0].removeprefix(LONG_OPTION_PREFIX)
    raise ValueError(f"{param_decls!r} has no long option to name a config key from")


# ── End-of-run chores ──────────────────────────────────────────────────────


def _warn_misplaced_settings(settings: Settings, app: "App") -> None:
    """Say so when a top-level option has landed inside a ``[table]``.

    TOML puts every key after a table header into that table, so an option
    written below one is read as part of it, and would otherwise be ignored
    without a word.
    """
    misplaced = misplaced_settings(
        settings.cfg, app.config_keys(), app.global_config_keys()
    )
    for table, key in misplaced:
        warn(
            f"⚠️  '{key}' is inside [{table}], so it is not read as "
            "the top-level option. If you meant the top-level option, move it "
            "above the first table in your config file."
        )


def _notify_update(settings: Settings) -> None:
    """Print an update notice to stderr if a newer release is available."""
    if not settings.update_check:
        return
    update_msg = check_for_update(show_summary=settings.update_summary)
    if update_msg:
        click.echo(
            click.style(update_msg, fg=NOTICE_COLOUR, bold=True),
            err=True,
            color=settings.colour,
        )


def _serve_easter_eggs(settings: Settings) -> None:
    """Print the recipe easter eggs, if today or the flags have earned one.

    The once-a-year gifts are gated on colour: they are pure decoration, so a
    user who asked for plain output should not have them appear unbidden.
    The explicit --burger/--cake flags are not gated — the user asked.
    All of it goes to stderr, so a piped stdout is never polluted.
    """
    if settings.colour and is_birthday() and not has_shown_holiday_gift("birthday"):
        recipe = get_random_cake_recipe()
        click.echo(
            render_cake_recipe(recipe, occasion="birthday", colour=settings.colour),
            err=True,
            color=settings.colour,
        )
        mark_holiday_gift_shown("birthday")
    elif settings.cake:
        click.echo(
            render_cake_recipe(get_random_cake_recipe(), colour=settings.colour),
            err=True,
            color=settings.colour,
        )

    if settings.colour and is_christmas() and not has_shown_holiday_gift("christmas"):
        recipe = get_random_burger_recipe()
        click.echo(
            render_burger_recipe(recipe, occasion="christmas", colour=settings.colour),
            err=True,
            color=settings.colour,
        )
        mark_holiday_gift_shown("christmas")
    elif settings.burger:
        click.echo(
            render_burger_recipe(get_random_burger_recipe(), colour=settings.colour),
            err=True,
            color=settings.colour,
        )


def _print_debug_summary(settings: Settings, features: frozenset[Feature]) -> None:
    """Print a run summary to stderr: timing, work done, and the app's rows.

    The app feeds it through ``settings.items_processed`` and
    ``settings.summary_rows``: request counts, rate limit headroom, bytes
    transferred, whatever its commands want to report. The cache row is left
    out when the app has no cache feature.
    """
    elapsed = time.monotonic() - settings.started_at
    rows = {
        "Total elapsed": f"{elapsed:{ELAPSED_FORMAT}}s",
        "Items processed": str(settings.items_processed),
    }
    if Feature.CACHE in features:
        rows["Cache"] = (
            f"enabled, ttl {settings.cache_ttl}s"
            if settings.cache_enabled
            else "disabled"
        )
    rows.update(settings.summary_rows)
    width = max(len(label) for label in rows)
    lines = [click.style("🐛 Debug summary", fg=NOTICE_COLOUR, bold=True)]
    lines += [f"  {label + ':':<{width + 1}} {value}" for label, value in rows.items()]
    click.echo("\n".join(lines), err=True, color=settings.colour)


def _finish_run(settings: Settings, features: frozenset[Feature]) -> None:
    """Run the end-of-invocation chores, after a command's own output."""
    _notify_update(settings)
    if settings.whimsy:
        _serve_easter_eggs(settings)
    if settings.debug_summary:
        _print_debug_summary(settings, features)


# ── Commands and groups ────────────────────────────────────────────────────


def _running_app(ctx: click.Context) -> "App":
    """The App this run belongs to, found when the command runs.

    A fiveclis command is not tied to an app when it is written, so one command
    can be added to several. Raises ``RuntimeError`` when the run is not under
    an :class:`App`, which is a programming error.
    """
    root = ctx.find_root().command
    if not isinstance(root, App):
        raise RuntimeError(
            "this command was made with fiveclis.app.command() but is not part "
            "of an app: add it to the App that app.new() returns, with "
            "cli.add_command(...)"
        )
    return root


def _command_function(func: Callable) -> Callable:
    """Wrap a command's function: it receives Settings, then the chores run.

    The chores run only once the outermost fiveclis command returns normally,
    however commands are chained with ``ctx.invoke``. Which features apply is
    decided by the app that is running it.
    """

    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        ctx = click.get_current_context()
        features = _running_app(ctx).features
        outermost = not ctx.meta.get(RUNNING_META_KEY)
        ctx.meta[RUNNING_META_KEY] = True
        try:
            result = func(ctx.obj, *args, **kwargs)
            if outermost and isinstance(ctx.obj, Settings):
                _finish_run(ctx.obj, features)
            return result
        finally:
            if outermost:
                ctx.meta.pop(RUNNING_META_KEY, None)

    return wrapper


def _group_function(func: Callable, group: "_AppCommands") -> Callable:
    """Wrap a group's function: a namespace that falls through to the default."""

    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        result = func(*args, **kwargs)
        ctx = click.get_current_context()
        if ctx.invoked_subcommand is None:
            group.run_bare(ctx)
        return result

    return wrapper


class _AppCommands:
    """Mixin for ``click.Group``: commands that are handed Settings.

    Shared by :class:`App` and the groups made by :func:`group`, so a command
    nested at any depth behaves the same.
    """

    _default_name: str | None = None

    def command(self, *args: Any, default: bool = False, **attrs: Any):
        """Decorator: make a command and add it here.

        The same as :func:`command` followed by :meth:`add_command`. With
        ``default=True`` it runs when this group is invoked with no subcommand.
        """
        if len(args) == 1 and callable(args[0]):
            return self.command(default=default, **attrs)(args[0])

        def decorator(func: Callable) -> click.Command:
            cmd = command(*args, **attrs)(func)
            self.add_command(cmd, default=default)
            return cmd

        return decorator

    def group(self, *args: Any, **attrs: Any):
        """Decorator: make a sub-group and add it here.

        The same as :func:`group` followed by :meth:`add_command`.
        """
        if len(args) == 1 and callable(args[0]):
            return self.group(**attrs)(args[0])

        def decorator(func: Callable) -> click.Group:
            sub = group(*args, **attrs)(func)
            self.add_command(sub)
            return sub

        return decorator

    def add_command(
        self, cmd: click.Command, name: str | None = None, *, default: bool = False
    ) -> None:
        """Add a command or group, optionally as this group's default.

        At most one command per group is the default, and it must be runnable
        with no arguments. A group cannot be the default.
        """
        effective = name or cmd.name or ""
        if default:
            self._check_can_be_default(cmd, effective)
        super().add_command(cmd, name)
        if default:
            self._default_name = effective

    def _check_can_be_default(self, cmd: click.Command, name: str) -> None:
        if isinstance(cmd, click.Group):
            raise ValueError(f"{name!r} is a group, so it cannot be the default")
        if self._default_name is not None and self._default_name != name:
            raise ValueError(
                f"{self._default_name!r} is already the default command, "
                f"so {name!r} cannot be as well"
            )
        self._check_runs_bare(cmd, name)

    @staticmethod
    def _check_runs_bare(cmd: click.Command, name: str) -> None:
        """A default command must be runnable with nothing on the command line.

        Checked when it is registered, and again before it runs, because a
        decorator stacked above ``@cli.command()`` adds its parameters later.
        """
        for param in cmd.params:
            if param.required and _default_of(param) is None:
                raise ValueError(
                    f"{name!r} cannot be the default command: "
                    f"{param.name!r} is required and has no default"
                )

    def run_bare(self, ctx: click.Context) -> None:
        """Run the default command, or show help when there is none.

        The default is looked up by name, so a command added later under the
        same name takes its place.
        """
        if self._default_name is not None:
            default = self.get_command(ctx, self._default_name)
            if default is not None:
                self._check_runs_bare(default, self._default_name)
                ctx.invoke(default)
                return
        click.echo(ctx.get_help(), color=_stdout_colour())
        ctx.exit(ExitCode.OK)


class _AppGroup(_AppCommands, click.Group):
    """A group made by :func:`group`: a namespace for fiveclis commands."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        kwargs.setdefault("invoke_without_command", True)
        kwargs.setdefault("no_args_is_help", False)
        super().__init__(*args, **kwargs)


def _refuse_default(attrs: dict, kind: str) -> None:
    """A free decorator does not know its group, so it cannot be the default."""
    if "default" in attrs:
        raise TypeError(
            f"app.{kind}() takes no default=: a default belongs to the group "
            "it is added to. Use cli.add_command(cmd, default=True), or "
            "@cli.command(default=True)"
        )


def command(*args: Any, **attrs: Any):
    """Decorator: make a command whose function receives ``settings`` first.

    Not tied to an app, so it can live in a module that never sees the
    :class:`App`. Add it with ``cli.add_command(...)``. When it runs, the app
    it runs under gives it its Settings and its end-of-run chores. Takes
    Click's own keywords, such as a name, and works with or without brackets.
    """
    _refuse_default(attrs, "command")
    if len(args) == 1 and callable(args[0]):
        return command(**attrs)(args[0])

    def decorator(func: Callable) -> click.Command:
        cmd = click.command(*args, **attrs)(func)
        cmd.callback = _command_function(func)
        return cmd

    return decorator


def group(*args: Any, **attrs: Any):
    """Decorator: make a group, a namespace for commands.

    Its function takes no ``settings``. Its commands do, and it has the same
    ``command``, ``group`` and ``add_command`` as an app. With no subcommand it
    shows its help, or runs its default command.
    """
    _refuse_default(attrs, "group")
    if len(args) == 1 and callable(args[0]):
        return group(**attrs)(args[0])

    def decorator(func: Callable) -> click.Group:
        made = click.group(*args, cls=_AppGroup, **attrs)(func)
        made.callback = _group_function(func, made)
        return made

    return decorator


class App(_AppCommands, click.Group):
    """A Click group with fiveclis' built-in options, commands and Settings.

    Make one with :func:`new`. It is a real ``click.Group``: add plain Click
    commands with ``add_command``, drive it with ``CliRunner``.

    Attributes:
        features: The enabled :class:`Feature` values.
        context: The identity this app runs as. Each run happens inside it, so
            two apps in one process each see their own.
    """

    def __init__(
        self,
        name: str,
        *,
        context: AppContext,
        features: frozenset[Feature],
        **attrs: Any,
    ) -> None:
        self.features = features
        self.context = context
        self._global_keys: dict[str, str] = {}
        self._global_params: dict[str, click.Option] = {}
        super().__init__(
            name=name,
            params=_builtin_options(features, context),
            callback=self._resolve_settings,
            context_settings={"help_option_names": HELP_OPTION_NAMES},
            invoke_without_command=True,
            no_args_is_help=False,
            **attrs,
        )
        self._config_free = CONFIG_FREE_COMMANDS & self._built_in_command_names()
        self._add_built_in_commands()

    def main(self, *args: Any, **kwargs: Any) -> Any:
        """Run the app, as its own identity."""
        with override_app(self.context):
            return super().main(*args, **kwargs)

    # -- the app's own global options --------------------------------------

    def global_option(
        self, *param_decls: str, config_key: str | None = None, **attrs: Any
    ) -> click.Option:
        """Add a global option, before the subcommand: ``myapp --json cmd``.

        Its value lands in ``settings.options``, keyed by the Click parameter
        name, resolved flag, then config file, then default. The config key is
        *config_key*, or the long option's name without the dashes.
        """
        if attrs.get("required") or attrs.get("expose_value") is False:
            raise ValueError(
                "a global option cannot be required or hidden from settings: "
                "it must be able to come from the config file, and completions "
                "and update run without it"
            )
        key = config_key or _config_key_for(param_decls)
        built = attrs.pop("cls", _AppOption)(list(param_decls), **attrs)
        self._check_global_is_free(built, key)
        self.params.append(built)
        self._global_keys[built.name] = key
        self._global_params[built.name] = built
        return built

    def _check_global_is_free(self, built: click.Option, key: str) -> None:
        taken_names = {param.name for param in self.params}
        if built.name in taken_names:
            raise ValueError(f"the option name {built.name!r} is already in use")
        taken_keys = self.config_keys() | self.global_config_keys()
        if key in taken_keys:
            raise ValueError(f"the config key {key!r} is already in use")

    def global_flag(
        self, *param_decls: str, config_key: str | None = None, **attrs: Any
    ) -> click.Option:
        """Add a global on/off flag, off unless given. See :meth:`global_option`."""
        attrs.setdefault("default", False)
        return self.global_option(
            *param_decls, config_key=config_key, is_flag=True, **attrs
        )

    # -- built-in commands -------------------------------------------------

    def add_command(
        self, cmd: click.Command, name: str | None = None, *, default: bool = False
    ) -> None:
        """Add a command, refusing a name an active built-in already has."""
        feature = BUILT_IN_COMMANDS.get(name or cmd.name or "")
        if feature in self.features:
            raise ValueError(
                f"{name or cmd.name!r} is a built-in command of the "
                f"{feature.name} feature; turn that off with features= to "
                f"define your own"
            )
        super().add_command(cmd, name, default=default)

    def config_keys(self) -> frozenset[str]:
        """The config-file options the enabled features offer."""
        keys = set(ALWAYS_CONFIG_KEYS)
        for feature in self.features:
            keys |= FEATURE_CONFIG_KEYS.get(feature, frozenset())
        return frozenset(keys)

    def global_config_keys(self) -> frozenset[str]:
        """The config-file keys of the app's own global options."""
        return frozenset(self._global_keys.values())

    def _built_in_command_names(self) -> frozenset[str]:
        names = set()
        if Feature.COMPLETIONS in self.features:
            names.add("completions")
        if Feature.UPDATES in self.features:
            names.add("update")
        return frozenset(names)

    def _add_built_in_commands(self) -> None:
        if Feature.CONFIG in self.features:
            click.Group.add_command(self, _config_group(self))
        if Feature.COMPLETIONS in self.features:
            click.Group.add_command(self, _completions_command(self))
        if Feature.UPDATES in self.features:
            click.Group.add_command(self, _update_command())

    # -- the group callback ------------------------------------------------

    def _resolve_settings(self, **opts: Any) -> None:
        """Resolve flags against the config file, once, into ``ctx.obj``."""
        # Before anything else, so the elapsed row covers config resolution too.
        started_at = time.monotonic()
        ctx = click.get_current_context()
        identity = current_app()
        configure_logging()
        features = self.features

        # Resolved by presence, not parsed: see env_flag_is_set. Composed with
        # the flag, and for the update check with the config key below too, so
        # any one of them switching it off is enough and none can switch it
        # back on.
        no_colour = bool(
            opts.get("no_colour")
            or env_flag_is_set(NO_COLOUR_ENVVAR)
            or env_flag_is_set(identity.no_colour_envvar)
        )
        ctx.meta[COLOUR_META_KEY] = not no_colour
        no_update_check = Feature.UPDATES in features and (
            opts.get("no_update_check")
            or env_flag_is_set(identity.no_update_check_envvar)
        )

        if ctx.invoked_subcommand in self._config_free:
            return
        if ctx.invoked_subcommand is None and self._default_name is None:
            self.run_bare(ctx)

        settings = self._build_settings(
            ctx, opts, no_colour, bool(no_update_check), started_at
        )
        ctx.obj = settings
        _warn_misplaced_settings(settings, self)
        if ctx.invoked_subcommand is None:
            self.run_bare(ctx)

    def _build_settings(
        self,
        ctx: click.Context,
        opts: dict,
        no_colour: bool,
        no_update_check: bool,
        started_at: float,
    ) -> Settings:
        features = self.features
        config_path = opts.get("config_path")

        def pick(feature: Feature, name: str, key: str, default):
            """Flag, then config file, then default; the default if disabled."""
            if feature not in features:
                return default
            return resolve_option(opts.get(name), cfg, key, default)

        try:
            cfg = load_config(config_path) if Feature.CONFIG in features else {}
            ttl = parse_ttl(
                pick(Feature.CACHE, "cache_ttl", "cache-ttl", DEFAULT_CACHE_TTL)
            )
        except ValueError as exc:
            raise click.ClickException(str(exc)) from exc

        theme_name = pick(Feature.THEMES, "theme", "theme", "default")
        whimsy = Feature.WHIMSY in features
        updates = Feature.UPDATES in features
        return Settings(
            cfg=cfg,
            config_path=config_path,
            theme_name=theme_name,
            theme=get_theme(theme_name),
            seasonal_colours=(
                pick(Feature.WHIMSY, "seasonal_colours", "seasonal-colours", True)
                if whimsy
                else False
            ),
            seasonal_calendar=pick(
                Feature.WHIMSY, "seasonal_calendar", "seasonal-calendar", "western"
            ),
            colour=not (no_colour or cfg.get("no-colour", False)),
            cache_enabled=pick(Feature.CACHE, "cache_enabled", "cache", False),
            cache_ttl=ttl,
            update_check=updates
            and not (no_update_check or cfg.get("no-update-check", False)),
            update_summary=pick(
                Feature.UPDATES, "update_summary", "update-summary", False
            ),
            debug_summary=pick(
                Feature.DEBUG_SUMMARY, "debug_summary", "debug-summary", False
            ),
            whimsy=whimsy,
            burger=bool(opts.get("burger")),
            cake=bool(opts.get("cake")),
            options=self._resolve_global_options(ctx, opts, cfg),
            started_at=started_at,
        )

    def _resolve_global_options(
        self, ctx: click.Context, opts: dict, cfg: dict
    ) -> dict[str, Any]:
        """The app's own global options: flag, then config file, then default."""
        resolved = {}
        for name, key in self._global_keys.items():
            if ctx.get_parameter_source(name) in EXPLICIT_SOURCES or key not in cfg:
                resolved[name] = opts[name]
            else:
                param = self._global_params[name]
                resolved[name] = self._from_config(ctx, param, key, cfg[key])
        return resolved

    @staticmethod
    def _from_config(
        ctx: click.Context, param: click.Option, key: str, value: Any
    ) -> Any:
        """Read a config-file value as if it had been typed on the command line.

        A flag takes a real TOML boolean only. Any other option takes a string,
        a number, or (for an option that takes several) a list of them, which
        become text and go through the option's type and callback. A boolean, a
        table, a date or time, or a list where one value is wanted is an error.
        """
        try:
            if isinstance(param.type, click.types.BoolParamType):
                if not isinstance(value, bool):
                    raise click.BadParameter(f"expected true or false, not {value!r}")
                return value
            wants_list = param.multiple or param.nargs != 1
            return param.process_value(ctx, _config_as_text(value, wants_list))
        except click.BadParameter as exc:
            raise click.ClickException(
                f"{key} in the config file: {exc.message}"
            ) from exc


def _is_nested(item: Any) -> bool:
    return isinstance(item, list)


def _config_as_text(value: Any, wants_list: bool) -> Any:
    """A config value as the text the command line would have given.

    Raises ``click.BadParameter`` for a value that has no command-line spelling.
    """
    if isinstance(value, list):
        if not wants_list:
            raise click.BadParameter("expected one value, not a list")
        return [_config_as_text(item, wants_list=_is_nested(item)) for item in value]
    if isinstance(value, bool | dict | datetime.date | datetime.time):
        raise click.BadParameter(f"expected a string or number, not {value!r}")
    return str(value)


def new(
    app_name: str,
    *,
    help: str | None = None,
    binary_name: str | None = None,
    envvar_prefix: str | None = None,
    version: str | None = None,
    update_repo: str | None = None,
    features: Iterable[Feature] = DEFAULT_FEATURES,
) -> App:
    """Say who the app is, and return its Click group.

    The identity arguments go straight to ``context.configure``, so the same
    defaults apply. *features* chooses the built-ins; ``Feature.UPDATES`` is
    dropped automatically when there is no *update_repo*, because there is
    nothing to check or install.
    """
    identity = configure(
        app_name,
        binary_name=binary_name,
        envvar_prefix=envvar_prefix,
        version=version,
        update_repo=update_repo,
    )
    enabled = frozenset(features)
    if identity.update_repo is None:
        enabled -= {Feature.UPDATES}
    return App(identity.binary_name, context=identity, features=enabled, help=help)


# ── Built-in commands ──────────────────────────────────────────────────────


def _config_group(root: App) -> click.Group:
    @click.group(
        CONFIG_GROUP_NAME,
        help=f"Manage the {root.context.binary_name} configuration file.",
    )
    def config_group():
        pass

    @config_group.command("show")
    @click.pass_obj
    def config_show(settings: Settings):
        """Print the resolved configuration."""
        click.echo(show_config(settings.cfg, settings.config_path))

    @config_group.command("init")
    def config_init():
        """Write a default config file to the XDG config directory."""
        path = write_default_config(root.config_keys())
        click.echo(f"✅ Default config written to: {path}")

    @config_group.command("update")
    @click.pass_obj
    def config_update(settings: Settings):
        """Merge missing keys from the template into your config file (with backup)."""
        if not update_config(settings.config_path, root.config_keys()):
            raise SystemExit(ExitCode.FAILURE)

    return config_group


class Shell(StrEnum):
    """A shell that ``completions`` can emit a completion script for.

    ``StrEnum`` + ``auto()`` yields the lowercase member name as the value, so
    members pass straight into Click's completion machinery and into f-strings
    without a trail of ``.value``.
    """

    BASH = auto()
    ZSH = auto()
    FISH = auto()


def _completions_command(root: click.Group) -> click.Command:
    # Click matches enum choices on member *names*, so click.Choice(Shell) would
    # demand "BASH" rather than "bash": pass the values explicitly instead.
    @click.command()
    @click.argument("shell", type=click.Choice([shell.value for shell in Shell]))
    def completions(shell: str):
        """Print the shell completion script for SHELL.

        Eval it in your shell config, for example
        ``eval "$(myapp completions bash)"``.
        """
        from click.shell_completion import get_completion_class

        identity = current_app()
        comp_cls = get_completion_class(Shell(shell))
        comp = comp_cls(
            cli=root,
            ctx_args={},
            prog_name=identity.binary_name,
            complete_var=identity.completion_var,
        )
        click.echo(comp.source(), nl=False)

    return completions


def _current_executable_path() -> str:
    """Resolve the absolute path of the running app executable.

    ``sys.argv[0]`` is what the user actually invoked, so prefer it whenever it
    names a real file: ``./five-clis update`` must update *that* copy, not a
    different one that happens to sit earlier on PATH. Fall back to a PATH
    lookup for the usual case, where argv[0] is the bare console-script name.

    ``abspath`` rather than ``resolve`` so a symlinked install has its link
    replaced and not the file it points at, and so a relative argv[0] cannot
    send ``os.replace()`` to the current working directory.
    """
    invoked = sys.argv[0]
    if os.sep in invoked and os.path.isfile(invoked):
        return os.path.abspath(invoked)
    return os.path.abspath(shutil.which(current_app().binary_name) or invoked)


def _update_command() -> click.Command:
    @click.command()
    def update():
        """Download and install the latest release over this executable."""
        # Settings does not exist here (config-free), so use the flag/env
        # decision. None keeps Click's usual tty detection; False strips the
        # escapes.
        colour = _stderr_colour()
        identity = current_app()
        if identity.update_repo is None:
            raise click.ClickException(
                f"{identity.binary_name} has no release repository, so "
                "self-update is unavailable."
            )
        click.echo(
            click.style("🔍 Checking for a newer release...", fg=NOTICE_COLOUR),
            err=True,
            color=colour,
        )
        status, current, detail = perform_update(_current_executable_path())

        if status is UpdateStatus.UNKNOWN:
            raise click.ClickException(
                "Could not reach GitHub to check for a new release."
            )
        if status is UpdateStatus.ERROR:
            raise click.ClickException(f"Update failed: {detail}")
        if status is UpdateStatus.UP_TO_DATE:
            click.echo(
                click.style(f"✅ Already up to date, v{current}.", fg=SUCCESS_COLOUR),
                err=True,
                color=colour,
            )
            return

        click.echo(
            click.style(
                f"✅ {identity.binary_name} has been updated to v{detail}.",
                fg=SUCCESS_COLOUR,
            ),
            err=True,
            color=colour,
        )
        # The completion scripts re-invoke the binary, so they track it for
        # free. The man page is a static file and may sit somewhere needing
        # privileges, so point at the installer rather than trying to rewrite
        # it here.
        click.echo(
            click.style(
                "   Re-run install.sh if you also want a refreshed man page.",
                fg=NOTICE_COLOUR,
            ),
            err=True,
            color=colour,
        )

    return update
