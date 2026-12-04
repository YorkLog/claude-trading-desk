"""线状态(待分流 / 派发确认 / 再吸筹 · DEC-312)与线的归属龙头 · 纯函数与读口(全仓多处读)· 0-LLM

🪦 **降腿作业已退场(W5j · 2026-11-23 · 重大修复「夜里不再出买单」)**:原 `direction_phase_leg_guard` 作业(每 15 分钟 22:00 ~ 09:59 ·
派发 / 待分流线内的在途 executable 买腿降 advisory + `event_inbox(plan_review · phase_distribute)` + 一庭日一行回执
`intraday_analysis(task_id='direction_phase_leg_guard')`)连同它的取腿 SQL、降腿 / 回执函数一并删 —— 夜里不再武装买入腿
(设计稿 `docs/audits/DESIGN-2026-11-18-desk-trader-night-prep.md` §16.1 第 1 行 · W0-SPEC §6.1 `night.buy_leg`),它守的对象没了;
执行官下单那一刻写口快核按同一把尺(`desk_floors.line_state_live` · 规则 `phase.line_state`)看所属对象的状态:待分流 = 必答读数、
不拦;题材簇 / 原因词线的派发确认 = 默认拦(先改判再买);板块的派发确认 = 必答读数、不拦(DEC-341 · DEC-342 A-10)。
下面「它治的病」「定」两节是那个作业的沿革,留作线状态判据的来历;线状态本体(`split_states` / `line_leaders` /
`load_split_states` 等)一字未动。

(原标题:簇判派发 ⇒ 簇内在途 executable 买腿降 advisory + 进庭必办 · DEC-237 ③ · 2026-09-24 · 承 DEC-229 ① 的机制,改归属粒度;
断板判据 DEC-239 D4 4.1 · 2026-09-25 · 簇 id 留痕 DEC-239 D3)

## 它治的病(三代)

- **DEC-229 ①(2026-09-16)**:300659 中孚信息 —— 09-15 夜研判场把方向 `cyber_security_situational_awareness`
  改判 `distribute`,09-16 10:06 甜点腿仍照响执行卡。存活核只撤三类硬事实,段位改判在腿级没有落点。
  ⇒ 本 job 出生:方向 `distribute` ⇒ 方向内在途 executable 买腿降 advisory(只降不撤)+ `plan_review`。
- **DEC-237 ③(2026-09-24 ·用户拍板 b)**:归属粒度错了。方向是研究单位(一条产业链跨十几个环),段位是博弈单位
  (主力在环里做周期)。09-24 现查 15 条 active 方向 **8 条 distribute**、1 条 early_markup;ai_compute_chain 方向级
  distribute 而其下 CPO 簇第 1 天 launch · 昨停溢价 +10%。按方向归属,方向内几乎所有在途买腿都被机械降级
  (09-23 XXXXXX 实发),而同一方向级标签对持仓又不连坐 —— 买卖两侧两种粒度。第一次真响(300659)响在一个
  DEC-233 三天后认定错判的方向段位上。
  ⇒ **归属改按主线簇**(`market_mainline_daily` · 涨停原因 / 概念聚簇 · 天然是环级粒度 · 0-LLM 每日机械产出);
  方向级 `cycle_phase` 退回研究层显示标签 + 研判场主攻排序输入,**不再机械降腿、不对持仓连坐**。
- **DEC-239 D4 4.1(2026-09-25)**:断板的旧判据「上一日龙头今日不在 `hit_codes`」把「龙头 +6% 未封板」也判成断板,
  而且它只能从**同 key 的前日行**取龙头 —— 第 2 批段一验证:真持续的 top-12 簇里 38% 当天没有同 key 前日行
  (合并吸收后代表概念天天换),这条判据对它们恒难命中。⇒ 新定义:**上一日龙头 ≥2 板 ∧(今日收跌 ≥ ½ 板幅 ∨ 炸板收阴)**,
  板幅按票的板别取(`ignition.board_limit_pct_from_code` · 主板 10 / 创业科创 20 / 北交所 30 / ST 5);
  上一日龙头**读今日行自己的 `cluster_history`**(簇档案按概念成员逐日记龙头与板数 · 不依赖前日行),缺才退到同 key 前日行。
- **DEC-257 方案 2(2026-09-29 ·用户拍板(略))· DEC-307(2026-10-26)**:主线表的行 = 题材(读数按归属票),
  本模块的派发判据(龙头断板读的 `cluster_history` 龙头 / 同键前日行、昨停溢价、ebb)按题材行判;同波龙头(`hit_codes[].wave_rank`)
  只进预裁角色档与高潮龙头通道,**不进派发判定**(`2026-09-29-mainline-cluster-rework/returns_eval.md`:龙头断板 t5 命中 − 无信号
  概念簇 −2.54% · 同波簇 +0.04%;题材行同一把尺重测 = `2026-10-26-theme-line/returns_eval_theme.md`)。

## 🔴 DEC-312(2026-10-28用户拍板 · 铁律 51)· 派发看**这条线自己的状态**(取代 DEC-283 R3(略)的判据对象 · 三态保留)

R3 要判的是「这条线有没有被派发」,量的却是昨日龙头一只票的价格 —— 10-28 机器人线龙头 603528 最低 −9.85% 而线内封板 13 → 53 家、
000678 晋级 5 板、炸板率 35% → 21%:线在扩张,R3 把整条线冻了一天。⇒ 判据换成线自己的四类读数(纯函数 `line_state.line_classes` ·
夜里本模块 / 白天 `desk_floors.line_state_live` 同一把尺):

| 类 | 读数(都按归属这条线的票 · DEC-306) |
|---|---|
| H 高度断层 | 线内今日最高封板 < 昨日线内最高封板 ∧ 昨日 ≥ 2 板(有人接上高度 = 换龙 ⇒ 不成立 · 今日 0 封板只算 B) |
| B 广度收缩 | 封板家数 ≤ 昨日 × 0.5 ∧ 昨日 ≥ 3 家(盘中另比今日峰值) |
| L 亏钱效应 | 炸板率 ≥ 40%(分母 ≥ 5)∨ 线内跌停 ≥ 2 |
| M 昨停股今日亏钱 | 本线昨停溢价 − 全市场 < −2 × 全市场横截面 sd / √n ∧ n ≥ 5(DEC-272 ② 口径)∨ 昨日本线涨停今日大面(≤ −半个板幅)≥ 2 |

| 态 | 何时 | 机器段位提示 | 腿 |
|---|---|---|---|
| **线待分流**(`pending`)| 最新数据日 ≥ 2 类同时成立(且前一日不是) | `unknown` + 解判读数(次日线状态) | 线内在途 executable 买腿降 advisory(**只降不撤** · 待分流当天不新买) |
| **派发确认**(`distribute` · `line_state_confirmed`)| 连续两个数据日 ≥ 2 类 | `distribute`(禁新买 · 持仓必出终态) | 同上(幂等) |
| **再吸筹**(`reclaim`)| 前一日待分流 ∧ 今日 < 2 类 ∧ 封板家数 ≥ 前一日 | `early_markup`(战法 ③ 弱转强可买 · 庭 / 执行官须 ≥2 条读数)| 不自动升回(只降不撤 · 庭重新出单) |

龙头断板(纯函数 `leader_break` · 上一日龙头 ≥2 板 ∧ 今日未封 ∧ 收跌 ≥ ½ 板幅 ∨ 炸板收阴)与换龙**只作读数**附在依据后。
DEC-235「下单夜写死的龙头断板证伪」(`plan_falsifier` `kind='leader_break'`)是单张庭单自己写的证伪条件 —— 🔴 DEC-312 起只许写**本票**
(写别的票拒收 · 线的事用 `cluster_count`)。`#873` 日线触板认炸板照旧(龙头断板读数用)。

## 定(只降不撤 · 机械动作不是判断)

- **簇成员**(纯函数 `cluster_members`):当日 `hit_codes ∪ first_boards ∪ second_boards ∪ high_boards ∪ surge_codes`。
  票不在任何簇 ⇒ 不归本 job 管(票级段与庭裁),**不按方向 key_stocks 兜底**(那正是被改掉的粒度)。
- 动作:`tier → 'advisory'`(执行卡 ⇒ 信息卡 · 腿与预案都不撤、不改价),`confirm` 追加审计段
  `[日期 簇 X#<cluster_id> 判派发(判据)⇒ 降 advisory · DEC-237 ③ / DEC-229 ①]`,镜像同步;写 `event_inbox(plan_review,
  direction='phase_distribute')`(payload 带 `cluster_id`)让庭必办(consume 才销)。
- 升回:庭复审认为簇判读错 ⇒ 按 DEC-211 载体唯一重新 `record_trade_plan`;本模块**不自动升回**。
- 幂等:`confirm` 已含 `DEC-229 ①` 的腿跳过(新旧审计段都含这四个字);同一预案同日 `event_inbox` 唯一键去重。

## 跑在哪

🪦 作业已退场(见抬头)。本模块只剩纯函数与读口,由庭 / 写口 / 证据包 / 网页等读方各自调用。
"""

