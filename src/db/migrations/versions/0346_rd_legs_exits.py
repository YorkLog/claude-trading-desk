"""0346 · expand:腿的生效日 · 灾难止损腿型 · 持有期读数 · 次日预期表与结算(派工单 C · DEC-341 · 2026-11-27)

## 为什么

整体修复派工单 C(出场与持仓 · W0-SPEC §2 K3)要四样落表的东西:

| 改动 | 装什么 | 规则键 |
|---|---|---|
| `trigger_ledger.effective_from`(date) | 腿从哪个交易日起生效:买入成交钩子挂的卖出腿 = **次一交易日**(当天买入的仓当天没有可执行的卖出腿 · 台账 #1355);扫描面(分钟级到价 · 竞价 · 尾盘 · 孤儿腿)一律跳过「生效日 > 今天」的腿 | `desk.stop_one_effective` · `holding.protection_rolls_daily` |
| `ck_trigger_ledger_leg` + `disaster_stop` | 灾难止损(成交价 − `STOP_FLOOR_ATR_K` × ATR20 · 盘中到价即交执行官 · 没裁全清)与结构止损(`conditional_exit`)两条腿各管各的,腿名分开(同一身份键下不能并存两条 `conditional_exit`)| `stop.two_kinds` |
| `holding_readings_tick` | 每拍每只持仓一组持有期读数(相对同角色中位 · 相对大盘 · 均价上方时间占比 · 自高点回撤 · 大单方向 · 所属线封板与状态)+ 「该强不强」连续计数 | `holding.underperform_peers` |
| `holding_next_day_expect` · `holding_expect_settlement` | 买入成交钩子把指令的次日预期表三支存成这只仓的第一版(庭写了剧本就以剧本为准);次日 09:25 竞价后 · 10:00 · 夜里定格三次结算每一支 成立 / 不成立 / 判不出 | `holding.next_day_three_branches` · `holding.positive_events` |

## 口径变更(生效日)· 2026-11-27

`effective_from` 是口径变更:**历史行(生效日为空)按「已生效」读**(扫描面的判据是 `effective_from IS NULL OR effective_from <= 今天`)。
本迁移不回填任何历史行。之后只有买入成交钩子写它(次一交易日);其余写方(庭 · 守护作业 · 浮盈保护 · 隔夜低开腿)照旧不写 = 武装即生效。

## expand-only(铁律 35)

只加列 · 加表 · 放宽 CHECK;没有视图引用 `trigger_ledger`(现查 `pg_depend` @2026-11-27 · 只有 `v_holding_origin` 依赖 `holdings` · 本迁移不碰 `holdings`)⇒ 不用刷视图。
downgrade:撤掉已落的 `disaster_stop` 腿(活的置 disarmed · 腿名置空 · 不冒充别的腿名)→ 收回 CHECK → 删两张新表 → 删列。

## 部署

迁移 → 重启调度器(未迁移就重启:成交钩子写 `effective_from` 列报 UndefinedColumn ⇒ 整笔成交回滚 · 不静默)。
主会话并入时把 `down_revision` 改接 `0345`(派工单 C §0 · 工作树里没有 0345)。

Revision ID: 0346
Revises: 0344
Create Date: 2026-11-27
"""

from __future__ import annotations

from alembic import op

revision = "0346"
down_revision = "0345"
branch_labels = None
depends_on = None

#: 0290 之后的腿名闭集(逐字同 0290 `_LEG_NEW`)
_LEG_OLD = (
    "auction_entry",
    "pullback_entry",
    "tail_entry",
    "tail_exit",
    "overnight_stop",
    "intraday_stop",
    "conditional_exit",
    "strength_exit",
    "breakout_entry",
    "sweet",
    "challenge_watch",
    "retest_entry",
    "relay_exit",
    "profit_guard",
)
_LEG_NEW = (*_LEG_OLD, "disaster_stop")


def _set_leg(values: tuple[str, ...]) -> None:
    op.drop_constraint("ck_trigger_ledger_leg", "trigger_ledger", type_="check")
    vals = ",".join(f"'{v}'" for v in values)
    op.create_check_constraint(
        "ck_trigger_ledger_leg",
        "trigger_ledger",
        f"leg IS NULL OR leg IN ({vals}) OR leg ~ '^kill_[1-9][0-9]*$'",
    )


