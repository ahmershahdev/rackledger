"""Archive completed event chains."""

import sqlalchemy as sa
from alembic import op

from migrations.event_schema import event_columns

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "deployments",
        sa.Column("archived", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_table("archived_events", *event_columns())


def downgrade():
    op.execute("INSERT INTO events SELECT * FROM archived_events")
    op.drop_table("archived_events")
    with op.batch_alter_table("deployments") as batch:
        batch.drop_column("archived")
