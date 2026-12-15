"""App identity, configured once per process.

A library cannot know the name of the app built on it, so the app says who it
is with one call, ``configure("myapp")``, before using the library. Everything
that needs the name, the version or the release repository then asks
:func:`current_app`. One app per process: the last call to :func:`configure`
wins. See ``docs/api/app-context.md``.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as distribution_version

from .constants import UNKNOWN_VERSION

__all__ = [
    "AppContext",
    "AppNotConfiguredError",
    "configure",
    "current_app",
    "override_app",
]

LOG_FILENAME_SUFFIX = ".log"
NO_COLOUR_ENVVAR_SUFFIX = "_NO_COLOUR"
NO_UPDATE_CHECK_ENVVAR_SUFFIX = "_NO_UPDATE_CHECK"
COMPLETION_VAR_PREFIX = "_"
COMPLETION_VAR_SUFFIX = "_COMPLETE"
GITHUB_URL = "https://github.com"
GITHUB_API_URL = "https://api.github.com"
ENVVAR_SEPARATOR = "_"
REPO_SEPARATOR = "/"


@dataclass(frozen=True)
class AppContext:
    """Who the app is: its names, its version and where its releases live.

    Immutable, so one instance can be shared freely, and compared in tests.

    Attributes:
        app_name: Directory and config identity of the app. Names its
            directories under the XDG cache, config and state roots, its
            dotfile and its logger.
        binary_name: The executable, as the user types it.
        envvar_prefix: Prefix of the app's environment variables, such as
            ``FIVE_CLIS`` for ``FIVE_CLIS_NO_COLOUR``.
        version: The app's own installed version, as a plain string.
        update_repo: ``owner/repo`` on GitHub that publishes releases. ``None``
            disables update checks and self-update.
    """

    app_name: str
    binary_name: str
    envvar_prefix: str
    version: str
    update_repo: str | None = None

    @property
    def log_filename(self) -> str:
        """Name of the log file in the state directory."""
        return f"{self.app_name}{LOG_FILENAME_SUFFIX}"

    @property
    def no_colour_envvar(self) -> str:
        """The app's own switch for plain output, such as ``FIVE_CLIS_NO_COLOUR``."""
        return f"{self.envvar_prefix}{NO_COLOUR_ENVVAR_SUFFIX}"

    @property
    def no_update_check_envvar(self) -> str:
        """The app's switch for the update check."""
        return f"{self.envvar_prefix}{NO_UPDATE_CHECK_ENVVAR_SUFFIX}"

    @property
    def completion_var(self) -> str:
        """Click's completion variable, such as ``_FIVE_CLIS_COMPLETE``.

        Click derives it from the invoked binary name, not from the
        environment variable prefix.
        """
        name = f"{COMPLETION_VAR_PREFIX}{self.binary_name}{COMPLETION_VAR_SUFFIX}"
        return name.replace("-", "_").upper()

    @property
    def latest_release_api_url(self) -> str | None:
        """GitHub API endpoint for the latest release, or None without a repo."""
        if self.update_repo is None:
            return None
        return f"{GITHUB_API_URL}/repos/{self.update_repo}/releases/latest"

    @property
    def latest_release_url(self) -> str | None:
        """Web page of the latest release, or None without a repo."""
        if self.update_repo is None:
            return None
        return f"{GITHUB_URL}/{self.update_repo}/releases/latest"

    @property
    def release_asset_url(self) -> str | None:
        """Download URL of the latest release's binary, or None without a repo."""
        if self.update_repo is None:
            return None
        return (
            f"{GITHUB_URL}/{self.update_repo}/releases/latest/download/"
            f"{self.binary_name}"
        )


class AppNotConfiguredError(RuntimeError):
    """The library was used before the app said who it is."""


#: The one configured identity, or None before :func:`configure` is called.
_current: AppContext | None = None


def _require_text(name: str, value: str) -> None:
    if not value.strip():
        raise ValueError(f"{name} must not be blank")


def _require_repo(value: str) -> None:
    if not value.strip():
        raise ValueError("update_repo must not be blank; pass None to turn updates off")
    owner, separator, repo = value.partition(REPO_SEPARATOR)
    if not (separator and owner and repo) or REPO_SEPARATOR in repo:
        raise ValueError(f"update_repo must be 'owner/repo', not {value!r}")


def configure(
    app_name: str,
    *,
    binary_name: str | None = None,
    envvar_prefix: str | None = None,
    version: str | None = None,
    update_repo: str | None = None,
) -> AppContext:
    """Say who the app is, once, at start-up. Returns the context it stored.

    Only *app_name* is required. The rest are derived when left out:

    - *binary_name* is *app_name*.
    - *envvar_prefix* is *binary_name*, upper-cased with ``-`` as ``_``.
    - *version* is the installed version of the distribution named *app_name*,
      or ``unknown`` when there is no such distribution.
    - *update_repo* is ``None``, which turns update checks off.

    A second call replaces the first: the last one wins.

    Raises:
        ValueError: *app_name*, or a *binary_name*, *envvar_prefix* or
            *version* that is given, is blank; or *update_repo* is given but
            is not ``owner/repo``.
    """
    global _current
    _require_text("app_name", app_name)
    for name, value in (
        ("binary_name", binary_name),
        ("envvar_prefix", envvar_prefix),
        ("version", version),
    ):
        if value is not None:
            _require_text(name, value)
    if update_repo is not None:
        _require_repo(update_repo)
    binary = app_name if binary_name is None else binary_name
    if version is None:
        try:
            version = distribution_version(app_name)
        except PackageNotFoundError:
            version = UNKNOWN_VERSION
    _current = AppContext(
        app_name=app_name,
        binary_name=binary,
        envvar_prefix=(
            binary.upper().replace("-", ENVVAR_SEPARATOR)
            if envvar_prefix is None
            else envvar_prefix
        ),
        version=version,
        update_repo=update_repo,
    )
    return _current


def current_app() -> AppContext:
    """Return the configured identity.

    Raises:
        AppNotConfiguredError: :func:`configure` has not been called.
    """
    if _current is None:
        raise AppNotConfiguredError(
            'call fiveclis.context.configure("<your app name>") once at '
            "start-up, before using the library"
        )
    return _current


@contextmanager
def override_app(app: AppContext | None) -> Iterator[AppContext | None]:
    """Use *app* as the identity inside the block, then restore the old one.

    For tests. ``None`` means "not configured", to test the error that gives.
    The previous identity comes back even when the block raises, and so does
    "not configured".
    """
    global _current
    previous = _current
    _current = app
    try:
        yield app
    finally:
        _current = previous
