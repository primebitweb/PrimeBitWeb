"""database/schema.sql must always match the migrations (no database needed)."""

from app.db.init import SCHEMA_SQL, generate_schema_sql


def test_schema_sql_is_up_to_date():
    assert SCHEMA_SQL.read_text(encoding="utf-8") == generate_schema_sql(), (
        "database/schema.sql is stale: run  python -m app.db.init --sql"
    )
