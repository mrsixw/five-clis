import dataclasses
import tomllib

import pytest

from fiveclis.config import (
    _DEFAULT_CONFIG_CONTENT,
    _ConfigUpdateError,
    _extract_option_blocks,
    _key_present_in_file,
    _place_options,
    load_config,
    misplaced_settings,
    show_config,
    update_config,
    write_default_config,
)


@pytest.fixture
def config_dir(tmp_path, monkeypatch):
    """Send every config search path into *tmp_path*, and return the XDG one."""
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.chdir(tmp_path)
    return tmp_path / "xdg" / "fiveclis"


TEMPLATE_DEFAULTS = {"cache": False, "seasonal-colours": True}
OPTION_LINES = tuple(f"# {key} =" for key in TEMPLATE_DEFAULTS)


def test_load_config_missing_explicit_path_raises(app, tmp_path):
    with pytest.raises(ValueError, match="not found"):
        load_config(app, str(tmp_path / "nonexistent.toml"))


def test_load_config_no_search_path_hit_returns_empty(app, config_dir):
    assert load_config(app) == {}


def test_load_config_finds_the_xdg_config_file(app, config_dir):
    config_dir.mkdir(parents=True)
    (config_dir / "config.toml").write_text('theme = "dark"\n')
    assert load_config(app) == {"theme": "dark"}


def test_load_config_reads_toml(app, tmp_path):
    cfg_file = tmp_path / "config.toml"
    cfg_file.write_text('theme = "rainbow"\ncache = true\n')
    result = load_config(app, str(cfg_file))
    assert result["theme"] == "rainbow"
    assert result["cache"] is True


def test_load_config_invalid_toml_raises(app, tmp_path):
    cfg_file = tmp_path / "bad.toml"
    cfg_file.write_text("not = [valid toml")
    with pytest.raises(ValueError, match="Config parse error"):
        load_config(app, str(cfg_file))


def test_write_default_config_creates_file(app, config_dir):
    path = write_default_config(app)
    assert path == config_dir / "config.toml"
    assert path.exists()
    assert "theme" in path.read_text()


def test_default_config_content_has_all_keys():
    assert "theme" in _DEFAULT_CONFIG_CONTENT
    assert "cache" in _DEFAULT_CONFIG_CONTENT
    assert "seasonal-colours" in _DEFAULT_CONFIG_CONTENT
    assert "no-update-check" in _DEFAULT_CONFIG_CONTENT


def test_show_config_empty(app):
    output = show_config(app, {})
    assert "no config keys set" in output


def test_show_config_with_values(app):
    output = show_config(app, {"theme": "rainbow", "cache": True})
    assert "theme" in output
    assert "rainbow" in output


def test_extract_option_blocks_returns_all_keys():
    blocks = _extract_option_blocks(_DEFAULT_CONFIG_CONTENT)
    keys = [k for k, _ in blocks]
    assert "theme" in keys
    assert "cache" in keys
    assert "seasonal-colours" in keys
    assert "no-update-check" in keys


def test_extract_option_blocks_block_includes_comment():
    blocks = dict(_extract_option_blocks(_DEFAULT_CONFIG_CONTENT))
    assert "# theme =" in blocks["theme"]
    assert "Equivalent to:" in blocks["theme"]


def test_key_present_in_file_active():
    assert _key_present_in_file("theme", 'theme = "dark"\n')


def test_key_present_in_file_commented():
    assert _key_present_in_file("theme", '# theme = "default"\n')


def test_key_present_in_file_absent():
    assert not _key_present_in_file("theme", "cache = true\n")


def test_update_config_names_the_app_it_belongs_to(app, config_dir, capsys):
    other = dataclasses.replace(app, binary_name="other-cli", version="7.8.9")
    assert update_config(other) is False
    assert "Run other-cli config init" in capsys.readouterr().err

    config_dir.mkdir(parents=True)
    cfg_file = config_dir / "config.toml"
    cfg_file.write_text("# minimal config\n")
    assert update_config(other) is True
    assert "(other-cli v7.8.9)" in cfg_file.read_text()


def test_update_config_no_file(app, config_dir):
    result = update_config(app)
    assert result is False


def test_update_config_already_up_to_date(app, config_dir):
    config_dir.mkdir(parents=True)
    cfg_file = config_dir / "config.toml"
    cfg_file.write_text(_DEFAULT_CONFIG_CONTENT)
    result = update_config(app)
    assert result is True
    # No backup should be written
    assert not list(config_dir.glob("*.bak.*"))