def upgrade() -> None:
    # ── ① 腿的生效日 ──
    op.execute("ALTER TABLE trigger_ledger ADD COLUMN IF NOT EXISTS effective_from date")
    op.execute(
        "COMMENT ON COLUMN trigger_ledger.effective_from IS "
        "'腿从哪个交易日开盘起生效(派工单 C · DEC-341 · 口径变更日 2026-11-27)· 买入成交钩子挂的卖出腿写次一交易日 ⇒ "
        "当天买入的仓当天没有可执行的卖出腿;扫描面(分钟级到价 · 竞价 · 尾盘 · 孤儿腿 · 机器代卖 · 15 点 25 分日终清扫)"
        "一律跳过生效日晚于今天的腿。NULL = 已生效(历史行与其余写方 · 武装即生效)'"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_trigger_ledger_effective_from ON trigger_ledger (effective_from) "
        "WHERE effective_from IS NOT NULL AND status = 'armed'"
    )
    # ── ② 灾难止损腿型 ──
    _set_leg(_LEG_NEW)
    # ── ③ 持有期读数(每拍每只持仓一行)──
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS holding_readings_tick (
            trade_date date NOT NULL,
            tick_ts timestamptz NOT NULL,
            account_id text NOT NULL DEFAULT 'main',
            code text NOT NULL,
            line_key text,
            role text,
            pct_change numeric(10,4),
            peer_basis text,
            peer_n integer,
            peer_median_pct numeric(10,4),
            rel_peer_pct numeric(10,4),
            line_member_pct_median numeric(10,4),
            line_rising boolean,
            line_n_sealed integer,
            line_state text,
            index_code text,
            index_pct numeric(10,4),
            rel_index_pct numeric(10,4),
            above_vwap_share numeric(6,4),
            drawdown_from_high_pct numeric(10,4),
            big_net_5m numeric(18,4),
            big_order_dir text,
            weak_vs_peer boolean,
            underperform_streak integer NOT NULL DEFAULT 0,
            cell_missing jsonb NOT NULL DEFAULT '{}'::jsonb,
            built_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (trade_date, tick_ts, account_id, code),
            CONSTRAINT ck_holding_readings_peer_basis CHECK (peer_basis IS NULL OR peer_basis IN ('same_role', 'line'))
        )
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_holding_readings_tick_code ON holding_readings_tick (code, trade_date, tick_ts DESC)"
    )
    op.execute(
        "COMMENT ON TABLE holding_readings_tick IS "
        "'持有期读数(派工单 C 组 C6 · 规则 holding.underperform_peers · DEC-341)· 每个线表拍每只持仓一行(此刻股数大于 0)· "
        "写方 src/analytics/holding_readings.py(分钟盯盘作业里按新拍算)· 只是读数:该强不强事件与正面事件从它派生'"
    )
    for col, txt in (
        ("role", "这只票在所属线成员表里的角色(line_member_tick.role · 当拍)"),
        (
            "peer_basis",
            "同伴口径 · same_role = 线内同角色的票(不含本票)· line = 同角色不足 3 只退到全线(标明)",
        ),
        ("peer_n", "同伴只数(不含本票)"),
        ("peer_median_pct", "同伴涨幅中位(百分数 · 当拍)"),
        ("rel_peer_pct", "本票涨幅减同伴中位(百分点)· 负 = 弱于同伴"),
        ("line_rising", "所属线成员涨幅中位大于 0(线在涨)"),
        (
            "index_code",
            "所属板别的宽基(exec_card.BOARD_INDEX · 主板沪深300 · 创业板创业板指 · 科创板科创50)",
        ),
        ("index_pct", "宽基涨幅(百分数 · 算这一行时的实时口 · 不是线表拍)"),
        ("rel_index_pct", "本票涨幅减宽基涨幅(百分点)"),
        (
            "above_vwap_share",
            "均价上方时间占比(0 到 1 · line_member_tick.min_above_vwap 除以开盘以来的交易分钟)",
        ),
        ("drawdown_from_high_pct", "自日内高点回撤(百分数 · line_member_tick 同名列)"),
        ("big_net_5m", "最近一档 5 分钟大单净额(intraday_readings_5min.big_net_5m · 亿元)"),
        (
            "big_order_dir",
            "大单方向一句(流入 / 流出 / 持平 / 翻向 · tactic_digest.big_order_dir 同一判法)",
        ),
        (
            "weak_vs_peer",
            "这一拍弱于同伴中位 UNDERPERFORM_GAP_PCT 个百分点以上且线在涨(该强不强的单拍条件)",
        ),
        ("underperform_streak", "到这一拍为止连续满足单拍条件的拍数(断一拍清零)"),
        ("cell_missing", "缺位的格与原因(not_collected / no_line / no_peer / index_unavailable)"),
    ):
        op.execute(f"COMMENT ON COLUMN holding_readings_tick.{col} IS '{txt}'")
    # ── ④ 次日预期表(成交钩子存的第一版)──
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS holding_next_day_expect (
            for_date date NOT NULL,
            account_id text NOT NULL DEFAULT 'main',
            code text NOT NULL,
            source text NOT NULL DEFAULT 'fill',
            source_ref text,
            expect jsonb NOT NULL,
            compiled jsonb NOT NULL DEFAULT '{}'::jsonb,
            notes jsonb NOT NULL DEFAULT '[]'::jsonb,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (for_date, account_id, code, source),
            CONSTRAINT ck_holding_next_day_expect_source CHECK (source IN ('fill', 'battle_plan'))
        )
        """
    )
    op.execute(
        "COMMENT ON TABLE holding_next_day_expect IS "
        "'次日预期表(派工单 C 组 C5 · 规则 holding.next_day_three_branches)· 买入成交钩子把指令 next_day_plan 的三支"
        "(beat 超预期 · inline 符合 · miss 不及)存成这只仓的第一版(for_date = 次一交易日 · source = fill);"
        "当晚庭写了持仓剧本 expect 就以剧本为准(剧本住 battle_plan_daily.holdings_scripts · 不抄进本表)。"
        "compiled = 每支 if 编得成条件的编译结果(card_judgement.compile_condition 同一个编译器)'"
    )
    # ── ⑤ 次日预期表结算 ──
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS holding_expect_settlement (
            for_date date NOT NULL,
            account_id text NOT NULL DEFAULT 'main',
            code text NOT NULL,
            check_point text NOT NULL,
            branch text NOT NULL,
            source text NOT NULL,
            source_ref text,
            if_text text,
            compiled jsonb,
            verdict text NOT NULL,
            detail jsonb NOT NULL DEFAULT '{}'::jsonb,
            settled_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (for_date, account_id, code, check_point, branch),
            CONSTRAINT ck_holding_expect_settlement_check_point CHECK (check_point IN ('auction', '10:00', 'night')),
            CONSTRAINT ck_holding_expect_settlement_branch CHECK (branch IN ('beat', 'inline', 'miss')),
            CONSTRAINT ck_holding_expect_settlement_source CHECK (source IN ('fill', 'battle_plan')),
            CONSTRAINT ck_holding_expect_settlement_verdict CHECK (verdict IN ('met', 'not_met', 'unknown'))
        )
        """
    )
    op.execute(
        "COMMENT ON TABLE holding_expect_settlement IS "
        "'次日预期表结算(派工单 C 组 C5 · 规则 holding.next_day_three_branches)· 每只持仓每一支在三个时点各一行:"
        "auction = 交易日 09:25 竞价后 · 10:00 · night = 夜里定格(19:05 守护作业)· verdict met 成立 / not_met 不成立 / "
        "unknown 判不出(编不成条件 · 那一刻没有拍 · 读数缺)· 写方 src/db/expect_settlement.py · 读方 包 E 记分'"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS holding_expect_settlement")
    op.execute("DROP TABLE IF EXISTS holding_next_day_expect")
    op.execute("DROP TABLE IF EXISTS holding_readings_tick")
    # 回滚前撤掉已落的灾难止损腿(语义退回「一仓一条止损」的旧世界 · 不改成别的腿名冒充止损)
    op.execute(
        "UPDATE trigger_ledger SET status = 'disarmed', disarm_reason = '0346 downgrade · 灾难止损腿回滚' "
        "WHERE leg = 'disaster_stop' AND status IN ('armed', 'pending_arm')"
    )
    op.execute("UPDATE trigger_ledger SET leg = NULL WHERE leg = 'disaster_stop'")
    _set_leg(_LEG_OLD)
    op.execute("DROP INDEX IF EXISTS ix_trigger_ledger_effective_from")
    op.execute("ALTER TABLE trigger_ledger DROP COLUMN IF EXISTS effective_from")
