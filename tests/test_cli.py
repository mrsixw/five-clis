import dataclasses
import re

import pytest
import requests_mock as req_mock
from click.testing import CliRunner
from freezegun import freeze_time

from fiveclis import app as app_mod
from fiveclis.cli import main
from fiveclis.constants import DEFAULT_CACHE_TTL, NO_COLOUR_ENVVAR, ExitCode


def _invoke(*args, **kwargs):
    runner = CliRunner()
    return runner.invoke(main, list(args), **kwargs)


def test_version():
    result = _invoke("--version")
    assert result.exit_code == ExitCode.OK
    # Assert the shape, not a substring of one particular version. The old
    # check looked for "0.", which matched 1.0.2 by luck and not 1.1.0; and
    # for "fiveclis", which never matched, since CliRunner takes the prog name
    # from the callback function (`main`) rather than the console script.
    assert re.search(r"\bversion \d+\.\d+\.\d+", result.output), result.output


def test_help():
    result = _invoke("--help")
    assert result.exit_code == ExitCode.OK
    assert "--theme" in result.output
    assert "greet" in result.output
    assert "completions" in result.output
    assert "update" in result.output
    assert "config" in result.output


def test_bare_invocation_runs_greet(monkeypatch):
    monkeypatch.setattr(app_mod, "check_for_update", lambda **_kw: None)
    result = _invoke("--no-colour")
    assert result.exit_code == ExitCode.OK
    assert "Hello" in result.output


def test_greet_default(monkeypatch):
    monkeypatch.setattr(app_mod, "check_for_update", lambda **_kw: None)
    result = _invoke("--no-colour", "greet")
    assert result.exit_code == ExitCode.OK
    assert "Hello" in result.output


def test_greet_with_name(monkeypatch):
    monkeypatch.setattr(app_mod, "check_for_update", lambda **_kw: None)
    result = _invoke("--no-colour", "greet", "--name", "Alice")
    assert result.exit_code == ExitCode.OK
    assert "Alice" in result.output


def test_completions_bash():
    result = _invoke("completions", "bash")
    assert result.exit_code == ExitCode.OK
    assert "_FIVE_CLIS_COMPLETE" in result.output


def test_completions_zsh():
    result = _invoke("completions", "zsh")
    assert result.exit_code == ExitCode.OK


def test_completions_fish():
    result = _invoke("completions", "fish")
    assert result.exit_code == ExitCode.OK


def test_completions_rejects_unknown_shell():
    result = _invoke("completions", "powershell")
    assert result.exit_code != ExitCode.OK


def test_completions_singular_name_is_gone():
    """The old spelling was removed outright — this is a template, not a product."""
    result = _invoke("completion", "bash")
    assert result.exit_code != ExitCode.OK


def test_shell_enum_members_are_their_lowercase_names():
    assert [s.value for s in app_mod.Shell] == ["bash", "zsh", "fish"]
    assert app_mod.Shell.BASH == "bash"


