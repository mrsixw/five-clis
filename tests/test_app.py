"""The app layer, driven through its public boundary.

Each test builds a small app with ``app.new`` and runs it with ``CliRunner``.
Only what lies beyond the boundary is faked: HTTP with ``requests-mock``, the
filesystem with ``tmp_path``, the environment with ``monkeypatch``.
"""

import pathlib
import re
import sys
from enum import StrEnum

import click
import pytest
import requests_mock as req_mock
from click.testing import CliRunner

from fiveclis import app
from fiveclis.constants import DEFAULT_CACHE_TTL, NO_COLOUR_ENVVAR, ExitCode
from fiveclis.context import current_app, override_app

REPO = "someone/demo"
ANSI = re.compile(r"\x1b\[[0-9;]*m")
USAGE_ERROR = 2
CUSTOM_EXIT = 7
NEWER = "99.0.0"
VERSION = "1.0.0"
FIVE_MINUTES = 300
ONE_HOUR = 3600
WITHOUT_WHIMSY = app.DEFAULT_FEATURES
WITH_WHIMSY = app.DEFAULT_FEATURES | {app.Feature.WHIMSY}


@pytest.fixture(autouse=True)
def _contain_identity():
    """``app.new`` configures the identity: put the previous one back after."""
    with override_app(current_app()):
        yield


@pytest.fixture(autouse=True)
def _isolated_dirs(tmp_path, monkeypatch):
    """Keep config, cache and state out of the real home directory."""
    for name in ("CONFIG", "CACHE", "STATE"):
        monkeypatch.setenv(f"XDG_{name}_HOME", str(tmp_path / name.lower()))
    for name in (NO_COLOUR_ENVVAR, "DEMO_NO_COLOUR", "DEMO_NO_UPDATE_CHECK"):
        monkeypatch.delenv(name, raising=False)


def _run(cli, *args, **kwargs):
    return CliRunner().invoke(cli, list(args), **kwargs)


def _demo(**kwargs):
    kwargs.setdefault("update_repo", REPO)
    return app.new("demo", version=VERSION, **kwargs)


def _config(tmp_path, text):
    path = tmp_path / "demo.toml"
    path.write_text(text)
    return str(path)


def _probe(cli, name="probe"):
    """Add a command that records the Settings it is handed."""
    seen = {}

    @cli.command(name)
    def probe(settings):
        """Record the settings."""
        seen["settings"] = settings

    return seen


# ── Commands, arguments, options ───────────────────────────────────────────


def test_a_command_takes_an_argument_and_options_and_is_handed_settings():
    cli = _demo()
    seen = {}

    @cli.command()
    @app.argument("place")
    @app.option("--radius", default="1km", help="How far to look.")
    @app.flag("-o", "--open-now", help="Only places that are open.")
    def near(settings, place, radius, open_now):
        """Find burgers near PLACE."""
        seen.update(settings=settings, place=place, radius=radius, open_now=open_now)
        app.echo(f"{place} {radius} {open_now}")

    result = _run(cli, "--no-colour", "near", "Leeds", "--radius", "5km", "-o")

    assert result.exit_code == ExitCode.OK, result.output
    assert result.stdout.startswith("Leeds 5km True")
    assert seen["settings"].colour is False
    assert (seen["place"], seen["radius"], seen["open_now"]) == ("Leeds", "5km", True)


def test_option_defaults_are_shown_in_help_unless_the_caller_says_otherwise():
    cli = _demo()

    @cli.command()
    @app.option("--radius", default="1km", help="How far.")
    @app.option("--quiet-default", default="x", show_default=False, help="Quiet.")
    @app.option("--verbose-level", count=True, help="Chatty.")
    @app.option("--colourful/--plain", default=True, help="Pair.")
    @app.option("--unset", help="No default.")
    @app.flag("--open-now", help="Only open places.")
    def near(settings, **kwargs):
        """Find burgers."""

    out = _run(cli, "near", "--help").output
    assert "[default: 1km]" in out
    assert "default: x" not in out
    assert "default: 0" not in out
    assert "default: colourful" not in out
    assert "default: False" not in out


def test_flag_passes_other_click_keywords_through():
    cli = _demo()

    @cli.command()
    @app.flag("--secret", hidden=True)
    @app.flag("-n", "--dry-run", help="Do nothing.")
    def job(settings, secret, dry_run):
        """Work."""
        app.echo(f"{secret} {dry_run}")

    assert "--secret" not in _run(cli, "job", "--help").output
    assert "-n, --dry-run" in _run(cli, "job", "--help").output
    assert _run(cli, "job", "--secret", "-n").stdout.startswith("True True")


def test_a_bare_decorator_works_without_brackets():
    cli = _demo()

    @cli.command
    def hello(settings):
        """Say hello."""
        app.echo("hello")

    assert _run(cli, "hello").stdout.startswith("hello")


def test_default_command_runs_when_no_subcommand_is_given():
    cli = _demo()

    @cli.command(default=True)
    def main_job(settings):
        """The usual job."""
        app.echo("default ran")

    @cli.command()
    def other(settings):
        """Something else."""
        app.echo("other ran")

    assert "default ran" in _run(cli, "--no-colour").stdout
    result = _run(cli, "--no-colour", "other")
    assert "other ran" in result.stdout
    assert "default ran" not in result.stdout


def test_two_defaults_are_rejected_when_defined():
    cli = _demo()

    @cli.command(default=True)
    def first(settings):
        """One."""

    with pytest.raises(ValueError, match="already the default"):

        @cli.command(default=True)
        def second(settings):
            """Two."""


def test_a_default_command_cannot_need_an_argument():
    cli = _demo()

    with pytest.raises(ValueError, match="'place' is required"):

        @cli.command(default=True)
        @app.argument("place")
        def near(settings, place):
            """Find burgers."""

    with pytest.raises(ValueError, match="'who' is required"):

        @cli.command(default=True)
        @app.option("--who", required=True)
        def hello(settings, who):
            """Greet."""

    @cli.command(default=True)
    @app.option("--who", default="you")
    def greet(settings, who):
        """Greet."""
        app.echo(who)

    assert _run(cli).stdout.startswith("you")


def test_without_a_default_a_bare_run_shows_help_and_succeeds():
    cli = _demo()

    @cli.command()
    def only(settings):
        """The only command."""

    result = _run(cli)

    assert result.exit_code == ExitCode.OK
    assert "Usage" in result.stdout
    assert "only" in result.stdout


def test_a_group_is_a_namespace_and_its_commands_get_settings():
    cli = _demo()

    @cli.group()
    def places():
        """Work with places."""

    @places.command()
    @app.argument("name")
    def add(settings, name):
        """Add NAME."""
        app.echo(f"added {name} colour={settings.colour}")

    result = _run(cli, "--no-colour", "places", "add", "Leeds")

    assert result.exit_code == ExitCode.OK, result.output
    assert "added Leeds colour=False" in result.stdout


