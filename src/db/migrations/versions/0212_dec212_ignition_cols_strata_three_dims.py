"""0212 · DEC-212 §1.4 expand(PLAN-2026-09-02 3.5):点火两列 + strata 三维 CHECK

## 两处各加什么(纯 expand · 既有行一字不动 · 铁律 35)

| 表 | 加什么 | 谁写 · 谁读 |
|---|---|---|
| `trigger_ledger` | `ignition_date date` · `ignition_ref_price numeric(18,4)`(与 `value / stop_price / fired_price` 同精度) | **W3-A 3.5 逻辑侧**:首板日 / 放量突破日(量 ≥2×20 日均 ∧ 涨 ≥5%;DualThrust 上轨 + MA20 作候选定义走 PREREG-D2,两种定义并列落库)/ 催化落地日 / 方向图催化日期,由触发器在 `_arm_one` 落两列;读方:3.7 `chase` 列「现价 > 点火日收盘 ×(1+板幅)」· 3.9 突破腿资格「距 `ignition_date` ≤ 10」· 3.14 strata `dist_ignition_bucket` |
| `decision_winrate_strata` | `ck_winrate_strata_dim` 12 → 15 值:`pre5_bucket / pre20_bucket / dist_ignition_bucket` | **W3-A 3.14 写侧产出**;本迁移同批把三维登记进 `src/db/decision_winrate_strata.STRATUM_DIMS`(三份镜像同批 · 0206 教训:少一处 = 16:15 整 job 死);写侧只迭代 `_stratum_values_for_row` 产出的维 ⇒ 登记而未产出 = 不落行,不是空行 |

## 为什么点火位是两列而不是一个 jsonb

`ignition_date` 是**时点**(距今几个交易日 = 进场资格的第一条),`ignition_ref_price` 是**位置**
(现价是否已离开点火位 = 第二条);两者分别进 SQL 判据(`trade_calendar` 距离 · 价格比)。
塞进 `mechanical_checks` jsonb 会让 3.7 / 3.9 / 3.14 三个读方各写一遍 `->>` 提取 —— 同一个数三份提取口径。
审计读数:距点火 0~3 日负、4~10 日 +5.3(win 75%)、21~60 日 −16(lane-L11 M11);**10 是数据切出来的**。

## 视图(铁律 33)

`pg_views.definition ~ '(trigger_ledger|decision_winrate_strata)\b'` 零命中 ⇒ 配套 refresh 0 个 view。

## downgrade

先清三维行再收回 CHECK(0178 / 0206 / 0209 同款 · 不先清行 ADD CONSTRAINT 当场炸);drop 两列(会丢点火留痕 ·
回滚前 `SELECT count(*) FROM trigger_ledger WHERE ignition_date IS NOT NULL` 看一眼)。

施工序列:PLAN-2026-09-02 3.5(总控迁移 · W3-A 逻辑)· 设计 DEC-212 §1.4 · 拍板 DEC-210 E-4 · 预注册 PREREG-D1 / D2 / D5。
"""

from __future__ import annotations

from alembic import op

revision = "0212"
down_revision = "0211"
branch_labels = None
depends_on = None

# 库里现查(0206 之后)的 12 值 + DEC-212 §1.4 三维
_STRATA_DIMS_OLD = (
    "entry_stage",
    "link_role",
    "position_role",
    "confidence_bucket",
    "action_type",
    "direction_key",
    "candidate_source",
    "task_id",
    "holding_horizon",
    "regime",
    "realize_basis",
    "campaign_role",
)
_STRATA_DIMS_ADDED = ("pre5_bucket", "pre20_bucket", "dist_ignition_bucket")
_STRATA_DIMS_NEW = (*_STRATA_DIMS_OLD, *_STRATA_DIMS_ADDED)


def _lst(vals: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in vals)


def upgrade() -> None:
    # ── trigger_ledger 点火两列(DEC-212 §1.4 · 时点 + 位置)──
    op.execute("ALTER TABLE trigger_ledger ADD COLUMN IF NOT EXISTS ignition_date date")
    op.execute(
        "ALTER TABLE trigger_ledger ADD COLUMN IF NOT EXISTS ignition_ref_price numeric(18,4)"
    )
    op.execute(
        "ALTER TABLE trigger_ledger ADD CONSTRAINT ck_trigger_ledger_ignition_ref_price "
        "CHECK (ignition_ref_price IS NULL OR ignition_ref_price > 0)"
    )
    op.execute(
        "COMMENT ON COLUMN trigger_ledger.ignition_date IS "
        "'点火时点(首板日 / 放量突破日 / 催化落地日 / 方向图催化日期 · 触发器武装时写)· "
        "进场资格第一条:距今 ≤10 个交易日 · DEC-212 §1.4 · PLAN 3.5 · 2026-09-03'"
    )
    op.execute(
        "COMMENT ON COLUMN trigger_ledger.ignition_ref_price IS "
        "'点火位(点火日收盘 · 原价 close_raw 坐标 · 与 value/stop_price 同精度)· "
        "进场资格第二条:现价 ≤ 点火位 ×(1+板幅)· DEC-212 §1.4 · PLAN 3.5 · 2026-09-03'"
    )

    # ── decision_winrate_strata 三维(DEC-212 §1.4 常驻量尺)──
    op.execute(
        "ALTER TABLE decision_winrate_strata DROP CONSTRAINT IF EXISTS ck_winrate_strata_dim"
    )
    op.execute(
        "ALTER TABLE decision_winrate_strata ADD CONSTRAINT ck_winrate_strata_dim "
        f"CHECK (stratum_dim IN ({_lst(_STRATA_DIMS_NEW)}))"
    )


def downgrade() -> None:
    op.execute(
        f"DELETE FROM decision_winrate_strata WHERE stratum_dim IN ({_lst(_STRATA_DIMS_ADDED)})"
    )
    op.execute(
        "ALTER TABLE decision_winrate_strata DROP CONSTRAINT IF EXISTS ck_winrate_strata_dim"
    )
    op.execute(
        "ALTER TABLE decision_winrate_strata ADD CONSTRAINT ck_winrate_strata_dim "
        f"CHECK (stratum_dim IN ({_lst(_STRATA_DIMS_OLD)}))"
    )
    op.execute(
        "ALTER TABLE trigger_ledger DROP CONSTRAINT IF EXISTS ck_trigger_ledger_ignition_ref_price"
    )
    op.execute("ALTER TABLE trigger_ledger DROP COLUMN IF EXISTS ignition_ref_price")
    op.execute("ALTER TABLE trigger_ledger DROP COLUMN IF EXISTS ignition_date")
