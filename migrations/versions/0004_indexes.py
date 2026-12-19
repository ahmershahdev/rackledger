"""Indexes for pagination and rate bucket expiry."""

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade():
    op.create_index("ix_server_project_id", "servers", ["project", "id"])
    op.create_index("ix_rate_window", "rate_buckets", ["window"])
    op.create_index(
        "ix_ironic_project_server_created",
        "ironic_history",
        ["project", "server_id", "created", "id"],
    )


def downgrade():
    op.drop_index("ix_ironic_project_server_created", table_name="ironic_history")
    op.drop_index("ix_rate_window", table_name="rate_buckets")
    op.drop_index("ix_server_project_id", table_name="servers")
