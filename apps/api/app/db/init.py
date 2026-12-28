"""Database initialization: create the database if needed, migrate, seed.

    python -m app.db.init            # create database (if missing) + migrate + seed
    python -m app.db.init --no-seed  # create + migrate only
    python -m app.db.init --status   # show connection, schema revision and row counts
    python -m app.db.init --sql      # regenerate database/schema.sql (no database needed)

Safe to run repeatedly. It never drops data.
"""

import argparse
import sys

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, create_engine, func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.core.config import ROOT_DIR, get_settings
from app.db.seed import seed
from app.models import Agent, AuditLog, Department, Notification, Permission, Role, User

COUNTED = {
    "departments": Department,
    "agents": Agent,
    "users": User,
    "roles": Role,
    "permissions": Permission,
    "audit_logs": AuditLog,
    "notifications": Notification,
}


def alembic_config(url: str) -> Config:
    cfg = Config(str(ROOT_DIR / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    cfg.attributes["configure_logger"] = False
    return cfg


def head_revision() -> str | None:
    return ScriptDirectory.from_config(alembic_config("postgresql://unused")).get_current_head()


def current_revision(engine: Engine) -> str | None:
    with engine.connect() as conn:
        return MigrationContext.configure(conn).get_current_revision()


def row_counts(engine: Engine) -> dict[str, int]:
    with Session(engine) as s:
        return {name: s.scalar(select(func.count()).select_from(model)) or 0 for name, model in COUNTED.items()}


SCHEMA_SQL = ROOT_DIR / "database" / "schema.sql"


def generate_schema_sql() -> str:
    """Full schema as SQL, produced by running the migrations in offline mode."""
    import contextlib
    import io

    buf = io.StringIO()
    cfg = alembic_config("postgresql+psycopg://")
    cfg.output_buffer = buf
    with contextlib.redirect_stdout(io.StringIO()):
        command.upgrade(cfg, "head", sql=True)
    header = "-- GENERATED from database/migrations by `python -m app.db.init --sql`. Do not edit by hand.\n\n"
    return header + buf.getvalue()


def ensure_database(url: str) -> bool:
    """Create the target database if it does not exist. Returns True if it was created."""
    target = make_url(url)
    name = target.database
    admin = create_engine(target.set(database="postgres"), isolation_level="AUTOCOMMIT", connect_args={"connect_timeout": 5})
    try:
        with admin.connect() as conn:
            exists = conn.scalar(text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": name})
            if exists:
                return False
            conn.execute(text(f'CREATE DATABASE "{name}"'))
            return True
    finally:
        admin.dispose()


def init_database(url: str, run_seed: bool = True, log=print) -> dict:
    created = ensure_database(url)
    log(f"Database {make_url(url).database!r}: {'created' if created else 'exists'}")
    command.upgrade(alembic_config(url), "head")
    engine = create_engine(url)
    try:
        log(f"Schema revision: {current_revision(engine)} (head {head_revision()})")
        inserted = {}
        if run_seed:
            with Session(engine) as s, s.begin():
                inserted = seed(s).inserted
            added = {k: v for k, v in inserted.items() if v}
            log(f"Seed: {'inserted ' + str(added) if added else 'nothing new (already seeded)'}")
        # LangGraph keeps workflow progress in its own tables (Phase 8); its setup is idempotent.
        from app.workflows.engine import setup_checkpointer

        setup_checkpointer(url)
        counts = row_counts(engine)
        log("Rows: " + ", ".join(f"{k}={v}" for k, v in counts.items()))
        return {"created": created, "inserted": inserted, "counts": counts}
    finally:
        engine.dispose()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Create, migrate and seed the PrimeBitWeb database.")
    parser.add_argument("--no-seed", action="store_true", help="migrate only")
    parser.add_argument("--status", action="store_true", help="show status without changing anything")
    parser.add_argument("--sql", action="store_true", help="regenerate database/schema.sql")
    args = parser.parse_args(argv)
    if args.sql:
        SCHEMA_SQL.write_text(generate_schema_sql(), encoding="utf-8")
        print(f"Wrote {SCHEMA_SQL.relative_to(ROOT_DIR)}")
        return 0
    settings = get_settings()
    print(f"Using {settings.database_url_safe}")
    try:
        if args.status:
            engine = create_engine(settings.database_url, connect_args={"connect_timeout": 5})
            print(f"Schema revision: {current_revision(engine)} (head {head_revision()})")
            print("Rows: " + ", ".join(f"{k}={v}" for k, v in row_counts(engine).items()))
            return 0
        init_database(settings.database_url, run_seed=not args.no_seed)
        print("Done.")
        return 0
    except Exception as exc:  # show a clear message, not a stack trace with the URL
        first_line = (str(exc).splitlines() or [""])[0][:300]
        print(f"FAILED: {type(exc).__name__}: {first_line}", file=sys.stderr)
        print("Check that PostgreSQL is running and DATABASE_URL in .env is correct.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