def test_a_group_with_no_subcommand_shows_its_help():
    cli = _demo()

    @cli.group()
    def places():
        """Work with places."""

    @places.command()
    def add(settings):
        """Add one."""

    result = _run(cli, "places")
    assert result.exit_code == ExitCode.OK
    assert "Work with places." in result.stdout
    assert "add" in result.stdout


def test_a_group_can_have_a_default_command():
    cli = _demo()

    @cli.group()
    def places():
        """Work with places."""

    @places.command(default=True)
    def ls(settings):
        """List places."""
        app.echo("listing")

    assert "listing" in _run(cli, "places").stdout


# ── Features ───────────────────────────────────────────────────────────────

FEATURE_MARKERS = {
    app.Feature.CONFIG: ["--config", "config"],
    app.Feature.THEMES: ["--theme"],
    app.Feature.CACHE: ["--cache", "--cache-ttl"],
    app.Feature.UPDATES: ["--no-update-check", "--update-summary", "update"],
    app.Feature.COMPLETIONS: ["completions"],
    app.Feature.DEBUG_SUMMARY: ["--debug-summary"],
}
WHIMSY_MARKERS = ["--seasonal-colours", "--seasonal-calendar"]


def _help(cli) -> str:
    return _run(cli, "--help").output


@pytest.mark.parametrize("feature", sorted(FEATURE_MARKERS))
def test_a_feature_is_in_help_when_on_and_gone_when_off(feature):
    on = _help(_demo())
    off = _help(_demo(features=app.DEFAULT_FEATURES - {feature}))
    for marker in FEATURE_MARKERS[feature]:
        assert marker in on, f"{marker} missing with {feature} on"
        assert marker not in off, f"{marker} still shown with {feature} off"


def test_no_colour_is_always_there_even_with_no_features():
    out = _help(_demo(features=[]))
    assert "--no-colour" in out
    assert "--no-color" in out
    assert "--version" in out
    for markers in FEATURE_MARKERS.values():
        for marker in markers:
            assert marker not in out


def test_no_colour_env_works_with_no_features():
    cli = _demo(features=[])
    seen = _probe(cli)
    _run(cli, "probe", env={"DEMO_NO_COLOUR": "0"})
    assert seen["settings"].colour is False


def test_a_disabled_option_is_a_usage_error():
    cli = _demo(features=app.DEFAULT_FEATURES - {app.Feature.THEMES})
    assert _run(cli, "--theme", "dark").exit_code == USAGE_ERROR


def test_update_is_dropped_when_there_is_no_update_repo():
    out = _help(app.new("demo", version=VERSION))
    assert "update" not in out
    assert "--no-update-check" not in out


def test_whimsy_brings_the_seasonal_options_and_is_off_by_default():
    assert app.Feature.WHIMSY not in app.DEFAULT_FEATURES
    plain = _demo()
    assert not any(marker in _help(plain) for marker in WHIMSY_MARKERS)
    assert _run(plain, "--burger").exit_code == USAGE_ERROR
    cheeky = _demo(features=WITH_WHIMSY)
    assert all(marker in _help(cheeky) for marker in WHIMSY_MARKERS)
    seen = _probe(cheeky, "noop")
    result = _run(cheeky, "--burger", "noop")
    assert result.exit_code == ExitCode.OK, result.output
    assert "Secret Burger Recipe" in result.output
    assert seen["settings"].whimsy is True


def test_whimsy_off_means_no_seasonal_colours_and_no_gifts():
    cli = _demo()
    seen = _probe(cli)
    result = _run(cli, "--no-update-check", "probe")
    assert result.exit_code == ExitCode.OK
    assert seen["settings"].seasonal_colours is False
    assert seen["settings"].whimsy is False


def test_a_config_file_cannot_switch_on_a_disabled_feature(tmp_path):
    path = _config(
        tmp_path,
        'theme = "dark"\ncache = true\ncache-ttl = "5m"\n'
        "seasonal-colours = true\ndebug-summary = true\nupdate-summary = true\n",
    )
    cli = _demo(
        features=frozenset(
            {app.Feature.CONFIG}  # nothing else: every other key is for a disabled one
        )
    )
    seen = _probe(cli)

    result = _run(cli, "--config", path, "probe")

    assert result.exit_code == ExitCode.OK, result.output
    settings = seen["settings"]
    assert settings.theme_name == "default"
    assert settings.cache_enabled is False
    assert settings.cache_ttl == DEFAULT_CACHE_TTL
    assert settings.seasonal_colours is False
    assert settings.debug_summary is False
    assert settings.update_summary is False
    assert settings.update_check is False
    assert settings.cfg["theme"] == "dark", "the key stays in cfg, it is just not read"
    assert "Debug summary" not in result.output


def test_a_config_file_still_drives_an_enabled_feature(tmp_path):
    path = _config(tmp_path, 'theme = "dark"\ncache = true\ncache-ttl = "5m"\n')
    cli = _demo()
    seen = _probe(cli)
    _run(cli, "--config", path, "--no-update-check", "probe")
    assert seen["settings"].theme_name == "dark"
    assert seen["settings"].cache_enabled is True
    assert seen["settings"].cache_ttl == FIVE_MINUTES


def test_without_config_no_file_is_read(tmp_path):
    config = tmp_path / "config" / "demo"
    config.mkdir(parents=True)
    (config / "config.toml").write_text('theme = "dark"\n')
    cli = _demo(features=app.DEFAULT_FEATURES - {app.Feature.CONFIG})
    seen = _probe(cli)

    assert _run(cli, "probe").exit_code == ExitCode.OK
    assert seen["settings"].cfg == {}
    assert seen["settings"].theme_name == "default"


def test_flags_beat_the_config_file(tmp_path):
    path = _config(tmp_path, 'theme = "dark"\ncache = true\n')
    cli = _demo()
    seen = _probe(cli)
    _run(cli, "--config", path, "--theme", "light", "--no-cache", "probe")
    assert seen["settings"].theme_name == "light"
    assert seen["settings"].cache_enabled is False


def test_a_missing_config_file_is_a_clean_error():
    cli = _demo()
    _probe(cli)

    result = _run(cli, "--config", "/nowhere/at/all.toml", "probe")

    assert result.exit_code == ExitCode.FAILURE
    assert "Config file not found" in result.output


def test_completions_still_work_when_the_config_is_broken(tmp_path):
    bad = _config(tmp_path, "broken = [\n")
    result = _run(_demo(), "--config", bad, "completions", "bash")
    assert result.exit_code == ExitCode.OK
    assert "_DEMO_COMPLETE" in result.output


def test_version_reports_the_binary_and_its_version():
    assert _run(_demo(), "--version").output.strip() == f"demo, version {VERSION}"


# ── The app's own global options ───────────────────────────────────────────


