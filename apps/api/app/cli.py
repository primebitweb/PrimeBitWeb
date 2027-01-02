"""Account administration from the command line.

    python -m app.cli create-user --email you@example.com --name "Your Name" --role ceo
    python -m app.cli set-password --email you@example.com
    python -m app.cli list-users
    python -m app.cli agents-defaults [--apply]

Passwords are typed at a hidden prompt (never on the command line, never logged).
For automation, --password-stdin reads the password from standard input instead.
"""

import argparse
import getpass
import sys

from email_validator import EmailNotValidError, validate_email
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core import audit
from app.core.config import get_settings
from app.core.database import get_engine
from app.core.security import hash_password, password_problems
from app.models import Role, User, UserSession


class CliError(Exception):
    pass


def normalize_email(email: str) -> str:
    try:
        return validate_email(email.strip(), check_deliverability=False).normalized.lower()
    except EmailNotValidError as exc:
        raise CliError(f"Invalid email: {exc}") from None


def check_password(password: str, email: str, name: str = "") -> None:
    problems = password_problems(password, email, name)
    if problems:
        raise CliError("Password " + "; ".join(problems) + ".")


def create_user(db: Session, email: str, name: str, password: str, roles: list[str], language: str = "ar") -> User:
    email = normalize_email(email)
    name = name.strip()
    if not name:
        raise CliError("Name is required.")
    if db.scalar(select(User).where(User.email == email)):
        raise CliError(f"A user with email {email} already exists. Use set-password to change the password.")
    check_password(password, email, name)
    role_rows = list(db.scalars(select(Role).where(Role.key.in_(roles))))
    missing = set(roles) - {r.key for r in role_rows}
    if missing:
        raise CliError(f"Unknown role(s): {', '.join(sorted(missing))}. Run db-init first.")
    user = User(email=email, full_name=name, password_hash=hash_password(password), preferred_language=language, roles=role_rows)
    db.add(user)
    db.flush()
    audit.record(
        db, "user.created", actor_type="system", actor_label="command line",
        entity_type="user", entity_id=user.id, details={"email": email, "roles": sorted(roles)},
    )
    return user


def set_password(db: Session, email: str, password: str) -> User:
    email = normalize_email(email)
    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        raise CliError(f"No user with email {email}.")
    check_password(password, email, user.full_name)
    user.password_hash = hash_password(password)
    user.failed_login_attempts = 0
    user.locked_until = None
    # Sign out every existing session.
    db.execute(update(UserSession).where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None)).values(revoked_at=func.now()))
    audit.record(
        db, "user.password_changed", actor_type="system", actor_label="command line",
        entity_type="user", entity_id=user.id, details={"email": email, "sessions_revoked": True},
    )
    return user


def read_password(from_stdin: bool) -> str:
    if from_stdin:
        return sys.stdin.readline().rstrip("\r\n")
    first = getpass.getpass("Password (min 12 characters, hidden): ")
    second = getpass.getpass("Repeat password: ")
    if first != second:
        raise CliError("Passwords do not match.")
    return first


KEY_KIND_TEXT = {
    "none": "not set",
    "unified": "set (looks like a FreeLLMAPI unified key: freellmapi- + 48 characters)",
    "licence": "WRONG KEY: this is the FreeLLMAPI licence key (fla_...). Copy the Unified API key from its Keys page",
    "spaces": "CHECK IT: it has spaces or quotes around or inside it. Write it as AI_API_KEY=freellmapi-... on one line",
    "short": "CHECK IT: starts with freellmapi- but the length is wrong (cut or extra characters). Copy it again",
    "other": "WRONG KEY: does not start with freellmapi- (a Groq/Google key goes in FreeLLMAPI, not here)",
    "custom": "set",
}