from __future__ import annotations

from datetime import date as date_type
from typing import Any

from src.core.logging import get_logger

logger = get_logger("rule_engine")

#: 幂等判据锚(新旧审计段都含它 · 别改:改了存量已降的腿会被再降一次)
AUDIT_TAG = "DEC-229 ①"
#: 本代归属规则的 DEC 号(审计段 / 事件 payload 用)
RULE_TAG = "DEC-237 ③"
#: 断板判据(DEC-239 D4 4.1 · 常量登记 `constant_registry`):上一日龙头至少几板才谈「断板」
LEADER_BREAK_MIN_BOARDS = 2
#: 断板判据:今日收跌 ≥ 这个比例 × 该票板幅(主板 10% ⇒ 收跌 ≥5%)即断板;炸板收阴另算一路
LEADER_BREAK_DROP_FRAC = 0.5

#: 🔴 DEC-283 R3:取**最近三个**数据日(断板次日分流要看「前天的龙头昨天断没断 + 今天怎么走」)· 变量名沿用(读方多)
_SQL_MAINLINE_LATEST_TWO = """
WITH days AS (
    SELECT DISTINCT trade_date FROM market_mainline_daily
    WHERE trade_date <= %(today)s ORDER BY trade_date DESC LIMIT 3
)
SELECT m.trade_date, m.cluster_id, m.cluster_key, m.cluster_name, m.labels, m.phase_reading, m.premium_yesterday,
       m.premium_n, m.market_premium, m.premium_negative_sig,
       m.leader_code, m.leader_name, m.leader_boards, m.hit_codes, m.first_boards, m.second_boards, m.high_boards,
       m.surge_codes, m.cluster_history,
       -- 2026-09-27(DEC-253 同批)· 预裁 `face_from_mainline` 读这五列而此前没选 ⇒ 簇名次恒 999(排序项死)、
       -- 机械默认行「主线第几天 · 峰几家 · 炸板率 · 家数」恒印 —(DEC-243 上线起)· 高潮龙头通道的名次条件恒不成立
       m.rank, m.blowup_rate, m.streak_days, m.peak_up_in_window, m.n_up,
       -- 2026-10-14 · 窗内点火天数:> streak_days ⇒ 预裁行印「非首波」(簇编号重开时「第 1 天」≠ 题材第 1 天)
       m.days_in_window
FROM market_mainline_daily m JOIN days d ON d.trade_date = m.trade_date
ORDER BY m.trade_date DESC, m.rank
"""

#: W2a · 同上,只取截至 `as_of` 已落库的页(`created_at ≤ as_of` · 回放与盘中读方用)
_SQL_MAINLINE_LATEST_TWO_ASOF = _SQL_MAINLINE_LATEST_TWO.replace(
    "WHERE trade_date <= %(today)s ORDER BY",
    "WHERE trade_date <= %(today)s AND created_at <= %(t)s ORDER BY",
).replace(
    "FROM market_mainline_daily m JOIN days d ON d.trade_date = m.trade_date",
    "FROM market_mainline_daily m JOIN days d ON d.trade_date = m.trade_date WHERE m.created_at <= %(t)s",
)

#: 上一日龙头的今日行情(断板判据的分母侧)· 涨跌幅按 daily_quotes 前收算 · 炸板状态读 limit_list_daily 同日行
_SQL_LEADER_QUOTES = """
WITH q AS (
  SELECT code, trade_date, open, high, low, close, adj_factor,
         LAG(close) OVER (PARTITION BY code ORDER BY trade_date) AS prev_close,
         LAG(adj_factor) OVER (PARTITION BY code ORDER BY trade_date) AS prev_af
    FROM daily_quotes
   WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s AND trade_date >= %(d)s::date - 20
)
SELECT q.code, q.trade_date, q.open, q.high, q.low, q.close,
       -- 前收按复权因子折到当日口径(除权日涨跌幅 / 涨停价不被假跳空骗)
       CASE WHEN q.prev_af > 0 AND q.adj_factor > 0 THEN q.prev_close * q.prev_af / q.adj_factor ELSE q.prev_close END
           AS prev_close,
       CASE WHEN q.prev_close > 0 THEN
           (q.close / (CASE WHEN q.prev_af > 0 AND q.adj_factor > 0 THEN q.prev_close * q.prev_af / q.adj_factor
                            ELSE q.prev_close END) - 1.0) * 100.0 END AS pct,
       l.limit_status
  FROM q
  LEFT JOIN limit_list_daily l ON l.code = q.code AND l.trade_date = q.trade_date
 WHERE q.trade_date = ANY(%(days)s)
"""