def test_a_global_flag_lands_in_settings_options(tmp_path):
    cli = _demo()
    cli.global_flag("--json", help="Machine-readable output.")
    seen = _probe(cli)

    _run(cli, "probe")
    assert seen["settings"].options == {"json": False}
    _run(cli, "--json", "probe")
    assert seen["settings"].options == {"json": True}
    assert "--json" in _help(cli)


def test_a_global_option_resolves_flag_then_config_then_default(tmp_path):
    cli = _demo()
    cli.global_option("--region", default="eu", help="Where.")
    cli.global_option("--limit", type=int, default=5, config_key="max-results")
    cli.global_flag("--json", help="Machine-readable output.")
    seen = _probe(cli)
    path = _config(tmp_path, 'region = "us"\nmax-results = 9\njson = true\n')

    _run(cli, "probe")
    assert seen["settings"].options == {"region": "eu", "limit": 5, "json": False}

    _run(cli, "--config", path, "probe")
    assert seen["settings"].options == {"region": "us", "limit": 9, "json": True}

    _run(cli, "--config", path, "--region", "ap", "--limit", "1", "probe")
    options = seen["settings"].options
    assert (options["region"], options["limit"]) == ("ap", 1)


def test_global_options_work_next_to_the_built_ins_and_show_in_help():
    cli = _demo()
    cli.global_option("--region", default="eu", help="Where to look.")
    out = _help(cli)
    assert "--region" in out
    assert "[default: eu]" in out
    assert "--theme" in out


# ── Identity ───────────────────────────────────────────────────────────────


def test_each_app_runs_as_its_own_identity():
    first = app.new("alpha", version="1.0.0")
    second = app.new("beta", version="2.0.0")
    for cli in (first, second):

        @cli.command()
        def who(settings):
            """Say who."""
            app.echo(current_app().app_name)

    assert _run(first, "who").stdout.startswith("alpha")
    assert _run(second, "who").stdout.startswith("beta")
    assert _run(first, "--version").output.strip() == "alpha, version 1.0.0"
    assert current_app().app_name == "beta", "outside a run, the last one built wins"


def test_new_configures_the_identity():
    _demo()
    assert current_app().app_name == "demo"
    assert current_app().update_repo == REPO


# ── End-of-run chores ──────────────────────────────────────────────────────


def _release_api(m, tag):
    m.get(current_app().latest_release_api_url, json={"tag_name": f"v{tag}"})


def test_the_update_notice_follows_the_commands_output():
    cli = _demo()

    @cli.command()
    def job(settings):
        """Work."""
        app.echo("the data")

    with req_mock.Mocker() as m:
        _release_api(m, NEWER)
        result = _run(cli, "--no-colour", "job")

    assert result.exit_code == ExitCode.OK, result.output
    assert result.stdout.strip() == "the data"
    assert "A fresh order is ready" in result.stderr
    assert result.output.index("the data") < result.output.index("fresh order")


def test_no_update_check_skips_the_request_and_the_notice():
    cli = _demo()
    _probe(cli, "job")

    with req_mock.Mocker() as m:
        _release_api(m, NEWER)
        result = _run(cli, "--no-update-check", "job")

    assert "fresh order" not in result.output
    assert not m.called


def test_the_update_notice_is_not_shown_when_the_feature_is_off():
    cli = _demo(features=app.DEFAULT_FEATURES - {app.Feature.UPDATES})
    _probe(cli, "job")

    with req_mock.Mocker() as m:
        _release_api(m, NEWER)
        result = _run(cli, "job")

    assert "fresh order" not in result.output
    assert not m.called


def test_chores_do_not_run_when_the_command_fails():
    cli = _demo()

    @cli.command()
    def job(settings):
        """Work."""
        app.fail("no luck")

    with req_mock.Mocker() as m:
        _release_api(m, NEWER)
        result = _run(cli, "job")

    assert result.exit_code == ExitCode.FAILURE
    assert not m.called


def test_built_in_commands_run_no_chores(tmp_path):
    cli = _demo()
    with req_mock.Mocker() as m:
        m.get(current_app().latest_release_api_url, json={"tag_name": f"v{VERSION}"})
        results = [
            _run(cli, "--debug-summary", "config", "show"),
            _run(cli, "--debug-summary", "completions", "bash"),
            _run(cli, "--debug-summary", "update"),
        ]
        requests_made = [request.url for request in m.request_history]

    for result in results:
        assert result.exit_code == ExitCode.OK, result.output
        assert "Debug summary" not in result.output
        assert "fresh order" not in result.output
    assert requests_made == [current_app().latest_release_api_url], "only update asked"


def test_chores_run_once_however_commands_chain():
    cli = _demo(update_repo=None)

    @cli.command()
    def inner(settings):
        """Inner."""
        app.echo("inner")

    @cli.command()
    def outer(settings):
        """Outer."""
        click.get_current_context().invoke(inner)
        app.echo("outer")

    result = _run(cli, "--no-colour", "--debug-summary", "outer")

    assert result.exit_code == ExitCode.OK, result.output
    assert result.stderr.count("Debug summary") == 1
    assert "inner\nouter" in result.stdout


def test_a_group_callback_runs_no_chores():
    cli = _demo(update_repo=None)

    @cli.group()
    def places():
        """Work with places."""

    result = _run(cli, "--debug-summary", "places")

    assert result.exit_code == ExitCode.OK
    assert "Debug summary" not in result.output


def test_debug_summary_reports_items_and_rows():
    cli = _demo(update_repo=None)

    @cli.command()
    def job(settings):
        """Work."""
        settings.items_processed = 3
        settings.summary_rows["Burgers"] = "12"

    result = _run(cli, "--no-colour", "--debug-summary", "job")

    assert result.exit_code == ExitCode.OK, result.output
    assert "Debug summary" in result.stderr
    assert re.search(r"Items processed:\s+3", result.stderr)
    assert re.search(r"Burgers:\s+12", result.stderr)
    assert re.search(r"Cache:\s+disabled", result.stderr)
    assert "Debug summary" not in result.stdout


def test_debug_summary_leaves_out_the_cache_row_without_a_cache():
    cli = _demo(update_repo=None, features=app.DEFAULT_FEATURES - {app.Feature.CACHE})
    _probe(cli, "job")

    result = _run(cli, "--debug-summary", "job")

    assert "Debug summary" in result.stderr
    assert "Cache" not in result.stderr


def test_no_debug_summary_by_default():
    cli = _demo(update_repo=None)
    _probe(cli, "job")
    assert "Debug summary" not in _run(cli, "job").output


def test_cache_settings_come_from_flags_and_the_library_default():
    cli = _demo(update_repo=None)
    seen = _probe(cli, "job")

    _run(cli, "job")
    assert seen["settings"].cache_ttl == DEFAULT_CACHE_TTL
    _run(cli, "--cache-ttl", "5m", "job")
    assert seen["settings"].cache_ttl == FIVE_MINUTES


