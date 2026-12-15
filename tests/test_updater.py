from dataclasses import replace
from datetime import timedelta
from http import HTTPStatus

import pytest
import requests
import requests_mock as req_mock
from freezegun import freeze_time

from fiveclis import updater as upd
from fiveclis.constants import (
    DOWNLOAD_CHUNK_SIZE,
    DOWNLOAD_TIMEOUT_SECONDS,
    EXECUTABLE_MODE,
    RELEASE_SUMMARY_MAX_BULLETS,
    RELEASE_SUMMARY_MAX_CHARS,
    UNKNOWN_VERSION,
    UPDATE_CHECK_TIMEOUT_SECONDS,
)
from fiveclis.context import override_app
from fiveclis.updater import UpdateStatus


def test_parse_version_tuple_basic():
    assert upd._parse_version_tuple("1.2.3") == (1, 2, 3)


def test_parse_version_tuple_prerelease():
    assert upd._parse_version_tuple("1.0.0a1") == (1, 0, 0)


def test_parse_version_tuple_empty():
    assert upd._parse_version_tuple("") == ()


def test_is_newer_basic():
    assert upd._is_newer("2.0.0", "1.0.0")
    assert not upd._is_newer("1.0.0", "2.0.0")


def test_is_newer_pads_missing_segments():
    assert not upd._is_newer("0.2.0", "0.2")
    assert not upd._is_newer("0.2", "0.2.0")
    assert upd._is_newer("0.2.1", "0.2")


def test_get_release_summary_bullets():
    body = "## What's new\n- Fix A\n- Fix B\n- Fix C\n- Fix D"
    summary = upd.get_release_summary(body)
    assert "Fix A" in summary
    assert "Fix D" not in summary  # only first 3


def test_get_release_summary_strips_urls():
    body = "- See https://example.com for details"
    summary = upd.get_release_summary(body)
    assert "https://" not in summary


def test_get_release_summary_truncates():
    body = "- " + "x" * 300
    summary = upd.get_release_summary(body, max_chars=50)
    assert len(summary) <= 50


def test_get_release_summary_default_cap_is_the_constant():
    over = "- " + "x" * (RELEASE_SUMMARY_MAX_CHARS + 100)
    assert len(upd.get_release_summary(over)) == RELEASE_SUMMARY_MAX_CHARS
    assert upd.get_release_summary(over).endswith("…")


def test_get_release_summary_empty():
    assert upd.get_release_summary("") == ""


def test_get_latest_version_from_cache(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    with freeze_time("2026-01-01 12:00:00") as frozen:
        upd._write_version_cache("9.9.9")
        frozen.tick(timedelta(hours=1))
        assert upd.get_latest_version() == "9.9.9"


def test_get_latest_version_expired_cache_fetches_api(app, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    with freeze_time("2026-01-01 12:00:00") as frozen:
        upd._write_version_cache("0.0.1")
        frozen.tick(timedelta(days=2))
        with req_mock.Mocker() as m:
            _serve_latest(m, app, "2.0.0")
            result = upd.get_latest_version()
    assert result == "2.0.0"


def test_get_latest_version_without_an_update_repo_asks_nobody(app):
    with override_app(replace(app, update_repo=None)), req_mock.Mocker() as m:
        assert upd.get_latest_version() is None
    assert not m.called


# ── perform_update ──────────────────────────────────────────────────────────


@pytest.fixture
def installed_exe(tmp_path):
    """A stand-in for the installed five-clis binary."""
    exe = tmp_path / "bin" / "five-clis"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"old binary")
    exe.chmod(0o755)
    return exe


@pytest.fixture(autouse=True)
def _cache_in_tmp(tmp_path, monkeypatch):
    """Keep the version cache out of the real home directory."""
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))


def _serve_latest(m, app, tag):
    """Have the release API report *tag* as the latest release."""
    m.get(app.latest_release_api_url, json={"tag_name": f"v{tag}", "body": None})


def test_perform_update_replaces_the_binary(app, installed_exe):
    with req_mock.Mocker() as m:
        _serve_latest(m, app, "2.0.0")
        m.get(app.release_asset_url, content=b"new binary")
        status, current, detail = upd.perform_update(installed_exe)
    assert status is UpdateStatus.UPDATED
    assert (current, detail) == (app.version, "2.0.0")
    assert installed_exe.read_bytes() == b"new binary"
    assert installed_exe.stat().st_mode & EXECUTABLE_MODE == EXECUTABLE_MODE