def test_update_config_adds_missing_keys(app, config_dir):
    config_dir.mkdir(parents=True)
    cfg_file = config_dir / "config.toml"
    cfg_file.write_text("# minimal config\n# theme = default\n")
    result = update_config(app)
    assert result is True
    updated = cfg_file.read_text()
    # backup written
    assert list(config_dir.glob("config.toml.bak.*"))
    # missing keys appended
    assert "cache" in updated
    assert "seasonal-colours" in updated
    assert "no-update-check" in updated
    # existing key not duplicated
    assert updated.count("# theme =") == 1


def test_update_config_preserves_modes(app, config_dir):
    config_dir.mkdir(parents=True)
    cfg_file = config_dir / "config.toml"
    cfg_file.write_text("# minimal config\n")
    cfg_file.chmod(0o600)
    assert update_config(app) is True
    assert (cfg_file.stat().st_mode & 0o777) == 0o600
    backup = next(config_dir.glob("config.toml.bak.*"))
    assert (backup.stat().st_mode & 0o777) == 0o600


def _update(app, tmp_path, content):
    """Run config update on *content* and return the file it leaves."""
    cfg_file = tmp_path / "config.toml"
    cfg_file.write_text(content)
    assert update_config(app, str(cfg_file)) is True
    return cfg_file.read_text()


TABLE = '# my server\n[server]\nhost = "example.com"\n'


def test_update_config_adds_options_above_the_first_table(app, tmp_path):
    """An option added below [server] would belong to that table."""
    updated = _update(app, tmp_path, f'theme = "dark"\n\n{TABLE}')
    # The table, with the comment above it, is still last and unchanged.
    assert updated.endswith(TABLE)
    assert updated.index("# --- Added by config update") < updated.index("# my")
    # Uncommented where it was put, an option is top level.
    enabled = tomllib.loads(updated.replace("# cache = false", "cache = true"))
    assert enabled["cache"] is True
    assert misplaced_settings(enabled) == []


def test_update_config_without_tables_still_appends(app, tmp_path):
    updated = _update(app, tmp_path, 'theme = "dark"')
    assert updated.startswith('theme = "dark"\n\n# --- Added by config update')
    assert tomllib.loads(updated) == {"theme": "dark"}


def test_new_options_go_above_a_heading_that_introduces_the_tables(app, tmp_path):
    heading = "# ----- Servers -----\n# Tables come last.\n\n"
    updated = _update(app, tmp_path, f'theme = "dark"\n\n{heading}{TABLE}')
    assert updated.endswith(heading + TABLE)


def test_a_heading_with_its_own_options_keeps_them_above_the_new_ones(app, tmp_path):
    content = '# ----- Display -----\n\n# theme = "default"\n\n' + TABLE
    updated = _update(app, tmp_path, content)
    assert updated.startswith(
        '# ----- Display -----\n\n# theme = "default"\n\n# --- Added'
    )


def test_misplaced_settings_names_options_inside_any_table():
    cfg = {
        "theme": "dark",
        "server": {"host": "example.com", "cache": True},
        "deploy": {"prod": {"theme": "mono"}},
        "hooks": [{"run": "make"}, {"run": "test", "no-colour": True}],
        "themes": ["dark", "light"],
        "lists": {"cache-ttl": ["5m"], "theme": []},
    }
    assert misplaced_settings(cfg) == [
        ("server", "cache"),
        ("deploy.prod", "theme"),
        ("hooks", "no-colour"),
        ("lists", "cache-ttl"),
        ("lists", "theme"),
    ]


def test_a_second_update_adds_below_the_first_one(app, tmp_path):
    first = "# --- Added by config update (five-clis v1.0.0) on 2026-11-26 ---\n"
    content = f'theme = "dark"\n\n{first}\n# cache = false\n\n{TABLE}'
    updated = _update(app, tmp_path, content)
    assert updated.index(first) < updated.index("# cache = false")
    assert updated.index("# cache = false") < updated.rindex("# --- Added by")
    assert updated.endswith(TABLE)


def test_a_nested_array_row_is_not_mistaken_for_a_table(app, tmp_path):
    content = 'theme = "dark"\nmatrix = [\n  ["a", "b"],\n]\n'
    updated = _update(app, tmp_path, content)
    assert updated.startswith(content)


