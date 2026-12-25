"""Phase 5.3 fix: client phone numbers in one international format (E.164).

Existing numbers are converted (numbers without a country code are read as Egyptian).
A number that is not valid is not lost: it is removed from the phone field and kept at the
end of the client's notes so it can be re-entered. Then a CHECK constraint allows only E.164.

Revision ID: 0005
Revises: 0004
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from app.core.phone import DEFAULT_REGION, E164_PATTERN, InvalidPhone, normalize_phone

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NOTE = "\n\n[Phone number before the phone-format update, not valid — please re-enter it: {old}]"


def upgrade() -> None:
    if not op.get_context().as_sql:  # data step needs a live database (skipped when only printing SQL)
        convert_existing_numbers()
    op.alter_column("clients", "phone", type_=sa.String(16), existing_type=sa.String(30), existing_nullable=True)
    op.create_check_constraint(op.f("ck_clients_phone_e164"), "clients", f"phone ~ '{E164_PATTERN}'")


def convert_existing_numbers() -> None:
    conn = op.get_bind()
    rows = conn.execute(sa.text("SELECT id, phone, notes FROM clients WHERE phone IS NOT NULL")).all()
    for cid, phone, notes in rows:
        try:
            new = normalize_phone(phone, DEFAULT_REGION)
        except InvalidPhone:
            conn.execute(
                sa.text("UPDATE clients SET phone = NULL, notes = :notes WHERE id = :id"),
                {"id": cid, "notes": ((notes or "") + NOTE.format(old=phone)).lstrip()[:5000]},
            )
            continue
        if new != phone:
            conn.execute(sa.text("UPDATE clients SET phone = :p WHERE id = :id"), {"id": cid, "p": new})


def downgrade() -> None:
    op.drop_constraint(op.f("ck_clients_phone_e164"), "clients", type_="check")
    op.alter_column("clients", "phone", type_=sa.String(30), existing_type=sa.String(16), existing_nullable=True)