def test_a_bad_cache_ttl_is_a_failure_not_a_usage_error():
    cli = _demo(update_repo=None)
    _probe(cli, "job")
    result = _run(cli, "--cache-ttl", "0", "job")
    assert result.exit_code == ExitCode.FAILURE
    assert "TTL must be positive" in result.output


# ── Output and errors ──────────────────────────────────────────────────────


def test_echo_goes_to_stdout_and_info_and_warn_to_stderr():
    cli = _demo(update_repo=None)

    @cli.command()
    def job(settings):
        """Work."""
        app.echo("data")
        app.info("progress")
        app.warn("careful")

    result = _run(cli, "--no-colour", "job")

    assert result.stdout.strip() == "data"
    assert "progress" in result.stderr
    assert "careful" in result.stderr
    assert "progress" not in result.stdout
    assert "careful" not in result.stdout


def test_nl_false_leaves_the_newline_off():
    cli = _demo(update_repo=None)

    @cli.command()
    def job(settings):
        """Work."""
        app.echo("a", nl=False)
        app.echo("b")
        app.info("c", nl=False)
        app.warn("d", nl=False)

    result = _run(cli, "--no-colour", "job")
    assert result.stdout == "ab\n"
    assert result.stderr == "cd"


def test_output_helpers_honour_no_colour():
    cli = _demo(update_repo=None)

    @cli.command()
    def job(settings):
        """Work."""
        app.echo(settings.paint("data"))
        app.info("progress")
        app.warn("careful")

    plain = _run(cli, "--no-colour", "job", color=True)
    coloured = _run(cli, "job", color=True)

    assert not ANSI.search(plain.stdout + plain.stderr)
    assert ANSI.search(coloured.stdout)
    assert ANSI.search(coloured.stderr)


def test_warn_uses_the_themes_warn_role():
    cli = _demo(update_repo=None)

    @cli.command()
    def job(settings):
        """Work."""
        app.warn("careful")

    default = _run(cli, "--theme", "default", "job", color=True).stderr
    dark = _run(cli, "--theme", "dark", "job", color=True).stderr
    assert default != dark
    assert ANSI.sub("", default).strip() == "careful"


def test_the_helpers_work_outside_a_command(capsys):
    app.echo("data")
    app.info("progress")
    app.warn("careful")
    captured = capsys.readouterr()
    assert captured.out == "data\n"
    assert "progress" in captured.err
    assert "careful" in captured.err


def test_fail_prints_the_message_and_exits_with_the_failure_code():
    cli = _demo(update_repo=None)

    @cli.command()
    def job(settings):
        """Work."""
        app.fail("it went wrong")

    result = _run(cli, "job")
    assert result.exit_code == app.ExitCode.FAILURE
    assert result.stderr.strip().endswith("Error: it went wrong")
    assert result.stdout == ""


def test_fail_takes_a_named_exit_code():
    cli = _demo(update_repo=None)

    @cli.command()
    def job(settings):
        """Work."""
        app.fail("custom", code=CUSTOM_EXIT)

    assert _run(cli, "job").exit_code == CUSTOM_EXIT


def test_fail_with_a_param_is_a_usage_error_naming_it():
    cli = _demo(update_repo=None)

    @cli.command()
    @app.option("--radius", default="1km", help="How far.")
    def job(settings, radius):
        """Work."""
        app.fail("too far", param="--radius")

    result = _run(cli, "job")
    assert result.exit_code == USAGE_ERROR
    assert "Invalid value for --radius: too far" in result.stderr


def test_fail_with_a_param_and_a_code_uses_the_code():
    cli = _demo(update_repo=None)

    @cli.command()
    def job(settings):
        """Work."""
        app.fail("too far", param="--radius", code=CUSTOM_EXIT)

    assert _run(cli, "job").exit_code == CUSTOM_EXIT


def test_exit_code_is_still_importable_from_constants():
    assert app.ExitCode is ExitCode


def test_ttl_type_parses_to_seconds():
    cli = _demo(update_repo=None)
    seen = []

    @cli.command()
    @app.option("--ttl", type=app.TTL, default="1h", help="Lifetime.")
    def job(settings, ttl):
        """Work."""
        seen.append(ttl)

    _run(cli, "job")
    _run(cli, "job", "--ttl", "5m")
    assert seen == [ONE_HOUR, FIVE_MINUTES]


def test_ttl_type_rejects_zero_naming_the_option():
    cli = _demo(update_repo=None)

    @cli.command()
    @app.option("--ttl", type=app.TTL, default="1h", help="Lifetime.")
    def job(settings, ttl):
        """Work."""

    result = _run(cli, "job", "--ttl", "0")
    assert result.exit_code == USAGE_ERROR
    assert "--ttl" in result.stderr
    assert "TTL must be positive" in result.stderr


def test_path_types(tmp_path):
    cli = _demo(update_repo=None)
    seen = []
    source = tmp_path / "in.txt"
    source.write_text("x")

    @cli.command()
    @app.argument("path", type=app.ExistingFile)
    @app.option("--into", type=app.ExistingDir, default=str(tmp_path))
    @app.option("--out", type=app.Path, default=None)
    def job(settings, path, into, out):
        """Work."""
        seen.append((path, into, out))

    assert _run(cli, "job", str(source), "--out", "new.txt").exit_code == ExitCode.OK
    assert seen == [(str(source), str(tmp_path), pathlib.Path("new.txt"))]
    assert isinstance(seen[0][0], str)
    assert isinstance(seen[0][2], pathlib.Path)
    assert _run(cli, "job", str(tmp_path)).exit_code == USAGE_ERROR
    assert _run(cli, "job", str(source), "--into", str(source)).exit_code == USAGE_ERROR
    assert _run(cli, "job", str(tmp_path / "missing")).exit_code == USAGE_ERROR


class Size(StrEnum):
    SMALL = "small"
    LARGE = "large"


def test_choice_is_case_insensitive_and_takes_a_list_or_a_str_enum():
    cli = _demo(update_repo=None)
    seen = []

    @cli.command()
    @app.option("--size", type=app.Choice(Size), default="small")
    @app.option("--colour", type=app.Choice(["red", "green"]), default="red")
    def job(settings, size, colour):
        """Work."""
        seen.append((size, colour))

    assert _run(cli, "job", "--size", "LARGE", "--colour", "GREEN").exit_code == 0
    assert seen == [("large", "green")]
    assert _run(cli, "job", "--size", "huge").exit_code == USAGE_ERROR


# ── Dropping down to Click ─────────────────────────────────────────────────


def test_the_app_is_a_real_click_group():
    cli = _demo()
    assert isinstance(cli, click.Group)
    assert cli.name == "demo"


