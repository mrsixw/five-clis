import json
import os
import re
import time
from datetime import datetime, timezone
from enum import Enum, auto
from pathlib import Path

import requests

from .constants import (
    DOWNLOAD_CHUNK_SIZE,
    DOWNLOAD_TIMEOUT_SECONDS,
    EXECUTABLE_MODE,
    RELEASE_SUMMARY_MAX_BULLETS,
    RELEASE_SUMMARY_MAX_CHARS,
    UPDATE_CHECK_TIMEOUT_SECONDS,
    VERSION_CACHE_FILENAME,
    VERSION_CACHE_TTL_SECONDS,
)
from .context import AppContext
from .fsutil import atomic_write_stream, atomic_write_text
from .logger import get_logger
from .xdg import get_cache_dir

__all__ = [
    "UpdateStatus",
    "check_for_update",
    "get_latest_version",
    "get_release_summary",
    "perform_update",
]

_MILLISECONDS_PER_SECOND = 1000


class UpdateStatus(Enum):
    """Outcome of a :func:`perform_update` attempt.

    The values are deliberately meaningless — nothing should serialise or
    compare against them, so call sites use ``is`` against the members.
    """

    UPDATED = auto()
    UP_TO_DATE = auto()
    UNKNOWN = auto()
    ERROR = auto()


def _read_version_cache(app: AppContext) -> dict | None:
    """Return the whole cached update-check record if fresh, else None."""
    cache_file = get_cache_dir(app) / VERSION_CACHE_FILENAME
    try:
        if not cache_file.exists():
            return None
        data = json.loads(cache_file.read_text())
        cached_at = datetime.fromisoformat(data["checked_at"])
        age = (datetime.now(timezone.utc) - cached_at).total_seconds()
        if age > VERSION_CACHE_TTL_SECONDS:
            return None
        return data
    except (OSError, json.JSONDecodeError, KeyError, ValueError, TypeError) as exc:
        get_logger(app).debug("version_cache_read_error error=%r", str(exc))
        return None


def _write_version_cache(app: AppContext, latest_version, release_body=None):
    try:
        cache_dir = get_cache_dir(app)
        cache_dir.mkdir(parents=True, exist_ok=True)
        payload = {
            "latest_version": latest_version,
            "checked_at": datetime.now(timezone.utc).isoformat(),
        }
        if release_body is not None:
            payload["release_body"] = release_body
        atomic_write_text(cache_dir / VERSION_CACHE_FILENAME, json.dumps(payload))
    except OSError as exc:
        get_logger(app).debug("version_cache_write_error error=%r", str(exc))


def get_latest_version(app: AppContext):
    """Return the latest released version, or None when it cannot be found.

    Always None for an app with no ``update_repo``.
    """
    api_url = app.latest_release_api_url
    if api_url is None:
        return None
    logger = get_logger(app)
    cached = _read_version_cache(app)
    if cached and cached.get("latest_version"):
        return cached["latest_version"]
    try:
        token = os.environ.get("GITHUB_TOKEN", "")
        headers = {"Accept": "application/vnd.github.v3+json"}
        if token:
            headers["Authorization"] = f"token {token}"
        t0 = time.monotonic()
        resp = requests.get(
            api_url,
            headers=headers,
            timeout=UPDATE_CHECK_TIMEOUT_SECONDS,
        )
        elapsed_ms = int((time.monotonic() - t0) * _MILLISECONDS_PER_SECOND)
        resp.raise_for_status()
        data = resp.json()
        tag = data.get("tag_name", "")
        latest = tag.lstrip("v")
        release_body = data.get("body") or None
        logger.debug(
            "update_check_response status=%d elapsed_ms=%d latest=%s",
            resp.status_code,
            elapsed_ms,
            latest,
        )
        _write_version_cache(app, latest, release_body=release_body)
        return latest
    except requests.exceptions.RequestException as exc:
        logger.debug("update_check_request_failed error=%r", str(exc))
        return None


def _parse_version_tuple(version_str):
    try:
        parts = []
        for segment in version_str.split("."):
            m = re.match(r"\d+", segment)
            if not m:
                break
            parts.append(int(m.group()))
        return tuple(parts)
    except (ValueError, AttributeError):
        return ()


