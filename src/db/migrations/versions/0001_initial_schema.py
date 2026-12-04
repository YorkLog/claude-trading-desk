"""Initial DEC-012 schema · 12 PG tables (2 SQLite tables handled elsewhere)

Revision ID: 0001
Revises: (base)
Create Date: 2026-04-25

DEC-012 defines 14 tables total. This migration creates the 12 PG tables.
The remaining 2 tables are in SQLite (not PG):
  - errors                 (DEC-007 · already in src/core/errors_db.py · v1 schema)
  - undelivered_messages   (Round 2 E3 · created by A-8 feishu retry queue)

Round 2 extensions already merged into fields:
  A1 annualized_expected_return / A3 target_prices (jsonb) / A4 benchmark_snapshot (jsonb)
  B3 financing_net_return / C4 weekly_reverse_info_log / D3 seats / traders tier enum
  E1 actions.t1/t5/t20_return + t1/t5/t20_status (enum)

Note on circular FK (traders <-> seats):
  1. seats created first (without primary_trader_id FK)
  2. traders created (with primary_seat_id FK -> seats)
  3. seats.primary_trader_id FK -> traders added via ALTER TABLE
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


# ---- enums (created via raw SQL, referenced with create_type=False) ----
ENUM_NAMES = (
    "market_enum",
    "board_enum",
    "trader_tier_enum",
    "trader_status_enum",
    "attribution_type_enum",
    "action_stage_enum",
    "action_type_enum",
    "tn_status_enum",
    "card_template_enum",
    "user_feedback_enum",
)


def _pg_enum(name: str, values: tuple[str, ...]) -> postgresql.ENUM:
    return postgresql.ENUM(*values, name=name, create_type=False)


def upgrade() -> None:
    # === CREATE TYPE (enums) ===
    op.execute("CREATE TYPE market_enum AS ENUM ('SH','SZ','BJ','HK','US')")
    op.execute("CREATE TYPE board_enum AS ENUM ('main','chinext','star','bj')")
    op.execute("CREATE TYPE trader_tier_enum AS ENUM ('top1','tier1','institution','tier2_active')")
    op.execute("CREATE TYPE trader_status_enum AS ENUM ('active','observe','archive')")
    op.execute("CREATE TYPE attribution_type_enum AS ENUM ('personal','system','unknown')")
    op.execute(
        "CREATE TYPE action_stage_enum AS ENUM "
        "('first_board','second_board','high_bar','busted','other')"
    )
    op.execute(
        "CREATE TYPE action_type_enum AS ENUM "
        "('buy','sell','reduce_30','reduce_50','residual','clear','hold','switch')"
    )
    op.execute(
        "CREATE TYPE tn_status_enum AS ENUM "
        "('normal','suspended','limit_up','limit_down','delisted')"
    )
    op.execute("CREATE TYPE card_template_enum AS ENUM ('A','B','C','D','E')")
    op.execute("CREATE TYPE user_feedback_enum AS ENUM ('valid','false_positive','ignored')")

    # === Domain 1: market & basic data ===
    op.create_table(
        "stocks",
        sa.Column("code", sa.Text, primary_key=True),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column(
            "market", _pg_enum("market_enum", ("SH", "SZ", "BJ", "HK", "US")), nullable=False
        ),
        sa.Column(
            "board",
            _pg_enum("board_enum", ("main", "chinext", "star", "bj")),
            nullable=False,
        ),
        sa.Column("industry", sa.Text),
        sa.Column("market_cap_bn", sa.Numeric),
        sa.Column("list_date", sa.Date),
        sa.Column("delist_date", sa.Date),
        sa.Column(
            "updated_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )

    op.create_table(
        "daily_quotes",
        sa.Column("code", sa.Text, nullable=False),
        sa.Column("trade_date", sa.Date, nullable=False),
        sa.Column("open", sa.Numeric),
        sa.Column("high", sa.Numeric),
        sa.Column("low", sa.Numeric),
        sa.Column("close", sa.Numeric),
        sa.Column("volume", sa.BigInteger),
        sa.Column("amount", sa.Numeric),
        sa.Column("pe", sa.Numeric),
        sa.Column("pb", sa.Numeric),
        sa.Column("turnover_rate", sa.Numeric),
        sa.PrimaryKeyConstraint("code", "trade_date", name="pk_daily_quotes"),
        sa.ForeignKeyConstraint(["code"], ["stocks.code"], name="fk_daily_quotes_stocks"),
    )
    op.create_index("idx_daily_quotes_trade_date", "daily_quotes", ["trade_date"])

    op.create_table(
        "trade_calendar",
        sa.Column("trade_date", sa.Date, primary_key=True),
        sa.Column("is_trading_day", sa.Boolean, nullable=False),
        sa.Column("previous_trading_day", sa.Date),
        sa.Column("next_trading_day", sa.Date),
    )

    # === Domain 2: hot-money traders & capital flow ===
    # seats first (without primary_trader_id FK - added after traders exists)
    op.create_table(
        "seats",
        sa.Column(
            "seat_id",
            postgresql.UUID(as_uuid=False),
            primary_key=True,
            server_default=sa.text("uuid_generate_v4()"),
        ),
        sa.Column("seat_name", sa.Text, nullable=False),
        sa.Column("seat_code", sa.Text, unique=True),
        sa.Column(
            "is_gathering_place", sa.Boolean, server_default=sa.text("false"), nullable=False
        ),
        sa.Column("primary_trader_id", postgresql.UUID(as_uuid=False)),
        sa.Column(
            "aliases",
            postgresql.ARRAY(sa.Text),
            server_default=sa.text("'{}'::text[]"),
            nullable=False,
        ),
    )

    op.create_table(
        "traders",
        sa.Column(
            "trader_id",
            postgresql.UUID(as_uuid=False),
            primary_key=True,
            server_default=sa.text("uuid_generate_v4()"),
        ),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column(
            "tier",
            _pg_enum("trader_tier_enum", ("top1", "tier1", "institution", "tier2_active")),
            nullable=False,
        ),
        sa.Column(
            "primary_seat_id",
            postgresql.UUID(as_uuid=False),
            sa.ForeignKey("seats.seat_id", name="fk_traders_seats"),
        ),
        sa.Column(
            "profile",
            postgresql.JSONB,
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "status",
            _pg_enum("trader_status_enum", ("active", "observe", "archive")),
            server_default="active",
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )

    # complete circular FK: seats.primary_trader_id -> traders.trader_id
    op.create_foreign_key(
        "fk_seats_traders",
        "seats",
        "traders",
        ["primary_trader_id"],
        ["trader_id"],
    )

    op.create_table(
        "actions",
        sa.Column(
            "action_id",
            postgresql.UUID(as_uuid=False),
            primary_key=True,
            server_default=sa.text("uuid_generate_v4()"),
        ),
        sa.Column("trade_date", sa.Date, nullable=False),
        sa.Column(
            "seat_id",
            postgresql.UUID(as_uuid=False),
            sa.ForeignKey("seats.seat_id", name="fk_actions_seats"),
            nullable=False,
        ),
        sa.Column(
            "stock_code",
            sa.Text,
            sa.ForeignKey("stocks.code", name="fk_actions_stocks"),
            nullable=False,
        ),
        sa.Column("net_amount", sa.Numeric, nullable=False),
        sa.Column("buy_amount", sa.Numeric),
        sa.Column("sell_amount", sa.Numeric),
        sa.Column(
            "trader_id",
            postgresql.UUID(as_uuid=False),
            sa.ForeignKey("traders.trader_id", name="fk_actions_traders"),
        ),
        sa.Column(
            "attribution_type",
            _pg_enum("attribution_type_enum", ("personal", "system", "unknown")),
        ),
        sa.Column(
            "stage",
            _pg_enum(
                "action_stage_enum",
                ("first_board", "second_board", "high_bar", "busted", "other"),
            ),
        ),
        sa.Column("theme", sa.Text),
        sa.Column("cohort_seat_ids", postgresql.ARRAY(postgresql.UUID(as_uuid=False))),
        sa.Column("t1_return", sa.Numeric),
        sa.Column("t5_return", sa.Numeric),
        sa.Column("t20_return", sa.Numeric),
        sa.Column(
            "t1_status",
            _pg_enum(
                "tn_status_enum",
                ("normal", "suspended", "limit_up", "limit_down", "delisted"),
            ),
        ),
        sa.Column(
            "t5_status",
            _pg_enum(
                "tn_status_enum",
                ("normal", "suspended", "limit_up", "limit_down", "delisted"),
            ),
        ),
        sa.Column(
            "t20_status",
            _pg_enum(
                "tn_status_enum",
                ("normal", "suspended", "limit_up", "limit_down", "delisted"),
            ),
        ),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
    op.create_index("idx_actions_trade_date", "actions", ["trade_date"])
    op.create_index("idx_actions_seat_id", "actions", ["seat_id"])
    op.create_index("idx_actions_stock_code", "actions", ["stock_code"])
    op.create_index("idx_actions_trader_id", "actions", ["trader_id"])

    # === Domain 3: decision archive ===
    op.create_table(
        "decisions",
        sa.Column(
            "decision_id",
            postgresql.UUID(as_uuid=False),
            primary_key=True,
            server_default=sa.text("uuid_generate_v4()"),
        ),
        sa.Column("decision_date", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column(
            "stock_code",
            sa.Text,
            sa.ForeignKey("stocks.code", name="fk_decisions_stocks"),
            nullable=False,
        ),
        sa.Column(
            "action_type",
            _pg_enum(
                "action_type_enum",
                (
                    "buy",
                    "sell",
                    "reduce_30",
                    "reduce_50",
                    "residual",
                    "clear",
                    "hold",
                    "switch",
                ),
            ),
            nullable=False,
        ),
        # Skill 38 fields
        sa.Column(
            "confidence",
            sa.Integer,
            sa.CheckConstraint(
                "confidence IS NULL OR confidence BETWEEN 1 AND 10",
                name="ck_decisions_confidence",
            ),
        ),
        sa.Column("reasons", postgresql.ARRAY(sa.Text)),
        sa.Column("falsification", sa.Text),
        # Round 2 A1/A3/A4
        sa.Column("annualized_expected_return", sa.Numeric),
        sa.Column("target_prices", postgresql.JSONB),
        sa.Column("benchmark_snapshot", postgresql.JSONB),
        # Skill 59 (sell)
        sa.Column("sell_dimension_scores", postgresql.JSONB),
        sa.Column("decision_score", sa.Numeric),
        # Round 2 B3
        sa.Column("financing_net_return", sa.Numeric),
        # position
        sa.Column("position_before", sa.Numeric),
        sa.Column("position_after", sa.Numeric),
        # DEC-012: account_snapshot is RECORD ONLY, not a threshold
        # (capital_agnostic_design · feedback memory)
        sa.Column("account_snapshot", sa.Numeric),
        # T+N backfill
        sa.Column("t1_return", sa.Numeric),
        sa.Column("t5_return", sa.Numeric),
        sa.Column("t20_return", sa.Numeric),
        sa.Column("t1_alpha", sa.Numeric),
        sa.Column("t5_alpha", sa.Numeric),
        sa.Column("t20_alpha", sa.Numeric),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
    op.create_index("idx_decisions_stock_code", "decisions", ["stock_code"])
    op.create_index("idx_decisions_decision_date", "decisions", ["decision_date"])

    op.create_table(
        "decision_hooks",
        sa.Column(
            "decision_id",
            postgresql.UUID(as_uuid=False),
            sa.ForeignKey("decisions.decision_id", name="fk_decision_hooks_decisions"),
            nullable=False,
        ),
        sa.Column("hook_id", sa.Text, nullable=False),
        sa.Column("triggered_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("decision_id", "hook_id", name="pk_decision_hooks"),
    )

    # === Domain 4: rule engine & hook runtime ===
    op.create_table(
        "hook_triggers",
        sa.Column(
            "trigger_id",
            postgresql.UUID(as_uuid=False),
            primary_key=True,
            server_default=sa.text("uuid_generate_v4()"),
        ),
        sa.Column("hook_id", sa.Text, nullable=False),
        sa.Column(
            "triggered_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("stock_code", sa.Text),
        sa.Column("context", postgresql.JSONB),
        sa.Column("rule_matched", sa.Text),
        sa.Column(
            "pushed_to_feishu",
            sa.Boolean,
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "user_feedback",
            _pg_enum("user_feedback_enum", ("valid", "false_positive", "ignored")),
        ),
    )
    op.create_index("idx_hook_triggers_hook_id", "hook_triggers", ["hook_id"])
    op.create_index("idx_hook_triggers_triggered_at", "hook_triggers", ["triggered_at"])

    op.create_table(
        "rule_engine_logs",
        sa.Column(
            "log_id",
            postgresql.UUID(as_uuid=False),
            primary_key=True,
            server_default=sa.text("uuid_generate_v4()"),
        ),
        sa.Column("event_type", sa.Text, nullable=False),
        sa.Column("matched_rule_id", sa.Text),
        sa.Column(
            "fallback_triggered",
            sa.Boolean,
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "card_template",
            _pg_enum("card_template_enum", ("A", "B", "C", "D", "E")),
        ),
        sa.Column(
            "pushed_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
    op.create_index(
        "idx_rule_engine_matched_rule",
        "rule_engine_logs",
        ["matched_rule_id"],
    )
    op.create_index("idx_rule_engine_pushed_at", "rule_engine_logs", ["pushed_at"])

    # undelivered_messages · SQLite only (A-8 feishu retry queue) · not created here

    # === Domain 5: system metadata ===
    op.create_table(
        "system_config",
        sa.Column("key", sa.Text, primary_key=True),
        sa.Column("value", postgresql.JSONB, nullable=False),
        sa.Column(
            "updated_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )

    # errors · SQLite only (DEC-007 already implemented in src/core/errors_db.py)

    op.create_table(
        "weekly_reverse_info_log",
        sa.Column(
            "log_id",
            postgresql.UUID(as_uuid=False),
            primary_key=True,
            server_default=sa.text("uuid_generate_v4()"),
        ),
        sa.Column(
            "stock_code",
            sa.Text,
            sa.ForeignKey("stocks.code", name="fk_weekly_reverse_stocks"),
            nullable=False,
        ),
        sa.Column("week_start", sa.Date, nullable=False),
        sa.Column("reverse_info", postgresql.ARRAY(sa.Text)),
        sa.Column("user_response", sa.Text),
        sa.Column(
            "created_at",
            sa.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )


def downgrade() -> None:
    # Reverse order: drop tables (FK-dependent first), then enums
    op.drop_table("weekly_reverse_info_log")
    op.drop_table("system_config")

    op.drop_index("idx_rule_engine_pushed_at", table_name="rule_engine_logs")
    op.drop_index("idx_rule_engine_matched_rule", table_name="rule_engine_logs")
    op.drop_table("rule_engine_logs")

    op.drop_index("idx_hook_triggers_triggered_at", table_name="hook_triggers")
    op.drop_index("idx_hook_triggers_hook_id", table_name="hook_triggers")
    op.drop_table("hook_triggers")

    op.drop_table("decision_hooks")

    op.drop_index("idx_decisions_decision_date", table_name="decisions")
    op.drop_index("idx_decisions_stock_code", table_name="decisions")
    op.drop_table("decisions")

    op.drop_index("idx_actions_trader_id", table_name="actions")
    op.drop_index("idx_actions_stock_code", table_name="actions")
    op.drop_index("idx_actions_seat_id", table_name="actions")
    op.drop_index("idx_actions_trade_date", table_name="actions")
    op.drop_table("actions")

    op.drop_constraint("fk_seats_traders", "seats", type_="foreignkey")
    op.drop_table("traders")
    op.drop_table("seats")

    op.drop_table("trade_calendar")

    op.drop_index("idx_daily_quotes_trade_date", table_name="daily_quotes")
    op.drop_table("daily_quotes")

    op.drop_table("stocks")

    # Drop enums last (tables referencing them are gone)
    for enum_name in ENUM_NAMES:
        op.execute(f"DROP TYPE IF EXISTS {enum_name}")