def test_a_table_header_inside_a_multiline_string_is_not_a_table(app, tmp_path):
    for quote in ('"""', "'''"):
        text = f"note = {quote}\n[server]\nnot a table\n{quote}\n\n{TABLE}"
        updated = _update(app, tmp_path, text)
        assert updated.startswith(text.split(TABLE)[0])
        assert updated.endswith(TABLE)
        assert tomllib.loads(updated)["note"].startswith("[server]")


def test_a_multiline_string_with_no_real_table_gets_options_at_the_end(app, tmp_path):
    text = 'note = """one line"""\nother = """\n[server]\n"""\n'
    updated = _update(app, tmp_path, text)
    assert updated.startswith(text)
    assert "# --- Added by config update" in updated[len(text) :]
    assert tomllib.loads(updated)["other"] == "[server]\n"


@pytest.mark.parametrize(
    "body",
    [
        'a \\""" b',  # escaped quote, then two more
        'a \\" "" b',
        'a \\\\\\""" b',  # three backslashes: the quote is still escaped
    ],
)
def test_escaped_quotes_do_not_close_a_basic_multiline_string(app, tmp_path, body):
    text = f'note = """\n{body}\n[server]\nx\n"""\n\n{TABLE}'
    expected = tomllib.loads(text)["note"]
    updated = _update(app, tmp_path, text)
    assert updated.endswith(TABLE)
    assert updated.startswith(text.split(TABLE)[0])
    assert tomllib.loads(updated)["note"] == expected


def test_extra_quotes_before_the_closer_belong_to_the_string(app, tmp_path):
    text = f'note = """\nends with quotes"""""\nother = 1\n\n{TABLE}'
    updated = _update(app, tmp_path, text)
    assert updated.endswith(TABLE)
    assert tomllib.loads(updated)["note"] == 'ends with quotes""'


def test_a_literal_multiline_string_has_no_escapes(app, tmp_path):
    text = f"note = '''\nends with a backslash\\'''\n\n{TABLE}"
    updated = _update(app, tmp_path, text)
    assert updated.endswith(TABLE)
    assert tomllib.loads(updated)["note"] == "ends with a backslash\\"


@pytest.mark.parametrize(
    "array",
    [
        'matrix = [\n  ["a", "b"],\n  ["c"]\n]\n',
        "ports = [\n  [8080]\n]\n",
        "pairs = [\n  { a = 1 },\n  [2]\n]\n",
    ],
)
def test_rows_of_a_multiline_array_are_not_tables(app, tmp_path, array):
    text = f"{array}\n{TABLE}"
    expected = tomllib.loads(text)
    updated = _update(app, tmp_path, text)
    assert updated.endswith(TABLE)
    assert updated.startswith(array)
    parsed = tomllib.loads(updated)
    assert {k: parsed[k] for k in expected} == expected


def test_a_table_key_named_like_an_option_does_not_hide_the_option(app, tmp_path):
    text = "[server]\ncache = true\n"
    updated = _update(app, tmp_path, text)
    assert updated.endswith(text)
    assert "# cache = false" in updated[: updated.index("[server]")]
    assert tomllib.loads(updated) == {"server": {"cache": True}}


def _assert_oracle(old, updated):
    """The data is unchanged, and the added options are top level once active."""
    assert tomllib.loads(updated) == tomllib.loads(old)
    lines = updated.split("\n")
    start = next(i for i, ln in enumerate(lines) if ln.startswith("# --- Added by"))
    activated = [
        ln.removeprefix("# ") if i > start and ln.startswith(OPTION_LINES) else ln
        for i, ln in enumerate(lines)
    ]
    parsed = tomllib.loads("\n".join(activated))
    added = {k: v for k, v in TEMPLATE_DEFAULTS.items() if k not in tomllib.loads(old)}
    assert added
    for key, value in added.items():
        assert parsed[key] == value


@pytest.mark.parametrize(
    "header",
    ['["a]b"]', '[sources."a=b"]', "[['env=prod']]", '[a."b,c"."d[e"]'],
)
def test_a_quoted_key_in_a_table_header_is_still_a_table(app, tmp_path, header):
    text = f'theme = "dark"\n\n{header}\nx = 1\n'
    updated = _update(app, tmp_path, text)
    assert updated.endswith(f"{header}\nx = 1\n")
    _assert_oracle(text, updated)


