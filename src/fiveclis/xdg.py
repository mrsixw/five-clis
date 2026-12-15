import os
from pathlib import Path

from .context import current_app

__all__ = [
    "get_cache_dir",
    "get_config_dir",
    "get_config_paths",
    "get_state_dir",
]


def _xdg_override(env_var: str) -> Path | None:
    """Return ``Path($env_var)`` only if it is set to an absolute path.

    Per the XDG Base Directory Specification, relative paths in
    ``$XDG_*_HOME`` variables must be considered invalid and ignored.
    """
    value = os.getenv(env_var)
    if value and Path(value).is_absolute():
        return Path(value)
    return None


def get_cache_dir() -> Path:
    """XDG cache directory: $XDG_CACHE_HOME/<app> or ~/.cache/<app>."""
    override = _xdg_override("XDG_CACHE_HOME")
    if override is not None:
        return override / current_app().app_name
    return Path.home() / ".cache" / current_app().app_name


def get_config_dir() -> Path:
    """XDG config directory: $XDG_CONFIG_HOME/<app> or ~/.config/<app>."""
    override = _xdg_override("XDG_CONFIG_HOME")
    if override is not None:
        return override / current_app().app_name
    return Path.home() / ".config" / current_app().app_name


def get_config_paths() -> list[Path]:
    """Return config file search paths in priority order (highest → lowest).

    Resolution order:
      1. ./.<app_name>.toml                (current directory)
      2. ~/.config/<app_name>/config.toml  (XDG default)
      3. ~/.<app_name>.toml                (legacy home directory)
    """
    return [
        Path.cwd() / f".{current_app().app_name}.toml",
        get_config_dir() / "config.toml",
        Path.home() / f".{current_app().app_name}.toml",
    ]


def get_state_dir() -> Path:
    """XDG state directory: $XDG_STATE_HOME/<app> or ~/.local/state/<app>."""
    override = _xdg_override("XDG_STATE_HOME")
    if override is not None:
        return override / current_app().app_name
    return Path.home() / ".local" / "state" / current_app().app_name
