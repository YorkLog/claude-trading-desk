"""0177 · F0 删轨改摆窗口带(DEC-203 §3.6 · pending_work#276 ①)· **expand-only**

## 它治什么

DEC-203 §3.6 的原话:**轨/basis 是(略)的属性,不是「这只票」的属性** ——
同一只票这个月可因业绩窗买(T=10),下个月可因题材点火买(T=3)。
而 `shortlist_daily.track` 是 **F0 在庭做判断之前**填的,它**结构上不可能知道** T 和 basis
⇒ 硬填一个轨正是 F0 赋轨归零(08-27 起 core/swing 非持仓 0 只/日)的病根。

**不是「换个地方赋轨」** —— 本轮已撤回过两次赋轨方案(① `key_stocks` 加 track
② 档案 L2 赋轨),两次都不如「不赋轨」。

## 换成什么:三档窗口带 + 窗口上限

F0 不挑窗口,**把三档全摆出来**(`bands`):短 T≤5 / 中 T6-40 / 长 T>40 ——
每档用**该档的 k×ATR20 止损下限**各算一套 RR / 保本胜率 / 止损宽度 / 目标权重。
再由三档 RR 反解 **`t_max_td` = 几何撑得起的最长兑现窗口**(`rr_min_for_window` 的反函数)。

🔴 **零新常量**:三档边界取自 `realization.TRACK_WINDOW_BOUNDS`,k 取自
`volatility.STOP_FLOOR_ATR_K_BY_TRACK`,线取自 `_RR_ANCHORS` —— 全是已拍板值,一个没新加。

## 三个 realize 列的语义订正(pending_work#276 ⑥)

0176 给 `shortlist_daily` 也加了 `realize_window_td` / `realize_basis` / `realize_deadline`,
但 **F0 结构上填不出它们**。⇒ 本迁移把它们的 COMMENT 改写成真实语义:
**「在途下注的兑现承诺」= 从 `decisions` 回填**(这只票已有一笔在跑的承诺,几天到期、靠什么兑现),
不是 F0 自己的判断。写入方 = `evidence_pack_render`,**数据源 = `decisions`**。

## ⚠️ 为什么本迁移**不 drop** `track` / `track_affinity` / `multi_track` / `rank_in_track`

铁律 35 expand/contract:`record_decision` MCP 跑在 **Cowork 进程内**,
它的 `fetch_size_hint` 现在还按 `track` 查 —— 在 Cowork 重启之前 drop 掉这几列
= 2026-06-15 事故A 原样复刻(`UndefinedColumn` 全失败 15h40m)。
⇒ 本迁移只**停写**(落 NULL);**drop 归 0178,且必须在 Cowork 重启之后跑**。
唯一索引同批换成不含 `track` 的版本(一 code 一行,天然唯一)。

⚠️ `shortlist_daily` **无 view 依赖**(现查 `pg_views` 零命中)⇒ 铁律 33 不适用。
"""

from __future__ import annotations

from alembic import op

revision = "0177"
down_revision = "0176"
branch_labels = None
depends_on = None

_T = "shortlist_daily"
_T_MAX_STATES = ("bounded", "unbounded", "none", "unknown")


