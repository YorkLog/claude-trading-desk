"""0356 · expand:选谁 · 怎么进出 · 怎么执行(全盘复盘 12-03 · 批 2 路 B · 行为表 `docs/audits/review-1203/BEHAVIOR-B.md`)

## 加了什么(只加不删 · 放宽 CHECK)

| 表 / 列 | 装什么 | 行为表 |
|---|---|---|
| `stocks` 行(数据) | 行业 ETF(`config/etf_line_map.yaml` 映射表里的全部码 · 与宽基 ETF 同一类:名称 / 市场 / 板)—— 五行买行业 ETF 的决策行有外键到 `stocks.code`,修前撞外键(#1402 · 159530) | B-14 |
| `intraday_analysis.written_at` | 事件行**写完那一刻**(`clock_timestamp()` · 不是作业开跑时刻 / 事务开始时刻 `now()`)· 「10 分钟没答记未解释」与读方排序按它(M085 · M086)· 先加列后设默认 ⇒ 迁移前的旧行为空(读方退 `created_at`)、不整表重写 | B-11 · B-12 |
| `desk_pass_ledger.price_at_pass` | 放过那一刻的价(#1394 前半 · 本路写、路 C 机会账读) | B-11 |
| `desk_pass_ledger.batch_ref` | 批量放过同一批的号(一批多条 · 每条照单条的核 · 逐条可回查) | B-11 |
| `desk_pass_ledger.kind` 放宽 | 加 `no_room`(今天装不下 · 一句「换不换仓」答完 · B-3 ②) | B-3 |
| `desk_gate_rejections.items` | 一次请求的**全部**缺项与错项(每项:字段 · 为什么 · 正确写法一句)(#1409 ③ · #1380) | B-13 |
| `line_member_tick.sealed_recent` / `entry_fit` | 近 1 ~ 3 个交易日封过板 · 当下能走的入场类别(只是读数 · 不拦) | B-2 |
| `holding_readings_tick.basket_id` / `basket_readings` / `confirm_hit` / `lag_hit` | 每拍每只持仓对着冻结篮子的读数(篮子中位 · 上涨占比 · 等权 · 票减中位 · 落后拍数 · 中证1000 · 昨收篮子状态)· 「确认」四条这一拍成不成立 · 「落后篮子中位跨两拍不收回」这一拍成不成立(判不了 = 空 · 叫醒去重按这两列逐拍重放) | B-7 · B-9 |
| `holding_readings_tick.peer_basis` 放宽 | 加 `basket_same_role`(篮子里与本票同角色的成员中位)· `basket`(角色空 / 同角色不足 ⇒ 篮子中位) | B-9 |

上面这几张表都没有视图(现查迁移全集 grep `VIEW` @2026-12-03 · 0355 头注同结论)⇒ 不用刷视图(铁律 33)。
downgrade = 收回放宽的 CHECK(新值的行先改回)→ 删列;ETF 行不删(决策行可能已外键引用)。

Revision ID: 0356
Revises: 0355
Create Date: 2026-12-03
"""

from __future__ import annotations

from pathlib import Path

from alembic import op

revision = "0356"
down_revision = "0355"
branch_labels = None
depends_on = None

#: 放过账 `kind` 闭集(`src/db/desk_act.PASS_KINDS` 同一份 · 单测钉)
_PASS_KINDS_OLD = ("explained", "unexplained", "blocked")
_PASS_KINDS_NEW = (*_PASS_KINDS_OLD, "no_room")
#: 持有期读数同伴口径(`src/analytics/holding_readings.PEER_BASES` 同一份 · 单测钉)· B-9 加篮子两种
_PEER_BASES_OLD = ("same_role", "line")
_PEER_BASES_NEW = (*_PEER_BASES_OLD, "basket_same_role", "basket")


def _in(vals: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in vals)


def _etf_rows() -> list[tuple[str, str, str, str]]:
    """映射表里的行业 ETF ⇒ [(码, 名, 市场, 板)](板:涨跌幅 20% ⇒ 沪 star / 深 chinext · 其余 main)· 读不到 ⇒ []."""
    import yaml

    p = Path(__file__).resolve().parents[4] / "config" / "etf_line_map.yaml"
    try:
        doc = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    except OSError:
        return []
    items = doc.get("etfs") if isinstance(doc, dict) else None
    out: list[tuple[str, str, str, str]] = []
    for it in items or []:
        if not isinstance(it, dict) or not it.get("code"):
            continue
        code = str(it["code"]).strip()
        mkt = str(it.get("market") or ("SZ" if code.startswith("15") else "SH")).upper()
        board = "main"
        if int(it.get("limit_pct") or 10) == 20:
            board = "star" if mkt == "SH" else "chinext"
        out.append((code, str(it.get("name") or code), mkt, board))
    return out