def _is_newer(latest: str, current: str) -> bool:
    """Compare versions with zero-padding so ``0.2.0`` is not newer than ``0.2``."""
    lt = _parse_version_tuple(latest)
    ct = _parse_version_tuple(current)
    width = max(len(lt), len(ct))
    return lt + (0,) * (width - len(lt)) > ct + (0,) * (width - len(ct))


def get_release_summary(body: str, max_chars: int = RELEASE_SUMMARY_MAX_CHARS) -> str:
    """Extract a short human-readable summary from a GitHub release body."""
    if not body:
        return ""
    lines = []
    for line in body.splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            continue
        if stripped.startswith(("- ", "* ", "• ")):
            lines.append(stripped)
            if len(lines) >= RELEASE_SUMMARY_MAX_BULLETS:
                break
    if not lines:
        for line in body.splitlines():
            stripped = line.strip()
            if stripped and not stripped.startswith("#"):
                lines.append(stripped)
                break
    summary = " ".join(lines)
    summary = re.sub(r"https?://\S+", "", summary).strip()
    if len(summary) > max_chars:
        summary = summary[: max_chars - 1] + "…"
    return summary


def check_for_update(app: AppContext, show_summary: bool = False):
    """Return an update notice if a newer release exists, else None.

    None too when the app has no ``update_repo``, or its own version is not
    one that can be compared (such as the ``unknown`` of an uninstalled app).
    """
    current = app.version
    if not _parse_version_tuple(current):
        get_logger(app).debug("version_not_comparable version=%r", current)
        return None
    latest = get_latest_version(app)
    if not latest:
        return None
    if _is_newer(latest, current):
        msg = (
            f"🍟 A fresh order is ready! "
            f"v{current} → v{latest} "
            f"— update at {app.latest_release_url}"
        )
        if show_summary:
            cached = _read_version_cache(app)
            body = cached.get("release_body") if cached else None
            if body:
                summary = get_release_summary(body)
                if summary:
                    msg += f"\n  📋 {summary}"
        return msg
    return None


def perform_update(
    app: AppContext, executable_path
) -> tuple[UpdateStatus, str, str | None]:
    """Download the latest release of the app and replace executable_path in place.

    Returns (status, current_version, detail):
      - UPDATED: executable_path now holds the release named by detail.
      - UP_TO_DATE: current_version already matches or exceeds detail (latest).
      - UNKNOWN: the latest version could not be determined, or the app has no
        update repository; detail is None. No request is made in the latter case.
      - ERROR: the download or install failed, or the installed version cannot be
        compared; detail carries the error message.
    """
    current = app.version
    asset_url = app.release_asset_url
    if asset_url is None:
        # No release repository: there is nothing to ask and nothing to fetch.
        return UpdateStatus.UNKNOWN, current, None
    executable_path = Path(executable_path)
    if executable_path.suffix == ".py":
        # Invoked from a source checkout (python -m <pkg>.cli), not an installed
        # release. Writing a downloaded binary here would destroy the source.
        return (
            UpdateStatus.ERROR,
            current,
            f"{executable_path} is a source file, not an installed binary — "
            "install a release before updating.",
        )

    if not _parse_version_tuple(current):
        return (
            UpdateStatus.ERROR,
            current,
            f"cannot compare the installed version {current!r} with a release.",
        )

    latest = get_latest_version(app)
    if not latest:
        return UpdateStatus.UNKNOWN, current, None
    if not _is_newer(latest, current):
        return UpdateStatus.UP_TO_DATE, current, latest

    # Stream straight into atomic_write_stream: it writes to a sibling temp file
    # and os.replace()s it into position, so an interrupted download can never
    # leave a half-written binary where the working one used to be.
    try:
        with requests.get(
            asset_url, timeout=DOWNLOAD_TIMEOUT_SECONDS, stream=True
        ) as resp:
            resp.raise_for_status()
            atomic_write_stream(
                executable_path,
                resp.iter_content(chunk_size=DOWNLOAD_CHUNK_SIZE),
                mode=EXECUTABLE_MODE,
            )
    except (OSError, requests.exceptions.RequestException) as exc:
        get_logger(app).debug("perform_update_failed error=%r", str(exc))
        return UpdateStatus.ERROR, current, str(exc)
    return UpdateStatus.UPDATED, current, latest