def ai_test(db: Session, settings, model: str | None) -> int:
    """Same check as the "Test connection" button; logged in the AI execution log as purpose=cli_test."""
    from app.ai.client import AIError, complete
    from app.api.v1.ai import ConnectionCheck
    from app.ai.providers import ProviderError, build_provider

    print(f"Provider : {settings.ai_provider}")
    if settings.ai_provider == "none":
        print("ERROR: AI_PROVIDER=none. Set AI_PROVIDER, AI_API_KEY and AI_MODEL in .env (see .env.example).", file=sys.stderr)
        return 2
    try:
        print(f"Address  : {build_provider(settings).public_url}")
    except ProviderError as e:
        print(f"ERROR: {e.message}", file=sys.stderr)
        return 2
    print(f"Model    : {model or settings.ai_model_effective or '-'}")
    from app.ai.providers import key_kind

    kind = key_kind(settings.ai_provider, settings.ai_api_key.get_secret_value())
    print(f"API key  : {KEY_KIND_TEXT.get(kind, kind)}")
    messages = [
        {"role": "system", "content": "You are the AI engine of PrimeBitWeb AI Company OS. This is a connection test from the command line."},
        {"role": "user", "content": "Connection test. Set ok to true and put one short, friendly sentence in Egyptian Arabic greeting the PrimeBitWeb team in message."},
    ]
    try:
        r = complete(db, messages, purpose="cli_test", model=model, schema=ConnectionCheck, max_tokens=300, settings=settings)
    except AIError as e:
        print(f"FAILED  : {e.code}: {e.message}", file=sys.stderr)
        return 1
    u = r.usage
    print("Result   : OK — a real answer came back from the provider")
    print(f"Answer   : {r.data.message}")
    print(f"Model    : {r.model_used or '-'} (as reported by the provider)")
    print(f"Time     : {r.latency_ms} ms, attempts: {r.attempts}")
    print(f"Tokens   : {u.total_tokens if u and u.total_tokens is not None else 'not reported'}")
    return 0


def agents_defaults(db: Session, apply: bool) -> int:
    """Compare each AI employee's tools, permissions and memory with its defaults in ai/employees/employees.json.

    A migration only fills the defaults when nobody had touched the employee yet, so an employee that was
    edited earlier can miss them. Without --apply this only shows the differences; with --apply it restores
    the defaults (status, model and instructions are kept) and records it in the activity log.
    Exit code: 0 everything matches (or was restored), 3 differences found (check only).
    """
    from app.ai.defaults import compare, describe, employee_defaults, restore
    from app.models import Agent

    differences = 0
    for key in employee_defaults():
        a = db.scalar(select(Agent).where(Agent.key == key))
        if a is None:
            print(f"{key:22} MISSING — run db-init.ps1")
            differences += 1
            continue
        d = compare(a)
        if d["matches"]:
            print(f"{key:22} OK      (status: {a.status})")
            continue
        differences += 1
        lines = describe(d, a.memory_config)
        print(f"{key:22} DIFFERS (status: {a.status})")
        for line in lines:
            print(f"{'':24}{line}")
        if apply:
            restore(a)
            audit.record(db, "agent.defaults_restored", actor_type="system", actor_label="cli agents-defaults",
                         entity_type="agent", entity_id=a.id, details={"key": key, "changes": lines})
            print(f"{'':24}-> restored to the defaults")
    if apply:
        db.commit()
        return 0
    if differences:
        print("\nRun again with --apply (scripts\\agents-defaults.ps1 -Apply) to restore the defaults.")
        return 3
    return 0


