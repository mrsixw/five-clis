"""AppContext: configure once, read anywhere, and only cli.py names the app.

The first half drives the public functions: how ``configure`` derives its
defaults, what ``current_app`` does when nothing is configured, and how
``override_app`` restores identity. The second half reads the source with
``ast``: no module but ``cli.py`` and ``constants.py`` may reach for the
identity constants.
"""

import ast
import dataclasses
import subprocess
import sys
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

import click
import pytest
from click.testing import CliRunner

from fiveclis import context, xdg
from fiveclis.constants import (
    APP_NAME,
    BINARY_NAME,
    ENVVAR_PREFIX,
    UNKNOWN_VERSION,
    UPDATE_CHECK_REPO,
)
from fiveclis.context import (
    AppContext,
    AppNotConfiguredError,
    configure,
    current_app,
    override_app,
)
from fiveclis.logger import get_logger

PACKAGE = Path(__file__).resolve().parent.parent / "src" / "fiveclis"
IDENTITY_CONSTANTS = frozenset(
    {"APP_NAME", "BINARY_NAME", "ENVVAR_PREFIX", "LOG_FILENAME", "UPDATE_CHECK_REPO"}
)
#: The modules allowed to read the identity constants: where they are defined,
#: and the one place the app is configured from them.
ALLOWED_MODULES = frozenset({Path("cli.py"), Path("constants.py")})


@pytest.fixture
def other_app() -> AppContext:
    """A second identity, for tests that switch."""
    return AppContext(
        app_name="otherapp",
        binary_name="other-app",
        envvar_prefix="OTHER_APP",
        version="3.1.4",
        update_repo="someone/other-app",
    )


@pytest.fixture
def unconfigured():
    """No identity at all, restored to the test's own afterwards."""
    with override_app(None):
        yield


@pytest.fixture
def not_installed(monkeypatch):
    """Make every distribution lookup fail, as for an app that is not installed."""

    def missing(_name):
        raise PackageNotFoundError

    monkeypatch.setattr(context, "distribution_version", missing)


# ── configure ──────────────────────────────────────────────────────────────


def test_configure_with_only_a_name_derives_the_rest(not_installed):
    app = configure("my-tool")
    assert app == AppContext(
        app_name="my-tool",
        binary_name="my-tool",
        envvar_prefix="MY_TOOL",
        version=UNKNOWN_VERSION,
        update_repo=None,
    )


def test_configure_stores_what_it_returns(not_installed):
    assert configure("anything") is current_app()


def test_configure_reads_the_version_of_the_distribution(monkeypatch):
    monkeypatch.setattr(context, "distribution_version", lambda name: f"9.9.9-{name}")
    assert configure("myapp").version == "9.9.9-myapp"


def test_configure_finds_a_really_installed_distribution():
    # pytest is installed, so a real lookup works with nothing faked.
    assert configure("pytest").version != UNKNOWN_VERSION


def test_configure_explicit_values_win(not_installed):
    app = configure(
        "breakfast",
        binary_name="bf",
        envvar_prefix="BREAKFAST",
        version="2.0.0",
        update_repo="mrsixw/breakfast",
    )
    assert (app.binary_name, app.envvar_prefix) == ("bf", "BREAKFAST")
    assert (app.version, app.update_repo) == ("2.0.0", "mrsixw/breakfast")


def test_envvar_prefix_follows_the_binary_name_when_it_is_not_given(not_installed):
    assert configure("breakfast", binary_name="bf").envvar_prefix == "BF"


def test_completion_var_follows_the_binary_not_the_prefix(not_installed):
    app = configure("breakfast", binary_name="bf", envvar_prefix="BREAKFAST")
    assert app.completion_var == "_BF_COMPLETE"
    assert app.no_colour_envvar == "BREAKFAST_NO_COLOUR"


@pytest.mark.parametrize("name", ["", "   "])
def test_configure_rejects_a_blank_name(name):
    with pytest.raises(ValueError, match="app_name"):
        configure(name)


