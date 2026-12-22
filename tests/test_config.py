import pytest

from linkage.config import ConfigError, config_from_dict, load_config


def _src(**over):
    base = {
        "name": "a",
        "path": "a.csv",
        "columns": {"first_name": "fn", "last_name": "ln", "dob": "dob"},
    }
    base.update(over)
    return base


def test_minimal_config_and_link_type():
    cfg = config_from_dict(
        {"sources": [_src()], "methods": ["deterministic"], "primary_method": "deterministic"},
        check_files=False,
    )
    assert cfg.link_type == "dedupe_only"
    assert cfg.deterministic.rules  # defaults filled in


def test_missing_required_field_message():
    with pytest.raises(ConfigError, match="missing \\['dob'\\]"):
        config_from_dict(
            {"sources": [_src(columns={"first_name": "a", "last_name": "b"})]}, check_files=False
        )


def test_unknown_key_is_rejected():
    with pytest.raises(ConfigError, match="sources.0.colums"):
        config_from_dict({"sources": [{**_src(), "colums": {}}]}, check_files=False)


def test_extraction_requires_notes_column():
    with pytest.raises(ConfigError, match="needs a 'notes' column"):
        config_from_dict({"sources": [_src()]}, check_files=False)


def test_primary_method_must_be_listed():
    with pytest.raises(ConfigError, match="primary_method"):
        config_from_dict(
            {"sources": [_src()], "methods": ["deterministic"], "primary_method": "probabilistic"},
            check_files=False,
        )


def test_bad_rule_field():
    with pytest.raises(ConfigError, match="unknown field"):
        config_from_dict(
            {
                "sources": [_src()],
                "methods": ["deterministic"],
                "primary_method": "deterministic",
                "deterministic": {"rules": [{"name": "r", "fields": ["surname"]}]},
            },
            check_files=False,
        )


def test_load_config_resolves_paths_and_checks_files(tmp_path):
    (tmp_path / "a.csv").write_text("record_id,fn,ln,dob\n", encoding="utf-8")
    p = tmp_path / "c.yaml"
    p.write_text(
        "sources:\n  - name: a\n    path: a.csv\n"
        "    columns: {first_name: fn, last_name: ln, dob: dob}\n"
        "methods: [deterministic]\nprimary_method: deterministic\n",
        encoding="utf-8",
    )
    cfg = load_config(p)
    assert cfg.sources[0].path == (tmp_path / "a.csv").resolve()
    (tmp_path / "a.csv").unlink()
    with pytest.raises(ConfigError, match="file not found"):
        load_config(p)


def test_load_config_errors(tmp_path):
    with pytest.raises(ConfigError, match="not found"):
        load_config(tmp_path / "nope.yaml")
    bad = tmp_path / "bad.yaml"
    bad.write_text("- just a list\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="mapping"):
        load_config(bad)