def audit_tag(
    cluster_key: str, today: date_type, why: str = "", cluster_id: int | None = None
) -> str:
    ident = f"{cluster_key}#{cluster_id}" if cluster_id is not None else cluster_key
    head = "线待分流" if "待分流" in why else "判派发"
    return f"[{today.isoformat()} 簇 {ident} {head}({why})⇒ 降 advisory · {RULE_TAG} / {AUDIT_TAG} · DEC-312]"


def _codes_of(v: Any) -> set[str]:
    """jsonb 列的三种形状(`[code,…]` / `[{code,…},…]` / None)⇒ code 集合(纯函数)."""
    out: set[str] = set()
    for e in v or []:
        c = e.get("code") if isinstance(e, dict) else e
        if c:
            out.add(str(c))
    return out


def cluster_members(row: dict[str, Any]) -> set[str]:
    """簇成员 = hit ∪ first ∪ second ∪ high ∪ surge(纯函数)."""
    out: set[str] = set()
    for k in ("hit_codes", "first_boards", "second_boards", "high_boards", "surge_codes"):
        out |= _codes_of(row.get(k))
    return out


def prev_leader_of(
    today_row: dict[str, Any], prev_day: date_type | None, prev_row: dict[str, Any] | None = None
) -> dict[str, Any] | None:
    """上一日龙头(纯函数 · 旧口径:簇档案按概念成员算):读今日行 `cluster_history` 里 d == prev_day 的项,缺才退到同 key 前日行。

    🔴 DEC-306(2026-10-26)起**生产不再走这里**:`split_states` 一律传入 `line_leaders` 算的**归属龙头**(归这条线的涨停票里的龙头),
    本函数只给离线复算脚本(`scripts/skill_recompute/b9_lm_pg_cluster_distribute.py`)与单测用(旧兜底方 `cluster_distributing` 2026-10-29 已删)。"""
    if prev_day is not None:
        want = prev_day.isoformat()
        for e in today_row.get("cluster_history") or []:
            if isinstance(e, dict) and str(e.get("d")) == want and e.get("leader"):
                return {"code": str(e["leader"]), "boards": int(e.get("boards") or 0)}
    if prev_row and prev_row.get("leader_code"):
        return {
            "code": str(prev_row["leader_code"]),
            "boards": int(prev_row.get("leader_boards") or 0),
            "name": prev_row.get("leader_name") or "",
        }
    return None


def leader_break(
    leader: dict[str, Any] | None,
    today_hit: set[str],
    quote: dict[str, Any] | None,
    board_pct: float | None,
) -> str | None:
    """龙头断板(DEC-239 D4 4.1 · 纯函数):上一日龙头 ≥2 板 ∧ 今日未封板 ∧(收跌 ≥ ½ 板幅 ∨ 炸板收阴)· 返判据句或 None.

    - 龙头首板(boards < LEADER_BREAK_MIN_BOARDS)不谈断板;今日仍在簇 hit(封板)不判;
    - `quote` = {pct(%), open, close, limit_status};缺 pct ⇒ 不判(no_data 不猜);
    - `board_pct` 小数板幅(0.10 / 0.20 / 0.30 / 0.05)· None 按主板 0.10;
    - **+6% 未封板不是断板**(反向单测钉住)。
    """
    if not leader or int(leader.get("boards") or 0) < LEADER_BREAK_MIN_BOARDS:
        return None
    code = str(leader.get("code") or "")
    if not code or code in today_hit:
        return None
    if not quote or quote.get("pct") is None:
        return None
    pct = float(quote["pct"])
    boards = int(leader.get("boards") or 0)
    width = float(board_pct if board_pct is not None else 0.10) * 100.0
    if pct <= -LEADER_BREAK_DROP_FRAC * width:
        return f"龙头 {code}({boards} 板)断板 · 收跌 {pct:+.1f}% ≥ ½ 板幅 {width:.0f}%"
    o, c = quote.get("open"), quote.get("close")
    blown = str(quote.get("limit_status") or "") == "Z" or touched_limit_not_sealed(
        quote, board_pct
    )
    if blown and o is not None and c is not None and float(c) < float(o):
        return f"龙头 {code}({boards} 板)炸板收阴 {pct:+.1f}%"
    return None


def touched_limit_not_sealed(quote: dict[str, Any] | None, board_pct: float | None) -> bool:
    """日线触板未封(`#873` · 纯函数):最高 ≥ 交易所涨停价(前收 × (1+板幅) 四舍五入到分)∧ 收盘 < 最高."""
    from decimal import ROUND_HALF_UP, Decimal

    if not quote:
        return False
    hi, c, pc = quote.get("high"), quote.get("close"), quote.get("prev_close")
    if hi is None or c is None or pc is None or float(pc) <= 0:
        return False
    w = Decimal(str(board_pct if board_pct is not None else 0.10))
    lim = (Decimal(str(float(pc))) * (1 + w)).quantize(Decimal("0.01"), ROUND_HALF_UP)
    return Decimal(str(float(hi))) >= lim - Decimal("0.005") and float(c) < float(hi)


SPLIT_EPS = 0.005


# 🪦 `split_outcome`(DEC-283 R3 断板次日分流:收回 / 破位 / 待定)与 `cluster_distributing`(簇按龙头断板判派发)
#    于 2026-10-29 删(规则时效收尾):DEC-312(2026-10-28)起派发 / 待分流看**本线线状态**四类(`split_states` · `line_state`),
#    龙头断板只是 H 类里的一个事实(读数照印在 `split_states` 的依据句里);两函数生产零调用、只剩单测在钉 R3 时期判据。
#    `SPLIT_EPS` 留着(`tactic_events.below_level` 关键位破 / 守住 / 收回在用 · 判据五件已登记);`prev_leader_of` / `leader_break` / `relay_members` 留着
#    (`split_states` 与 `scripts/skill_recompute/b9_lm_pg_cluster_distribute.py` 在用)。别从 git 历史把龙头判法接回降腿 / 写口。




def relay_members(leader: dict[str, Any] | None, hit_codes: Any) -> list[dict[str, Any]]:
    """断板日同簇「接棒者」(纯函数 · Q4 回测严口径):今日封板成员里板数 ≥ 上一日龙头板数的票(不含龙头本身 · 板数降序)."""
    if not leader:
        return []
    lb_n = int(leader.get("boards") or 0)
    lc = str(leader.get("code") or "")
    out: list[dict[str, Any]] = []
    for e in hit_codes or []:
        if not isinstance(e, dict) or not e.get("code") or str(e["code"]) == lc:
            continue
        b = int(e.get("boards") or 0)
        if lb_n and b >= lb_n:
            out.append({"code": str(e["code"]), "name": str(e.get("name") or ""), "boards": b})
    return sorted(out, key=lambda x: -x["boards"])


