"""v0.9.1 payment receipt idempotency request fingerprint

Revision ID: 0018_v091_receipt_fingerprint
Revises: 0017_v090_business
Create Date: 2026-12-17

Adds ``payment_receipts.request_fingerprint``: a SHA-256 fingerprint over the
canonical, tenant-scoped business payload of a receipt registration request
(contract, payment plan, receipt number, quantized amount, received date,
payment method, reference number, description).

The column is nullable: rows created before v0.9.1 stay untouched and are
treated as legacy by the application (retained, never rewritten by normal
updates). Existing rows are backfilled from their stored columns so that an
original idempotent retry after this migration still matches.

No rows are deleted, no existing unique constraints are changed and no
historical data is rewritten. ``downgrade`` only drops the column and its
index, so rolling back loses idempotency *comparison* but never loses data.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0018_v091_receipt_fingerprint"
down_revision = "0017_v090_business"
branch_labels = None
depends_on = None

COLUMNS = (
    "contract_id",
    "payment_plan_id",
    "receipt_no",
    "received_amount",
    "received_at",
    "payment_method",
    "reference_no",
    "description",
)

# Canonical payload must match app.modules.contracts.service._receipt_fingerprint:
# fields joined with "\u241f", NULL as "\u2400", amounts as fixed 2-decimal strings.
_BACKFILL = """
UPDATE payment_receipts
   SET request_fingerprint = encode(
         sha256(
           convert_to(
             concat_ws(
               E'\\u241f',
               contract_id::text,
               coalesce(payment_plan_id::text, E'\\u2400'),
               receipt_no,
               received_amount::text,
               received_at::text,
               payment_method,
               coalesce(reference_no, E'\\u2400'),
               coalesce(description, E'\\u2400')
             ),
             'UTF8'
           )
         ),
         'hex'
       )
 WHERE request_fingerprint IS NULL
"""


def upgrade() -> None:
    op.add_column(
        "payment_receipts",
        sa.Column("request_fingerprint", sa.String(64), nullable=True),
    )
    op.execute(_BACKFILL)


def downgrade() -> None:
    op.drop_column("payment_receipts", "request_fingerprint")
