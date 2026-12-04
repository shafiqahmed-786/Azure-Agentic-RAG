import pytest
from app.services.sql_safety import validate_readonly_sql

ALLOWED = {"states_history"}


def test_allow_select():
    assert validate_readonly_sql("SELECT state FROM states_history LIMIT 5", ALLOWED).startswith("SELECT")


def test_allow_with():
    assert validate_readonly_sql("WITH x AS (SELECT 1) SELECT * FROM x", ALLOWED)


def test_reject_dml():
    for sql in ["INSERT INTO t VALUES (1)", "UPDATE t SET a=1", "DELETE FROM t",
                "DROP TABLE t", "ALTER TABLE t ADD x INT", "CREATE TABLE t (a INT)",
                "TRUNCATE TABLE t", "GRANT SELECT ON t TO x"]:
        with pytest.raises(ValueError):
            validate_readonly_sql(sql, ALLOWED)


def test_reject_multiple_and_comments():
    with pytest.raises(ValueError):
        validate_readonly_sql("SELECT 1; SELECT 2", ALLOWED)
    with pytest.raises(ValueError):
        validate_readonly_sql("SELECT 1 -- comment", ALLOWED)


def test_reject_unknown_table():
    with pytest.raises(ValueError, match="Unknown table"):
        validate_readonly_sql("SELECT * FROM secret_table", ALLOWED)