#: R3 龙头取数(DEC-306):最近三个数据日的当日真涨停(`leader_of` 要的列)
_SQL_UPS_DAYS = """
SELECT trade_date, code, stock_name, limit_status, limit_times, first_time, open_times, fd_amount, float_mv
FROM limit_list_daily WHERE trade_date = ANY(%(days)s) AND limit_status = 'U'
"""

#: DEC-312 线状态 · 同三日的炸板(Z)/ 跌停(D)行(亏钱效应 L 类)
_SQL_ZD_DAYS = """
SELECT trade_date, code, stock_name, limit_status FROM limit_list_daily
WHERE trade_date = ANY(%(days)s) AND limit_status IN ('Z', 'D')
"""

#: 「真成交」谓词(`analytics.consensus.is_traded` 同一把尺:量 · 额 · 最高价都 > 0 · 停牌日 `daily_quotes` 照落一行)
_TRADED = (
    "(COALESCE({q}.volume, 0) > 0 AND COALESCE({q}.amount, 0) > 0 AND COALESCE({q}.high, 0) > 0)"
)
#: 🔴 台账 #1250 C · 这几天停牌、且停牌前最后一个真成交日是涨停的票 + 那天的板数(H 类:停牌的票今天不带任何信息;
#:    它的高度挂在停牌里,复牌那天照常比)· 往回找最后成交日限 60 自然日(更久的停牌 = 重组类 · 不再挂高度)
_SQL_HALTED_HEIGHTS = f"""
SELECT q.trade_date, q.code, y.limit_times AS boards
FROM daily_quotes q
JOIN LATERAL (
    SELECT z.trade_date FROM daily_quotes z
     WHERE z.code = q.code AND z.trade_date < q.trade_date AND z.trade_date >= q.trade_date - 60
       AND {_TRADED.format(q="z")}
     ORDER BY z.trade_date DESC LIMIT 1
) lt ON TRUE
JOIN limit_list_daily y ON y.code = q.code AND y.trade_date = lt.trade_date AND y.limit_status = 'U'
WHERE q.trade_date = ANY(%(days)s) AND NOT {_TRADED.format(q="q")}
"""


# rule:phase.line_state
def build_line_days(
    days: list[Any],
    ups_by_day: dict[Any, list[dict[str, Any]]],
    zd_by_day: dict[Any, list[dict[str, Any]]],
    homes_by_day: dict[Any, dict[str, Any]],
    homes: dict[str, Any],
    rows: list[dict[str, Any]],
    pct_by_day: dict[Any, dict[str, float]] | None = None,
    halted_by_day: dict[Any, dict[str, int]] | None = None,
) -> dict[Any, dict[str, Any]]:
    """每个数据日 × 每条线的线读数 `LineDay`(纯函数 · DEC-312)· 归属按那一天的归属认(缺 ⇒ 最新日).

    大面 = 前一日归本线的涨停票今日跌到 ≤ −半个板幅(`pct_by_day[日][码]` · 复权涨跌幅 %)· 前一日或涨跌幅缺 ⇒ None(不判)。
    溢价 = 主线页那一天这条线的 `premium_negative_sig`(DEC-272 ② 显著转负口径)。
    🔴 台账 #1250 C:`halted_by_day` = {日: {停牌票: 停牌前最后一个成交日的涨停板数}}(`_SQL_HALTED_HEIGHTS`)⇒ 每条线的
    `LineDay` 带上逐票板数(`boards`)· 本线停牌票的高度(`halted_heights`)· 当天全部停牌票(`halted_codes`)——
    H 类判「昨日最高板」时剔掉今天停牌的票、复牌那天按停牌前板数照常比(`line_state.prev_height`)。
    """
    from src.db.ignition import board_limit_pct_from_code
    from src.fetch.line_state import LineDay

    pcts = pct_by_day or {}
    prem = {
        (r["trade_date"], str(r.get("cluster_key") or "")): r.get("premium_negative_sig")
        for r in rows
    }
    out: dict[Any, dict[str, Any]] = {}
    for i, d in enumerate(days):
        hd = homes_by_day.get(d) or homes
        acc: dict[str, dict[str, Any]] = {}

        def _ck(code: str, _hd: dict[str, Any] = hd) -> str | None:
            h = _hd.get(code)
            return str(h.cluster_key) if h is not None and h.cluster_key else None

        boards_by: dict[str, list[tuple[str, int]]] = {}
        for u in ups_by_day.get(d) or []:
            ck = _ck(str(u.get("code") or ""))
            if ck:
                a = acc.setdefault(ck, {"n_up": 0, "max_board": 0, "n_blow": 0, "n_ld": 0})
                a["n_up"] += 1
                a["max_board"] = max(a["max_board"], int(u.get("limit_times") or 1))
                boards_by.setdefault(ck, []).append(
                    (str(u.get("code")), int(u.get("limit_times") or 1))
                )
        halted = (halted_by_day or {}).get(d) or {}
        halted_by: dict[str, list[tuple[str, int]]] = {}
        for c, b in halted.items():
            ck = _ck(str(c))
            if ck:
                halted_by.setdefault(ck, []).append((str(c), int(b)))
        for z in zd_by_day.get(d) or []:
            ck = _ck(str(z.get("code") or ""))
            if ck:
                a = acc.setdefault(ck, {"n_up": 0, "max_board": 0, "n_blow": 0, "n_ld": 0})
                a["n_blow" if z.get("limit_status") == "Z" else "n_ld"] += 1
        big: dict[str, int | None] = {}
        if i >= 1 and d in pcts:
            pd_ = days[i - 1]
            hp = homes_by_day.get(pd_) or homes
            for u in ups_by_day.get(pd_) or []:
                c = str(u.get("code") or "")
                h = hp.get(c)
                if h is None or not h.cluster_key:
                    continue
                ck = str(h.cluster_key)
                v = pcts[d].get(c)
                if v is None:
                    continue
                bp = board_limit_pct_from_code(c, str(u.get("stock_name") or ""))
                if bp is None:
                    continue  # 板幅认不出 ⇒ 这只不计大面(不猜板幅)
                big[ck] = (big.get(ck) or 0) + (1 if v <= -(bp * 100.0 / 2.0) else 0)
        # 🔴 DEC-326(2026-11-02):∪ 前一日有归本线涨停的线(`big` 的键)—— 今天一家没封、不在主线页的线也有一行读数
        #    (封板 0 · 炸板 / 跌停照计 · 昨停股今日大面照算),否则「次日仍 ≥2 类」在这种线上无处可判(10-28 零售 #710)
        #    台账 #1250 C:∪ 有本线停牌票的线(高度挂在停牌里 · 次日复牌要比得到)
        for ck in set(acc) | {k for (dd, k) in prem if dd == d and k} | set(big) | set(halted_by):
            a = acc.get(ck) or {"n_up": 0, "max_board": 0, "n_blow": 0, "n_ld": 0}
            pn = prem.get((d, ck))
            out.setdefault(d, {})[ck] = LineDay(
                n_up=a["n_up"],
                max_board=a["max_board"],
                n_blow=a["n_blow"],
                n_limit_down=a["n_ld"],
                big_loss=big.get(ck) if (i >= 1 and d in pcts) else None,
                premium_neg=(bool(pn) if pn is not None else None),
                boards=tuple(sorted(boards_by.get(ck, []))),
                halted_heights=tuple(sorted(halted_by.get(ck, []))),
                halted_codes=frozenset(str(c) for c in halted),
            )
    return out


