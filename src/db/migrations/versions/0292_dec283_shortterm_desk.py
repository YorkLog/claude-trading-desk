"""0292 · DEC-283 短线作战台:环境档 · 作战计划 · 到价先交 AI · 指令账 · 日终权益 · 三段账(纯 expand · 铁律 35)

2026-10-11 用户拍板 DEC-283(夜里定战略 · 白天 AI 当执行官 · 程序守底线)。本迁移只建表 / 加列 / 放宽一条 CHECK,
旧代码零感知(不删列、不收紧任何约束)。

## 新表

| 表 | 写方 | 读方 | 一句话 |
|---|---|---|---|
| `env_gear_daily` | `market_panorama` 20:01(同一信号函数 `src/analytics/env_gear.py`) | 证据包环境档锚页 · 庭 `record_battle_plan` · 快核 | 收盘口径 12 信号 + 慢档机器锚 + 收盘快闸(次日冰点锁) |
| `env_intraday_state` | `intraday_readings_job`(5 分钟)· `auction_panorama`(09:25:40) | 快核 · `query_battle_plan` · 作战台 | 盘中快闸实时版(当天锁存)· 竞价全景摘要 · 冰点锁机器条件 |
| `battle_plan_daily` | MCP `record_battle_plan`(夜庭段 B 收尾)· `desk_act(set_gear / release_ice_lock)` | 快核 · 哨兵 · 就绪包 · 作战台 · 段 C | 作战计划(档位 + 首选 2 / 备选 4 + 持仓剧本)+ 盘中改档日志 |
| `account_equity_daily` | 15:05 0-LLM job | 停手线(快核)· 18:20 日报 · 周会 | 日终权益(现金 + Σ股数 × 收盘价)+ 当日本金流 |
| `desk_arrival_pending` | 到价路由 `src/core/arrival_router.py`(三条到价路径共用) | 15 秒超时扫描 job · `desk_events` · `desk_act(arrival_verdict)` | 买入腿 / 兑现腿到价先交 AI,90 秒无应答直推 |
| `desk_directives` | `record_decision`(盘中指令落库后)· `desk_act(directive_response)` | 视图 `v_desk_directive_ledger` · 段 C 复盘 · 周会三段账 | 指令账薄表:送达时刻 · 快核结果 · 用户回应 |
| `desk_offlist_proposals` | `desk_act(propose_offlist)` | `record_decision` 核码 | 清单外提议的用户拍板凭据(只存哈希 · 码只印在飞书卡上) |

## 加列 / 放宽

- `trade_plans.playbook` JSONB:作战清单项的剧本(竞价三档 · 买点区间 · 两笔建仓 · 放弃条件 · 止损 · 卖出计划 · 时间止损)
- `playbook_outcomes.decision_id` / `section`:三段账(夜里清单照做 / 盘中指令照做 / 实际成交)· 定位 CHECK 放宽为
  `trigger_id ∨ plan_id ∨ decision_id`(只放宽 · 旧行全满足 · 旧写方不受影响)

铁律 33:`trade_plans` / `playbook_outcomes` 无挂 view(2026-10-11 现查 pg_depend 为空),不需 refresh。
新视图 `v_desk_directive_ledger` 只读 `desk_directives` × `decisions`,本迁移同建。

Revision ID: 0292
Revises: 0291
Create Date: 2026-10-11
"""

from __future__ import annotations

from alembic import op

revision = "0292"
down_revision = "0291"
branch_labels = None
depends_on = None

_GEAR_CHECK = "('attack','normal','defensive','flat')"


