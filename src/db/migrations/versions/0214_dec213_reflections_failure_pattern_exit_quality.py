"""0214 · DEC-213 §1.4 expand(PLAN-2026-09-02 4.13 · 与 7.5 同批提前):`reflections.failure_pattern` 加四值

## 为什么在 B 轮落(W4-B 2026-09-03 开工现查 · 总控裁定)

PLAN 4.13「`reflections.failure_pattern` 四值(与 7.5 同批可提前)」—— 四值 = `exit_too_early / profit_giveback /
capitulation_exit / chase_entry`(PLAN 7.5 原文)。它有**三份镜像**:DB CHECK `ck_reflections_failure_pattern`(0111 之后 8 值)·
Python `src/db/reflections.FAILURE_PATTERNS` · MCP Literal 两处(`query_decisions.ReflectionFailureLiteral` 读侧 ·
`record_decision` `record_reflection` 入参 Literal 写侧)。W4-B 的文件集只盖 `reflections.py` 一处 ⇒ 只改它会把写入从
「干净 ValueError」变成「DB CHECK 抛错」,比不改更差;归 C 轮 7.5 又是铁律 41 伪装 1(「DB CHECK 不在工单面」不是阻塞 ——
总控可以现在就迁)。⇒ 总控同批落 **CHECK + 三份 Python/Literal 镜像**(与 0212 `STRATUM_DIMS` 同款「登记而未产出 = 不落行」),
W4-B 只做 4.13 的真逻辑(卖出臂回吐判据 · `winrate_verdict` capture/giveback · spec)。

## 四值的语义(写进 CHECK 之前先写清「对谁」· 铁律 44)

| 值 | 记什么 | 与 `exit_quality_daily` 的对应(DEC-213 §1.4) |
|---|---|---|
| `exit_too_early` | 卖了以后又涨:出场后 t5/t10/t20 显著为正 | `post_exit_t5 / t10 / t20` |
| `profit_giveback` | 到过目标 / 峰值没兑现,回吐了:`giveback_pct` 高、`capture_ratio` 低 | `giveback_pct` · `capture_ratio` · `target_touched` |
| `capitulation_exit` | 在谷底割肉:出场点 ≈ `mae` 且出场后反弹 | `mae` · `post_exit_*` |
| `chase_entry` | 追高进场:pre5 > +15 / 距点火 0~3 日(DEC-212 §1.4 追高闸) | `pre5_bucket` / `dist_ignition_bucket`(0212 三维) |

前 8 值(认知类 6 + 踏空 + 执行断层)一字不动;新四值是**卖出侧与进场位置**的失败形态 —— 此前全部被迫归入
`fundamental_signal_miss` / `execution_gap`(lane-L7 F-06:反思词表里没有「卖飞 / 回吐 / 追高」)。

## 性质

纯 expand(铁律 35):只放宽 CHECK,既有行不动;downgrade 先核无新值行(0111 同款 RAISE)再收回 CHECK。
`reflections` 无视图引用(2026-09-03 现查 `pg_views` 零命中)。

施工序列:PLAN-2026-09-02 4.13(W4-B · Python 侧逻辑)· 7.5(词表 · 本迁移提前落)· 迁移归 B 轮总控。
"""

from __future__ import annotations

from alembic import op

revision = "0214"
down_revision = "0213"
branch_labels = None
depends_on = None

# 0111 之后的 8 值(测试库 2026-09-03 现查 `pg_get_constraintdef`)
_FP_OLD = (
    "entry_stage_weight_error",
    "fundamental_signal_miss",
    "technical_overfit",
    "sentiment_trap",
    "liquidity_trap",
    "external_shock",
    "missed_opportunity",
    "execution_gap",
)
_FP_ADDED = ("exit_too_early", "profit_giveback", "capitulation_exit", "chase_entry")
_FP_NEW = (*_FP_OLD, *_FP_ADDED)


def _lst(vals: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in vals)


def upgrade() -> None:
    op.execute("ALTER TABLE reflections DROP CONSTRAINT IF EXISTS ck_reflections_failure_pattern")
    op.execute(
        "ALTER TABLE reflections ADD CONSTRAINT ck_reflections_failure_pattern "
        f"CHECK (failure_pattern IN ({_lst(_FP_NEW)}))"
    )


def downgrade() -> None:
    # 0111 同款:有新值行就拒绝回滚(反思是人写的判断,不许静默删)
    op.execute(
        "DO $$ BEGIN "
        "IF EXISTS (SELECT 1 FROM reflections WHERE failure_pattern IN "
        f"({_lst(_FP_ADDED)})) THEN "
        "RAISE EXCEPTION '存在 0214 新四值 failure_pattern 行 · 回滚前须先改归类'; "
        "END IF; END $$;"
    )
    op.execute("ALTER TABLE reflections DROP CONSTRAINT IF EXISTS ck_reflections_failure_pattern")
    op.execute(
        "ALTER TABLE reflections ADD CONSTRAINT ck_reflections_failure_pattern "
        f"CHECK (failure_pattern IN ({_lst(_FP_OLD)}))"
    )