# rule:line.leader_judged_branch
def line_leaders(
    ups_by_day: dict[Any, list[dict[str, Any]]],
    homes: dict[str, Any],
    homes_by_day: dict[Any, dict[str, Any]] | None = None,
    rulings: dict[Any, dict[str, dict[str, Any]]] | None = None,
) -> dict[Any, dict[str, dict[str, Any]]]:
    """每个数据日 × 每条线的**归属龙头**(纯函数 · DEC-306):那天真涨停、且按 `home_line` 归这条线的票里
    `market_mainline_daily.leader_of` 同一把尺(连板 → 首封 → 封单 / 流通)选出的那只 ⇒ {日: {cluster_key: {code, name, boards, …}}}.

    🔴 评审 M1(2026-10-26):**每天的龙头按那一天的归属认**(`homes_by_day[日]` · 龙头身份是那天的事实)—— 用最新一天的归属认
    前两天的龙头,最新一天一条新快讯就能把龙头挪出线、「龙头断板」漏判(买入侧放行);缺那一天 ⇒ 退回 `homes`。
    夜里认的「上一日龙头」与建页写的龙头由此同一个答案(🔴 DEC-312 起白天快核看线状态 `desk_floors.line_state_live`,不再按龙头拦)。
    挂名成员(同花顺把它放在这个概念里、涨停原因却指向别处 · 600178 型)不当这条线的龙头。

    🔴 DEC-311 ①(2026-10-28):`rulings` = `line_leader_ruling.load_leader_rulings`(研判场裁的龙头 · {日: {cluster_key: 行}})——
    裁了且裁定那只当天仍是本线涨停票、板数在最高一档 ⇒ 用它(项上 `ruled=True` · `machine_code` = 机器选的那只);
    裁定失效(不在本线涨停 / 不够格)或没裁 ⇒ 机器龙头(旧口径 · 不比现在更松)。R3 夜判与次日快核都从这里取 ⇒ 同一个答案。
    """
    from src.db.line_leader_ruling import tier_ok
    from src.fetch.market_mainline_daily import leader_of

    out: dict[Any, dict[str, dict[str, Any]]] = {}
    for d, ups in ups_by_day.items():
        by: dict[str, list[dict[str, Any]]] = {}
        day_homes = (homes_by_day or {}).get(d) or homes
        for u in ups:
            h = day_homes.get(str(u.get("code") or ""))
            if h is not None and h.cluster_key:
                by.setdefault(h.cluster_key, []).append(u)
        day_rul = (rulings or {}).get(d) or {}
        res: dict[str, dict[str, Any]] = {}
        for ck, lst in by.items():
            mech = leader_of(lst)
            if not mech:
                continue
            r = day_rul.get(ck)
            pick = (
                next((u for u in lst if str(u.get("code")) == str(r.get("leader_code"))), None)
                if r
                else None
            )
            mx = max(int(u.get("limit_times") or 1) for u in lst)
            if pick is not None and (ld := leader_of([pick])) and tier_ok(int(ld["boards"]), mx):
                ld = dict(ld)
                ld["ruled"] = True
                ld["machine_code"] = mech["code"]
                ld["ruled_by"] = (r or {}).get("source_task")
                res[ck] = ld
            else:
                res[ck] = mech
        out[d] = res
    return out


