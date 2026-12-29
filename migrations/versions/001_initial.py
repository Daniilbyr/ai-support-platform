"""Initial support, booking and outbox tables."""
from alembic import op
import sqlalchemy as sa

revision = "001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("conversations",
        sa.Column("chat_id", sa.String(40), primary_key=True),
        sa.Column("mode", sa.String(20), nullable=False),
        sa.Column("updated_at", sa.String(40), nullable=False))
    op.create_table("messages",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("chat_id", sa.String(40), sa.ForeignKey("conversations.chat_id"), nullable=False),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("created_at", sa.String(40), nullable=False))
    op.create_index("ix_messages_chat_id", "messages", ["chat_id"])
    op.create_table("bookings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("chat_id", sa.String(40), sa.ForeignKey("conversations.chat_id"), nullable=False),
        sa.Column("resource", sa.String(100), nullable=False),
        sa.Column("starts_at", sa.String(40), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False))
    op.create_index("uq_booking_active_slot", "bookings", ["resource", "starts_at"], unique=True,
                    sqlite_where=sa.text("active = 1"), postgresql_where=sa.text("active = true"))
    op.create_table("outbox",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("target", sa.String(40), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("delivered", sa.Boolean(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("next_attempt_at", sa.String(40), nullable=False),
        sa.Column("created_at", sa.String(40), nullable=False))


def downgrade():
    op.drop_table("outbox")
    op.drop_table("bookings")
    op.drop_index("ix_messages_chat_id", table_name="messages")
    op.drop_table("messages")
    op.drop_table("conversations")