@pytest.mark.parametrize("field", ["binary_name", "envvar_prefix", "version"])
@pytest.mark.parametrize("blank", ["", "  "])
def test_configure_rejects_a_blank_optional_value(field, blank):
    """An empty string is a mistake, not a request for the default."""
    with pytest.raises(ValueError, match=field):
        configure("myapp", **{field: blank})


@pytest.mark.parametrize("blank", ["", "  "])
def test_configure_rejects_a_blank_update_repo(blank):
    with pytest.raises(ValueError, match="pass None to turn updates off"):
        configure("myapp", update_repo=blank)


@pytest.mark.parametrize(
    "repo", ["owner", "owner/", "/repo", "a/b/c", "/", "owner repo"]
)
def test_configure_rejects_an_update_repo_that_is_not_owner_slash_repo(repo):
    with pytest.raises(ValueError, match="owner/repo"):
        configure("myapp", update_repo=repo)


def test_a_rejected_configure_leaves_the_identity_alone(app):
    with pytest.raises(ValueError):
        configure("")
    assert current_app() is app


def test_last_call_wins(not_installed):
    configure("first")
    configure("second")
    assert current_app().app_name == "second"


# ── current_app ────────────────────────────────────────────────────────────


def test_current_app_before_configure_says_what_to_call(unconfigured):
    with pytest.raises(AppNotConfiguredError) as raised:
        current_app()
    assert 'fiveclis.context.configure("<your app name>")' in str(raised.value)
    assert "once at start-up" in str(raised.value)


def test_a_library_function_before_configure_fails_the_same_way(unconfigured):
    with pytest.raises(AppNotConfiguredError):
        xdg.get_cache_dir()


# ── override_app ───────────────────────────────────────────────────────────


def test_override_app_restores_the_previous_identity(app, other_app):
    with override_app(other_app) as inside:
        assert inside is other_app
        assert current_app() is other_app
    assert current_app() is app


def test_override_app_restores_after_an_exception(app, other_app):
    with pytest.raises(RuntimeError):
        with override_app(other_app):
            raise RuntimeError("boom")
    assert current_app() is app


def test_override_app_restores_the_unconfigured_state(unconfigured, other_app):
    with override_app(other_app):
        assert current_app() is other_app
    with pytest.raises(AppNotConfiguredError):
        current_app()


def test_override_app_none_means_not_configured(app):
    with override_app(None):
        with pytest.raises(AppNotConfiguredError):
            current_app()
    assert current_app() is app


def test_override_app_switches_directories_and_logger(other_app, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    assert xdg.get_cache_dir() == tmp_path / "fiveclis"
    assert get_logger().name == "fiveclis"
    with override_app(other_app):
        assert xdg.get_cache_dir() == tmp_path / "otherapp"
        assert get_logger().name == "otherapp"
    assert xdg.get_cache_dir() == tmp_path / "fiveclis"


# ── The properties ─────────────────────────────────────────────────────────


def test_is_frozen(app):
    with pytest.raises(dataclasses.FrozenInstanceError):
        app.app_name = "renamed"


def test_derived_names(app):
    assert app.log_filename == "fiveclis.log"
    assert app.no_colour_envvar == "FIVE_CLIS_NO_COLOUR"
    assert app.no_update_check_envvar == "FIVE_CLIS_NO_UPDATE_CHECK"
    assert app.completion_var == "_FIVE_CLIS_COMPLETE"


@pytest.mark.parametrize(
    ("binary_name", "envvar_prefix"),
    [("five-clis", "FIVE_CLIS"), ("bf", "BREAKFAST"), ("my-tool", "TOOL")],
)
def test_click_enters_completion_mode_on_completion_var(
    app, binary_name, envvar_prefix
):
    """The variable is the one Click itself checks, whatever the prefix."""
    named = dataclasses.replace(
        app, binary_name=binary_name, envvar_prefix=envvar_prefix
    )

    @click.group()
    def tool():
        """A stand-in command."""

    result = CliRunner().invoke(
        tool, [], prog_name=binary_name, env={named.completion_var: "bash_source"}
    )
    assert "complete -o" in result.output


def test_derived_release_urls(app):
    assert (
        app.latest_release_url == "https://github.com/mrsixw/five-clis/releases/latest"
    )
    assert app.latest_release_api_url == (
        "https://api.github.com/repos/mrsixw/five-clis/releases/latest"
    )
    assert app.release_asset_url == (
        "https://github.com/mrsixw/five-clis/releases/latest/download/five-clis"
    )


def test_no_update_repo_means_no_release_urls(app):
    quiet = dataclasses.replace(app, update_repo=None)
    assert quiet.latest_release_url is None
    assert quiet.latest_release_api_url is None
    assert quiet.release_asset_url is None


def test_update_repo_defaults_to_none():
    bare = AppContext(app_name="a", binary_name="a", envvar_prefix="A", version="1")
    assert bare.update_repo is None


def test_importing_the_cli_is_the_whole_set_up():
    """A fresh process that only imports cli.py has the app's identity."""
    program = (
        "from fiveclis import cli\n"
        "from fiveclis.context import current_app\n"
        "app = current_app()\n"
        "print(app.app_name, app.binary_name, app.envvar_prefix, app.update_repo,"
        " app.version)\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", program], capture_output=True, text=True, check=True
    )
    assert result.stdout.split() == [
        APP_NAME,
        BINARY_NAME,
        ENVVAR_PREFIX,
        UPDATE_CHECK_REPO,
        version(APP_NAME),
    ]
    # The version is the installed distribution's, so APP_NAME has not drifted
    # away from the distribution name.
    assert result.stdout.split()[-1] != UNKNOWN_VERSION