def services_import(db: Session) -> int:
    """Add the starting catalog in database/seeds/services.json: only services whose name is not in the catalog yet.

    Nothing that exists is changed, and a service you deleted comes back only if you run this again. Each added
    service is checked with the same rules as the API and recorded in the activity log.
    """
    import json

    from pydantic import ValidationError

    from app.api.v1.services import ServiceCreate, set_prices, snapshot
    from app.db.seed import SEEDS
    from app.models import Service

    data = json.loads((SEEDS / "services.json").read_text(encoding="utf-8"))
    added = skipped = 0
    for raw in data["services"]:
        raw = {**raw, "prices": [{"currency": c, "amount": a} for c, a in raw.get("prices", {}).items()]}
        try:
            body = ServiceCreate(**raw)
        except ValidationError as exc:
            raise CliError(f"services.json: {raw.get('name')!r} is not valid: {exc.errors()[0]['msg']}") from None
        if db.scalar(select(Service.id).where(func.lower(Service.name) == body.name.lower()).limit(1)) is not None:
            print(f"  exists   {body.name}")
            skipped += 1
            continue
        s = Service(name=body.name, name_ar=body.name_ar, category=body.category, pricing=body.pricing, description=body.description,
                    description_ar=body.description_ar, includes=body.includes or [], delivery_days=body.delivery_days,
                    active=body.active, sort_order=body.sort_order or 0)
        set_prices(s, body.prices or [])
        db.add(s)
        db.flush()
        db.refresh(s)
        audit.record(db, "service.created", actor_type="system", actor_label="cli services-import", entity_type="service",
                     entity_id=s.id, details={"code": s.code, **snapshot(s)})
        prices = ", ".join(f"{p.amount:,.0f} {p.currency}" for p in s.prices)
        print(f"  added    {s.code}  {s.name}  ({prices})")
        added += 1
    db.commit()
    print(f"\nServices: {added} added, {skipped} already in the catalog (left as they are).")
    return 0


def email_test(db: Session, to: str) -> int:
    """scripts/email-test.ps1: send a test email now with the SMTP settings in .env and say what happened."""
    from app.api.v1.email import record_test
    from app.core.config import get_settings

    s = get_settings()
    print(f"SMTP: {s.smtp_host or '(SMTP_HOST empty)'}:{s.smtp_port} ({s.smtp_security}) as {s.smtp_username or '(no username)'}, "
          f"from {s.smtp_sender or '(no sender)'}, password {'set' if s.smtp_password else 'NOT set'}")
    result = record_test(db, s, to.strip().lower(), None, "ar")
    audit.record(db, "email.test_sent" if result["ok"] else "email.test_failed", actor_type="system", actor_label="cli email-test",
                 details={"to": result["to"], "code": result["code"]})
    db.commit()
    if result["ok"]:
        print(f"Sent to {result['to']}. Check the inbox (and the spam folder).")
        return 0
    raise CliError(f"Not sent [{result['code']}]: {result['message']}")


def leads_pilot(city: str) -> int:
    """scripts/leads-pilot.ps1 (Phase 13.1): read one city's places from Overture Maps and count them per industry,
    with and without their own website. Changes nothing in the database; keeps the city's places in data/overture."""
    import time
    from types import SimpleNamespace

    from app.core import lead_finder as lf
    from app.core.config import get_settings

    if city not in lf.CITIES:
        raise CliError(f"Unknown city {city!r}. Choose one of: {', '.join(lf.CITIES)}")
    s = get_settings()
    w, so, e, n = lf.CITIES[city]["box"]
    camp = SimpleNamespace(city=city, country=lf.CITIES[city]["country"], min_lon=w, min_lat=so, max_lon=e, max_lat=n)
    print(f"Reading {lf.CITIES[city]['name']} from Overture Maps ({s.overture_release or 'latest release'})... this can take a few minutes the first time.")
    started = time.monotonic()
    try:
        release, path = lf.area_file(s, camp)
    except lf.FinderError as x:
        raise CliError(f"[{x.code}] {x.message}") from None
    r = lf.scan(lf.read_rows(path), camp)
    print(f"Release {release}: {r['places']} open places in the area ({time.monotonic() - started:.0f}s; kept in {path}).")
    print(f"{'industry':34} {'total':>6} {'no site':>8} {'site':>6} {'reachable':>10}")
    for group, names in ((r["industries"], lf.INDUSTRIES), (r["partners"], lf.PARTNERS)):
        for k, v in group.items():
            print(f"{names[k]['name']:34} {v['total']:>6} {v['without_website']:>8} {v['with_website']:>6} {v['reachable']:>10}")
    if r["other_categories"]:
        print("Most common other categories: " + ", ".join(f"{x['category']} ({x['count']})" for x in r["other_categories"][:10]))
    return 0