def test_config_init(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    result = _invoke("config", "init")
    assert result.exit_code == ExitCode.OK
    assert "config.toml" in result.output
    assert (tmp_path / "fiveclis" / "config.toml").exists()


def test_config_show(monkeypatch):
    monkeypatch.setattr(app_mod, "check_for_update", lambda **_kw: None)
    result = _invoke("config", "show")
    assert result.exit_code == ExitCode.OK
    assert "Config file" in result.output


def test_theme_rainbow(monkeypatch):
    monkeypatch.setattr(app_mod, "check_for_update", lambda **_kw: None)
    result = _invoke("--theme", "rainbow", "greet")
    assert result.exit_code == ExitCode.OK


def test_no_update_check_skips_update(monkeypatch):
    called = {"n": 0}

    def counting_check(**kw):
        called["n"] += 1
        return None

    monkeypatch.setattr(app_mod, "check_for_update", counting_check)
    _invoke("--no-update-check", "--no-colour", "greet")
    assert called["n"] == 0


def test_update_check_runs_by_default(monkeypatch):
    called = {"n": 0}

    def counting_check(**kw):
        called["n"] += 1
        return None

    monkeypatch.setattr(app_mod, "check_for_update", counting_check)
    _invoke("--no-colour", "greet")
    assert called["n"] == 1


def test_update_check_not_run_for_config_show(monkeypatch):
    called = {"n": 0}

    def counting_check(**kw):
        called["n"] += 1
        return None

    monkeypatch.setattr(app_mod, "check_for_update", counting_check)
    _invoke("config", "show")
    assert called["n"] == 0


def test_invalid_config_exits_with_error(tmp_path):
    bad_cfg = tmp_path / "bad.toml"
    bad_cfg.write_text("not = [valid toml")
    result = _invoke("--config", str(bad_cfg), "greet")
    assert result.exit_code == ExitCode.FAILURE


def test_missing_explicit_config_exits_with_error(tmp_path):
    result = _invoke("--config", str(tmp_path / "nope.toml"), "greet")
    assert result.exit_code == ExitCode.FAILURE
    assert "not found" in result.output


def test_invalid_cache_ttl_exits_with_error():
    result = _invoke("--cache-ttl", "banana", "greet")
    assert result.exit_code == ExitCode.FAILURE


def test_settings_resolution_config_beats_default(tmp_path, monkeypatch):
    monkeypatch.setattr(app_mod, "check_for_update", lambda **_kw: None)
    cfg = tmp_path / "cfg.toml"
    cfg.write_text('theme = "rainbow"\n"cache-ttl" = "5m"\n')
    result = _invoke("--config", str(cfg), "--no-colour", "greet")
    assert result.exit_code == ExitCode.OK


@pytest.fixture
def config_home(tmp_path, monkeypatch):
    """Send every config search path into *tmp_path*; return the XDG file's folder."""
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.chdir(tmp_path)
    return tmp_path / "xdg" / "fiveclis"


def test_config_update_no_config_exits_1(config_home):
    result = _invoke("config", "update")
    assert result.exit_code == ExitCode.FAILURE


def test_config_update_up_to_date_exits_0(config_home):
    from fiveclis.config import _default_config_content

    config_home.mkdir(parents=True)
    (config_home / "config.toml").write_text(_default_config_content())
    result = _invoke("config", "update")
    assert result.exit_code == ExitCode.OK


# ── update ──────────────────────────────────────────────────────────────────


def _stub_update(monkeypatch, status, current="1.0.0", detail="2.0.0"):
    monkeypatch.setattr(
        app_mod, "perform_update", lambda _path: (status, current, detail)
    )
    monkeypatch.setattr(app_mod, "_current_executable_path", lambda: "/tmp/five-clis")


def test_update_without_a_release_repository_says_so(app, monkeypatch):
    # The real CLI always has a repository, so the only way to run it without
    # one is to substitute the identity, which is what override_app is for.
    # The app now runs as its own identity, so build one whose identity has no
    # repository but which still carries the update command.
    no_repo = app_mod.App(
        "five-clis",
        context=dataclasses.replace(app, update_repo=None),
        features=app_mod.DEFAULT_FEATURES,
    )
    with req_mock.Mocker() as m:
        result = CliRunner().invoke(no_repo, ["update"])
    assert result.exit_code != ExitCode.OK
    assert "no release repository" in result.output
    assert "Could not reach GitHub" not in result.output
    assert not m.called


def test_update_reports_success(monkeypatch):
    _stub_update(monkeypatch, app_mod.UpdateStatus.UPDATED)
    result = _invoke("--no-colour", "update")
    assert result.exit_code == ExitCode.OK
    assert "updated to v2.0.0" in result.output
    assert "install.sh" in result.output


def test_update_reports_already_current(monkeypatch):
    _stub_update(monkeypatch, app_mod.UpdateStatus.UP_TO_DATE)
    result = _invoke("--no-colour", "update")
    assert result.exit_code == ExitCode.OK
    assert "Already up to date, v1.0.0" in result.output


def test_update_unreachable_github_fails_cleanly(monkeypatch):
    _stub_update(monkeypatch, app_mod.UpdateStatus.UNKNOWN, detail=None)
    result = _invoke("--no-colour", "update")
    assert result.exit_code != ExitCode.OK
    assert "Could not reach GitHub" in result.output
    assert "Traceback" not in result.output


def test_update_error_surfaces_detail(monkeypatch):
    _stub_update(monkeypatch, app_mod.UpdateStatus.ERROR, detail="Permission denied")
    result = _invoke("--no-colour", "update")
    assert result.exit_code != ExitCode.OK
    assert "Permission denied" in result.output
    assert "Traceback" not in result.output


def test_update_does_not_also_print_the_update_notice(monkeypatch):
    """The trailing 'a new version exists' notice would be noise here."""
    _stub_update(monkeypatch, app_mod.UpdateStatus.UP_TO_DATE)
    monkeypatch.setattr(
        app_mod, "check_for_update", lambda **_kw: "🍟 A fresh order is ready!"
    )
    result = _invoke("--no-colour", "update")
    assert "fresh order" not in result.output


def test_current_executable_path_is_absolute(monkeypatch):
    monkeypatch.setattr(app_mod.shutil, "which", lambda _name: None)
    monkeypatch.setattr(app_mod.sys, "argv", ["./five-clis"])
    assert app_mod._current_executable_path().startswith("/")


def test_completions_survives_a_broken_config(tmp_path):
    """The shell runs this on every tab-press; a bad config must not leak in."""
    bad = tmp_path / "config.toml"
    bad.write_text('cache-ttl = "not-a-duration"\n')
    result = _invoke("--config", str(bad), "completions", "bash")
    assert result.exit_code == ExitCode.OK
    assert "_FIVE_CLIS_COMPLETE" in result.stdout
    assert "Invalid TTL" not in result.output


def test_update_survives_a_broken_config(tmp_path, monkeypatch):
    """A config bad enough to break the CLI must not block updating past it."""
    _stub_update(monkeypatch, app_mod.UpdateStatus.UP_TO_DATE)
    bad = tmp_path / "config.toml"
    bad.write_text('cache-ttl = "not-a-duration"\n')
    result = _invoke("--config", str(bad), "update")
    assert result.exit_code == ExitCode.OK
    assert "Already up to date" in result.output


def test_config_update_still_resolves_config(tmp_path):
    """'config update' must not be mistaken for the top-level 'update'."""
    bad = tmp_path / "config.toml"
    bad.write_text('cache-ttl = "not-a-duration"\n')
    result = _invoke("--config", str(bad), "config", "update")
    assert result.exit_code != ExitCode.OK
    assert "Invalid TTL" in result.output


def test_seasonal_calendar_off_is_accepted():
    # Regression: "off" was handled by apply_seasonal_colour but missing from
    # CALENDAR_NAMES, so click.Choice rejected it before it ever got there.
    result = _invoke("--seasonal-calendar", "off", "greet", "--name", "x")
    assert result.exit_code == ExitCode.OK
    assert "Hello, x!" in result.output


def test_seasonal_calendar_rainbow_is_accepted():
    result = _invoke("--seasonal-calendar", "rainbow", "greet", "--name", "x")
    assert result.exit_code == ExitCode.OK
    assert "Hello, x!" in result.output


def test_seasonal_calendar_rejects_unknown_values():
    result = _invoke("--seasonal-calendar", "klingon", "greet")
    assert result.exit_code != ExitCode.OK


# ── Release summary in the update notice ───────────────────────────────────


def _stub_update_check(monkeypatch, calls):
    def fake(show_summary=False):
        calls.append(show_summary)
        notice = "🍟 A fresh order is ready!"
        return notice + "\n  📋 - Did a thing" if show_summary else notice

    monkeypatch.setattr(app_mod, "check_for_update", fake)


def test_update_summary_defaults_to_off(monkeypatch):
    calls = []
    _stub_update_check(monkeypatch, calls)
    result = _invoke("greet", "--name", "x")
    assert result.exit_code == ExitCode.OK
    assert calls == [False]
    assert "📋" not in result.output


def test_update_summary_flag_shows_the_highlights(monkeypatch):
    calls = []
    _stub_update_check(monkeypatch, calls)
    result = _invoke("--update-summary", "greet", "--name", "x")
    assert result.exit_code == ExitCode.OK
    assert calls == [True]
    assert "📋 - Did a thing" in result.output


def test_update_summary_reads_from_the_config_file(monkeypatch, tmp_path):
    calls = []
    _stub_update_check(monkeypatch, calls)
    cfg = tmp_path / "config.toml"
    cfg.write_text("update-summary = true\n")
    result = _invoke("--config", str(cfg), "greet", "--name", "x")
    assert result.exit_code == ExitCode.OK
    assert calls == [True]


def test_no_update_summary_flag_beats_the_config_file(monkeypatch, tmp_path):
    calls = []
    _stub_update_check(monkeypatch, calls)
    cfg = tmp_path / "config.toml"
    cfg.write_text("update-summary = true\n")
    result = _invoke(
        "--config", str(cfg), "--no-update-summary", "greet", "--name", "x"
    )
    assert result.exit_code == ExitCode.OK
    assert calls == [False]


def test_update_summary_is_skipped_when_update_check_is_off(monkeypatch):
    calls = []
    _stub_update_check(monkeypatch, calls)
    result = _invoke("--no-update-check", "--update-summary", "greet", "--name", "x")
    assert result.exit_code == ExitCode.OK
    assert calls == []


# ── Easter eggs ────────────────────────────────────────────────────────────


@pytest.fixture
def quiet_updates(monkeypatch):
    """Silence the update notice so easter-egg output stands alone."""
    monkeypatch.setattr(app_mod, "check_for_update", lambda show_summary=False: None)


@pytest.fixture
def gift_state(tmp_path, monkeypatch):
    """Point the once-a-year gift state at a temp dir."""
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    return tmp_path / "fiveclis"


def test_burger_flag_prints_a_recipe(quiet_updates):
    result = _invoke("--burger", "greet", "--name", "x")
    assert result.exit_code == ExitCode.OK
    assert "Secret Burger Recipe" in result.output


def test_cake_flag_prints_a_recipe(quiet_updates):
    result = _invoke("--cake", "greet", "--name", "x")
    assert result.exit_code == ExitCode.OK
    assert "Secret Cake Recipe" in result.output


def test_easter_egg_flags_are_hidden_from_help():
    result = _invoke("--help")
    assert "--burger" not in result.output
    assert "--cake" not in result.output


def test_no_easter_eggs_by_default(quiet_updates):
    result = _invoke("greet", "--name", "x")
    assert "Secret Burger Recipe" not in result.output
    assert "Secret Cake Recipe" not in result.output


@freeze_time("2026-12-25")
def test_christmas_serves_a_burger_once_a_year(quiet_updates, gift_state):
    first = _invoke("greet", "--name", "x")
    assert "Merry Christmas" in first.output
    second = _invoke("greet", "--name", "x")
    assert "Merry Christmas" not in second.output


@freeze_time("2026-01-08")
def test_birthday_serves_cake_once_a_year(quiet_updates, gift_state):
    first = _invoke("greet", "--name", "x")
    assert "birthday" in first.output
    second = _invoke("greet", "--name", "x")
    assert "birthday" not in second.output


@freeze_time("2026-12-25")
def test_no_colour_suppresses_the_unbidden_gift(quiet_updates, gift_state):
    # Decoration nobody asked for should not appear in plain output.
    result = _invoke("--no-colour", "greet", "--name", "x")
    assert "Merry Christmas" not in result.output


@freeze_time("2026-12-25")
def test_explicit_flag_still_works_with_no_colour(quiet_updates, gift_state):
    # --burger was asked for, so --no-colour only strips the styling.
    result = _invoke("--no-colour", "--burger", "greet", "--name", "x")
    assert "Secret Burger Recipe" in result.output


def test_easter_eggs_go_to_stderr(quiet_updates):
    runner = CliRunner()
    result = runner.invoke(
        main, ["--burger", "greet", "--name", "x"], catch_exceptions=False
    )
    assert "Secret Burger Recipe" in result.output
    assert "Secret Burger Recipe" not in result.stdout


# ── Debug summary ──────────────────────────────────────────────────────────


def test_no_debug_summary_by_default(quiet_updates):
    result = _invoke("greet", "--name", "x")
    assert "Debug summary" not in result.output


def test_debug_summary_reports_timing_and_work(quiet_updates):
    result = _invoke("--debug-summary", "greet", "--name", "x")
    assert result.exit_code == ExitCode.OK
    assert "🐛 Debug summary" in result.output
    assert "Total elapsed:" in result.output
    assert "Items processed: 1" in result.output


def test_debug_summary_reports_cache_state(quiet_updates):
    off = _invoke("--debug-summary", "greet", "--name", "x")
    assert re.search(r"Cache:\s+disabled", off.output)
    on = _invoke("--debug-summary", "--cache", "--cache-ttl", "2h", "greet")
    assert re.search(r"Cache:\s+enabled, ttl 7200s", on.output)


def test_debug_summary_includes_command_supplied_rows(quiet_updates):
    result = _invoke("--debug-summary", "greet", "--name", "Ada")
    assert "Greeted:" in result.output
    assert "Ada" in result.output


def test_debug_summary_rows_are_aligned(quiet_updates):
    result = _invoke("--debug-summary", "greet", "--name", "x")
    # Labels differ in width, so it is the value column that must line up.
    # Only the summary block counts — greet prints its own indented lines.
    lines = result.output.splitlines()
    body = lines[next(i for i, ln in enumerate(lines) if "Debug summary" in ln) + 1 :]
    matches = [re.match(r"^ {2}(.+?):\s+(\S)", ln) for ln in body]
    value_columns = {m.start(2) for m in matches if m}
    assert len(value_columns) == 1, result.output


def test_debug_summary_reads_from_the_config_file(quiet_updates, tmp_path):
    cfg = tmp_path / "config.toml"
    cfg.write_text("debug-summary = true\n")
    result = _invoke("--config", str(cfg), "greet", "--name", "x")
    assert "🐛 Debug summary" in result.output


def test_no_debug_summary_flag_beats_the_config_file(quiet_updates, tmp_path):
    cfg = tmp_path / "config.toml"
    cfg.write_text("debug-summary = true\n")
    result = _invoke("--config", str(cfg), "--no-debug-summary", "greet", "--name", "x")
    assert "Debug summary" not in result.output


def test_debug_summary_goes_to_stderr(quiet_updates):
    runner = CliRunner()
    result = runner.invoke(main, ["--debug-summary", "greet", "--name", "x"])
    assert "Debug summary" in result.output
    assert "Debug summary" not in result.stdout


# ── Environment-variable presence semantics ────────────────────────────────


@pytest.mark.parametrize("value", ["1", "0", "false", "off", "banana"])
def test_no_update_check_env_any_non_empty_value_suppresses(
    monkeypatch, quiet_updates, value
):
    # Presence is the signal, per no-color.org: the value is never parsed.
    calls = []
    monkeypatch.setattr(
        app_mod, "check_for_update", lambda show_summary=False: calls.append(1)
    )
    monkeypatch.setenv("FIVE_CLIS_NO_UPDATE_CHECK", value)
    result = _invoke("greet", "--name", "x")
    assert result.exit_code == ExitCode.OK, result.output
    assert calls == [], f"{value!r} should suppress the update check"


def test_no_update_check_env_empty_leaves_check_enabled(monkeypatch):
    calls = []
    monkeypatch.setattr(
        app_mod, "check_for_update", lambda show_summary=False: calls.append(1)
    )
    monkeypatch.setenv("FIVE_CLIS_NO_UPDATE_CHECK", "")
    result = _invoke("greet", "--name", "x")
    assert result.exit_code == ExitCode.OK
    assert calls == [1], "an empty value must not suppress the update check"


@pytest.mark.parametrize("value", ["1", "0", "false", "banana"])
def test_no_colour_env_any_non_empty_value_disables_colour(
    monkeypatch, quiet_updates, value
):
    monkeypatch.setenv("FIVE_CLIS_NO_COLOUR", value)
    runner = CliRunner()
    result = runner.invoke(
        main, ["--seasonal-calendar", "rainbow", "greet", "--name", "x"], color=True
    )
    assert result.exit_code == ExitCode.OK, result.output
    assert "\033[" not in result.output, f"{value!r} should disable colour"


def test_no_colour_env_empty_leaves_colour_enabled(monkeypatch, quiet_updates):
    monkeypatch.setenv("FIVE_CLIS_NO_COLOUR", "")
    runner = CliRunner()
    result = runner.invoke(
        main, ["--seasonal-calendar", "rainbow", "greet", "--name", "x"], color=True
    )
    assert result.exit_code == ExitCode.OK
    assert "\033[" in result.output


RAINBOW_GREET = ["--seasonal-calendar", "rainbow", "greet", "--name", "x"]


@pytest.fixture
def clean_colour_env(monkeypatch):
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.delenv("FIVE_CLIS_NO_COLOUR", raising=False)


@pytest.mark.parametrize("value", ["1", "0", "false", "x"])
def test_standard_no_colour_env_any_non_empty_value_disables_colour(
    monkeypatch, quiet_updates, clean_colour_env, value
):
    monkeypatch.setenv(NO_COLOUR_ENVVAR, value)
    result = CliRunner().invoke(main, RAINBOW_GREET, color=True)
    assert result.exit_code == ExitCode.OK, result.output
    assert "\033[" not in result.output, f"{value!r} should disable colour"


def test_standard_no_colour_env_empty_leaves_colour_enabled(
    monkeypatch, quiet_updates, clean_colour_env
):
    monkeypatch.setenv(NO_COLOUR_ENVVAR, "")
    result = CliRunner().invoke(main, RAINBOW_GREET, color=True)
    assert result.exit_code == ExitCode.OK
    assert "\033[" in result.output


def test_standard_no_colour_env_unset_leaves_colour_enabled(
    quiet_updates, clean_colour_env
):
    result = CliRunner().invoke(main, RAINBOW_GREET, color=True)
    assert result.exit_code == ExitCode.OK
    assert "\033[" in result.output


@pytest.mark.parametrize("flag", ["--no-colour", "--no-color"])
def test_both_flag_spellings_disable_colour(quiet_updates, clean_colour_env, flag):
    result = CliRunner().invoke(main, [flag, *RAINBOW_GREET], color=True)
    assert result.exit_code == ExitCode.OK, result.output
    assert "\033[" not in result.output


def test_help_lists_both_spellings_and_the_standard_variable():
    result = _invoke("--help")
    assert "--no-colour" in result.output
    assert "--no-color" in result.output
    assert NO_COLOUR_ENVVAR in result.output


@pytest.mark.parametrize("via", ["flag", "NO_COLOR", "FIVE_CLIS_NO_COLOUR"])
def test_update_command_honours_every_colour_switch(monkeypatch, clean_colour_env, via):
    _stub_update(monkeypatch, app_mod.UpdateStatus.UP_TO_DATE)
    args = ["update"]
    if via == "flag":
        args.insert(0, "--no-color")
    else:
        monkeypatch.setenv(via, "1")
    result = CliRunner().invoke(main, args, color=True)
    assert result.exit_code == ExitCode.OK, result.output
    assert "Already up to date" in result.output
    assert "\033[" not in result.output


def test_update_command_keeps_colour_by_default(monkeypatch, clean_colour_env):
    _stub_update(monkeypatch, app_mod.UpdateStatus.UP_TO_DATE)
    result = CliRunner().invoke(main, ["update"], color=True)
    assert "\033[" in result.output


@pytest.mark.parametrize(
    "var", ["FIVE_CLIS_NO_UPDATE_CHECK", "FIVE_CLIS_NO_COLOUR", NO_COLOUR_ENVVAR]
)
def test_unparsable_env_value_never_aborts_the_run(monkeypatch, quiet_updates, var):
    # The regression: Click's envvar= on a flag rejected unrecognised values,
    # so a typo in a shell profile broke every invocation.
    monkeypatch.setenv(var, "banana")
    result = _invoke("greet", "--name", "x")
    assert result.exit_code == ExitCode.OK, result.output
    assert "not a valid boolean" not in result.output


# ── no-colour config key ───────────────────────────────────────────────────


def _greet_output(tmp_path, body="", extra_args=()):
    """Invoke greet with colour forced on, returning the output."""
    cfg = tmp_path / "config.toml"
    cfg.write_text(body)
    runner = CliRunner()
    return runner.invoke(
        main,
        [
            "--config",
            str(cfg),
            "--seasonal-calendar",
            "rainbow",
            *extra_args,
            "greet",
            "--name",
            "x",
        ],
        color=True,
    )


def test_colour_on_by_default(tmp_path, quiet_updates, monkeypatch):
    monkeypatch.delenv("FIVE_CLIS_NO_COLOUR", raising=False)
    result = _greet_output(tmp_path)
    assert result.exit_code == ExitCode.OK, result.output
    assert "\033[" in result.output


def test_no_colour_config_key_disables_colour(tmp_path, quiet_updates, monkeypatch):
    monkeypatch.delenv("FIVE_CLIS_NO_COLOUR", raising=False)
    result = _greet_output(tmp_path, "no-colour = true\n")
    assert result.exit_code == ExitCode.OK, result.output
    assert "\033[" not in result.output


def test_no_colour_config_key_false_leaves_colour_on(
    tmp_path, quiet_updates, monkeypatch
):
    monkeypatch.delenv("FIVE_CLIS_NO_COLOUR", raising=False)
    result = _greet_output(tmp_path, "no-colour = false\n")
    assert "\033[" in result.output


def test_no_colour_flag_beats_a_false_config_key(tmp_path, quiet_updates, monkeypatch):
    # Any one of the three switching colour off is enough; none can switch it
    # back on.
    monkeypatch.delenv("FIVE_CLIS_NO_COLOUR", raising=False)
    result = _greet_output(tmp_path, "no-colour = false\n", ["--no-colour"])
    assert "\033[" not in result.output


def test_no_colour_env_beats_a_false_config_key(tmp_path, quiet_updates, monkeypatch):
    monkeypatch.setenv("FIVE_CLIS_NO_COLOUR", "1")
    result = _greet_output(tmp_path, "no-colour = false\n")
    assert "\033[" not in result.output


def test_an_option_below_a_table_is_named_not_silently_ignored(tmp_path):
    # TOML reads a key after [server] as part of that table.
    cfg = tmp_path / "config.toml"
    cfg.write_text('[server]\nhost = "example.com"\nno-colour = true\n')
    result = _invoke("--config", str(cfg), "--no-update-check", "greet")
    assert result.exit_code == ExitCode.OK, result.output
    assert "'no-colour' is inside [server]" in result.stderr
    assert "not read as the top-level option" in result.stderr


def test_an_option_above_the_tables_draws_no_warning(tmp_path):
    cfg = tmp_path / "config.toml"
    cfg.write_text('no-colour = true\n\n[server]\nhost = "example.com"\n')
    result = _invoke("--config", str(cfg), "--no-update-check", "greet")
    assert result.exit_code == ExitCode.OK, result.output
    assert "is inside" not in result.stderr


def test_config_show_warns_about_an_option_below_a_table(tmp_path):
    cfg = tmp_path / "config.toml"
    cfg.write_text('[server]\nhost = "example.com"\nno-colour = true\n')
    result = _invoke("--config", str(cfg), "--no-update-check", "config", "show")
    assert result.exit_code == ExitCode.OK, result.output
    assert "'no-colour' is inside [server]" in result.stderr


def test_config_update_puts_options_above_a_table(tmp_path):
    cfg = tmp_path / "config.toml"
    table = '[server]\nhost = "example.com"\n'
    cfg.write_text(f'theme = "dark"\n\n{table}')
    result = _invoke("--config", str(cfg), "--no-update-check", "config", "update")
    assert result.exit_code == ExitCode.OK, result.stderr
    updated = cfg.read_text()
    assert updated.endswith(table)
    assert updated.index("# --- Added by config update") < updated.index("[server]")


def test_config_update_on_invalid_toml_fails_and_leaves_the_file(tmp_path):
    cfg = tmp_path / "config.toml"
    cfg.write_text("theme = [\n")
    result = _invoke("--config", str(cfg), "--no-update-check", "config", "update")
    # The group callback loads the config first, so it is what rejects the file.
    assert result.exit_code == ExitCode.FAILURE
    assert "Config parse error" in result.stderr
    assert cfg.read_text() == "theme = [\n"
    assert not list(tmp_path.glob("*.bak.*"))


def test_cache_ttl_help_states_the_default_from_the_constant():
    result = _invoke("--help")
    assert f"seconds ({DEFAULT_CACHE_TTL})" in " ".join(result.output.split())
    assert f"Default: {DEFAULT_CACHE_TTL}." in " ".join(result.output.split())