# rule:phase.line_state
def split_states(
    rows: list[dict[str, Any]],
    quotes: dict[str, dict[str, Any]] | None = None,
    homes: dict[str, Any] | None = None,
    *,
    prev_quotes: dict[str, dict[str, Any]] | None = None,
    leaders: dict[Any, dict[str, dict[str, Any]]] | None = None,
    ups_by_day: dict[Any, list[dict[str, Any]]] | None = None,
    line_days: dict[Any, dict[str, Any]] | None = None,
    thresholds: dict[str, float] | None = None,
    prior_memos: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """🔴 DEC-312 线状态三态(纯函数 · 2026-10-28 取代 DEC-283 R3 的龙头判法 · 判据见 `src/fetch/line_state.py`)

    🔴 DEC-312:态由**这条线自己的四类读数**定(H 高度 · B 广度 · L 亏钱效应 · M 溢价 · 两类同时成立 = 待分流 ·
    连续两日 = 派发确认 · 之后 <2 类且封板不少于昨日 = 再吸筹)· `line_days` = `build_line_days` 的结果(缺 ⇒ 只按涨停行算 H / B)。
    龙头断板 / 换龙只作读数附在依据后。最近三日主线行 ⇒ {'distribute': …, 'pending': …, 'reclaim': …},
    每态 {簇键: (成员, 依据, cluster_id)}:

    - `pending`  = 最新日 ≥2 类(前一日不是)⇒ 线待分流(依据以 `line_state.PENDING_MARK` 开头)
    - `distribute` = 连续两个数据日 ≥2 类 ⇒ 派发确认(`line_state_confirmed`)
    - `reclaim`  = 前一日待分流 ∧ 今日 <2 类 ∧ 封板家数 ≥ 前一日 ⇒ 再吸筹
    `quotes` / `prev_quotes` = 龙头最新日 / 上一数据日行情(只给龙头断板读数用 · 缺 ⇒ 读数不印,不影响线状态)。

    🔴 DEC-306(2026-10-26用户拍板(略)· 取代 DEC-302 ② 主簇判法与 DEC-273 Q1 按原因排除):
    `homes` = {码: `home_line.Home`}(最新数据日 · 全系统同一份)· 每态的「成员」= **归这条线的票**(只此一条 · 没有旁簇选主簇);
    挂名成员(在本行概念里、却归别线 / 无线)落 `<态>_side`(只印读数)。`leaders` = `line_leaders` 的结果(归属龙头 ·
    缺 ⇒ 从 `ups_by_day` 现算)· `ups_by_day` = {日: 当日真涨停行}(龙头今天封没封、接棒读数用)。
    返回体另带 `homes` / `leaders` / `data_day`(读方印「归哪条线」「上一日龙头」用)。
    """
    out: dict[str, Any] = {
        "distribute": {},
        "pending": {},
        "reclaim": {},
        "distribute_side": {},
        "pending_side": {},
        "reclaim_side": {},
        "homes": dict(homes or {}),
        "leaders": {},
        "data_day": None,
        # 🔴 DEC-341 · 包 B1:每条线收盘那一拍的机器初判(`line_state.judge_state` · beat=day)与防抖记忆(盘中第一拍接它)
        "verdicts": {},
        "memos": {},
    }
    if not rows:
        return out
    from src.db.ignition import board_limit_pct_from_code

    homes = homes or {}
    ups = ups_by_day or {}
    lead = leaders if leaders is not None else line_leaders(ups, homes)
    out["leaders"] = lead
    days = sorted({r["trade_date"] for r in rows})
    latest = days[-1]
    out["data_day"] = latest
    prev_day = days[-2] if len(days) >= 2 else None
    prev2_day = days[-3] if len(days) >= 3 else None
    today_rows = [r for r in rows if r["trade_date"] == latest]
    up_today = {str(u.get("code")) for u in ups.get(latest) or []}
    boards_today = {
        str(u.get("code")): (int(u.get("limit_times") or 1), str(u.get("stock_name") or ""))
        for u in ups.get(latest) or []
    }

    def _bp(ld: dict[str, Any] | None) -> float | None:
        return board_limit_pct_from_code(ld["code"], str(ld.get("name") or "")) if ld else None

    # rule:phase.distribute_primary_cluster
    # 🔴 DEC-312(2026-10-28):态按线状态判 · 龙头断板只作读数
    from src.fetch.line_state import (
        BEAT_DAY,
        LINE_PENDING_MIN_CLASSES,
        LineDay,
        judge_state,
        line_classes,
        rule_set_for,
    )

    ld_all = line_days
    if ld_all is None:
        ld_all = {}
        for dd in days:
            for ck_, a in _ups_line_counts(ups.get(dd) or [], homes).items():
                ld_all.setdefault(dd, {})[ck_] = LineDay(n_up=a[0], max_board=a[1])
    out["line_days"] = ld_all
    out["classes"] = {}
    on_page = {str(r["cluster_key"]) for r in today_rows}
    gone_rows: list[dict[str, Any]] = []
    if prev_day is not None:
        for r in rows:
            ck = str(r["cluster_key"])
            if r["trade_date"] != prev_day or ck in on_page:
                continue
            p_ld = (ld_all.get(prev_day) or {}).get(ck)
            p2_ld = (ld_all.get(prev2_day) or {}).get(ck) if prev2_day is not None else None
            if (
                p_ld is not None
                and len(line_classes(p_ld, p2_ld, thresholds=thresholds))
                >= LINE_PENDING_MIN_CLASSES
            ):
                gone_rows.append(r)
    for r in today_rows + gone_rows:
        ck = str(r["cluster_key"])
        gone = r["trade_date"] != latest
        cid = r.get("cluster_id")
        cid_i = int(cid) if cid is not None else None
        members = {c for c, h in homes.items() if h.cluster_key == ck}  # DEC-306 · 只此一条线
        # 挂名(归别线 / 无线)⇒ 只印读数 · 不在页上的线 = 上一日页上的成员
        side = cluster_members(r) - members
        t_ld = (ld_all.get(latest) or {}).get(ck)
        if t_ld is None:
            if not gone:
                continue
            # 今天这条线一点动静都没有
            t_ld = LineDay(n_up=0, max_board=0, n_blow=0, n_limit_down=0)
        p_ld = (ld_all.get(prev_day) or {}).get(ck) if prev_day is not None else None
        p2_ld = (ld_all.get(prev2_day) or {}).get(ck) if prev2_day is not None else None
        # 🔴 DEC-341 · 包 B1 组 B1:夜里与盘中同一把尺 `judge_state`(一天 = 一拍)· 上一数据日先判(记忆)再判最新一日
        # 🔴 评审回修 3:记忆先取上一交易日留下的状态(线表那天最后一拍 · `prior_memos` · 与簇 / 板块同一个取法)——
        #    三日页只有两天深度,判前一日时从头判会把「派发确认」降成「待分流」;取不到才退回三日页从头判
        pm = (prior_memos or {}).get(ck)
        use_prior = (
            pm is not None and prev_day is not None and getattr(pm, "day", None) == str(prev_day)
        )
        v_p = (
            None
            if use_prior
            else judge_state(
                p_ld,
                p2_ld,
                memo=None,
                beat=BEAT_DAY,
                at="15:00",
                day=str(prev_day),
                thresholds=thresholds,
                rule_set=rule_set_for(p_ld),
            )
            if (p_ld is not None and p2_ld is not None)
            else None
        )
        v_t = judge_state(
            t_ld,
            p_ld,
            memo=pm if use_prior else (v_p.memo if v_p is not None else None),
            beat=BEAT_DAY,
            at="15:00",
            day=str(latest),
            thresholds=thresholds,
            rule_set=rule_set_for(t_ld),
        )
        out["classes"][ck] = dict(v_t.classes)
        out["verdicts"][ck] = v_t
        out["memos"][ck] = v_t.memo
        state = _NIGHT_STATE_KEY.get(v_t.state)
        why = v_t.why
        if state is None:
            continue
        if gone:
            why += " 〔今天这条线不在主线页 · 照这条线的成员算 · DEC-326〕"
        # 读数:上一日龙头今天断没断 · 换龙(只印 · 不定态)
        leader = (lead.get(prev_day) or {}).get(ck) if prev_day is not None else None
        if leader:
            lb = leader_break(leader, up_today, (quotes or {}).get(leader["code"]), _bp(leader))
            if lb:
                relay = relay_members(
                    leader,
                    [
                        {"code": c, "name": boards_today[c][1], "boards": boards_today[c][0]}
                        for c in sorted(members & up_today)
                    ],
                )
                why += (
                    f" 〔读数:{lb}"
                    + (
                        " · 换龙:" + " / ".join(f"{x['code']}({x['boards']} 板)" for x in relay)
                        if relay
                        else ""
                    )
                    + "〕"
                )
        out[state][ck] = (set(members), why, cid_i)
        if side:
            out[f"{state}_side"][ck] = (set(side), why, cid_i)
    return out


#: 机器初判 ⇒ 夜里三态的旧键(读方照旧读 distribute / pending / reclaim · 正常不进)
_NIGHT_STATE_KEY: dict[str, str] = {
    "distribution": "distribute",
    "pending_split": "pending",
    "reaccumulate": "reclaim",
}


def _ups_line_counts(
    ups: list[dict[str, Any]], homes: dict[str, Any]
) -> dict[str, tuple[int, int]]:
    """某日归属涨停 ⇒ {线键: (封板家数, 最高板)}(纯函数 · `line_days` 缺时的兜底)."""
    acc: dict[str, list[int]] = {}
    for u in ups:
        h = homes.get(str(u.get("code") or ""))
        if h is None or not h.cluster_key:
            continue
        a = acc.setdefault(str(h.cluster_key), [0, 0])
        a[0] += 1
        a[1] = max(a[1], int(u.get("limit_times") or 1))
    return {k: (v[0], v[1]) for k, v in acc.items()}


def distributing_clusters(
    rows: list[dict[str, Any]],
    quotes: dict[str, dict[str, Any]] | None = None,
    homes: dict[str, Any] | None = None,
    *,
    prev_quotes: dict[str, dict[str, Any]] | None = None,
    ups_by_day: dict[Any, list[dict[str, Any]]] | None = None,
) -> dict[str, tuple[set[str], str, int | None]]:
    """派发确认的线(R3 · `split_states` 的 distribute 态)· 键按最新一日行的顺序(名次最好的在前)."""
    return split_states(rows, quotes, homes, prev_quotes=prev_quotes, ups_by_day=ups_by_day)[
        "distribute"
    ]


def load_distributing_clusters(
    cur: Any, d: date_type, codes: Any = None
) -> tuple[
    list[dict[str, Any]], dict[str, dict[str, Any]], dict[str, tuple[set[str], str, int | None]]
]:
    """主线表 ≤ d 最近两日 + 上一日龙头当日行情 ⇒ (两日行, 龙头行情, `distributing_clusters`)· `cur` 须 dict_row.

    夜闸本 job 与证据包主线页「读数」列同用这一处(2026-10-08 · 10-07 夜机器人簇:夜闸 / 预裁按昨日词族龙头
    603949 跌停判派发,主线页却只印「高潮」、还把 603949 列成「簇外高标」⇒ 研判场以为机器漏判)。
    """
    rows, quotes, states = load_split_states(cur, d, codes)
    return rows, quotes, states["distribute"]


def load_split_states(
    cur: Any, d: date_type, codes: Any = None, *, as_of: Any = None
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]], dict[str, Any]]:
    """🔴 DEC-283 R3 · DEC-306 · 主线表 ≤ d 最近三日 + 三日真涨停 + 归属表 + 归属龙头两日行情 ⇒ (行, 龙头最新日行情, 三态)· `cur` 须 dict_row.

    `codes` = 调用方要判的票(写口那一只 · 夜闸的在途腿 · 一致看多的票 · 预裁候选面)—— 它们不一定在主线页的行里
    (涨停原因 / 主驱动可以把一只没上页的票归到某条线),一并认线。归属一律按最新数据日(`home_line.load_homes` 唯一入口)。
    """
    from src.fetch.market_theme import as_theme_rows

    # 🔴 W2a(W0-SPEC §1.2 · DEC-338):`as_of` 给了(盘中某一刻)⇒ 页只取截至那一刻已落库的(回放里当天夜里才写的页读不到)·
    #    最新数据日的归属走 `home_line.homes_asof`(说法 / 裁定都读到那一刻为止 · 执行官当天改的归属算数)。不给 ⇒ 原样。
    if as_of is not None:
        cur.execute(_SQL_MAINLINE_LATEST_TWO_ASOF, {"today": d, "t": as_of})
    else:
        cur.execute(_SQL_MAINLINE_LATEST_TWO, {"today": d})
    raw = [dict(r) for r in cur.fetchall()]
    # 🔴 DEC-307:返回的行也是题材行(旧页的概念行按同一规则换成题材键 · 新页行原样)⇒ 读方拿行的键对三态 / 龙头时与判法同一个键
    days = sorted({r["trade_date"] for r in raw})
    rows = [r for dd in days for r in as_theme_rows([x for x in raw if x["trade_date"] == dd])]
    quotes, states = compute_split_states(cur, rows, codes, as_of=as_of)
    return rows, quotes, states