def inbox_test() -> int:
    """scripts/inbox-test.ps1 (Phase 15.2): sign in to the inbox and count recent emails. Reads nothing else, changes nothing."""
    from app.core.config import get_settings
    from app.core.inbox import InboxError, test_connection

    s = get_settings()
    try:
        r = test_connection(s)
    except InboxError as e:
        raise CliError(f"{e.message} ({e.code})") from None
    print(f"Signed in to {r['server']} as {r['user']}. Folder {r['folder']}: {r['recent']} emails in the last {r['days']} days.")
    print("Reading is " + ("ON: replies are read every %d minutes while the system runs." % s.inbox_poll_minutes if s.inbox_read
                           else "OFF: put INBOX_READ=true in .env and restart the system to turn it on."))
    return 0


def backup_cmd(keep: int, if_older: float, quiet: bool) -> int:
    """scripts/backup.ps1 (Phase 14): one backup of the database in backups/."""
    from app.core.backup import BackupError, backup
    from app.core.config import get_settings

    try:
        f = backup(get_settings().database_url, keep=keep, if_older_than_hours=if_older)
    except BackupError as e:
        raise CliError(str(e)) from None
    if f is None:
        if not quiet:
            print(f"A backup from the last {if_older:g} hours exists already; nothing to do.")
        return 0
    print(f"Backup written: {f} ({f.stat().st_size / 1024:.0f} KB). .env is not in it: keep a copy of .env somewhere safe.")
    return 0