def upgrade() -> None:
    # ── 环境档(收盘口径)───────────────────────────────────────────────
    op.execute(
        f"""
        CREATE TABLE env_gear_daily (
            as_of_date        date PRIMARY KEY,
            for_trade_date    date NOT NULL,
            loss_hits         jsonb NOT NULL,
            win_hits          jsonb NOT NULL,
            loss_n            smallint NOT NULL,
            win_n             smallint NOT NULL,
            loss5             numeric(6,3),
            win5              numeric(6,3),
            window_n          smallint NOT NULL,
            machine_gear      text NOT NULL CHECK (machine_gear IN {_GEAR_CHECK}),
            machine_cap_pct   numeric(5,4) NOT NULL,
            quick_gate_close  boolean NOT NULL,
            readings          jsonb NOT NULL,
            source            text NOT NULL DEFAULT 'market_panorama',
            computed_at       timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute("CREATE INDEX ix_env_gear_daily_for ON env_gear_daily (for_trade_date)")
    op.execute(
        "COMMENT ON TABLE env_gear_daily IS 'DEC-283 R1 · 环境档机器锚(收盘口径 12 信号 · 慢档 = 近 5 日均值 · "
        "收盘快闸 = 当天亏钱信号 ≥3 ⇒ 次日冰点锁)· 写方 market_panorama 20:01 · 判据单一真相 src/analytics/env_gear.py'"
    )

    # ── 环境档(盘中实时 · 快闸锁存 · 竞价全景摘要)─────────────────────────
    op.execute(
        """
        CREATE TABLE env_intraday_state (
            trade_date           date PRIMARY KEY,
            quick_gate_hit       boolean NOT NULL DEFAULT false,
            quick_gate_at        timestamptz,
            quick_gate_readings  jsonb,
            last_loss_hits       jsonb,
            last_loss_n          smallint,
            last_readings        jsonb,
            last_at              timestamptz,
            auction              jsonb,
            auction_at           timestamptz,
            updated_at           timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        "COMMENT ON TABLE env_intraday_state IS 'DEC-283 R1 / R2 · 盘中快闸实时版(当天任一时刻 ≥3 个亏钱信号 ⇒ 锁存到收盘)"
        "+ 09:25 竞价全景摘要(冰点锁两项机器条件)· 写方 intraday_readings_job / auction_panorama'"
    )

    # ── 作战计划 ────────────────────────────────────────────────────────
    op.execute(
        f"""
        CREATE TABLE battle_plan_daily (
            plan_date          date PRIMARY KEY,
            court_day          date NOT NULL,
            env_as_of          date,
            machine_gear       text CHECK (machine_gear IN {_GEAR_CHECK}),
            gear               text NOT NULL CHECK (gear IN {_GEAR_CHECK}),
            gear_reasons       jsonb NOT NULL DEFAULT '[]'::jsonb,
            gear_effective     text NOT NULL CHECK (gear_effective IN {_GEAR_CHECK}),
            gear_log           jsonb NOT NULL DEFAULT '[]'::jsonb,
            items              jsonb NOT NULL,
            holdings_scripts   jsonb NOT NULL DEFAULT '[]'::jsonb,
            research_seat      jsonb,
            demoted            jsonb NOT NULL DEFAULT '[]'::jsonb,
            ice_lock           jsonb,
            recorded_by        text NOT NULL,
            version            integer NOT NULL DEFAULT 1,
            created_at         timestamptz NOT NULL DEFAULT now(),
            updated_at         timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        "COMMENT ON TABLE battle_plan_daily IS 'DEC-283 D5 · 作战计划(夜庭段 B 收尾 record_battle_plan · 首选 2 + 备选 4 · "
        "同方向一只 · 每只剧本在 trade_plans.playbook)· 盘中改档写 gear_effective + gear_log(desk_act · 三道防护)'"
    )
    op.execute("ALTER TABLE trade_plans ADD COLUMN playbook jsonb")
    op.execute(
        "COMMENT ON COLUMN trade_plans.playbook IS 'DEC-283 R4 · 作战清单项剧本(战法 · 竞价三档 · 买点区间 · 首笔 / 目标 · "
        "加仓条件 · 放弃条件 · 止损 · 卖出计划 · 证伪 · 时间止损)· 写方 record_battle_plan · NULL = 非清单单'"
    )

    # ── 日终权益(停手线)────────────────────────────────────────────────
    op.execute(
        """
        CREATE TABLE account_equity_daily (
            trade_date     date NOT NULL,
            account_id     text NOT NULL,
            cash           numeric(18,2) NOT NULL,
            market_value   numeric(18,2) NOT NULL,
            equity         numeric(18,2) NOT NULL,
            capital_flow   numeric(18,2) NOT NULL DEFAULT 0,
            positions_n    smallint NOT NULL,
            priced_n       smallint NOT NULL,
            detail         jsonb NOT NULL DEFAULT '[]'::jsonb,
            source         text NOT NULL DEFAULT 'eod_close',
            computed_at    timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (trade_date, account_id)
        )
        """
    )
    op.execute(
        "COMMENT ON TABLE account_equity_daily IS 'DEC-283 D3-3 · 日终权益(15:45 · 现金 + Σ股数 × 收盘价)+ 当日本金流 · "
        "停手线(当日 −5% / 本周 −12%)的昨收 / 上周收盘基准 · 写方 src/fetch/desk_jobs.py::job_account_equity_eod'"
    )

    # ── 到价先交 AI ─────────────────────────────────────────────────────
    op.execute(
        """
        CREATE TABLE desk_arrival_pending (
            arrival_id      bigserial PRIMARY KEY,
            trade_date      date NOT NULL,
            code            text NOT NULL,
            trigger_id      bigint,
            plan_id         uuid,
            leg             text,
            path            text NOT NULL CHECK (path IN ('intraday','auction','close','near_miss')),
            side            text NOT NULL CHECK (side IN ('buy','sell')),
            leg_kind        text NOT NULL CHECK (leg_kind IN ('entry','realize')),
            fired_at        timestamptz NOT NULL,
            fired_price     numeric(18,4),
            deadline_at     timestamptz NOT NULL,
            card            jsonb NOT NULL,
            facts           jsonb NOT NULL DEFAULT '{}'::jsonb,
            status          text NOT NULL DEFAULT 'awaiting_ai'
                            CHECK (status IN ('awaiting_ai','ai_resolved','timeout_pushed','expired')),
            verdict         text CHECK (verdict IN ('buy','sell','wait','abandon','hold')),
            verdict_by      text,
            verdict_at      timestamptz,
            verdict_reason  text,
            decision_id     uuid,
            pushed_at       timestamptz,
            created_at      timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        "CREATE INDEX ix_desk_arrival_pending_open ON desk_arrival_pending (status, deadline_at) "
        "WHERE status = 'awaiting_ai'"
    )
    op.execute(
        "COMMENT ON TABLE desk_arrival_pending IS 'DEC-283 R9 · 买入腿 / 向上兑现腿到价先交 AI 的待判记录(三条到价路径共用路由)· "
        "90 秒无 AI 应答 ⇒ 0-LLM 扫描 job 直推原执行卡(卡头注「AI 未在 90 秒内回应」)· 保护腿不进本表'"
    )

    # ── 指令账 ──────────────────────────────────────────────────────────
    op.execute(
        """
        CREATE TABLE desk_directives (
            decision_id     uuid PRIMARY KEY,
            trade_date      date NOT NULL,
            task_id         text NOT NULL,
            code            text NOT NULL,
            action          text NOT NULL,
            playbook_ref    text,
            parent_decision_id uuid,
            arrival_id      bigint,
            offlist         boolean NOT NULL DEFAULT false,
            quick_check     jsonb NOT NULL DEFAULT '{}'::jsonb,
            card_sent_at    timestamptz,
            user_response  text CHECK (user_response IN ('followed','vetoed','no_reply')),
            responded_at    timestamptz,
            response_note   text,
            created_at      timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute("CREATE INDEX ix_desk_directives_date ON desk_directives (trade_date)")
    op.execute(
        "COMMENT ON TABLE desk_directives IS 'DEC-283 D7 · 盘中执行官指令账薄表(指令本体 = decisions 行 · 本表只记送达时刻 / "
        "快核结果 / 用户回应)· 视图 v_desk_directive_ledger · 段 C 当日指令复盘与周会三段账读'"
    )
    op.execute(
        """
        CREATE VIEW v_desk_directive_ledger AS
        SELECT dd.decision_id, dd.trade_date, dd.task_id, dd.code, dd.action, dd.playbook_ref,
               dd.parent_decision_id, dd.arrival_id, dd.offlist, dd.quick_check, dd.card_sent_at,
               dd.user_response, dd.responded_at, dd.response_note,
               d.target_position_pct, d.reasons, d.created_at AS decided_at,
               (SELECT min(f.created_at) FROM decisions f
                 WHERE f.stock_code = dd.code AND f.decision_class = 'execution'
                   AND f.actually_executed IS TRUE AND f.created_at >= dd.created_at
                   AND f.created_at::date = dd.trade_date) AS first_fill_at
        FROM desk_directives dd
        LEFT JOIN decisions d ON d.decision_id = dd.decision_id
        """
    )

    # ── 清单外拍板凭据 ───────────────────────────────────────────────────
    op.execute(
        """
        CREATE TABLE desk_offlist_proposals (
            proposal_id     bigserial PRIMARY KEY,
            trade_date      date NOT NULL,
            code            text NOT NULL,
            task_id         text NOT NULL,
            size_pct        numeric(6,4) NOT NULL,
            code_hash       text NOT NULL,
            summary         text NOT NULL,
            expires_at      timestamptz NOT NULL,
            consumed_at     timestamptz,
            consumed_decision_id uuid,
            created_at      timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        "COMMENT ON TABLE desk_offlist_proposals IS 'DEC-283 R7 · 清单外新机会的用户拍板凭据:6 位码只印在飞书卡上(本表与 "
        "alert_history 只存哈希)· AI 拿不到 ⇒ 指令带对码才算拍板 · 30 分钟有效 · 一码一用'"
    )

    # ── 三段账(扩 playbook_outcomes · 不替换)──────────────────────────────
    op.execute("ALTER TABLE playbook_outcomes ADD COLUMN decision_id uuid")
    op.execute("ALTER TABLE playbook_outcomes ADD COLUMN section text")
    op.execute(
        "ALTER TABLE playbook_outcomes ADD CONSTRAINT ck_playbook_outcomes_section CHECK "
        "(section IS NULL OR section IN ('night_plan','intraday_directive','actual_fill'))"
    )
    op.execute("ALTER TABLE playbook_outcomes DROP CONSTRAINT ck_playbook_outcomes_locator")
    op.execute(
        "ALTER TABLE playbook_outcomes ADD CONSTRAINT ck_playbook_outcomes_locator CHECK "
        "(trigger_id IS NOT NULL OR plan_id IS NOT NULL OR decision_id IS NOT NULL)"
    )
    op.execute(
        "CREATE UNIQUE INDEX uq_playbook_outcomes_directive ON playbook_outcomes (decision_id, section) "
        "WHERE trigger_id IS NULL AND plan_id IS NULL"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS uq_playbook_outcomes_directive")
    op.execute("DELETE FROM playbook_outcomes WHERE trigger_id IS NULL AND plan_id IS NULL")
    op.execute("ALTER TABLE playbook_outcomes DROP CONSTRAINT ck_playbook_outcomes_locator")
    op.execute(
        "ALTER TABLE playbook_outcomes ADD CONSTRAINT ck_playbook_outcomes_locator CHECK "
        "(trigger_id IS NOT NULL OR plan_id IS NOT NULL)"
    )
    op.execute(
        "ALTER TABLE playbook_outcomes DROP CONSTRAINT IF EXISTS ck_playbook_outcomes_section"
    )
    op.execute("ALTER TABLE playbook_outcomes DROP COLUMN IF EXISTS section")
    op.execute("ALTER TABLE playbook_outcomes DROP COLUMN IF EXISTS decision_id")
    op.execute("DROP TABLE IF EXISTS desk_offlist_proposals")
    op.execute("DROP VIEW IF EXISTS v_desk_directive_ledger")
    op.execute("DROP TABLE IF EXISTS desk_directives")
    op.execute("DROP TABLE IF EXISTS desk_arrival_pending")
    op.execute("DROP TABLE IF EXISTS account_equity_daily")
    op.execute("ALTER TABLE trade_plans DROP COLUMN IF EXISTS playbook")
    op.execute("DROP TABLE IF EXISTS battle_plan_daily")
    op.execute("DROP TABLE IF EXISTS env_intraday_state")
    op.execute("DROP TABLE IF EXISTS env_gear_daily")
