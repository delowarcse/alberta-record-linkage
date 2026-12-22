import pytest

from linkage.config import ConfigError, SourceConfig
from linkage.io import read_source
from linkage.privacy import split_identifiers


def _src(path, **over):
    kw = {
        "name": "a",
        "path": path,
        "columns": {"first_name": "fn", "last_name": "ln", "dob": "dob", "notes": "notes"},
    }
    kw.update(over)
    return SourceConfig(**kw)


def test_read_keeps_text_and_splits_content(tmp_path):
    p = tmp_path / "a.csv"
    p.write_text(
        "record_id,fn,ln,dob,notes,program\n007,Ann,Lee,19800305,goes by Annie,income\n",
        encoding="utf-8",
    )
    src = _src(p)
    df = read_source(src)
    assert df.loc[0, "record_id"] == "007"
    assert df.loc[0, "dob"] == "19800305"
    ids, content = split_identifiers(df, src)
    assert "notes" in ids.columns and "program" not in ids.columns
    assert list(content.columns) == ["record_id", "program"]


def test_missing_column_message_lists_available(tmp_path):
    p = tmp_path / "a.csv"
    p.write_text("record_id,first,ln,dob,notes\n1,a,b,c,d\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="Available columns"):
        read_source(_src(p))


def test_duplicate_ids_rejected(tmp_path):
    p = tmp_path / "a.csv"
    p.write_text("record_id,fn,ln,dob,notes\n1,a,b,c,\n1,a,b,c,\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="not unique"):
        read_source(_src(p))


def test_unsupported_file_type(tmp_path):
    p = tmp_path / "a.xlsx"
    p.write_text("x", encoding="utf-8")
    with pytest.raises(ConfigError, match="unsupported file type"):
        read_source(_src(p))


def _db_source(path, table="clients"):
    return SourceConfig(
        name="db",
        path=path,
        table=table,
        id_column="record_id",
        columns={"first_name": "fn", "last_name": "ln", "dob": "dob"},
    )


def test_read_sqlite_table(tmp_path):
    import sqlite3

    path = tmp_path / "clients.sqlite"
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE clients (record_id TEXT, fn TEXT, ln TEXT, dob INTEGER)")
    con.execute("INSERT INTO clients VALUES ('007', 'Ann', NULL, 19800305)")
    con.commit()
    con.close()
    df = read_source(_db_source(path))
    assert df.loc[0, "record_id"] == "007"
    assert df.loc[0, "dob"] == "19800305"
    assert df.loc[0, "ln"] is None


def test_read_duckdb_table(tmp_path):
    import duckdb

    path = tmp_path / "clients.duckdb"
    with duckdb.connect(str(path)) as con:
        con.execute(
            "CREATE TABLE clients AS SELECT '1' AS record_id, 'Bo' AS fn, 'Ng' AS ln, "
            "'1990-01-01' AS dob"
        )
    df = read_source(_db_source(path))
    assert df.loc[0, "fn"] == "Bo"


def test_database_needs_table_and_valid_name(tmp_path):
    path = tmp_path / "x.sqlite"
    path.write_bytes(b"")
    with pytest.raises(ConfigError, match="add 'table"):
        read_source(_db_source(path, table=None))
    with pytest.raises(ValueError):
        _db_source(path, table="clients; DROP TABLE clients")
    with pytest.raises(ConfigError, match="could not read table"):
        read_source(_db_source(path, table="missing"))