def restore_cmd(file: str | None, yes: bool) -> int:
    """scripts/restore.ps1 (Phase 14): replace the database with a backup (a safety backup is made first)."""
    import socket

    from app.core.backup import BackupError, backups, restore
    from app.core.config import get_settings
    from app.db.init import init_database

    s = get_settings()
    path = file or (str(next((p for p in backups() if "before-restore" not in p.name), "")) or None)
    if not path:
        raise CliError("No backup found in backups/. Give the file: restore.ps1 -File <path>")
    with socket.socket() as sock:
        sock.settimeout(0.3)
        if sock.connect_ex(("127.0.0.1", 8000)) == 0:
            raise CliError("The system is running (port 8000). Close the run.ps1 / dev.ps1 windows first.")
    if not yes:
        print(f"This REPLACES everything in the database with the backup:\n  {path}\nA backup of the current data is made first.")
        if input('Type RESTORE to continue: ').strip() != "RESTORE":
            print("Nothing changed.")
            return 1
    try:
        safety = restore(s.database_url, path)
    except BackupError as e:
        raise CliError(str(e)) from None
    print(f"Restored from {path}. The data before the restore was saved in {safety}.")
    init_database(s.database_url, log=lambda *a: None)   # the backup may be from an older version
    print("Database updated to this version. Start the system again with run.ps1.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli", description="PrimeBitWeb account administration")
    sub = parser.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("create-user", help="create a user")
    c.add_argument("--email", required=True)
    c.add_argument("--name", required=True)
    c.add_argument("--role", action="append", default=None, help="role key (repeatable), default: viewer")
    c.add_argument("--language", choices=["ar", "en"], default="ar")
    c.add_argument("--password-stdin", action="store_true")
    s = sub.add_parser("set-password", help="set a new password, unlock the account and sign out all sessions")
    s.add_argument("--email", required=True)
    s.add_argument("--password-stdin", action="store_true")
    sub.add_parser("list-users", help="list users and their roles")
    t = sub.add_parser("ai-test", help="send one real request to the configured AI provider and show the result")
    t.add_argument("--model", default=None, help="model to try (default: AI_MODEL)")
    d = sub.add_parser("agents-defaults", help="compare AI employees' tools, permissions and memory with their defaults")
    d.add_argument("--apply", action="store_true", help="restore the defaults (status, model and instructions are kept)")
    et = sub.add_parser("email-test", help="send a test email with the SMTP settings in .env")
    et.add_argument("--to", required=True)
    sub.add_parser("services-import", help="add the starting services and packages (database/seeds/services.json) that are missing")
    sub.add_parser("push-keys", help="make a VAPID key pair for push notifications (prints lines for .env)")
    sub.add_parser("inbox-test", help="sign in to the inbox (IMAP) and count recent emails (changes nothing)")
    bk = sub.add_parser("backup", help="back up the database to backups/ (pg_dump)")
    bk.add_argument("--keep", type=int, default=14)
    bk.add_argument("--if-older-than-hours", type=float, default=0)
    bk.add_argument("--quiet", action="store_true")
    rs = sub.add_parser("restore", help="replace the database with a backup (a safety backup is made first)")
    rs.add_argument("--file")
    rs.add_argument("--yes", action="store_true")
    lp = sub.add_parser("leads-pilot", help="count one city's places in Overture Maps per industry (changes nothing)")
    lp.add_argument("--city", default="mansoura")
    args = parser.parse_args(argv)

    if args.cmd in ("leads-pilot", "backup", "restore", "inbox-test"):   # no session needed
        try:
            if args.cmd == "inbox-test":
                return inbox_test()
            if args.cmd == "leads-pilot":
                return leads_pilot(args.city)
            if args.cmd == "backup":
                return backup_cmd(args.keep, args.if_older_than_hours, args.quiet)
            return restore_cmd(args.file, args.yes)
        except CliError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2
        except (EOFError, KeyboardInterrupt):
            print("\nCancelled.", file=sys.stderr)
            return 130

    if args.cmd == "push-keys":  # needs no database
        from app.core.push import generate_keys

        public, private = generate_keys()
        print("Put these lines in .env (keep the private key secret), then restart the system:")
        print(f"VAPID_PUBLIC_KEY={public}")
        print(f"VAPID_PRIVATE_KEY={private}")
        return 0

    settings = get_settings()
    engine = get_engine(settings.database_url, settings.db_connect_timeout)
    try:
        with Session(engine) as db:
            if args.cmd == "ai-test":
                return ai_test(db, settings, args.model)
            if args.cmd == "agents-defaults":
                return agents_defaults(db, args.apply)
            if args.cmd == "email-test":
                return email_test(db, args.to)
            if args.cmd == "services-import":
                return services_import(db)
            if args.cmd == "list-users":
                users = list(db.scalars(select(User).order_by(User.created_at)))
                if not users:
                    print("No users yet. Create the CEO account with create-user (scripts\\create-admin.ps1).")
                for u in users:
                    state = "active" if u.is_active else "inactive"
                    print(f"{u.email:40} {u.full_name:25} roles={','.join(r.key for r in u.roles) or '-'} {state}")
                return 0
            password = read_password(args.password_stdin)
            if args.cmd == "create-user":
                user = create_user(db, args.email, args.name, password, args.role or ["viewer"], args.language)
                db.commit()
                print(f"Created {user.email} with role(s): {', '.join(r.key for r in user.roles)}")
            else:
                user = set_password(db, args.email, password)
                db.commit()
                print(f"Password updated for {user.email}. The account is unlocked and all sessions were signed out.")
            return 0
    except CliError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    except (EOFError, KeyboardInterrupt):
        print("\nCancelled.", file=sys.stderr)
        return 130
    except Exception as exc:
        first_line = (str(exc).splitlines() or [""])[0][:300]
        print(f"FAILED: {type(exc).__name__}: {first_line}", file=sys.stderr)
        print("Check that PostgreSQL is running, DATABASE_URL in .env is correct, and db-init has been run.", file=sys.stderr)
        return 1
    finally:
        engine.dispose()


if __name__ == "__main__":
    sys.exit(main())
