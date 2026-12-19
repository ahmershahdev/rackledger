"""Archive completed event chains."""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "deployments",
        sa.Column("archived", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.create_table(
        "archived_events",
        sa.Column("id", sa.String(128), primary_key=True),
        sa.Column("project", sa.String(128), primary_key=True),
        sa.Column("deployment_id", sa.String(36), sa.ForeignKey("deployments.id"), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("recorded", sa.DateTime(timezone=True), nullable=False),
        sa.Column("previous_hash", sa.String(64), nullable=False),
        sa.Column("digest", sa.String(64), nullable=False),
        sa.UniqueConstraint("deployment_id", "sequence"),
    )


def downgrade():
    op.execute("INSERT INTO events SELECT * FROM archived_events")
    op.drop_table("archived_events")
    with op.batch_alter_table("deployments") as batch:
        batch.drop_column("archived")