def test_a_plain_click_command_can_be_added_and_gets_settings_from_ctx_obj():
    cli = _demo(update_repo=None)

    @click.command()
    @click.pass_obj
    def plain(settings):
        """A plain Click command."""
        click.echo(f"plain colour={settings.colour}")

    cli.add_command(plain)

    result = _run(cli, "--no-colour", "--debug-summary", "plain")

    assert result.exit_code == ExitCode.OK, result.output
    assert "plain colour=False" in result.stdout
    assert "Debug summary" not in result.output, "chores are for fiveclis commands"


def test_an_unexpected_exception_is_not_swallowed():
    cli = _demo(update_repo=None)

    @cli.command()
    def job(settings):
        """Work."""
        raise RuntimeError("a genuine bug")

    result = _run(cli, "job")

    assert isinstance(result.exception, RuntimeError)
    assert result.exit_code == ExitCode.FAILURE


def test_a_value_error_from_a_command_is_not_swallowed_either():
    cli = _demo(update_repo=None)

    @cli.command()
    def job(settings):
        """Work."""
        raise ValueError("not for the wrapper to hide")

    assert isinstance(_run(cli, "job").exception, ValueError)


# ── Global options from the config file ────────────────────────────────────


def _global_app(**options):
    cli = _demo(update_repo=None)
    for name, attrs in options.items():
        cli.global_option(f"--{name}", **attrs)
    return cli


def test_a_global_ttl_from_the_config_file_is_converted(tmp_path):
    cli = _global_app(keep={"type": app.TTL, "default": "1h"})
    seen = _probe(cli)

    _run(cli, "--config", _config(tmp_path, 'keep = "5m"\n'), "probe")
    assert seen["settings"].options["keep"] == FIVE_MINUTES

    result = _run(cli, "--config", _config(tmp_path, 'keep = "0"\n'), "probe")
    assert result.exit_code == ExitCode.FAILURE
    assert "keep in the config file: TTL must be positive" in result.stderr


def test_a_global_choice_from_the_config_file_is_validated(tmp_path):
    cli = _global_app(size={"type": app.Choice(Size), "default": "small"})
    seen = _probe(cli)

    _run(cli, "--config", _config(tmp_path, 'size = "LARGE"\n'), "probe")
    assert seen["settings"].options["size"] == "large"

    result = _run(cli, "--config", _config(tmp_path, 'size = "huge"\n'), "probe")
    assert result.exit_code == ExitCode.FAILURE
    assert "size in the config file" in result.stderr


def test_a_global_path_from_the_config_file_is_a_pathlib_path(tmp_path):
    cli = _global_app(into={"type": app.Path, "default": None})
    seen = _probe(cli)
    _run(cli, "--config", _config(tmp_path, 'into = "out/here"\n'), "probe")
    assert seen["settings"].options["into"] == pathlib.Path("out/here")


@pytest.mark.parametrize("text", ['"false"', '"yes"', "1"])
def test_a_global_flag_in_the_config_file_must_be_a_real_boolean(tmp_path, text):
    cli = _demo(update_repo=None)
    cli.global_flag("--json", help="JSON.")
    seen = _probe(cli)

    result = _run(cli, "--config", _config(tmp_path, f"json = {text}\n"), "probe")

    assert result.exit_code == ExitCode.FAILURE
    assert "json in the config file" in result.stderr
    assert "settings" not in seen

    _run(cli, "--config", _config(tmp_path, "json = true\n"), "probe")
    assert seen["settings"].options["json"] is True


# ── The config template, per app and per feature ───────────────────────────


def _init_config(cli, tmp_path):
    result = _run(cli, "config", "init")
    assert result.exit_code == ExitCode.OK, result.output
    return (tmp_path / "config" / cli.context.app_name / "config.toml").read_text()


def test_config_init_names_the_app_and_leaves_out_disabled_features(tmp_path):
    cli = app.new("demo", version=VERSION)

    text = _init_config(cli, tmp_path)

    assert "demo config init" in text
    assert "DEMO_NO_COLOUR" in text
    for absent in ("five-clis", "FIVE_CLIS", "seasonal", "update", "NO_UPDATE"):
        assert absent not in text, absent
    for present in ("theme", "no-colour", "cache-ttl", "debug-summary"):
        assert f"# {present} =" in text
    assert "Seasonal colours" not in text, "an empty section heading is dropped"
    assert "Updates" not in text


def test_config_init_with_every_feature_matches_the_full_template(tmp_path):
    from fiveclis.config import _default_config_content

    cli = app.new("demo", version=VERSION, update_repo=REPO, features=list(app.Feature))
    text = _init_config(cli, tmp_path)
    with override_app(cli.context):
        assert text == _default_config_content()


def test_config_init_leaves_out_the_apps_global_options(tmp_path):
    cli = _demo()
    cli.global_flag("--json", help="JSON.")
    assert "json" not in _init_config(cli, tmp_path)


def test_config_update_only_adds_enabled_features_options(tmp_path):
    cli = app.new("demo", version=VERSION)
    path = _config(tmp_path, '# nothing here\ntheme = "dark"\n')

    result = _run(cli, "--config", path, "config", "update")

    assert result.exit_code == ExitCode.OK, result.output
    text = pathlib.Path(path).read_text()
    assert "# cache-ttl =" in text
    assert "seasonal" not in text
    assert "no-update-check" not in text


def test_a_disabled_features_key_in_a_table_is_not_warned_about(tmp_path):
    cli = app.new("demo", version=VERSION)
    _probe(cli)
    path = _config(tmp_path, "[server]\nseasonal-colours = true\ncache = true\n")

    result = _run(cli, "--config", path, "probe")

    assert "'cache' is inside [server]" in result.stderr
    assert "seasonal-colours" not in result.stderr


def test_a_global_option_key_in_a_table_is_warned_about(tmp_path):
    cli = _demo(update_repo=None)
    cli.global_flag("--json", help="JSON.")
    _probe(cli)
    path = _config(tmp_path, "[server]\njson = true\n")

    result = _run(cli, "--config", path, "probe")

    assert "'json' is inside [server]" in result.stderr


# ── Click internals, names and decorators ──────────────────────────────────


def test_option_works_above_or_below_the_command_decorator():
    cli = _demo(update_repo=None)

    @app.option("--above", default="a", help="Above.")
    @cli.command()
    @app.option("--below", default="b", help="Below.")
    def job(settings, above, below):
        """Work."""
        app.echo(f"{above}{below}")

    out = _run(cli, "job", "--help").output
    assert "[default: a]" in out
    assert "[default: b]" in out
    assert _run(cli, "job", "--above", "x").stdout.startswith("xb")


def test_a_required_option_stacked_above_a_default_command_fails_when_run():
    cli = _demo(update_repo=None)

    @app.option("--who", required=True)
    @cli.command(default=True)
    def hello(settings, who):
        """Greet."""

    result = _run(cli)

    assert isinstance(result.exception, ValueError)
    assert "'who' is required" in str(result.exception)


