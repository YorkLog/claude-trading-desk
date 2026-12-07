"""资金流镜像表主键补 `source_vendor` —— 两家付费源互相覆盖了三个月(2026-09-09)

## 病(用户 2026-09-09 追问(略)时挖到)

`ifind_individual_capital_flow_daily` 的主键是 **`(code, trade_date)`** —— 一天一只票只有一行。
而**两条链都在写它**:

| 链 | job | 北京时刻 | 量级 |
|---|---|---|---|
| iFinD `ths_dp` p02026(**P0 主源**) | `ifind_supplement_evening` | 19:30 | ~6,300 行/日 |
| tushare `moneyflow_dc`(P1 次源) | `tushare_supplement_*` | 17:00 / 19:40 / **21:30 晚间兜底** | ~380 或 ~6,000 行/日 |

两边都是无条件 `ON CONFLICT DO UPDATE` ⇒ **谁最后跑谁赢**。
而「谁最后」不是设计出来的,是两个 cron 的相对时刻**碰巧**决定的。

**实测(2026-09-09 现查 · 近 63 个有行日)**:

```
iFinD 行数 ≥5,000 的天数     34
tushare 行数 ≥5,000 的天数   28
两家同时齐全的天数            0     ← 完美互斥 = 每天都在互相覆盖
```

两条**决策序列都是残的**,而且互补 —— 一家有数据的那天正好是另一家的空洞:

* `redflag_daily.swing_fund_leg_mkt`(闸门 18 的资金腿)硬过滤 `source_vendor='tushare'`
  算 **20 日窗 z** ⇒ 它的窗从来没有连续过;
* `evidence_pack._SQL_FLOW` / `evidence_tape` / `cycle_readings` 读 iFinD 序列算分位 ⇒ 同样是残的。

**触发这次事故的那一下**:09-07 起 tushare 的 21:30 晚间兜底班(`tushare_supplement_late_retry`,
节后 stale 驱动)开始真写这张表,就排到了 iFinD 19:30 **之后** ——
把当日 **6,291 行 iFinD 主源整片盖成 tushare**,只剩 tushare 覆盖不到的 605 只(老三板 400xxx)
还挂着 `source_vendor='ifind'` 且五档全 NULL。
于是从数据面看像「iFinD 那班坏了」,真相是**它被覆盖了**。**全程零告警**
—— 因为对写入侧来说,`DO UPDATE` 成功就是成功。

## 治法:让两家各存各的,把「谁最后写谁赢」这件事从系统里删掉

主键改成 **`(code, trade_date, source_vendor)`**。

* 不是「让 tushare 别覆盖 iFinD」(那是补丁):两条序列**都有唯一读方**
  —— 闸门 18 要 tushare 口径、证据包要 iFinD 口径,**谁也不能少**。
  单行主键下,给任何一家让路都是把另一家饿死,过去三个月正是这样来回饿。
* 也不是「靠 cron 排序」:那恰好是本次事故的成因 —— 时刻一变,静默翻盘。

改完之后:同日同码可以并存两行,**每一行都如实带着自己的口径标签**,
跨源比对从此是**真的交叉验证**(方案 §3 规则 4),而不是覆盖。

## 不引起回归 —— 读方逐个核过(2026-09-09 · 铁律 36.4)

| 读方 | 原本 | 处置 |
|---|---|---|
| `redflag_daily._SQL_SWING_FUND_MKT` | `WHERE source_vendor='tushare'` | ✅ 原样安全 |
| `evidence_pack._SQL_FLOW` | `PARTITION BY code, source_vendor` + `DISTINCT ON` 择家 | ✅ 原样安全(择家逻辑本就为多家写的) |
| `evidence_tape` / `cycle_readings` | 同上 | ✅ 原样安全 |
| `direction_ignition._SQL_FLOW3` | **无 vendor 过滤** | 🔧 同批加择家 |
| `trigger_scan_job._latest_main_net_pct` | `vendor IN (...)` 无同日 tiebreak | 🔧 同批加 iFinD 优先 |
| `china_market.get_main_capital_flow` | 序列 `ORDER BY trade_date DESC` | 🔧 同批加同日去重(否则 LLM 会看到同一天两行不同的数) |
| `ifind_supplement.backfill_capflow_5tier_from_mirror` | `JOIN USING (code, trade_date)` | 🔧 同批改成择一家 |
| 写入侧 `ifind_supplement._upsert_rows` | **从不显式写 `source_vendor`**(靠列默认值 `'ifind'`) | 🔧 必须同批显式写 —— 否则 PK 补列后 `all(pk in filtered)` 恒假,**iFinD 侧一行都写不进去** |

⚠️ 现存数据在 `(code, trade_date)` 上本来就唯一 ⇒ 补列进 PK 不会有冲突,不需要去重。
⚠️ `ifind_industry_flow_history` 同样被两条链写,但它的 PK 含 `period`
   而两家写的 `period` 不同(iFinD `day` / tushare `realtime`)⇒ 天然隔离,**本迁移不动它**
   (2026-09-09 现查:ifind 1,197 行全 `day`、tushare 5,940 行全 `realtime`)。

Revision ID: 0237
Revises: 0236
"""

from __future__ import annotations

from alembic import op

revision = "0237"
down_revision = "0236"
branch_labels = None
depends_on = None

_TABLE = "ifind_individual_capital_flow_daily"
_PK = f"{_TABLE}_pkey"


def upgrade() -> None:
    # source_vendor 已是 NOT NULL DEFAULT 'ifind'(0046 建列时定的)⇒ 直接进 PK 即可
    op.drop_constraint(_PK, _TABLE, type_="primary")
    op.create_primary_key(_PK, _TABLE, ["code", "trade_date", "source_vendor"])


def downgrade() -> None:
    # ⚠️ 回滚会失败,如果此时库里已经有同日同码两家并存的行 —— 那正是本迁移的目的。
    #    真要回滚,必须先人裁**丢掉哪一家**(而那正是本迁移在治的病)⇒ 不自动删数。
    op.drop_constraint(_PK, _TABLE, type_="primary")
    op.create_primary_key(_PK, _TABLE, ["code", "trade_date"])