def test_comment_like_lines_ending_a_multiline_string_stay_inside_it(app, tmp_path):
    text = 'script = """\n#!/bin/sh\n# end"""\n[server]\nhost = "x"\n'
    updated = _update(app, tmp_path, text)
    assert updated.startswith('script = """\n#!/bin/sh\n# end"""\n')
    assert updated.endswith('[server]\nhost = "x"\n')
    _assert_oracle(text, updated)


def test_unicode_line_separators_in_a_string_do_not_split_lines(app, tmp_path):
    # U+2028 and U+0085 are legal inside a TOML string; neither is a newline.
    text = 'note = "a\u2028# b\u0085[server]"\n\n' + TABLE
    updated = _update(app, tmp_path, text)
    assert updated.endswith(TABLE)
    assert updated.startswith(text.split(TABLE)[0])
    _assert_oracle(text, updated)


def test_a_key_inside_a_multiline_string_does_not_count_as_present(app, tmp_path):
    text = 'note = """\ncache = true\n# seasonal-colours = true\n"""\n'
    updated = _update(app, tmp_path, text)
    assert updated.count("# cache = false") == 1
    assert updated.count("# seasonal-colours = true") == 2
    _assert_oracle(text, updated)


def test_a_rejected_preferred_spot_falls_back_to_the_top_of_the_file():
    content = 'note = """\ninside\n"""\n\n' + TABLE
    blocks = [("cache", "# cache = false")]
    # Line 1 is inside the multi-line string, so the oracle must reject it.
    placed = _place_options(content, blocks, "# --- Added ---", at=1)
    assert placed.startswith("# --- Added ---\n\n# cache = false\n")
    assert placed.endswith(content)
    assert tomllib.loads(placed) == tomllib.loads(content)


def test_no_safe_spot_raises_instead_of_producing_a_file():
    # The key is already set, so adding it again is a duplicate wherever it goes.
    content = "cache = 1\n"
    blocks = [("cache", "# cache = false")]
    with pytest.raises(_ConfigUpdateError):
        _place_options(content, blocks, "# --- Added ---")


def test_an_unparsable_file_is_left_untouched(app, tmp_path, capsys):
    cfg = tmp_path / "config.toml"
    cfg.write_text('theme = "unterminated\n')
    assert update_config(app, str(cfg)) is False
    assert cfg.read_text() == 'theme = "unterminated\n'
    assert not list(tmp_path.glob("*.bak.*"))
    assert "not valid TOML" in capsys.readouterr().err


@pytest.mark.parametrize(
    "spelling",
    ['"cache" = true', "'cache' = true", '# "cache" = true', "# 'cache' = true"],
)
def test_a_quoted_spelling_of_an_option_counts_as_present(app, tmp_path, spelling):
    text = f"{spelling}\n\n{TABLE}"
    updated = _update(app, tmp_path, text)
    assert updated.count("cache = false") == 0
    assert tomllib.loads(updated) == tomllib.loads(text)


def test_nan_values_do_not_defeat_the_check(app, tmp_path):
    text = "[thresholds]\nscore = nan\n"
    updated = _update(app, tmp_path, text)
    assert updated.endswith(text)
    assert "# cache = false" in updated


def test_a_broken_file_is_never_reported_up_to_date(app, tmp_path, capsys):
    cfg = tmp_path / "config.toml"
    cfg.write_text(_DEFAULT_CONFIG_CONTENT + "\nbroken = [\n")
    assert update_config(app, str(cfg)) is False
    assert "up to date" not in capsys.readouterr().err


def test_a_heading_directly_above_the_table_stays_with_it(app, tmp_path):
    text = "# ----- General -----\n# notes\n\n# ----- Servers -----\n[server]\n"
    updated = _update(app, tmp_path, text)
    assert updated.startswith("# ----- General -----\n# notes\n\n# --- Added by")
    assert updated.endswith("# ----- Servers -----\n[server]\n")


def test_misplaced_settings_names_an_array_entry_once():
    cfg = {"hooks": [{"cache": 1}, {"cache": 2}]}
    assert misplaced_settings(cfg) == [("hooks", "cache")]


def test_config_template_states_the_default_cache_ttl_from_the_constant():
    from fiveclis.constants import DEFAULT_CACHE_TTL

    assert f"seconds ({DEFAULT_CACHE_TTL})" in _DEFAULT_CONFIG_CONTENT
    assert f'# cache-ttl = "{DEFAULT_CACHE_TTL}"' in _DEFAULT_CONFIG_CONTENT