def test_perform_update_downloads_from_the_apps_own_repo(app, installed_exe):
    other = replace(app, binary_name="other-cli", update_repo="someone/other-cli")
    with override_app(other), req_mock.Mocker() as m:
        _serve_latest(m, other, "2.0.0")
        m.get(
            "https://github.com/someone/other-cli/releases/latest/download/other-cli",
            content=b"other binary",
        )
        status, _current, _detail = upd.perform_update(installed_exe)
    assert status is UpdateStatus.UPDATED
    assert installed_exe.read_bytes() == b"other binary"


def test_perform_update_leaves_no_temp_file_behind(app, installed_exe):
    with req_mock.Mocker() as m:
        _serve_latest(m, app, "2.0.0")
        m.get(app.release_asset_url, content=b"new binary")
        upd.perform_update(installed_exe)
    assert [f.name for f in installed_exe.parent.iterdir()] == ["five-clis"]


def test_perform_update_already_current(app, installed_exe):
    current_app = replace(app, version="2.0.0")
    with override_app(current_app), req_mock.Mocker() as m:
        _serve_latest(m, current_app, "2.0.0")
        status, current, detail = upd.perform_update(installed_exe)
    assert status is UpdateStatus.UP_TO_DATE
    assert (current, detail) == ("2.0.0", "2.0.0")
    assert installed_exe.read_bytes() == b"old binary"


def test_perform_update_unknown_when_latest_cannot_be_resolved(app, installed_exe):
    with req_mock.Mocker() as m:
        m.get(
            app.latest_release_api_url,
            exc=requests.exceptions.ConnectTimeout("boom"),
        )
        status, current, detail = upd.perform_update(installed_exe)
    assert status is UpdateStatus.UNKNOWN
    assert detail is None
    assert installed_exe.read_bytes() == b"old binary"


def test_perform_update_unknown_without_an_update_repo(app, installed_exe):
    with override_app(replace(app, update_repo=None)), req_mock.Mocker() as m:
        status, _current, detail = upd.perform_update(installed_exe)
    assert status is UpdateStatus.UNKNOWN
    assert detail is None
    assert not m.called


def test_perform_update_download_failure_leaves_binary_untouched(app, installed_exe):
    with req_mock.Mocker() as m:
        _serve_latest(m, app, "2.0.0")
        m.get(app.release_asset_url, exc=requests.exceptions.ConnectTimeout("boom"))
        status, _current, detail = upd.perform_update(installed_exe)
    assert status is UpdateStatus.ERROR
    assert "boom" in detail
    assert installed_exe.read_bytes() == b"old binary"
    assert [f.name for f in installed_exe.parent.iterdir()] == ["five-clis"]


def test_perform_update_http_error_leaves_binary_untouched(app, installed_exe):
    with req_mock.Mocker() as m:
        _serve_latest(m, app, "2.0.0")
        m.get(app.release_asset_url, status_code=HTTPStatus.NOT_FOUND)
        status, _current, _detail = upd.perform_update(installed_exe)
    assert status is UpdateStatus.ERROR
    assert installed_exe.read_bytes() == b"old binary"


def test_perform_update_permission_denied_reports_detail(app, installed_exe):
    """A make-installed binary under /usr/local/bin is not writable by the user."""
    installed_exe.parent.chmod(0o555)
    try:
        with req_mock.Mocker() as m:
            _serve_latest(m, app, "2.0.0")
            m.get(app.release_asset_url, content=b"new binary")
            status, _current, detail = upd.perform_update(installed_exe)
        assert status is UpdateStatus.ERROR
        assert "Permission denied" in detail
        assert installed_exe.read_bytes() == b"old binary"
    finally:
        installed_exe.parent.chmod(0o755)


def test_perform_update_refuses_to_overwrite_a_source_file(tmp_path):
    """`python -m fiveclis.cli update` must not write a binary over cli.py."""
    source = tmp_path / "cli.py"
    source.write_text("# the actual source\n")
    status, _current, detail = upd.perform_update(source)
    assert status is UpdateStatus.ERROR
    assert "source file" in detail
    assert source.read_text() == "# the actual source\n"