def upgrade() -> None:
    # ── B-14 · #1402 行业 ETF 进 stocks(与 0325 宽基三只同一类)────────────────
    for code, name, mkt, board in _etf_rows():
        nm = name.replace("'", "''")
        op.execute(
            f"INSERT INTO stocks (code, name, market, board) VALUES ('{code}', '{nm}', '{mkt}', '{board}') "
            "ON CONFLICT (code) DO NOTHING"
        )

    # ── B-11 · B-12 · 事件行写完那一刻 ────────────────────────────────────────
    #    🔴 先加列(不带默认)再设默认:`ADD COLUMN … DEFAULT clock_timestamp()`(易变默认)会整表重写、把迁移那一刻填进每一行旧行
    #    (生产 7.2 万行 · 457 MB · 读方「缺 ⇒ 退 created_at」就退不回来了);分两句 ⇒ 旧行为空(读方退 created_at)、新行写入那一刻 · 不重写表
    op.execute("ALTER TABLE intraday_analysis ADD COLUMN IF NOT EXISTS written_at timestamptz")
    op.execute(
        "ALTER TABLE intraday_analysis ALTER COLUMN written_at SET DEFAULT clock_timestamp()"
    )
    op.execute(
        "COMMENT ON COLUMN intraday_analysis.written_at IS "
        "'这一行写完那一刻(clock_timestamp · 不是作业开跑 / 事务开始时刻)· 必答计时与读方排序按它(全盘复盘 12-03 B-11 · B-12 · M085 · M086)'"
    )

    # ── B-11 · 放过账 ─────────────────────────────────────────────────────────
    op.execute("ALTER TABLE desk_pass_ledger ADD COLUMN IF NOT EXISTS price_at_pass numeric")
    op.execute("ALTER TABLE desk_pass_ledger ADD COLUMN IF NOT EXISTS batch_ref text")
    op.execute(
        "COMMENT ON COLUMN desk_pass_ledger.price_at_pass IS "
        "'放过那一刻这只票的价(元 · 写口当场取实时价 · 多票的放过记第一只 · 读不到为空)· 写方 desk_act · 读方 机会账(#1394 前半)'"
    )
    op.execute(
        "COMMENT ON COLUMN desk_pass_ledger.batch_ref IS "
        "'批量放过同一批的号(desk_act op=pass_batch · 同一拍 · 同一对象 · 同一理由的多条)· 单条放过为空'"
    )
    op.execute("ALTER TABLE desk_pass_ledger DROP CONSTRAINT IF EXISTS ck_desk_pass_kind")
    op.execute(
        f"ALTER TABLE desk_pass_ledger ADD CONSTRAINT ck_desk_pass_kind CHECK (kind IN ({_in(_PASS_KINDS_NEW)}))"
    )

    # ── B-13 · 写口一次返回全部缺项 ────────────────────────────────────────────
    op.execute("ALTER TABLE desk_gate_rejections ADD COLUMN IF NOT EXISTS items jsonb")
    op.execute(
        "COMMENT ON COLUMN desk_gate_rejections.items IS "
        "'这一次请求的全部缺项与错项 [{field, why, fix}](一次返回全部 · 不再拒一道改一道 · #1409 ③ · #1380)'"
    )

    # ── B-2 · 成员表两列(只是读数)────────────────────────────────────────────
    op.execute("ALTER TABLE line_member_tick ADD COLUMN IF NOT EXISTS sealed_recent boolean")
    op.execute("ALTER TABLE line_member_tick ADD COLUMN IF NOT EXISTS entry_fit text[]")
    op.execute(
        "COMMENT ON COLUMN line_member_tick.sealed_recent IS "
        "'近 1 ~ 3 个交易日封过板(收盘口径 · limit_list_daily)· 只是读数(全盘复盘 12-03 B-2)'"
    )
    op.execute(
        "COMMENT ON COLUMN line_member_tick.entry_fit IS "
        "'这只票在当下能走的入场类别(题材线封过板的龙头前排 ⇒ ① ② ③ ⑥ ⑯ · 没封过板的前排 / 板块前排与有趋势的中军 ⇒ ⑩ · 跟风 ⇒ 空)· 只是读数 · 不拦'"
    )

    # ── B-7 · B-9 · 持有期读数对着冻结篮子 ─────────────────────────────────────
    op.execute("ALTER TABLE holding_readings_tick ADD COLUMN IF NOT EXISTS basket_id bigint")
    op.execute("ALTER TABLE holding_readings_tick ADD COLUMN IF NOT EXISTS basket_readings jsonb")
    op.execute("ALTER TABLE holding_readings_tick ADD COLUMN IF NOT EXISTS confirm_hit boolean")
    op.execute("ALTER TABLE holding_readings_tick ADD COLUMN IF NOT EXISTS lag_hit boolean")
    for col, txt in (
        ("basket_id", "这一持仓周期冻结的篮子号(holding_basket.basket_id · 没有篮子为空)"),
        (
            "basket_readings",
            "这一拍对着篮子的读数 {median_pct, up_share, eq_pct, stock_minus_median, behind_ticks, n_valid, bench_pct(中证1000 此刻), "
            "state(篮子昨收状态), price, cost, why}(读不到的格为空 · why 写原因 · 写方 src/analytics/holding_readings.py)",
        ),
        (
            "confirm_hit",
            "「确认」四条这一拍是否同时成立(篮子昨收正常或再吸筹 ∧ 篮子等权涨幅 > 中证1000 ∧ 票领先篮子中位 ∧ 现价 > 成本)· "
            "任一格读不到 = 空(判不了 · 不当不成立)· holding_positive(kind=basket_confirm)按它逐拍重放去重",
        ),
        (
            "lag_hit",
            "这一拍票是否落后篮子中位且跨两拍没收回(behind_ticks ≥ 2)· 读不到 = 空 · holding_basket_weak(理由 lag)按它逐拍重放去重",
        ),
    ):
        op.execute(
            f"COMMENT ON COLUMN holding_readings_tick.{col} IS '{txt}(全盘复盘 12-03 B-7 · B-9)'"
        )
    op.execute(
        "ALTER TABLE holding_readings_tick DROP CONSTRAINT IF EXISTS ck_holding_readings_peer_basis"
    )
    op.execute(
        "ALTER TABLE holding_readings_tick ADD CONSTRAINT ck_holding_readings_peer_basis "
        f"CHECK (peer_basis IS NULL OR peer_basis IN ({_in(_PEER_BASES_NEW)}))"
    )
    op.execute(
        "COMMENT ON COLUMN holding_readings_tick.peer_basis IS "
        "'同伴口径 · basket_same_role = 冻结篮子里与本票同角色的成员(不含本票)· basket = 角色空或同角色不足 3 只 ⇒ 篮子全部成员中位 · "
        "same_role / line = 12-03 之前的旧口径(线内同角色 / 全线 · 只在旧行)'"
    )


