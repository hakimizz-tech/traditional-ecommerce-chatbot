"""Create the initial persistence schema."""

import sqlalchemy as sa
from alembic import op

revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "chat_transcripts",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("session_id", sa.String(length=128), nullable=False),
        sa.Column("node_id", sa.String(length=128), nullable=False),
        sa.Column("flow_version", sa.String(length=32), nullable=False),
        sa.Column("sender", sa.String(length=32), nullable=False),
        sa.Column("redacted_payload", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_chat_transcripts_session_created",
        "chat_transcripts",
        ["session_id", "created_at"],
    )
    op.create_index("ix_chat_transcripts_created_at", "chat_transcripts", ["created_at"])

    op.create_table(
        "consent_records",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("user_id", sa.String(length=128), nullable=False),
        sa.Column("purpose", sa.String(length=64), nullable=False),
        sa.Column("granted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("withdrawn_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("policy_version", sa.String(length=32), nullable=False),
        sa.Column("channel", sa.String(length=32), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_consent_records_user_purpose_granted",
        "consent_records",
        ["user_id", "purpose", "granted_at"],
    )

    op.create_table(
        "handoff_tickets",
        sa.Column("ticket_id", sa.String(length=128), nullable=False),
        sa.Column("session_id", sa.String(length=128), nullable=False),
        sa.Column("reason", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("ticket_id"),
    )
    op.create_index(
        "ix_handoff_tickets_session_created",
        "handoff_tickets",
        ["session_id", "created_at"],
    )

    op.create_table(
        "restock_subscriptions",
        sa.Column("sub_id", sa.String(length=128), nullable=False),
        sa.Column("user_id", sa.String(length=128), nullable=False),
        sa.Column("sku", sa.String(length=128), nullable=False),
        sa.Column("variant", sa.String(length=128), nullable=True),
        sa.Column("variant_key", sa.String(length=128), nullable=False),
        sa.Column("channel", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("notified_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("sub_id"),
        sa.UniqueConstraint(
            "user_id",
            "sku",
            "variant_key",
            "channel",
            name="uq_restock_subscriptions_user_sku_variant_channel",
        ),
    )
    op.create_index("ix_restock_subscriptions_user_id", "restock_subscriptions", ["user_id"])
    op.create_index(
        "ix_restock_subscriptions_due",
        "restock_subscriptions",
        ["notified_at", "created_at"],
    )

    op.create_table(
        "webhook_events",
        sa.Column("event_id", sa.String(length=256), nullable=False),
        sa.Column("provider", sa.String(length=64), nullable=False),
        sa.Column("body_hash", sa.String(length=64), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("event_id"),
    )
    op.create_index(
        "ix_webhook_events_provider_received",
        "webhook_events",
        ["provider", "received_at"],
    )


def downgrade() -> None:
    op.drop_table("webhook_events")
    op.drop_index("ix_restock_subscriptions_due", table_name="restock_subscriptions")
    op.drop_index("ix_restock_subscriptions_user_id", table_name="restock_subscriptions")
    op.drop_table("restock_subscriptions")
    op.drop_index("ix_handoff_tickets_session_created", table_name="handoff_tickets")
    op.drop_table("handoff_tickets")
    op.drop_index("ix_consent_records_user_purpose_granted", table_name="consent_records")
    op.drop_table("consent_records")
    op.drop_index("ix_chat_transcripts_created_at", table_name="chat_transcripts")
    op.drop_index("ix_chat_transcripts_session_created", table_name="chat_transcripts")
    op.drop_table("chat_transcripts")
