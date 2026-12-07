"""0180 · 跨纪元 0-LLM 对照基线(DEC-203 第 4 步④ · 用户 2026-08-29 拍板(略))

## 它治什么:**系统重构了六次,而没有一次能回答「这一版比上一版好吗」**

每一轮重构(DEC-128 三轨 → DEC-163 裁决庭 → DEC-171 v4 → DEC-202/203 v6)都改了
选票逻辑、闸门、信封、排序。于是**每一版的历史战绩都只在它自己的口径下成立** ——
`decision_winrate_strata` 的分层随轨变、`source_contest_ledger` 的源随拓扑变、
`shadow_nav` 的两个纪元各自跟着当时的下注单跑。
⇒ 想问「v6 比 v4 好吗」,**没有任何一条序列是两版都可比的**。

本表就是那条序列:**一条永不改的、0-LLM 的、机械的选票规则**,每天照跑,
只记 t1/t5/t20,**不下注、不进任何闸、不喂任何判断**。它唯一的用途是当**尺子**。

## 🔴 要害在「永不改」—— 所以规则被刻意设计成不依赖任何会演进的东西

用户的原话是(略)。一条会跟着系统演进的基线,失去的正是它的全部价值。
所以四条规则的输入**只有 `daily_quotes`**(全系统最稳定的表 · 3.37M 行 / 644 交易日):

| 不许用 | 为什么 |
|---|---|
| 红旗门 / 闸门 18 | 判据每轮都在动 |
| F0 排序 / `shortlist_daily` | 排序公式已改过三次(EV → 校准 EV → 几何 RR) |
| 轨(core/swing/t1)/ `realize_basis` | DEC-203 已把轨降为显示标签,basis 是新概念 |
| `daily_basic_daily` / 概念 / 资金流 | 都换过源(本轮就在换) |
| 任何常量表里的阈值 | `constant_registry` 40 条里 21 条状态是 `no_probe` |

⇒ 只留下**价格与成交额**这两个市场事实,和**日历**。它们不会因为我们改系统而改变。

## 四条规则(`rule_key` · v1 · 永不改)

| rule_key | 选什么 | 它当什么尺子 |
|---|---|---|
| `random_seeded` | `md5(code‖trade_date)` 排序 —— 确定性伪随机 | **真正的零假设**。系统的选票若跑不赢它,那就是在做负功 |
| `amount_top` | 当日成交额降序 | 「任何系统都会看到的那批票」= 最容易被选中的池子 |
| `gain_top` | 当日涨幅降序 | 动量基准(追涨) |
| `loss_top` | 当日涨幅升序 | 反转基准(抄底) |

后三条不是随便凑的:一个系统的选票**要么偏动量、要么偏反转、要么偏流动性**,
三条各钉一个方向,加上随机这条零假设,任何一版系统的偏好都能被定位在这四条之间。

## 🔴 刻意不定 N —— 每条规则**存到 rank 50**,分析时再切

「每天选 N 只」里的 N 一旦冻进表,就是一个**永远改不了的参数**,而它的合理值取决于
将来拿它跟什么比。⇒ 存深一点(50),分析时 `WHERE rank <= 10/20/50` 自己切。
**存得下的东西不该变成参数**(与 `SAME_INDUSTRY_CAP` 先例同向:不拍数)。

## 入场口径:D 日收盘后选,**D+1 开盘价**入 —— 结构上不可能前视

`entry_price` 取 D+1 的 `open`。D 日的收盘数据在 D 日 15:00 后才有,而 D+1 开盘是
之后发生的事 ⇒ **不存在「拿明天的信息选今天」的可能**。
t1/t5/t20 = 从 `entry_price` 到 D+1/D+5/D+20 的收盘。
alpha = 同期沪深 300(`benchmark_quotes`)的对应收益之差。

⚠️ 与 `shadow_*` 系列的分工:影子组合跟的是**系统真实下注单**(它跟着系统演进,应该演进);
本表跟的是**市场本身**(它必须不变)。两者互补,不重叠。
⚠️ 本表**不是** `shadow_strategy_epochs` 的一个纪元 —— 刻意不复用那套机制:
影子那套在 v6 改过一次语义(执行日归属 / 悲观成交),而**基线不能挂在会改的机制上**。

## 回填 job 的两段式

选票(`baseline_pick`)与回填(`baseline_fill`)分两个 job:选票每交易日 EOD 跑一次即定;
回填每天扫**所有 t20 未满**的历史行,谁的窗口到了就填谁 ⇒ **任何一天漏跑都会自愈**
(与 `t_card_job` 的 `EOD_FILL_LOOKBACK` 同款教训:只填当天 = 错过就是永久错过)。
"""

from __future__ import annotations

from alembic import op

revision = "0180"
down_revision = "0179"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE IF NOT EXISTS baseline_picks_daily (
            trade_date    date        NOT NULL,
            rule_key      text        NOT NULL,
            rank          integer     NOT NULL,
            code          text        NOT NULL,
            entry_date    date,
            entry_price   numeric(14,4),
            t1_ret        numeric(12,4),
            t5_ret        numeric(12,4),
            t20_ret       numeric(12,4),
            t1_alpha      numeric(12,4),
            t5_alpha      numeric(12,4),
            t20_alpha     numeric(12,4),
            rule_version  text        NOT NULL DEFAULT 'v1',
            computed_at   timestamptz NOT NULL DEFAULT now(),
            filled_at     timestamptz,
            PRIMARY KEY (trade_date, rule_key, rank),
            CONSTRAINT ck_baseline_rule_key
                CHECK (rule_key IN ('random_seeded','amount_top','gain_top','loss_top')),
            CONSTRAINT ck_baseline_rank CHECK (rank >= 1 AND rank <= 50)
        )
    """)
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_baseline_unfilled "
        "ON baseline_picks_daily (trade_date) WHERE t20_ret IS NULL"
    )
    op.execute(
        "COMMENT ON TABLE baseline_picks_daily IS "
        "'跨纪元 0-LLM 对照基线(DEC-203 第4步④ · 用户 2026-08-29 拍板冻结)。"
        "四条永不改的机械选票规则,只读 daily_quotes,每交易日各存 rank 1-50,"
        "只记 t1/t5/t20 与相对沪深300 的 alpha。**不下注、不进闸、不喂任何判断** —— "
        "唯一用途是当尺子,让下一次重构能回答「比上一版好吗」。"
        "🔴 rule_version=v1 的规则永不修改;要改就新增 v2 并两版并行,旧版一行不动。'"
    )
    op.execute(
        "COMMENT ON COLUMN baseline_picks_daily.entry_date IS "
        "'入场日 = 选票日的下一个交易日(D 日收盘后选 → D+1 开盘入)。"
        "结构上不可能前视:D+1 开盘发生在 D 日收盘之后。'"
    )
    op.execute(
        "COMMENT ON COLUMN baseline_picks_daily.rule_version IS "
        "'规则版本。v1 永不改 —— 一条会跟着系统演进的基线没有对照价值。'"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS idx_baseline_unfilled")
    op.execute("DROP TABLE IF EXISTS baseline_picks_daily")