@pytest.mark.parametrize(
    ("name", "feature"),
    [("config", "CONFIG"), ("completions", "COMPLETIONS"), ("update", "UPDATES")],
)
def test_a_command_may_not_shadow_an_active_built_in(name, feature):
    cli = _demo()

    with pytest.raises(ValueError, match=feature):

        @cli.command(name)
        def clash(settings):
            """Clash."""

    with pytest.raises(ValueError, match=feature):

        @cli.group(name)
        def clash_group():
            """Clash."""


def test_a_command_may_take_a_built_in_name_when_that_feature_is_off():
    cli = _demo(features=app.DEFAULT_FEATURES - {app.Feature.COMPLETIONS})

    @cli.command("completions")
    def mine(settings):
        """Mine."""
        app.echo("mine")

    assert _run(cli, "completions").stdout.startswith("mine")


def test_a_sub_group_cannot_be_a_default():
    cli = _demo()

    with pytest.raises(TypeError):

        @cli.group(default=True)
        def places():
            """Places."""


def test_chores_run_for_the_next_invocation_after_a_failure():
    cli = _demo(update_repo=None)
    calls = []

    @cli.command()
    def job(settings):
        """Work."""
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("first run fails")

    first = _run(cli, "--debug-summary", "job")
    second = _run(cli, "--debug-summary", "job")

    assert isinstance(first.exception, RuntimeError)
    assert "Debug summary" not in first.output
    assert "Debug summary" in second.stderr


def test_the_running_flag_is_cleared_when_the_command_ends():
    cli = _demo(update_repo=None)
    seen = {}

    @cli.command()
    def job(settings):
        """Work."""
        seen["ctx"] = click.get_current_context()

    _run(cli, "job")
    assert "fiveclis.running" not in seen["ctx"].meta


def test_outside_a_command_no_colour_in_the_environment_strips_escapes(
    capsys, monkeypatch
):
    monkeypatch.setenv(NO_COLOUR_ENVVAR, "1")
    app.info("progress")
    assert not ANSI.search(capsys.readouterr().err)


def test_outside_a_command_the_apps_own_switch_is_honoured(capsys, monkeypatch):
    _demo()
    monkeypatch.setenv("DEMO_NO_COLOUR", "0")
    app.info("progress")
    app.echo(click.style("data", fg="red"))
    captured = capsys.readouterr()
    assert not ANSI.search(captured.err + captured.out)


def test_outside_a_command_and_unconfigured_it_still_works(capsys):
    with override_app(None):
        app.warn("careful")
    assert "careful" in capsys.readouterr().err


def test_choice_takes_a_str_enum_class_but_not_a_plain_enum():
    from enum import Enum

    class Plain(Enum):
        A = "a"

    assert list(app.Choice(Size).choices) == ["small", "large"]
    with pytest.raises(TypeError):
        app.Choice(Plain)


# ── Config values read as if typed on the command line ─────────────────────

SHAPES = {
    "text": 'v = "hello"',
    "int": "v = 3",
    "float": "v = 3.9",
    "bool": "v = true",
    "list": 'v = ["a", "b"]',
    "table": "[v]\nx = 1",
    "date": "v = 2026-12-15",
    "time": "v = 07:30:00",
}


def _typed_app(tmp_path, **attrs):
    cli = _demo(update_repo=None)
    cli.global_option("--v", **attrs)
    seen = _probe(cli)
    (tmp_path / "in.txt").write_text("x")
    return cli, seen


def _with_config(cli, tmp_path, line):
    return _run(cli, "--config", _config(tmp_path, line + "\n"), "probe")


@pytest.mark.parametrize(
    ("shape", "expected"),
    [("text", "hello"), ("int", "3"), ("float", "3.9")],
)
def test_a_str_option_takes_scalars_as_text(tmp_path, shape, expected):
    cli, seen = _typed_app(tmp_path, default="d")
    assert _with_config(cli, tmp_path, SHAPES[shape]).exit_code == ExitCode.OK
    assert seen["settings"].options["v"] == expected


@pytest.mark.parametrize("shape", ["bool", "list", "table", "date", "time"])
@pytest.mark.parametrize(
    "attrs",
    [
        {"default": "d"},
        {"type": int, "default": 1},
        {"type": app.Choice(["hello", "3", "3.9"]), "default": "hello"},
        {"type": app.Path, "default": None},
        {"type": app.ExistingFile, "default": None},
        {"type": app.TTL, "default": "1h"},
    ],
    ids=["str", "int", "choice", "path", "existing-file", "ttl"],
)
def test_other_shapes_are_clean_errors_for_every_option_type(tmp_path, shape, attrs):
    cli, seen = _typed_app(tmp_path, **attrs)

    result = _with_config(cli, tmp_path, SHAPES[shape])

    assert result.exit_code == ExitCode.FAILURE, result.output
    assert "v in the config file" in result.stderr
    assert not isinstance(result.exception, Exception) or isinstance(
        result.exception, SystemExit
    ), "no traceback"
    assert "settings" not in seen


@pytest.mark.parametrize(
    ("attrs", "line", "expected"),
    [
        ({"type": int, "default": 1}, "v = 3", 3),
        ({"type": int, "default": 1}, 'v = "3"', 3),
        ({"type": float, "default": 1.0}, "v = 3.9", 3.9),
        ({"type": app.TTL, "default": "1h"}, "v = 90", 90),
        ({"type": app.TTL, "default": "1h"}, 'v = "2m"', 120),
        ({"type": app.Choice(["a", "b"]), "default": "a"}, 'v = "B"', "b"),
    ],
)
def test_scalars_go_through_the_options_type(tmp_path, attrs, line, expected):
    cli, seen = _typed_app(tmp_path, **attrs)
    assert _with_config(cli, tmp_path, line).exit_code == ExitCode.OK
    assert seen["settings"].options["v"] == expected


def test_a_float_for_an_int_option_fails_as_the_command_line_would(tmp_path):
    cli, _ = _typed_app(tmp_path, type=int, default=1)
    assert _run(cli, "--v", "3.9", "probe").exit_code == USAGE_ERROR
    result = _with_config(cli, tmp_path, "v = 3.9")
    assert result.exit_code == ExitCode.FAILURE
    assert "v in the config file" in result.stderr


def test_a_path_and_an_existing_file_from_config(tmp_path):
    cli, seen = _typed_app(tmp_path, type=app.ExistingFile, default=None)
    good = str(tmp_path / "in.txt")
    assert _with_config(cli, tmp_path, f"v = '{good}'").exit_code == ExitCode.OK
    assert seen["settings"].options["v"] == good
    missing = _with_config(cli, tmp_path, "v = '/nowhere/at/all'")
    assert missing.exit_code == ExitCode.FAILURE
    assert "v in the config file" in missing.stderr