# ── Only cli.py names the app ──────────────────────────────────


def _modules():
    return sorted(
        path
        for path in PACKAGE.rglob("*.py")
        if path.relative_to(PACKAGE) not in ALLOWED_MODULES
    )


def _constants_aliases(tree: ast.Module) -> set[str]:
    """Names under which the module imports ``constants`` itself."""
    aliases = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            if node.module is None or node.module == PACKAGE.name:
                aliases |= {
                    alias.asname or alias.name
                    for alias in node.names
                    if alias.name == "constants"
                }
        elif isinstance(node, ast.Import):
            aliases |= {
                alias.asname or alias.name
                for alias in node.names
                if alias.name == f"{PACKAGE.name}.constants"
            }
    return aliases


def _identity_uses(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(), filename=str(path))
    aliases = _constants_aliases(tree)
    found = []
    for node in ast.walk(tree):
        # from .constants import APP_NAME  /  from fiveclis.constants import ...
        if (
            isinstance(node, ast.ImportFrom)
            and (node.module or "").split(".")[-1] == "constants"
        ):
            found += [
                f"{path.name}:{node.lineno} imports {alias.name}"
                for alias in node.names
                if alias.name in IDENTITY_CONSTANTS or alias.name == "*"
            ]
        # constants.APP_NAME  /  fiveclis.constants.APP_NAME
        elif isinstance(node, ast.Attribute) and node.attr in IDENTITY_CONSTANTS:
            owner = ast.unparse(node.value)
            if owner in aliases or owner == f"{PACKAGE.name}.constants":
                found.append(f"{path.name}:{node.lineno} reads {owner}.{node.attr}")
    return found


@pytest.mark.parametrize("path", _modules(), ids=lambda p: str(p.relative_to(PACKAGE)))
def test_only_cli_reads_the_identity_constants(path):
    """Everything else asks current_app() instead."""
    assert _identity_uses(path) == []


def test_the_check_catches_both_spellings(tmp_path):
    """The rule above is only worth having if it can fail."""
    sneaky = tmp_path / "sneaky.py"
    sneaky.write_text(
        "from .constants import APP_NAME\n"
        "from . import constants\n"
        "from fiveclis import constants as c\n"
        "x = constants.BINARY_NAME\n"
        "y = c.ENVVAR_PREFIX\n"
        "z = fiveclis.constants.LOG_FILENAME\n"
        "from .constants import *\n"
        "from fiveclis.constants import *\n"
    )
    assert len(_identity_uses(sneaky)) == 6


def test_the_allowed_modules_exist():
    for relative in ALLOWED_MODULES:
        assert (PACKAGE / relative).exists()