# rule:line.theme_is_the_line
def compute_split_states(
    cur: Any, rows: list[dict[str, Any]], codes: Any = None, *, as_of: Any = None
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    """给定最近三日主线行(调用方可能已改写相位 · 预裁)⇒ (龙头最新日行情, 三态) · 夜闸 / 预裁 / 写口 / ⓔ / 证据包同一个函数.

    三日真涨停 + 归属表(`home_line.load_homes` · 最新数据日 · `codes` 一并认线)+ 归属龙头两日行情 ⇒ `split_states`。`cur` 须 dict_row。
    """
    from src.fetch.home_line import load_homes, row_codes
    from src.fetch.market_theme import as_theme_rows

    quotes: dict[str, dict[str, Any]] = {}
    prev_quotes: dict[str, dict[str, Any]] = {}
    if not rows:
        return quotes, split_states([], {}, {})
    days = sorted({r["trade_date"] for r in rows})
    rows = [r for dd in days for r in as_theme_rows([x for x in rows if x["trade_date"] == dd])]
    latest = days[-1]
    prev = days[-2] if len(days) >= 2 else latest
    cur.execute(_SQL_UPS_DAYS, {"days": days})
    ups_by_day: dict[Any, list[dict[str, Any]]] = {}
    for u in cur.fetchall():
        ups_by_day.setdefault(u["trade_date"], []).append(dict(u))
    # 🔴 DEC-312 线状态 · 炸板 / 跌停(L 类)
    cur.execute(_SQL_ZD_DAYS, {"days": days})
    zd_by_day: dict[Any, list[dict[str, Any]]] = {}
    for z in cur.fetchall():
        zd_by_day.setdefault(z["trade_date"], []).append(dict(z))
    # 🔴 台账 #1250 C · 停牌票(停牌前最后成交日是涨停)⇒ H 类昨日高度剔掉今天停牌的 · 复牌那天照常比
    cur.execute(_SQL_HALTED_HEIGHTS, {"days": days})
    halted_by_day: dict[Any, dict[str, int]] = {}
    for h in cur.fetchall():
        halted_by_day.setdefault(h["trade_date"], {})[str(h["code"])] = int(h["boards"] or 1)
    today_rows = [r for r in rows if r["trade_date"] == latest]
    universe: set[str] = {str(c) for c in (codes or []) if c}
    for r in today_rows:
        universe |= row_codes(r)
    for lst in ups_by_day.values():
        universe |= {str(u["code"]) for u in lst}
    universe |= {str(z["code"]) for z in zd_by_day.get(latest) or []}
    universe |= set(halted_by_day.get(latest) or {})
    if as_of is not None:  # W2a · 带截点的入口(盘中读方 · 快核所属线 W4 改调这一条)
        from src.fetch.home_line import homes_asof

        # 回修 2:线的昨日读数(line_days)按昨夜那份算;返回的 `homes`(本票此刻归哪条线)另叠当天层(见函数尾)
        homes = homes_asof(cur, universe, as_of, rows=today_rows, today_layer=False)
    else:
        homes = load_homes(cur, today_rows, universe, latest)
    # 评审 M1:前两天的龙头按各自那一天的线与说法认(那天的主线页行 + 截至那天收盘的说法)
    homes_by_day: dict[Any, dict[str, Any]] = {latest: homes}
    for dd in days[:-1]:
        d_rows = [r for r in rows if r["trade_date"] == dd]
        d_codes = (
            {str(u["code"]) for u in ups_by_day.get(dd) or []}
            | {str(z["code"]) for z in zd_by_day.get(dd) or []}
            | set(halted_by_day.get(dd) or {})
        )
        if d_rows and d_codes:
            homes_by_day[dd] = load_homes(cur, d_rows, d_codes, dd)
    # 🔴 DEC-311 ①:研判场裁的龙头(没裁 / 失效 ⇒ 机器龙头)· DEC-312 起只作读数(依据里附「龙头断板 / 换龙」)
    from src.db.line_leader_ruling import load_leader_rulings

    leaders = line_leaders(ups_by_day, homes, homes_by_day, load_leader_rulings(cur, days))
    lcodes = sorted(
        {
            ld["code"]
            for dd in (prev, days[-3] if len(days) >= 3 else None)
            for ld in (leaders.get(dd) or {}).values()
        }
    )
    if lcodes:
        cur.execute(_SQL_LEADER_QUOTES, {"codes": lcodes, "d": latest, "days": [latest, prev]})
        for r in cur.fetchall():
            (quotes if r["trade_date"] == latest else prev_quotes)[str(r["code"])] = dict(r)
    # 🔴 DEC-312 · 大面:前一日涨停票在后一日的复权涨跌幅(同一条行情 SQL)
    pct_by_day: dict[Any, dict[str, float]] = {}
    big_codes = sorted({str(u["code"]) for dd in days[:-1] for u in ups_by_day.get(dd) or []})
    if big_codes:
        cur.execute(_SQL_LEADER_QUOTES, {"codes": big_codes, "d": latest, "days": days[1:]})
        for r in cur.fetchall():
            if r.get("pct") is not None:
                pct_by_day.setdefault(r["trade_date"], {})[str(r["code"])] = float(r["pct"])
    line_days = build_line_days(
        days, ups_by_day, zd_by_day, homes_by_day, homes, rows, pct_by_day, halted_by_day
    )
    # 🔴 全盘复盘 12-03 · B3:最近两个数据日补上「价」一类的输入(成员等权指数 · 上涨占比下尾 · 读不到 ⇒ 价类记缺)
    from src.analytics.object_price import attach_line_prices

    line_days = attach_line_prices(cur, line_days, days, homes)
    from src.analytics.rolling_thresholds import line_state_thresholds

    states = split_states(
        rows,
        quotes,
        homes,
        prev_quotes=prev_quotes,
        leaders=leaders,
        ups_by_day=ups_by_day,
        line_days=line_days,
        thresholds=line_state_thresholds(cur, latest),
        prior_memos=prior_memos_of(cur, prev) if prev != latest else {},
    )
    states["homes_night"] = dict(states.get("homes") or {})
    if as_of is not None and latest < _as_of_date(as_of):
        # W2a 回修 2:本票此刻归哪条线 = homes_asof 那一拍的结果(昨夜那份 + 当天裁定 / 涨停池快照)· 线的昨夜态不动
        from src.fetch.home_line import today_home_layer

        states["homes"] = {
            **dict(states.get("homes") or {}),
            **today_home_layer(cur, universe, as_of, rows=today_rows),
        }
    return quotes, states


_SQL_PRIOR_MEMOS = """
SELECT DISTINCT ON (line_key) line_key, machine_state, machine_basis FROM line_tick_5min
 WHERE trade_date = %(d)s AND tick_kind = 'regular' AND object_kind = 'reason' AND machine_state IS NOT NULL
 ORDER BY line_key, tick_ts DESC
"""


# rule:phase.line_state
def prior_memos_of(cur: Any, d: date_type) -> dict[str, Any]:
    """上一交易日每条原因词线留下的状态(线表那天最后一拍的 `machine_state` / `machine_basis` ⇒ 防抖记忆)· 读不到 ⇒ {}(退回三日页从头判)."""
    from src.fetch.line_state import memo_from_basis

    try:
        with cur.connection.transaction():
            cur.execute(_SQL_PRIOR_MEMOS, {"d": d})
            rows = [dict(r) for r in cur.fetchall()]
    except Exception:  # noqa: BLE001 · 线表 / 新列读不到 ⇒ 退回三日页(旧口径)
        return {}
    out: dict[str, Any] = {}
    for r in rows:
        m = memo_from_basis(r.get("machine_basis"), r.get("machine_state"))
        if m is not None and m.state in ("normal", "pending_split", "distribution", "reaccumulate"):
            out[str(r["line_key"])] = m
    return out


def _as_of_date(as_of: Any) -> date_type:
    """`as_of` 的北京日(无时区按北京认)."""
    from zoneinfo import ZoneInfo

    tz = ZoneInfo("Asia/Shanghai")
    return (as_of.replace(tzinfo=tz) if as_of.tzinfo is None else as_of.astimezone(tz)).date()


def distribute_why_for(code: str, dist: dict[str, tuple[Any, ...]]) -> tuple[str, str] | None:
    """本票所在那条线(DEC-306 归属 · 只此一条)若在派发 / 待分流 ⇒ (簇键, 判据);不在 ⇒ None(纯函数 · 夜闸 / 预裁 / 写口同源)."""
    for ck, v in dist.items():
        if code in v[0]:
            return ck, str(v[1])
    return None


def prev_leaders_by_cluster(
    rows: list[dict[str, Any]], states: dict[str, Any] | None = None
) -> dict[str, dict[str, Any]]:
    """最新一日各线的上一日**归属龙头**(纯函数 · DEC-306)· {上一日龙头码: {cluster_key, cluster_name, boards}}.

    `states` = `split_states` / `load_split_states` 的返回(读其中 `leaders`);缺 ⇒ {}(不再按簇档案的概念龙头取)。
    """
    if not rows or not states:
        return {}
    latest = max(r["trade_date"] for r in rows)
    prev_days = sorted({r["trade_date"] for r in rows if r["trade_date"] != latest})
    prev_day = prev_days[-1] if prev_days else None
    lead = (states.get("leaders") or {}).get(prev_day) or {}
    out: dict[str, dict[str, Any]] = {}
    for r in sorted(
        (x for x in rows if x["trade_date"] == latest), key=lambda x: x.get("rank") or 999
    ):
        ld = lead.get(str(r["cluster_key"]))
        if ld and ld["code"] not in out:
            out[ld["code"]] = {
                "cluster_key": str(r["cluster_key"]),
                "cluster_name": r.get("cluster_name") or "",
                "boards": ld.get("boards"),
            }
    return out


__all__ = [
    "prior_memos_of",
    "load_split_states",
    "split_states",
    "touched_limit_not_sealed",
    "LEADER_BREAK_DROP_FRAC",
    "LEADER_BREAK_MIN_BOARDS",
    "RULE_TAG",
    "audit_tag",
    "cluster_members",
    "compute_split_states",
    "distribute_why_for",
    "distributing_clusters",
    "leader_break",
    "line_leaders",
    "load_distributing_clusters",
    "prev_leader_of",
    "prev_leaders_by_cluster",
]