def test_a_list_is_accepted_only_for_an_option_that_takes_several(tmp_path):
    cli, seen = _typed_app(tmp_path, multiple=True, type=int)
    assert _with_config(cli, tmp_path, "v = [1, 2]").exit_code == ExitCode.OK
    assert seen["settings"].options["v"] == (1, 2)
    bad = _with_config(cli, tmp_path, 'v = [1, "x"]')
    assert bad.exit_code == ExitCode.FAILURE
    assert "v in the config file" in bad.stderr
    nested = _with_config(cli, tmp_path, "v = [true]")
    assert nested.exit_code == ExitCode.FAILURE


def test_the_options_callback_runs_on_a_config_value(tmp_path):
    cli, seen = _typed_app(
        tmp_path, default="d", callback=lambda ctx, param, value: value.upper()
    )
    _with_config(cli, tmp_path, 'v = "quiet"')
    assert seen["settings"].options["v"] == "QUIET"


def test_the_config_template_always_ends_with_one_newline(tmp_path):
    cli = app.new(
        "demo",
        version=VERSION,
        features=app.DEFAULT_FEATURES - {app.Feature.DEBUG_SUMMARY},
    )
    text = _init_config(cli, tmp_path)
    assert text.endswith("\n")
    assert not text.endswith("\n\n")
    assert "debug-summary" not in text


def test_a_template_with_every_feature_names_no_other_app(tmp_path):
    cli = app.new("demo", version=VERSION, update_repo=REPO, features=list(app.Feature))
    text = _init_config(cli, tmp_path)
    assert "five-clis" not in text
    assert "FIVE_CLIS" not in text
    assert "demo config init" in text


# ── global_option guards ───────────────────────────────────────────────────


def test_a_global_option_cannot_be_required_or_unexposed():
    cli = _demo()
    with pytest.raises(ValueError, match="required"):
        cli.global_option("--must", required=True)
    with pytest.raises(ValueError, match="required"):
        cli.global_option("--hidden-value", expose_value=False)


def test_a_global_option_cannot_collide_with_a_built_in_or_another():
    cli = _demo()
    with pytest.raises(ValueError, match="already in use"):
        cli.global_option("--theme")
    with pytest.raises(ValueError, match="already in use"):
        cli.global_option("--other", config_key="cache-ttl")
    cli.global_option("--region", default="eu")
    with pytest.raises(ValueError, match="already in use"):
        cli.global_option("--region")


def test_a_global_option_may_use_a_name_a_disabled_feature_would_have():
    cli = _demo(features=app.DEFAULT_FEATURES - {app.Feature.THEMES})
    cli.global_option("--theme", default="x")
    seen = _probe(cli)
    _run(cli, "--theme", "mine", "probe")
    assert seen["settings"].options["theme"] == "mine"


def test_a_global_option_takes_a_custom_option_class():
    class Loud(click.Option):
        pass

    cli = _demo()
    assert isinstance(cli.global_option("--shout", cls=Loud, is_flag=True), Loud)


# ── Plain Click commands and built-in names ────────────────────────────────


def test_add_command_cannot_take_an_active_built_ins_name():
    cli = _demo()

    @click.command("update")
    def plain():
        """Mine."""

    with pytest.raises(ValueError, match="UPDATES"):
        cli.add_command(plain)
    with pytest.raises(ValueError, match="COMPLETIONS"):
        cli.add_command(plain, "completions")
    cli.add_command(plain, "refresh")
    assert "refresh" in cli.commands


def test_add_command_may_take_a_built_in_name_when_it_is_off():
    cli = _demo(features=app.DEFAULT_FEATURES - {app.Feature.CONFIG})

    @click.command("config")
    def plain():
        """Mine."""
        click.echo("mine")

    cli.add_command(plain)
    assert _run(cli, "config").stdout.startswith("mine")


# ── Colour inside a plain Click context ────────────────────────────────────


def test_a_plain_click_command_without_the_decision_falls_back_to_the_environment(
    monkeypatch,
):
    @click.command()
    def plain():
        """No app, so no colour decision in the context."""
        app.info("progress")

    monkeypatch.setenv(NO_COLOUR_ENVVAR, "1")
    plain_result = CliRunner().invoke(plain, [], color=True)
    assert not ANSI.search(plain_result.stderr)
    monkeypatch.delenv(NO_COLOUR_ENVVAR)
    assert ANSI.search(CliRunner().invoke(plain, [], color=True).stderr)


# ── Free-standing commands and groups ──────────────────────────────────────


@app.command()
@app.argument("place")
def free_near(settings, place):
    """Find burgers near PLACE."""
    app.echo(f"near {place} as {current_app().app_name}")
    settings.items_processed = 4


@app.command()
def free_bare(settings):
    """Runs when nothing else is named."""
    app.echo("bare ran")


@app.command()
@app.argument("place")
def free_needs_place(settings, place):
    """Cannot run bare."""


@app.group()
def free_places():
    """Work with places."""


@free_places.command()
@app.argument("name")
def add(settings, name):
    """Add NAME."""
    app.echo(f"added {name}")


@free_places.group()
def deep():
    """Nested."""


@deep.command(default=True)
def show(settings):
    """Show."""
    app.echo("deep show")


def test_a_free_command_added_to_an_app_gets_settings_and_chores():
    cli = _demo(update_repo=None)
    cli.add_command(free_near)

    result = _run(cli, "--no-colour", "--debug-summary", "free-near", "Leeds")

    assert result.exit_code == ExitCode.OK, result.output
    assert result.stdout.strip() == "near Leeds as demo"
    assert re.search(r"Items processed:\s+4", result.stderr)


def test_a_free_group_with_nested_commands_works_at_any_depth():
    cli = _demo(update_repo=None)
    cli.add_command(free_places)

    added = _run(cli, "--no-colour", "free-places", "add", "Leeds")
    deep_result = _run(cli, "--no-colour", "--debug-summary", "free-places", "deep")

    assert added.stdout.strip() == "added Leeds"
    assert deep_result.stdout.strip() == "deep show"
    assert "Debug summary" in deep_result.stderr


def test_one_free_command_behaves_under_each_app_it_is_added_to():
    plain = app.new("alpha", version=VERSION)
    cheeky = app.new("beta", version=VERSION, features=WITH_WHIMSY)
    plain.add_command(free_near)
    cheeky.add_command(free_near)

    first = _run(plain, "--no-colour", "free-near", "x")
    second = _run(cheeky, "--no-colour", "free-near", "x")

    assert first.stdout.strip() == "near x as alpha"
    assert second.stdout.strip() == "near x as beta"
    assert "--burger" not in _run(plain, "free-near", "--help").output
    assert _run(plain, "--burger", "free-near", "x").exit_code == USAGE_ERROR
    assert "Secret Burger Recipe" in _run(cheeky, "--burger", "free-near", "x").stderr