def downgrade() -> None:
    op.execute(
        "UPDATE holding_readings_tick SET peer_basis = 'line' WHERE peer_basis IN ('basket_same_role', 'basket')"
    )
    op.execute(
        "ALTER TABLE holding_readings_tick DROP CONSTRAINT IF EXISTS ck_holding_readings_peer_basis"
    )
    op.execute(
        "ALTER TABLE holding_readings_tick ADD CONSTRAINT ck_holding_readings_peer_basis "
        f"CHECK (peer_basis IS NULL OR peer_basis IN ({_in(_PEER_BASES_OLD)}))"
    )
    for col in ("lag_hit", "confirm_hit", "basket_readings", "basket_id"):
        op.execute(f"ALTER TABLE holding_readings_tick DROP COLUMN IF EXISTS {col}")
    op.execute("ALTER TABLE line_member_tick DROP COLUMN IF EXISTS entry_fit")
    op.execute("ALTER TABLE line_member_tick DROP COLUMN IF EXISTS sealed_recent")
    op.execute("ALTER TABLE desk_gate_rejections DROP COLUMN IF EXISTS items")
    op.execute("UPDATE desk_pass_ledger SET kind = 'explained' WHERE kind = 'no_room'")
    op.execute("ALTER TABLE desk_pass_ledger DROP CONSTRAINT IF EXISTS ck_desk_pass_kind")
    op.execute(
        f"ALTER TABLE desk_pass_ledger ADD CONSTRAINT ck_desk_pass_kind CHECK (kind IN ({_in(_PASS_KINDS_OLD)}))"
    )
    op.execute("ALTER TABLE desk_pass_ledger DROP COLUMN IF EXISTS batch_ref")
    op.execute("ALTER TABLE desk_pass_ledger DROP COLUMN IF EXISTS price_at_pass")
    op.execute("ALTER TABLE intraday_analysis DROP COLUMN IF EXISTS written_at")
