"""Record business events for period reports."""
from alembic import op
import sqlalchemy as sa

revision = "002_reporting_events"
down_revision = "001_initial"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("chat_id", sa.String(40), sa.ForeignKey("conversations.chat_id"), nullable=False),
        sa.Column("kind", sa.String(40), nullable=False),
        sa.Column("created_at", sa.String(40), nullable=False))
    op.create_index("ix_events_kind", "events", ["kind"])
    op.create_index("ix_events_created_at", "events", ["created_at"])


def downgrade():
    op.drop_table("events")