def test_features_are_resolved_when_the_free_command_runs():
    with_cache = app.new("alpha", version=VERSION)
    without_cache = app.new(
        "beta", version=VERSION, features=app.DEFAULT_FEATURES - {app.Feature.CACHE}
    )
    with_cache.add_command(free_near)
    without_cache.add_command(free_near)

    first = _run(with_cache, "--no-colour", "--debug-summary", "free-near", "x")
    second = _run(without_cache, "--no-colour", "--debug-summary", "free-near", "x")

    assert "Debug summary" in first.stderr
    assert "Cache:" in first.stderr
    assert "Debug summary" in second.stderr
    assert "Cache:" not in second.stderr


def test_add_command_default_runs_bare_and_only_one_may_be_default():
    cli = _demo(update_repo=None)
    cli.add_command(free_bare, default=True)

    assert "bare ran" in _run(cli, "--no-colour").stdout
    with pytest.raises(ValueError, match="already the default"):
        cli.add_command(free_near, default=True)


def test_add_command_default_with_a_required_parameter_is_rejected():
    cli = _demo(update_repo=None)
    with pytest.raises(ValueError, match="'place' is required"):
        cli.add_command(free_needs_place, default=True)
    assert "free-needs-place" not in cli.commands


def test_a_group_cannot_be_added_as_the_default():
    cli = _demo(update_repo=None)
    with pytest.raises(ValueError, match="group"):
        cli.add_command(free_places, default=True)


def test_add_command_on_a_free_group_takes_default_too():
    @app.group()
    def tools():
        """Tools."""

    tools.add_command(free_bare, default=True)
    cli = _demo(update_repo=None)
    cli.add_command(tools)

    assert "bare ran" in _run(cli, "--no-colour", "tools").stdout
    with pytest.raises(ValueError, match="already the default"):
        tools.add_command(free_near, default=True)


def test_a_free_command_added_to_a_plain_click_group_names_app_new():
    plain = click.Group("plain")
    plain.add_command(free_bare)

    result = _run(plain, "free-bare")

    assert isinstance(result.exception, RuntimeError)
    assert "app.new()" in str(result.exception)


def test_a_free_command_cannot_take_an_active_built_ins_name():
    cli = _demo()

    @app.command("update")
    def mine(settings):
        """Mine."""

    with pytest.raises(ValueError, match="UPDATES"):
        cli.add_command(mine)


def test_decorated_commands_and_groups_still_register_on_the_app():
    cli = _demo(update_repo=None)

    @cli.group()
    def places():
        """Places."""

    @places.command(default=True)
    def ls(settings):
        """List."""
        app.echo("listing")

    assert "listing" in _run(cli, "--no-colour", "places").stdout


def test_an_app_split_across_modules_runs(tmp_path, monkeypatch):
    package = tmp_path / "splitdemo"
    package.mkdir()
    (package / "__init__.py").write_text("")
    (package / "near.py").write_text(
        "from fiveclis import app\n\n\n"
        "@app.command()\n"
        '@app.argument("place")\n'
        "def near(settings, place):\n"
        '    """Find places."""\n'
        '    app.echo(f"near {place}")\n'
        "    settings.items_processed = 2\n"
    )
    (package / "main.py").write_text(
        "from fiveclis import app\n"
        "from splitdemo import near\n\n"
        'cli = app.new("splitdemo", version="1.0.0")\n'
        "cli.add_command(near.near)\n"
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    try:
        main = __import__("splitdemo.main", fromlist=["cli"])
        result = _run(main.cli, "--no-colour", "--debug-summary", "near", "Leeds")
    finally:
        for name in [m for m in sys.modules if m.split(".")[0] == "splitdemo"]:
            sys.modules.pop(name, None)

    assert result.exit_code == ExitCode.OK, result.output
    assert result.stdout.strip() == "near Leeds"
    assert re.search(r"Items processed:\s+2", result.stderr)


# ── Bare decorators, names and shared groups ───────────────────────────────


@app.command
def free_bare_decorated(settings):
    """Made without brackets."""
    app.echo("no brackets")


@app.group
def bare_tools():
    """A group made without brackets."""


@bare_tools.command
def inside(settings):
    """Inside it."""
    app.echo("inside ran")


def test_the_free_decorators_work_without_brackets():
    cli = _demo(update_repo=None)
    cli.add_command(free_bare_decorated)
    cli.add_command(bare_tools)

    assert _run(cli, "free-bare-decorated").stdout.startswith("no brackets")
    assert _run(cli, "bare-tools", "inside").stdout.startswith("inside ran")


def test_add_command_under_a_new_name_runs_under_that_name():
    cli = _demo(update_repo=None)
    cli.add_command(free_bare, name="find")

    assert "bare ran" in _run(cli, "find").stdout
    assert _run(cli, "free-bare").exit_code == USAGE_ERROR


def test_add_command_name_is_checked_against_the_built_ins():
    cli = _demo()
    with pytest.raises(ValueError, match="UPDATES"):
        cli.add_command(free_bare, name="update")


def test_default_errors_name_the_name_it_was_added_under():
    cli = _demo(update_repo=None)
    with pytest.raises(ValueError, match="'towns' cannot be the default"):
        cli.add_command(free_needs_place, name="towns", default=True)

    cli.add_command(free_bare, name="towns", default=True)
    with pytest.raises(ValueError, match="'towns' is already the default.*'other'"):
        cli.add_command(free_near, name="other", default=True)
    with pytest.raises(ValueError, match="'places' is a group"):
        cli.add_command(free_places, name="places", default=True)


def test_replacing_a_default_by_name_makes_the_new_command_the_default():
    cli = _demo(update_repo=None)
    cli.add_command(free_bare, name="towns", default=True)

    @app.command()
    def replacement(settings):
        """The new one."""
        app.echo("replacement ran")

    cli.add_command(replacement, name="towns")

    assert "replacement ran" in _run(cli, "--no-colour").stdout


@app.group()
def shared_tools():
    """Tools shared by two apps."""


@shared_tools.command(default=True)
def overview(settings):
    """Overview."""
    app.echo(f"overview from {current_app().app_name}")


def test_one_free_group_with_a_default_works_under_two_apps():
    first = app.new("alpha", version=VERSION)
    second = app.new("beta", version=VERSION)
    first.add_command(shared_tools)
    second.add_command(shared_tools)

    assert "overview from alpha" in _run(first, "--no-colour", "shared-tools").stdout
    assert "overview from beta" in _run(second, "--no-colour", "shared-tools").stdout


@pytest.mark.parametrize("decorator", [app.command, app.group])
def test_a_free_decorator_refuses_default_with_a_pointer(decorator):
    with pytest.raises(TypeError, match=r"add_command\(cmd, default=True\)"):

        @decorator(default=True)
        def thing(settings=None):
            """Thing."""
