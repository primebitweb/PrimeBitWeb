"""Tables Alembic must leave alone.

LangGraph creates and migrates its own checkpoint tables (Phase 8, ``PostgresSaver.setup`` in db-init).
Alembic must never try to drop or change them when it compares the models with the database.
"""

LANGGRAPH_TABLES = frozenset({"checkpoints", "checkpoint_blobs", "checkpoint_writes", "checkpoint_migrations"})


def include_object(obj, name, type_, reflected, compare_to) -> bool:
    if type_ == "table":
        return name not in LANGGRAPH_TABLES
    table = getattr(obj, "table", None)
    return getattr(table, "name", None) not in LANGGRAPH_TABLES