def upgrade() -> None:
    op.execute(f"ALTER TABLE {_T} ADD COLUMN IF NOT EXISTS t_max_td integer")
    op.execute(f"ALTER TABLE {_T} ADD COLUMN IF NOT EXISTS t_max_state text")
    op.execute(f"ALTER TABLE {_T} ADD COLUMN IF NOT EXISTS bands jsonb")
    op.execute(f"ALTER TABLE {_T} ADD COLUMN IF NOT EXISTS friction_share_pct numeric")
    op.execute(f"ALTER TABLE {_T} ADD COLUMN IF NOT EXISTS realize_clues jsonb")
    op.execute(
        f"ALTER TABLE {_T} ADD CONSTRAINT ck_{_T}_t_max_state "
        f"CHECK (t_max_state IS NULL OR t_max_state IN "
        f"({', '.join(repr(s) for s in _T_MAX_STATES)}))"
    )
    # 🔴 `bounded` 必带 T_max,其余三态必不带 —— 防「状态说 unknown 却填了个数」这类自相矛盾行
    op.execute(
        f"ALTER TABLE {_T} ADD CONSTRAINT ck_{_T}_t_max_pair "
        f"CHECK ((t_max_state = 'bounded') = (t_max_td IS NOT NULL))"
    )
    _comment(
        "t_max_td",
        "窗口上限(交易日)· 几何撑得起的最长兑现窗口 = rr_min_for_window 反函数 · DEC-203",
    )
    _comment(
        "t_max_state",
        "bounded=撑得起 t_max_td 以内 / unbounded=长档已达线无几何上限 / "
        "none=算得出 RR 但三档全不达线(结论) / unknown=三档 RR 全缺(缺数据)",
    )
    _comment(
        "bands",
        "三档窗口带几何 {short|mid|long: {rr, breakeven_p, stop_distance_pct, size_hint, "
        "sizing_basis, sizing_reason, sizing_binding}} · F0 不挑窗口,三档全摆(DEC-203 §3.6)",
    )
    _comment(
        "friction_share_pct",
        "双边显性摩擦吃掉目标收益的百分之几 · 只上卡面不进 RR 公式(DEC-203 §2 · 频率提到 ~50 次/年)",
    )
    _comment(
        "realize_clues",
        "四类兑现依据的线索(earnings/chain/capital/ignition)· F0 摆线索,填 T 和 basis 是庭的活",
    )
    # 🔴 语义订正:F0 结构上填不出自己的兑现窗口 —— 这三列是**在途下注承诺的回填**
    for col, txt in (
        (
            "realize_window_td",
            "【在途承诺回填 · 非 F0 判断】该 code 当前在途买入决策的兑现窗口(交易日)· "
            "源 = decisions · 让庭看见「这票已有一笔在跑的承诺」· DEC-203 pending_work#276⑥",
        ),
        (
            "realize_basis",
            "【在途承诺回填 · 非 F0 判断】该 code 当前在途买入决策的兑现依据 · 源 = decisions · "
            "basis 集中度按它算(cap 留 None · 占比上卡面裁量交庭 · SAME_INDUSTRY_CAP 先例)",
        ),
        (
            "realize_deadline",
            "【在途承诺回填 · 非 F0 判断】该 code 当前在途买入决策的兑现到期日 · 源 = decisions",
        ),
    ):
        _comment(col, txt)
    # 🔴 存量去重(建唯一键前必须先做,否则 CREATE UNIQUE INDEX 当场炸)
    #
    # 一票多轨 = 同一 (trade_date, code) 出现多行。现查 **30 组 / 1054 行**,
    # 且这些行的 `t1_alpha/t5_alpha/t20_alpha` **全部为 NULL**(名单只有 12 个交易日,t20 未到期)
    # ⇒ **去重不损失任何测量值**。
    # 而留着它们才是有害的:`payoff_ledger._backfill_table_tn` 按行回填 tN,
    # 一码多行 = 同一只票在全谱账本里被**重复计数**(轨越多权重越大)——
    # 那是一个从 0139 起就存在、只是因为多轨行少而没被读出来的静默缺陷。
    # 保留规则:优先留算得出 RR 的那行(信息多),同 RR 状态留 `MIN(id)`(确定性)。
    op.execute(
        f"""
        DELETE FROM {_T} a USING {_T} b
         WHERE a.trade_date = b.trade_date AND a.code = b.code AND a.id <> b.id
           AND ( (a.rr IS NULL AND b.rr IS NOT NULL)
              OR ((a.rr IS NULL) = (b.rr IS NULL) AND a.id > b.id) )
        """
    )
    # 唯一键去掉 track(一 code 一行)· 旧键 NULLS NOT DISTINCT 是为「无轨行」打的补丁,随轨一起退役
    op.execute(f"DROP INDEX IF EXISTS uq_{_T}_key")
    op.execute(f"CREATE UNIQUE INDEX uq_{_T}_key ON {_T} (trade_date, code)")
    op.execute(f"DROP INDEX IF EXISTS ix_{_T}_date_track")
    op.execute(f"CREATE INDEX ix_{_T}_date_tmax ON {_T} (trade_date, t_max_state)")
    _comment_track_deprecated()


def _comment(col: str, txt: str) -> None:
    op.execute(f"COMMENT ON COLUMN {_T}.{col} IS {_q(txt)}")


def _q(txt: str) -> str:
    return "'" + txt.replace("'", "''") + "'"


def _comment_track_deprecated() -> None:
    """停写四列打上「0178 drop」标记 —— 不许只停写不标(「标退役了事」是用户点名禁止的)。"""
    for col in ("track", "track_affinity", "multi_track", "rank_in_track"):
        _comment(
            col,
            f"🔴 DEC-203 §3.6 起**停写落 NULL**(轨是「这一笔」的属性,F0 判断前填不出)· "
            f"0178 在 Cowork 重启后 DROP(铁律 35 contract 段)· 历史行保留可读 · 列名 {col}",
        )


def downgrade() -> None:
    op.execute(f"DROP INDEX IF EXISTS ix_{_T}_date_tmax")
    op.execute(f"CREATE INDEX ix_{_T}_date_track ON {_T} (trade_date, track)")
    op.execute(f"DROP INDEX IF EXISTS uq_{_T}_key")
    op.execute(
        f"CREATE UNIQUE INDEX uq_{_T}_key ON {_T} (trade_date, code, track) NULLS NOT DISTINCT"
    )
    op.execute(f"ALTER TABLE {_T} DROP CONSTRAINT IF EXISTS ck_{_T}_t_max_pair")
    op.execute(f"ALTER TABLE {_T} DROP CONSTRAINT IF EXISTS ck_{_T}_t_max_state")
    for col in ("t_max_td", "t_max_state", "bands", "friction_share_pct", "realize_clues"):
        op.execute(f"ALTER TABLE {_T} DROP COLUMN IF EXISTS {col}")