def test_perform_update_cleans_up_after_a_keyboard_interrupt(
    app, installed_exe, monkeypatch
):
    """Ctrl-C mid-download must not strand a temp file next to the binary."""

    class _Interrupting:
        def __iter__(self):
            yield b"partial"
            raise KeyboardInterrupt

    # A fresh cache answers "what is the latest?", so the one thing streamed
    # below is the download.
    upd._write_version_cache("2.0.0")
    with req_mock.Mocker() as m:
        m.get(app.release_asset_url, content=b"ignored")
        # The 3-arg form, not the dotted-string form: breakfast wraps
        # monkeypatch.setattr in an autouse fixture that only accepts it.
        monkeypatch.setattr(
            requests.Response, "iter_content", lambda self, **_kw: _Interrupting()
        )
        with pytest.raises(KeyboardInterrupt):
            upd.perform_update(installed_exe)

    assert installed_exe.read_bytes() == b"old binary"
    assert [f.name for f in installed_exe.parent.iterdir()] == ["five-clis"]


def test_perform_update_without_a_repo_asks_nobody_whatever_the_version(
    app, installed_exe, tmp_path
):
    source = tmp_path / "cli.py"
    source.write_text("# source\n")
    bare = replace(app, update_repo=None, version=UNKNOWN_VERSION)
    with override_app(bare), req_mock.Mocker() as m:
        for target in (installed_exe, source):
            status, _current, detail = upd.perform_update(target)
            assert status is UpdateStatus.UNKNOWN
            assert detail is None
    assert not m.called


def test_perform_update_refuses_a_version_it_cannot_compare(app, installed_exe):
    with override_app(replace(app, version=UNKNOWN_VERSION)), req_mock.Mocker() as m:
        status, current, detail = upd.perform_update(installed_exe)
    assert status is UpdateStatus.ERROR
    assert current == UNKNOWN_VERSION
    assert "cannot compare" in detail
    assert not m.called
    assert installed_exe.read_bytes() == b"old binary"


# ── check_for_update ────────────────────────────────────────────────────────


def test_check_for_update_announces_a_newer_release(app):
    with req_mock.Mocker() as m:
        _serve_latest(m, app, "2.0.0")
        notice = upd.check_for_update()
    assert f"v{app.version} → v2.0.0" in notice
    assert app.latest_release_url in notice


def test_check_for_update_is_silent_when_up_to_date(app):
    with req_mock.Mocker() as m:
        _serve_latest(m, app, app.version)
        assert upd.check_for_update() is None


def test_check_for_update_is_silent_without_an_update_repo(app):
    with override_app(replace(app, update_repo=None)), req_mock.Mocker() as m:
        assert upd.check_for_update() is None
    assert not m.called


def test_check_for_update_is_silent_for_an_unknown_version(app):
    with override_app(replace(app, version=UNKNOWN_VERSION)), req_mock.Mocker() as m:
        _serve_latest(m, app, "2.0.0")
        assert upd.check_for_update() is None
    assert not m.called


def test_get_release_summary_keeps_at_most_the_bullet_cap():
    over = RELEASE_SUMMARY_MAX_BULLETS + 1
    body = "\n".join(f"- item{i}" for i in range(over))
    summary = upd.get_release_summary(body)
    assert f"item{RELEASE_SUMMARY_MAX_BULLETS - 1}" in summary
    assert f"item{RELEASE_SUMMARY_MAX_BULLETS}" not in summary


def test_update_check_uses_the_update_check_timeout(app):
    with req_mock.Mocker() as m:
        _serve_latest(m, app, "2.0.0")
        upd.get_latest_version()
    assert m.last_request.timeout == UPDATE_CHECK_TIMEOUT_SECONDS


def test_download_uses_the_download_timeout(app, installed_exe):
    with req_mock.Mocker() as m:
        _serve_latest(m, app, "2.0.0")
        m.get(app.release_asset_url, content=b"new binary")
        upd.perform_update(installed_exe)
    assert m.last_request.timeout == DOWNLOAD_TIMEOUT_SECONDS


def test_download_larger_than_one_chunk_is_written_whole(app, installed_exe):
    payload = bytes(range(256)) * (DOWNLOAD_CHUNK_SIZE // 256 * 2 + 1)
    assert len(payload) > DOWNLOAD_CHUNK_SIZE
    with req_mock.Mocker() as m:
        _serve_latest(m, app, "2.0.0")
        m.get(app.release_asset_url, content=payload)
        status, _current, _detail = upd.perform_update(installed_exe)
    assert status is UpdateStatus.UPDATED
    assert installed_exe.read_bytes() == payload
