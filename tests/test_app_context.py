"""AppContext: its contract, and the rule that identity is passed in, not imported.

The first half drives the public functions with two different apps in one
process, which is the whole point of passing identity explicitly. The second
half reads the source with ``ast``: no module but ``cli.py`` and
``constants.py`` may reach for the identity constants.
"""

import ast
import dataclasses
from importlib.metadata import PackageNotFoundError
from pathlib import Path

import click
import pytest
from click.testing import CliRunner

from fiveclis import cli as cli_mod
from fiveclis import xdg
from fiveclis.cache import read_cache, write_cache
from fiveclis.constants import UNKNOWN_VERSION
from fiveclis.context import AppContext
from fiveclis.logger import configure, get_logger

PACKAGE = Path(__file__).resolve().parent.parent / "src" / "fiveclis"
IDENTITY_CONSTANTS = frozenset(
    {"APP_NAME", "BINARY_NAME", "ENVVAR_PREFIX", "LOG_FILENAME", "UPDATE_CHECK_REPO"}
)
#: The modules allowed to read the identity constants: where they are defined,
#: and the one place the AppContext is built from them.
ALLOWED_MODULES = frozenset({Path("cli.py"), Path("constants.py")})


@pytest.fixture
def other_app() -> AppContext:
    """A second app, as a different CLI built on the library would be."""
    return AppContext(
        app_name="otherapp",
        binary_name="other-app",
        envvar_prefix="OTHER_APP",
        version="3.1.4",
        update_repo="someone/other-app",
    )


@pytest.fixture
def homes(tmp_path, monkeypatch):
    """Send the XDG cache and state roots into *tmp_path*."""
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    return tmp_path


# ── The contract ───────────────────────────────────────────────────────────


def test_is_frozen(app):
    with pytest.raises(dataclasses.FrozenInstanceError):
        app.app_name = "renamed"


def test_derived_names(app):
    assert app.log_filename == "fiveclis.log"
    assert app.no_colour_envvar == "FIVE_CLIS_NO_COLOUR"
    assert app.no_update_check_envvar == "FIVE_CLIS_NO_UPDATE_CHECK"
    assert app.completion_var == "_FIVE_CLIS_COMPLETE"


def test_completion_var_follows_the_binary_name_not_the_envvar_prefix(app):
    differing = dataclasses.replace(app, binary_name="bf", envvar_prefix="BREAKFAST")
    assert differing.completion_var == "_BF_COMPLETE"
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


def test_build_app_context_reads_the_installed_version(monkeypatch):
    monkeypatch.setattr(cli_mod, "pkg_version", lambda _name: "4.5.6")
    built = cli_mod.build_app_context()
    assert built.version == "4.5.6"
    assert built.app_name == "fiveclis"
    assert built.update_repo == "mrsixw/five-clis"


def test_build_app_context_falls_back_when_not_installed(monkeypatch):
    def not_installed(_name):
        raise PackageNotFoundError

    monkeypatch.setattr(cli_mod, "pkg_version", not_installed)
    assert cli_mod.build_app_context().version == UNKNOWN_VERSION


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


# ── Two apps in one process ────────────────────────────────────────────────


def test_each_app_gets_its_own_directories(app, other_app, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    assert xdg.get_cache_dir(app) == tmp_path / "cache" / "fiveclis"
    assert xdg.get_cache_dir(other_app) == tmp_path / "cache" / "otherapp"
    assert xdg.get_config_dir(other_app) == tmp_path / "config" / "otherapp"
    assert xdg.get_state_dir(other_app) == tmp_path / "state" / "otherapp"


def test_each_app_has_its_own_config_dotfile(app, other_app, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    names = {path.name for path in xdg.get_config_paths(other_app)}
    assert ".otherapp.toml" in names
    assert ".fiveclis.toml" not in names


def test_each_app_has_its_own_cache(app, other_app, homes):
    write_cache(app, "key", {"owner": "first"})
    assert read_cache(other_app, "key", ttl=60) is None
    write_cache(other_app, "key", {"owner": "second"})
    assert read_cache(app, "key", ttl=60) == {"owner": "first"}
    assert read_cache(other_app, "key", ttl=60) == {"owner": "second"}


@pytest.fixture
def clean_loggers(app, other_app):
    """Close and detach only the handlers these two apps' loggers gained."""
    yield
    for each in (app, other_app):
        logger = get_logger(each)
        for handler in list(logger.handlers):
            handler.flush()
            handler.close()
            logger.removeHandler(handler)


def test_each_app_logs_to_its_own_file(app, other_app, homes, clean_loggers):
    configure(app)
    configure(other_app)
    get_logger(app).debug("from the first app")
    get_logger(other_app).debug("from the second app")
    for each in (app, other_app):
        for handler in get_logger(each).handlers:
            handler.flush()
    first = (homes / "state" / "fiveclis" / "fiveclis.log").read_text()
    second = (homes / "state" / "otherapp" / "otherapp.log").read_text()
    assert "from the first app" in first
    assert "from the second app" not in first
    assert "from the second app" in second


def test_get_logger_is_named_after_the_app(app, other_app):
    assert get_logger(app).name == "fiveclis"
    assert get_logger(other_app).name == "otherapp"


# ── Identity is passed in, never imported ──────────────────────────────────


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
    """Everything else is handed an AppContext instead."""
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
