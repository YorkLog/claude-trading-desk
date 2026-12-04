"""active_directions 表 PG 访问层(DEC-109 Phase 1b · 2026-06-02)

模块定位:
- 活跃主线方向(漏斗1 周末研究写 · 日漏斗读多行)→ 漏斗2 只在 active 方向内选股
- 跟 src/db/regime_context.py(结构 · 五件套)范式一致 · 差异:LLM 写(非 cron)· 读多行

设计取舍(防"凭感觉" · 防"提前抽象"):
- 独立表 active_directions(无 view · 铁律33 不适用)· 红线 2
- direction_key PK · upsert 幂等(周度重研究同 key 更新 · 不重复建)
- Python 层 fail-fast 校验(镜像 migration 0035 DB CHECK · 早抛清晰 ValueError 不等 PG 报)

红线落实:
- 读 helper:空表/不存在 → [] / None(自然)· **DB 错传播让 MCP 工具 wrap ToolError**(L6 不裸返 [])
  ⚠️ 跟 regime_context 模板差异:regime_context 读被 cron 调(返 None 不抛);active_directions 唯一消费者
     = MCP 读工具 query_active_directions(必走 query_intraday L6 黄金范式抛 ToolError)· 故读不吞 DB 错
- 红线 7 · 无 anthropic / openai · 纯 SQL

⚠️ DEC-109 Phase 1b 钦定(2026-06-02)· 重大变更需用户当场拍板
详见 docs/decisions/DEC-109-v9-comprehensive-upgrade-blueprint-2026-06-02.md

DEC-109 Phase 1d 增量(2026-06-02 ·用户拍板):
- key_stocks 链上映射 link_role 受控词表(LINK_ROLE_VALUES)+ upsert 宽松校验
  (0035 列注释"完整链图留 1d"的落地)· 产业链图谱地基 · 不建新表/新 MCP
- 链图定性研究在 KB(knowledge-base/industry-supply-chain/ · LLM Read · Cowork digestion)
- 此处只守"写入端桥"的 link_role 词表;chain.md 结构校验在 src/kb/chain_graph.py
"""

from __future__ import annotations

import datetime as _dt
import decimal as _decimal
import json
import json as _json
import re
from collections.abc import Iterable
from datetime import date
from typing import Any, cast

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.core.logging import get_logger
from src.core.time_utils import court_day, data_day, today_cn
from src.db.pool import db_session, transactional

logger = get_logger("db")

#: 🔴 AUDIT-2026-08-31 B-01(ISSUE-0830A)· `upsert_active_direction` 走**部分更新**的七列。
#: 语义:**不传/传 None = 保留库里原值**;传空值([] / {} / '')= 写入空值;
#: 标量列(weight / time_stop_date)要真清空只能走 `clear_fields`。
#: ⚠️ 加列时同步这里 —— 漏加 = 那一列退回「漏传即清空」的老语义(那正是 0830A 的病)。
PARTIAL_UPDATE_COLS: tuple[str, ...] = (
    "weight",
    "valuation_anchor",
    "time_stop_date",
    "consensus_gap",
    "key_stocks",
    "parallel_sectors",
    "reasons",
    # DEC-218 D0 / D8(2026-09-04 · 0222 三列 · 步 9b 写口):同样「不传 = 保留」· 清空走 clear_fields
    # 🔴 DEC-313:方向段位三格(cycle_phase / cycle_phase_basis / game_q)写口停收,留在白名单里只为
    #    `clear_fields` 能清掉残留旧值(传值一律拒收 · 见 `DIRECTION_PHASE_RETIRED_MSG`)
    "cycle_phase",
    "tier",
    "retire_review_due",
    # DEC-252(0275):方向级段位依据(list[str])· 同「不传 = 保留」
    "cycle_phase_basis",
    # DEC-262 C6(0282):方向级博弈四问(dict)· 同「不传 = 保留」
    "game_q",
)

# ── DEC-218 D0 / D8 · 三列词表(镜像 migration 0222 CHECK · 防漂移由 test 守护)──
#: 主力周期段四值(与 `record_decision.CyclePhaseLiteral` 同源 · 方向级)
CYCLE_PHASE_VALUES: tuple[str, ...] = ("accumulate", "early_markup", "distribute", "unknown")
#: 方向两层:`main` = 明日主攻(每晚 ≤3)· `watch` = 观察方向(照常维护四价不上桌)
TIER_VALUES: tuple[str, ...] = ("main", "watch")

# ── 枚举(镜像 migration 0035 + 0227 CHECK · 防漂移由 test 守护)──
#: `active` 在册 · `parked` **这周排不进前 10**(#424 排序截断 · 论点没死)· `retired` **论点死了**
#:
#: 🔴 **`parked` 与 `retired` 必须分开**(0227 ·用户2026-09-08 拍板):
#: `retired` = 硬判据判死(逻辑证伪 / `time_stop_date` 到期 / `ebb_tail` 连续 10 个交易日)⇒ 要复活须重新立论;
#: `parked` = 周日正研按「这条方向现在能供出的最强票有多强」排序后落到第 11 名往后 ⇒
#: **thesis / 链图 / 四价全保留,下周排得回来直接改回 `active`**。
#: 合用一个状态 = 「排不进前 10」与「论点死了」在库里长得一模一样,下一个人会拿活论点当死的读。
#:
#: ⚠️ **读侧不需要为 `parked` 加过滤**:全仓读方一律写 `status = 'active'`(无一处写 `<> 'retired'`)
#: ⇒ 点火榜 / 候选面 / 事件哨兵 / 证据包自动排除它。**新增读方也必须沿用 `= 'active'`,
#: 不许写 `<> 'retired'`** —— 那会把 parked 悄悄放回下注面。
STATUS_VALUES: tuple[str, ...] = ("active", "parked", "retired")

# ── link_role 受控词表(DEC-109 Phase 1d · key_stocks 链上映射 · 漏斗2 方向→个股按链位置选)──
# 5 值粗粒度(红线 2 避提前细抽象 · 够漏斗 2"链位置 + 早中段优先"用)· 防漂移由 test 守护(对 README 词表表 + chain.md 模板)
# leader=链主/盈利确认策源 · upstream/midstream/downstream=上中下游 · cross_link=跨多环节同时受益
# ⚠️ DEC-109 Phase 1d 钦定(2026-06-02 ·用户拍板 5 值粗粒度 + 宽松校验)· 改动需用户当场拍板
LINK_ROLE_VALUES: tuple[str, ...] = (
    "leader",
    "upstream",
    "midstream",
    "downstream",
    "cross_link",
)

# ══════════════════════════════════════════════════════════════════════════
# ⭐ DEC-208 · `campaign_role` 受控词表(资金博弈角色 · 与 link_role 产业位置**并存**)
# ══════════════════════════════════════════════════════════════════════════
#
# ## 病:盲区在**产出规格的语言**里,不在数据里
#
# `link_role` 五个取值 `upstream / midstream / downstream / leader / cross_link`
# **全是产业链位置语言,没有一个是「交易载体」语言**。研判场被要求回答的是
# 「这只票在链上的哪个环节」,**从来没被要求回答「这条链上谁是交易载体、谁弹性最大」**
# —— 表单上没有那一栏,所以它永远产不出来。这不是研究不努力。
#
# **实测后果(2026-08-31)**:active 主线 key_stocks 66 只,市值中位按链:
# `ai_compute_chain` **2358 亿(<200亿 0 只)** / `semiconductor_localization` 2273 亿(0 只)/
# `copper_supply_chain` 2559 亿(0 只)。**凡是真产业链,成员中位全在 230~2559 亿。**
# 全市场 <200 亿占 **82%**,而研究面只有 **17.6%** ⇒ 小市值**欠配 4.7 倍**、大市值**超配 7.8 倍**。
# 这是**透镜的成像范围**,不是缺陷:能代表一个产业环节的公司,定义上就是有份额、有产能、
# 有研报覆盖的那些。
#
# ## 🔴 为什么用 `campaign_role` 而不新造一个 link_role 值(铁律 36.3 复用不重造)
#
# `mainline_review` spec 早就写着「`key_stocks[].campaign_role`(资金博弈角色,
# **与 link_role 产业位置并存**)」—— **槽位本来就在**。
#
# ## 🔴🔴 本词表是「规范值」不是「白名单」—— 这一条是拿一次真实误伤换来的
#
# 施工时我先按 `link_role` 的样子写了 fail-fast 白名单校验,并跑了一个「归一脚本」
# 把存量自由文本压进 6 个词 —— **当场清掉了 36 个 `campaign_role`**(已从 `note` 全量还原,
# 逐字核对 43/43 一致)。那 36 个**不是垃圾**,是研判场写的真判断:
# `材料跟随(吃产线开工率)` · `政策执行方(≥50% 国产采购直接落地方)· 08-28 全链最抗跌 −0.36%` ·
# `链主/共识逆风(180d up3 down6 · 确认782→目标814 仅+4.09% 已致 rr_gate 拒 T≤20/T≤60)`。
#
# 🔑 **而且我的前提本身是错的**:现查 43/66(65%)有值(不是我先前说的 12% —— 那次只看了
# GROUP BY 的头几行),**里面早就有交易载体语言**:`elastic` ×2 / `elastic_integrator` /
# `ignition_relay` / `faded_leader` / `late_relative_strength` / `弹性题材腿`。
# ⇒ 真病**不是**「表单上没有那一栏」,而是 **那一栏是自由文本 ⇒ 下游没有任何东西能消费它**。
#
# ⇒ 校验改为:**词表内的值是规范值(机器可精确匹配);词表外的自由文本照样合法。**
#    词表的作用是**给关键角色一个机器认得出的写法**,不是限制研判场的表达。
#    🔴 **不许再把它改回 fail-fast 白名单** —— 那会第二次杀掉研究成果。
CAMPAIGN_ROLE_VALUES: tuple[str, ...] = (
    # 🔴 本轮核心:同链 ∩ 小市值 ∩ 筹码干净 ∩ 上方压力小 ∩ 有游资拉板基因
    #    —— 「同一个产业逻辑,更高 beta 的载体」。事实面由 `t1_gene_daily` 机器摆
    #    (circ_mv_yi / seal_cost_yi / winner_rate / chip_range_pct / hot_money_gene),
    #    **谁是载体是判断,归研判场**(哲学 3:判断归 LLM,核对归机器)。
    "hot_money_vehicle",
    # 该题材当前**资金选出**的龙头(连板/封单/席位集中)· 区别于 `link_role='leader'`(基本面龙头)
    # —— A 股里这两者经常不是同一只票,而系统此前只产后者。
    "ladder_leader",
    "second_line",  # 跟风二线
    "fundamental_anchor",  # 基本面中军(原自由文本「顺价主受益·中军」归此)
    "gatekeeper",  # 卡位 / 门票(存量值保留)
    "beta_follower",  # 纯贝塔跟随(存量值保留)
)

#: `campaign_role` 单格**提示线**(字符 · `len()` 口径)· 🔴 DEC-287 J-4(2026-10-13)· W1-E E.2(2026-10-14):
#:   超过**不再拒收** —— 全文照落(研究表达不截 · 读方按等值匹配规范值自取,长文本不会被误当规范值),
#:   只在回执 `normalizations` 提示「角色位过长 · 依据写 note」;**含换行仍拒**(一行一个组会把按角色分组的读方炸开)。
#:   旧口径(2026-09-13 ~ 2026-10-14):>120 字 ∨ 含换行 ⇒ 拒 —— 09-11 研判场 / 09-13 ICR 各实拒 203 字一次,拆分后仍有「不以规范值开头」的真判断被拒。
CAMPAIGN_ROLE_MAX_LEN = 120

# 🔴 2026-09-13 · 「规范值 + 分隔符 + 说明」自动拆分(研判场 09-11 / ICR 09-13 两次实拒 203 字)
#
# 两夜的拒收形态一模一样:研判场按 spec「方向内最强票写 hot_money_vehicle」照做,
# 顺手把**为什么是它**接在后面 —— `hot_money_vehicle · 单股净流入 +8.93 亿全行业第一 …`。
# 这不是写错,是**两条要求撞在一格里**:机器要精确匹配的规范值,与人要留下的依据。
# 分开放正是 `note` 存在的理由(见上方 CAMPAIGN_ROLE_VALUES 段);机器替它分,并在回执里说。
# ⚠️ 只拆**以规范值开头**的写法(无歧义);不以规范值开头的长文仍拒(拆不出角色 · 文案已指向 `note`)。
_CAMPAIGN_ROLE_LEAD_RE = re.compile(
    r"^\s*(?P<role>" + "|".join(CAMPAIGN_ROLE_VALUES) + r")\s*"
    r"(?:[:：·•\-–—|(（]\s*|\s+)(?P<rest>\S.*)$",
    re.DOTALL,
)


def normalize_key_stocks_campaign_role(
    key_stocks: list[Any] | None,
) -> tuple[list[Any], list[str]]:
    """`campaign_role='<规范值> · <说明>'` ⇒ `campaign_role='<规范值>'` + 说明并入 `note` · 返 `(新列表, 留痕)`.

    纯函数 · 不改入参;非 dict / 非 str / 已是规范值 / 不以规范值开头的项原样带过。
    `note` 已有内容时用「 · 」接在后面(不覆盖研判场先前写的字)。
    """
    if not key_stocks or not isinstance(key_stocks, list):
        return list(key_stocks or []), []
    out: list[Any] = []
    notes: list[str] = []
    for it in key_stocks:
        if not isinstance(it, dict) or not isinstance(it.get("campaign_role"), str):
            out.append(it)
            continue
        raw = it["campaign_role"]
        if raw.strip() in CAMPAIGN_ROLE_VALUES:
            out.append(it)
            continue
        m = _CAMPAIGN_ROLE_LEAD_RE.match(raw)
        if not m:
            out.append(it)
            continue
        role = m.group("role")
        # 去首尾空白、孤立分隔符与收尾括号(`hot_money_vehicle ·` 的那个 `·` 不是说明)
        rest = m.group("rest").strip().lstrip(":：·•-–—| 	").rstrip(")）").strip()
        new = dict(it)
        new["campaign_role"] = role
        old_note = new.get("note")
        if rest:
            new["note"] = (
                f"{old_note} · {rest}" if isinstance(old_note, str) and old_note.strip() else rest
            )
        out.append(new)
        notes.append(
            f"key_stocks[{it.get('code')!r}].campaign_role 拆分:{raw[:60]!r}… → "
            f"campaign_role={role!r} · 说明并入 note({len(rest)} 字)"
        )
    return out, notes


def campaign_role_length_notes(key_stocks: list[Any] | None) -> list[str]:
    """`campaign_role` 超过提示线 `CAMPAIGN_ROLE_MAX_LEN` 的项 ⇒ 一条回执提示(纯函数 · 不改入参 · 不拒 · W1-E E.2).

    DEC-287 J-4:形态闸从「拒」改「提示」—— 全文照落。含换行的项不在这里(那一条仍由 `_validate_key_stocks_link_roles` 拒)。
    """
    notes: list[str] = []
    for it in key_stocks or []:
        if not isinstance(it, dict):
            continue
        crole = it.get("campaign_role")
        if isinstance(crole, str) and len(crole) > CAMPAIGN_ROLE_MAX_LEN and "\n" not in crole:
            notes.append(
                f"key_stocks[{it.get('code')!r}].campaign_role 过长({len(crole)} 字 > 提示线 {CAMPAIGN_ROLE_MAX_LEN})"
                "· 已照落全文(DEC-287 J-4 · 不拒);角色位只放角色(规范值或一短句),依据 / 长说明下次写同一项的 `note`"
            )
    return notes


# 批3 B3-4:四价时效戳(`anchor_as_of` 龄超此值即判 stale · 与 light 档案新鲜度 14d 同量级)
ANCHOR_STALE_DAYS = 14
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

_JSONB_COLS = (
    "valuation_anchor",
    "key_stocks",
    "reasons",
    "parallel_sectors",
    "provisional_deltas",  # DEC-172(0112)· 漏登记会让防御性 str→json 解析对本列失效
    # DEC-204 · v6 五列接读口:漏登记 ⇒ 读方拿到的是 jsonb 字符串而不是 dict/list,
    # 而那跟「这一列是空的」在读方眼里几乎一样(它 truthy,但取键全失败)。
    "capital_evidence",
    "kill_conditions",
    "capital_sponsor",  # DEC-263 E3(0283)· `#821`
)
# 🔴 DEC-204(2026-08-30)· v6 五列**接读口** —— 本轮全案最要紧的一条接线
#
# 0168 建了 6 列、`upsert_active_direction` 收得下、`record_decision` 的参数与 description
# 也都在说它们「直接改变庭的腿型选择」——**而这里没有它们**。⇒ `query_active_directions`
# (研判场与裁决庭读方向的唯一 MCP 口)与证据包方向摘要**结构上永远返不出这五列**。
#
# 后果不是「LLM 忘了写」这么轻:LLM 第二晚读回来的方向面里没有上一晚写的值 ⇒
# **没有可维护的对象**,于是「逐链维护」这个动作在结构上就不存在。实测 active 12 条链
# × 6 列填充 **0/12**,`direction_stage_daily` 空表 —— 这不是注意力问题,是管子断在读端。
# ⚠️ 教训同型于 ISSUE-0817A(读方随退役宿主失效)与 `same_chain_pct`(插座建好零调用方):
#    **「写口通 + 读口无」跟「整个功能不存在」在所有读数上一模一样。**
#
# `position_budget_pct` **故意不在此列** —— 它随 DEC-204 撤销(见 migration 0190 抬头)。
_SELECT_COLS = (
    "direction_key, direction_name, status, thesis, weight, valuation_anchor, "
    "time_stop_date, consensus_gap, key_stocks, parallel_sectors, source_task, reasons, "
    "created_at, updated_at, retired_at, provisional_deltas, "  # DEC-172 · 方向增量(0112)
    "lifecycle_stage, dominant_force, campaign_type, capital_evidence, kill_conditions, "
    # DEC-218 D8(0222):写口写了就得有读口(铁律 36.2「放进容器 ≠ 有人消费」)
    # 🔴 DEC-313(0318):方向段位三格(cycle_phase / cycle_phase_basis / game_q)写口停收、读口不再给 ——
    #    方向答它和市场线的关系 + 两格判断日期(3 个交易日没重判 ⇒ 过期 · 读方印「过期 · 未重判」)
    "tier, retire_review_due, line_relations, relations_as_of, lifecycle_as_of, "
    # `#498`(0239):立项者血缘 · 同上,写口写了就得有读口
    "created_by, "
    # DEC-263 E3(0283):资金主体画像 · 20:03 `research_layer_fill` 机器 UPDATE 写(不走 upsert INSERT)
    #   2026-10-07 `#821`:读口曾拒收 fields=['capital_sponsor'] ⇒ ICR 五路子代理全被拒(那道引它的方向段位依据闸随 DEC-313 停)
    "capital_sponsor"
)
#: `query_active_directions(fields=[...])` 列投影的合法名(= `_SELECT_COLS` 逐列 · 2026-09-16 `#590`)
SELECT_COL_NAMES: tuple[str, ...] = tuple(c.strip() for c in _SELECT_COLS.split(",") if c.strip())


def _to_float(v: Any) -> float | None:
    if v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _serialize_row(row: dict[str, Any]) -> dict[str, Any]:
    """date/datetime → ISO · Decimal(weight)→ float · jsonb str → 解析(防御)"""
    out: dict[str, Any] = {}
    for k, v in row.items():
        if isinstance(v, (_dt.datetime, _dt.date)) or hasattr(v, "isoformat"):
            out[k] = v.isoformat()
        elif isinstance(v, _decimal.Decimal):
            out[k] = _to_float(v)
        elif k in _JSONB_COLS and isinstance(v, str):
            try:
                out[k] = json.loads(v)
            except (ValueError, TypeError):
                out[k] = v
        else:
            out[k] = v
    return out


_KEY_STOCK_NUMERIC_KEYS: tuple[str, ...] = (
    "forward_sweet_price",
    "breakout_confirm_price",
    "target_price",
    "exit_price",
)
# 词表权威 = alembic 0043(DEC-112 批5.5)+ industry_chain_research SKILL.md §3.1(已涨/正涨/待涨)
ROTATION_STATUS_VALUES: tuple[str, ...] = ("已涨", "正涨", "待涨")


_SQL_LATEST_CLOSE_LE = (
    "SELECT close FROM daily_quotes WHERE code = %(c)s AND trade_date <= %(d)s "
    "ORDER BY trade_date DESC LIMIT 1"
)


def _verify_below_price_claim(
    conn: psycopg.Connection[Any], item: dict[str, Any], *, code: str, direction_key: str
) -> None:
    """🔴 2026-10-07 检查优化官 G1(用户拍板)· `below_price=True` 是读数,不是序关闸的放行开关 —— 写口按最新收盘核一次.

    DEC-263 E1 让「目标低于现价(已透支)」照写并对「确认 < 目标」放行;但写口此前只核它是不是 bool ⇒ LLM 自传 true
    就能把任何目标 < 确认的组合写进来(10-07 现查 18 只目标 ≤ 确认全是 true,其中 11 只目标 < 甜点,如 688028
    甜点 114.95 / 目标 51.98)。核法:最新收盘(≤ 今日)≤ 目标 ⇒ 目标并不低于现价 ⇒ 拒收(去掉 below_price 或改目标);
    收盘读不到 ⇒ 不猜,放行(20:03 `research_layer_fill` 每晚按收盘重标)。
    """
    if item.get("below_price") is not True:
        return
    tgt = _num_or_none(item.get("target_price"))
    if tgt is None:
        return
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_LATEST_CLOSE_LE, {"c": code, "d": today_cn()})
        row = cur.fetchone()
    close = _num_or_none((row or {}).get("close"))
    if close is None or tgt < close:
        return
    raise ValueError(
        f"below_price=True 但目标 {tgt} ≥ 最新收盘 {close} · {direction_key}/{code} —— 目标并不低于现价,"
        "`below_price` 不能拿来放行四价序关(检查优化官 G1 · 2026-10-07):去掉 below_price 并修正四价顺序,"
        "或在真透支(目标 < 现价)时再标。"
    )


def _assert_price_ordering(item: dict[str, Any], *, code: str, direction_key: str) -> None:
    """四价序关守卫 · 全序 **甜点 < 确认 < 目标 ≤ 离场**(DEC-173 批2 补齐 exit 侧两条).

    **为什么要在写入侧硬拦**:0-LLM 机械层读四价照单执行,不读报告不读便签;
    DEC-171「执行窗前最后一步 0-LLM 机械扳机」的全部前提是**入参可信**,机械层
    不会觉得「买入触发挂在目标价之上」有什么不对。而靠人工/LLM 抽查发现倒挂**会漏**
    (08-06 当晚四只里只查出两只)。

    ⚠️⚠️ **`exit_price` 语义裁定(DEC-173 批2 · 2026-08-08)· 上方离场价(估值透支/兑现线)**
    —— 首版守卫把它排除在外,因为系统内部两份证据打架;本批按三条硬证据定案:

    | 证据 | 指向 |
    |---|---|
    | 生产数据 **36/39**(有 exit 的)`exit ≥ target`、33/36 `exit > 确认` | 上方离场价 |
    | **`direction_health.py` 现役代码**:`if close >= exit_p → 「现价 ≥ 离场价(估值透支线)」` | 上方离场价 |
    | DEC-158 C6 设计原文「越目标价 / 破离场价机器告警」与 target 并列(同为上行复核线) | 上方离场价 |
    | `anchor_daily_recalib` spec 旧第 63 行「跌破关键结构位 → 上移收紧」 | ❌ 下方止损(**唯一反例 · 本批已改**) |

    3 : 1,且那 1 条是纯文本、没有任何代码或数据支持它。**定义即:exit_price 是价格向上
    穿过后要复核兑现的线,不是止损。** 下方止损另有承载(`holding_thesis.kill_conditions`
    / `trigger_ledger` below 卖腿 / `position_guard` 动态保护位),不与本字段混用。

    ⚠️ 打击面实测(存量 39 只 key_stock · 交付前必做的那一步):新增两条
    (确认 ≥ 离场 / 目标 > 离场)的**增量拦截 = 0** —— 触发它们的 3 只(XXXXXX/300054/XXXXXX)
    早已被既有的「确认 ≥ 目标」拦下。即本次补齐是**面向未来的护栏**,不是批量拒收器。
    (对比 §3.5 首版教训:按 spec 那一半证据写的判据会拦掉 35/39 = anchor 日更整批写不进去。)

    ⚠️ 倒挂的根因通常**不是录错字**,是估值锚被价格涨穿而结构位没跟上 —— 正确处置是
    **拒收并逼回深研重定锚**,绝不自动排序糊弄过去。另一条合法出路 = `clear_prices`
    把失效价诚实置 None(DEC-133:不硬凑数)。
    """
    sweet = _num_or_none(item.get("forward_sweet_price"))
    confirm = _num_or_none(item.get("breakout_confirm_price"))
    target = _num_or_none(item.get("target_price"))
    exit_p = _num_or_none(item.get("exit_price"))
    bad: list[str] = []
    # 🔴 DEC-263 E1(2026-10-03):`below_price=True` = 研究层诚实写下「目标低于现价(已透支)」—— 这是一条读数不是倒挂,
    #    目标侧的两条序关(确认 < 目标)对它不施;甜点 < 确认 与 目标 ≤ 离场 照查。腿价层与研究目标层本就是两类价(PLAN §3.4)。
    below = item.get("below_price") is True
    if not below and confirm is not None and target is not None and confirm >= target:
        bad.append(f"确认价 {confirm} ≥ 目标价 {target}(买入触发挂在目标之上 = 一进场就没有空间)")
    if sweet is not None and confirm is not None and sweet >= confirm:
        bad.append(f"甜点价 {sweet} ≥ 确认价 {confirm}(回调买点高于突破确认点 = 口径颠倒)")
    # DEC-173 批2 · exit 语义定案后补齐(见上表)
    if confirm is not None and exit_p is not None and confirm >= exit_p:
        bad.append(
            f"确认价 {confirm} ≥ 离场价 {exit_p}(买入触发挂在估值透支线之上 = 买进去当天就该走)"
        )
    if target is not None and exit_p is not None and target > exit_p:
        bad.append(f"目标价 {target} > 离场价 {exit_p}(目标定在估值透支线之上 = 目标本身不可兑现)")
    if bad:
        raise ValueError(
            f"四价序关倒挂 · {direction_key}/{code}:" + " | ".join(bad) + " —— "
            "疑估值锚已失效(目标被价格涨穿,而确认位还留在上方)。"
            "**不自动排序**:请走深研重定估值锚;若当前体系确实定不出,用 "
            "clear_prices=['breakout_confirm_price'] 之类**诚实置空**(DEC-133 禁硬凑数);"
            "若目标确在现价之下(已透支 · 不是倒挂)⇒ 标 `below_price=True` 照写(DEC-263 E1 · 序关闸对目标侧放行)。"
        )


def _num_or_none(v: Any) -> float | None:
    """数值 → float · 非数值(含 bool / None / 字符串)→ None(序关守卫只比真数)"""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    return float(v)


# ══ `#575`(2026-09-17)· key_stocks 四价的**除权折算**(纯函数 · 0-LLM)══════════════════════
#
# 病:603456 09-11 除息,`ignition_watch_materialize` 仍按研判场 09-05 定的 `above 16.60` 挂腿,
#   而现价已在新坐标系 14.51 —— 预案腿有偏离防呆(`plan_triggers` 防呆 #5 `exright_suspect`),
#   观察腿没有 ⇒ 除权日观察腿要么误响(送转)、要么永不响(除息)。
# 根因:四价是 LLM 在 `anchor_as_of` 那天的**不复权坐标**里写的;除权后价格坐标整体平移,
#   四价没人动 ⇒ 每一条从四价派生的机械腿都在旧坐标里等一个永远不会再出现的价。
# 治:**坐标平移是机械事实不是新判断**(与 `position_guard` 的除权成本锚重置同款 · DEC-171 边界),
#   0-LLM 按交易所前收盘调整公式折算:`P' = (P − 每股现金红利[税前]) / (1 + 每股送转)`;
#   若拿得到复权因子,则 `P' = P × f(锚日) / f(今日)`(tushare 累计因子只在除权日跳变)。
#   折算后在该 key_stock 上落 `exright_as_of`(折算到哪一天的坐标)+ `exright_note`(人可读留痕);
#   `anchor_as_of` **不动** —— 它记的是「研判场什么时候定的锚」,折算不等于重估。
# ⚠️ 折算是**线性保序**变换,四价序关(甜点 < 确认 < 目标 ≤ 离场)自然保持;调用方仍过一遍
#   `_assert_price_ordering`,失败(如现金红利 ≥ 某个价这种脏数据)就跳过并报,不硬写。
EXRIGHT_AS_OF_KEY = "exright_as_of"
EXRIGHT_NOTE_KEY = "exright_note"


def exright_rescale_key_stock(
    item: dict[str, Any],
    *,
    as_of: str,
    cash_div: float = 0.0,
    stk_div: float = 0.0,
    factor_ratio: float = 1.0,
    why: str = "",
) -> tuple[dict[str, Any], dict[str, tuple[float, float]]]:
    """按除权参数折算一只 key_stock 的四价 · 返 (新 item, {价名: (旧, 新)}) · 不碰入参.

    两种参数二选一(都给也按公式顺序叠加,调用方不该这么用):
    - 公告腿:`cash_div`(每股现金红利 · 税前)/ `stk_div`(每股送转股数)——
      交易所口径 `P' = (P − cash_div) / (1 + stk_div)`;
    - 因子腿:`factor_ratio = f(锚日) / f(今日)`(tushare 累计复权因子 · 除权日跳变)—— `P' = P × ratio`。
    `as_of` = 折算后的坐标日期(ISO)· 落 `exright_as_of`;`why` 进 `exright_note`。
    四价里为 None 的不动;没有任何一价 ⇒ 原样返回、空 changed(调用方据此不写库)。
    """
    if cash_div < 0 or stk_div < 0 or factor_ratio <= 0:
        raise ValueError(
            f"除权参数非法 · cash_div={cash_div} stk_div={stk_div} factor_ratio={factor_ratio}"
        )
    changed: dict[str, tuple[float, float]] = {}
    new_item = dict(item)
    for key in _KEY_STOCK_NUMERIC_KEYS:
        old = _num_or_none(item.get(key))
        if old is None:
            continue
        new = round((old - cash_div) / (1.0 + stk_div) * factor_ratio, 2)
        if new <= 0:
            raise ValueError(f"{key} {old} 折算后 ≤ 0(cash_div={cash_div})· 脏数据不写")
        if new != old:
            changed[key] = (old, new)
            new_item[key] = new
    if changed:
        new_item[EXRIGHT_AS_OF_KEY] = as_of
        new_item[EXRIGHT_NOTE_KEY] = (
            f"{as_of} 除权折算 · {why} · "
            + " / ".join(f"{k.split('_')[0]} {o:g}→{n:g}" for k, (o, n) in changed.items())
        )[:200]
    return new_item, changed


# ══════════════════════════════════════════════════════════════════════════
# 🔴 5.10 · 四价**完整性**(ISSUE-0831F · DEC-214 §1.6)—— 序关之外的另一半
# ══════════════════════════════════════════════════════════════════════════
#
# 病(002049 紫光国微 2026-08-31 实测):甜点 61.50 < 确认 66.50 < 目标 115.26 < **null**。
# 序关守卫**全绿**(没有倒挂),而 `exit_price` 是 null ⇒ 这笔一旦买入,
# **上方没有任何复核线**,退出纪律只剩一条 −8.4% 止损。
# 🔑 「没有倒挂」与「四个价都在」是两件事,而此前只有前者有守卫。
#
# ⚠️ **不拒收**(【技术】栏原文:「目标非空而离场为空时**回执告警**,不拒收」):
#    `clear_prices` 诚实置空的语义必须保留(DEC-133 禁硬凑数)——
#    定不出就是定不出,硬填一个数比留空更坏。缺的不是「拦」,是**让庭看见**。
#
# ⚠️ **不落新字段**:缺口用 SQL 直接查得出
#    (`ks->>'target_price' IS NOT NULL AND ks->>'exit_price' IS NULL` = ISSUE-0831F 的
#    verify 判据本身)⇒ 再往 JSONB 里盖一个派生戳,就是给同一个事实造第二个真相。

#: 四价缺口码 —— 出现在写入回执里,研判场按它逐条回答(`tgt_null` 是「必答」那一类)
FOUR_PRICE_GAPS: tuple[str, ...] = ("tgt_null", "exit_null", "entry_null")


def research_face_lost(
    direction_key: str, stored_key_stocks: Any, new_key_stocks: Any
) -> list[str]:
    """`#612` · 本次写入把哪些 code 移出了研究面(纯函数 · 链图读取走 `direction_ignition`).

    `new_key_stocks is None`(部分更新没传)⇒ 什么都没移出 ⇒ 空。
    被移出的 code:在本方向链图节点里 ⇒ 仍在研究面(不报);不在 / 链图不存在 ⇒ 报一句。
    """
    if new_key_stocks is None or not isinstance(stored_key_stocks, list):
        return []
    _codes = lambda ks: {  # noqa: E731
        str(i.get("code")).strip()
        for i in (ks or [])
        if isinstance(i, dict) and str(i.get("code") or "").strip()
    }
    removed = sorted(_codes(stored_key_stocks) - _codes(new_key_stocks))
    if not removed:
        return []
    try:
        from src.fetch.direction_ignition import chain_member_candidates

        cc = chain_member_candidates(direction_key)
    except Exception as e:  # noqa: BLE001 · 链图核不了 ⇒ 全部如实报(不猜它在链图里)
        logger.warning(
            f"research_face_lost · 链图读取失败 {direction_key} · {type(e).__name__}: {e}"
        )
        cc = None
    out: list[str] = []
    for c in removed:
        if cc is not None and c in cc[0]:
            continue
        where = "链图不存在" if cc is None else ("链图里没有它" + ("(锚节)" if cc[1] else "(全文)"))
        out.append(
            f"{c} 已移出 {direction_key} 的 key_stocks 且{where} ⇒ 从研究面消失(#612 · "
            "若只是降为链图节点,先把它写进链图再移出;若确要出研究面,回执留痕即可)"
        )
    return out


def four_price_gaps(item: dict[str, Any]) -> tuple[str, ...]:
    """单只 key_stock 的四价**缺口**(纯函数 · 与 `_assert_price_ordering` 正交).

    - `entry_null` —— 甜点与确认**两个进场位都空** ⇒ 这只票没有可武装的进场腿
    - `tgt_null` —— 目标价空 ⇒ 赔率算不出(`rr_from_prices` 返 None),**出研判场必答**
    - `exit_null` —— **目标非空而离场空** ⇒ 买入后上方无复核线(ISSUE-0831F 本体)

    🔴 全空**不算缺口**:一只还没定过锚的票留四个 None 是诚实状态,不是缺陷;
    报它只会把回执灌满噪声,而噪声会让真缺口被划过去(哲学 7:骚扰有代价)。
    """
    sweet = _num_or_none(item.get("forward_sweet_price"))
    confirm = _num_or_none(item.get("breakout_confirm_price"))
    target = _num_or_none(item.get("target_price"))
    exit_p = _num_or_none(item.get("exit_price"))
    if sweet is None and confirm is None and target is None and exit_p is None:
        return ()
    gaps: list[str] = []
    if sweet is None and confirm is None:
        gaps.append("entry_null")
    if target is None:
        gaps.append("tgt_null")
    elif exit_p is None:
        gaps.append("exit_null")
    return tuple(gaps)


_GAP_WHY: dict[str, str] = {
    "entry_null": "甜点与确认两个进场位都空 ⇒ 这只票没有可武装的进场腿(方向图论点等不到点火)",
    "tgt_null": "目标价空 ⇒ RR 算不出(三价不全)⇒ 卡面与兑现腿缺这一格读数 —— **出研判场必答**",
    "exit_null": (
        "目标非空而离场价空 ⇒ **买入后上方没有复核线**(ISSUE-0831F 本体:002049 实测)。"
        "`exit_price` 是上方离场价/估值透支线(DEC-173 批2 定案),不是止损 —— "
        "它缺位时「涨到哪儿该重新想一想」结构上无人回答"
    ),
}


def four_price_warnings(key_stocks: list[Any] | None, *, direction_key: str) -> list[str]:
    """四价完整性回执告警(**不拒收** · ISSUE-0831F 【修】①)· 无缺口返 []。"""
    out: list[str] = []
    for item in key_stocks or []:
        if not isinstance(item, dict):
            continue
        gaps = four_price_gaps(item)
        if not gaps:
            continue
        code = str(item.get("code") or "?")
        out.append(
            f"四价完整性 · {direction_key}/{code} 缺 {'/'.join(gaps)} —— "
            + " · ".join(_GAP_WHY[g] for g in gaps)
            + " · 🔴 **不拒收**:定不出就用 clear_prices 诚实置空(DEC-133 禁硬凑数),"
            "但这一条要么回填要么在研判场答一句为什么定不出。"
        )
    return out


# ══════════════════════════════════════════════════════════════════════════
# 🔴 5.6 · 点火触发器 = **研究层的出口**(DEC-214 §1.5 · 拍板 DEC-210 §1 C-1)
# ══════════════════════════════════════════════════════════════════════════
#
# C-1 有两半,而只落一半会把整条改写读成「系统不看长线了」:
#   前半 = 下注 = 兑现窗 ≤10 的论点(闸门 15 · 默认先验可推翻 · DEC-289 P6);
#   后半 = **三年十倍照研究、进方向图、武装点火触发器,触发才进机会法庭按兑现窗 ≤10 下注**。
#
# DEC-214 §1.5 的验收判据原文:「方向图每条 T>10 论点有 advisory 观察腿 ——
# **没有它研究层就真的没有下注通道**」(PROPOSAL §3 风险 1 的对冲)。
#
# 🔴 **必须是 advisory,不是 executable**:executable 会成为第三条武装路径,
#    而 DEC-211 A-1 已裁「载体唯一」。观察腿的职责只有一个:**价格走到点火位时把这条
#    研究层论点推到机会法庭面前**,由庭按兑现两问重评(兑现窗 ≤10 默认先验 · DEC-289 P6)。它不预授权任何买卖。


# rule:ignition.watch_leg_advisory
def ignition_watch_legs(
    key_stocks: list[Any] | None, *, blocked_codes: Iterable[str] | None = None
) -> list[dict[str, Any]]:
    """方向图论点 → **advisory 观察腿**入参(纯函数 · 不碰 DB · 单测可钉).

    🔴 DEC-313(2026-10-29):不再按**方向级**段位整条不挂(原 W1-19:方向 `distribute` ⇒ 返空)——
    方向是研究单位,段位是票级;10-29 现查 6 个停放方向的「派发」停在 09-23 / 09-25、依据 0 条,还在挡整条方向的观察腿。
    改成按**每只票所属市场线**:`blocked_codes` = 所属线派发确认的票(物化方 `ignition_watch_materialize` 按线状态算)
    —— 派发确认的线禁新买(DEC-312),这一只不挂;同方向别的线上的票照挂。

    每只有点火位的 key_stock 产一条 `above <点火位>` 的 advisory 腿:
    点火位 = `breakout_confirm_price`(突破确认位)—— **不用甜点价**:
    甜点是「回调到这里可以买」,那是下注层的进场价;而观察腿问的是
    「这条长周期论点**点火了没有**」,答它的是突破确认位(DEC-212 `ignition` 同源语义)。

    🔴 **没有确认位 ⇒ 不产腿**(如实返少一条),不拿甜点价顶替 ——
    顶替出来的腿会在回调时误报点火,而那正好是研究层最不该被惊动的时刻。
    这一条与 `four_price_gaps` 的 `entry_null` 是同一件事的两面:
    缺口在回执里说,腿在这里少 —— 两处都看得见才不会被划过去。
    """
    out: list[dict[str, Any]] = []
    blocked = {str(c) for c in blocked_codes or ()}
    for item in key_stocks or []:
        if not isinstance(item, dict):
            continue
        code = str(item.get("code") or "").strip()
        confirm = _num_or_none(item.get("breakout_confirm_price"))
        if not code or confirm is None or code in blocked:
            continue
        out.append(
            {
                "code": code,
                "trigger_type": "above",
                "value": confirm,
                # 🔴 tier 恒 advisory —— 见上方 §5.6 注释;这里**不接受入参覆盖**,
                #    与 `kill_materialize` / `unlock_materialize` 两个 0-LLM 产腿口同款:
                #    硬编码的 tier 是「不会变成第三条武装路径」的机械保证。
                "tier": "advisory",
                "action_on_fire": IGNITION_WATCH_ACTION,
            }
        )
    return out


#: 观察腿触发后的动作文案 —— **只是把论点推上庭,不预授权任何买卖**
#: (与 `trigger_ledger.ADVISORY_DEFAULT_ACTION` 同一句纪律,措辞按点火语义特化)
IGNITION_WATCH_ACTION = (
    "点火位已到 · 研究层论点进机会法庭重评(按兑现两问裁 · DEC-214 / DEC-289 P6)· "
    "advisory 信息卡 —— **不预授权任何买卖**"
)


# ══ DEC-263 E1(2026-10-03 · 批 6)· 四价拆两层:腿价层(甜点 / 确认)机器兜底必有 · 研究目标层(目标 / 离场)三源并排 ══
#: 腿价来源:mechanical = 20:03 `research_layer_fill` 兜底(max(本轮点火位, 筹码 70% 下沿, MA20) 最近者 / 本轮高点 ×1.005 或前高)
#:          research = 研判场 / 周日正研写的(写口自动标:LLM 给了数值且没带来源键 ⇒ research)
LEG_PRICE_KEYS: tuple[str, ...] = ("forward_sweet_price", "breakout_confirm_price")
LEG_PRICE_SOURCE_VALUES: tuple[str, ...] = ("mechanical", "research")
#: 目标三源(机器每晚算 · 落 `key_stocks[].target_price_sources`)+ 研究自写 ⇒ `target_price_source` 四选一
TARGET_SOURCE_VALUES: tuple[str, ...] = (
    "system_eps_pe",
    "sell_side_median",
    "geometric",
    "research",
)
#: 系统 EPS 算不出的四个合法原因(E1 验收格:每方向 ≥80% key_stock 有 system_eps_forward **或** 写明此项)
EPS_NOT_COMPUTABLE_REASONS: tuple[str, ...] = ("cyclical", "loss", "restructuring", "data_gap")
#: 机器写的腿价依据(每价一句)· LLM 覆盖该价时写口把对应那句删掉
LEG_PRICE_BASIS_KEY = "leg_price_basis"


def _validate_key_stocks_research_layer(key_stocks: list[Any] | None) -> None:
    """DEC-263 E1 · 新键形状守卫:来源枚举 · `below_price` 布尔 · `system_eps_not_computable_reason` 枚举且只在没算 EPS 时合法 ·
    `target_price_sources` 为 dict。向后兼容:没这些键 ⇒ 放行。"""
    for i, item in enumerate(key_stocks or []):
        if not isinstance(item, dict):
            continue
        tag = f"key_stocks[{i}]({item.get('code')})"
        for k in LEG_PRICE_KEYS:
            sv = item.get(f"{k}_source")
            if sv is not None and sv not in LEG_PRICE_SOURCE_VALUES:
                raise ValueError(f"{tag}.{k}_source 必须 ∈ {LEG_PRICE_SOURCE_VALUES} · 收到 {sv!r}")
        ts = item.get("target_price_source")
        if ts is not None and ts not in TARGET_SOURCE_VALUES:
            raise ValueError(
                f"{tag}.target_price_source 必须 ∈ {TARGET_SOURCE_VALUES} · 收到 {ts!r}"
            )
        bp = item.get("below_price")
        if bp is not None and not isinstance(bp, bool):
            raise ValueError(
                f"{tag}.below_price 必须是 bool(目标低于现价照写并标 true · DEC-263 E1)· 收到 {bp!r}"
            )
        tps = item.get("target_price_sources")
        if tps is not None and not isinstance(tps, dict):
            raise ValueError(
                f"{tag}.target_price_sources 必须是 dict(机器三源并排 · 不要手写成字符串)"
            )
        rsn = item.get("system_eps_not_computable_reason")
        if rsn is not None:
            if rsn not in EPS_NOT_COMPUTABLE_REASONS:
                raise ValueError(
                    f"{tag}.system_eps_not_computable_reason 必须 ∈ {EPS_NOT_COMPUTABLE_REASONS} · 收到 {rsn!r}"
                )
            if item.get("system_eps_forward") is not None:
                raise ValueError(
                    f"{tag} 既写了 system_eps_forward 又写 not_computable_reason —— 算得出就不是算不出,二选一"
                )


def _mark_leg_price_sources(key_stocks: list[Any] | None) -> None:
    """DEC-263 E1 · LLM 整块写 key_stocks 时:腿价有数值且没带来源键 ⇒ 标 research;价为 None 却带 mechanical 来源 ⇒ 来源与依据一并清掉
    (机械层 20:03 会重新兜底)。原地改,不返。"""
    for item in key_stocks or []:
        if not isinstance(item, dict):
            continue
        basis = item.get(LEG_PRICE_BASIS_KEY)
        for k in LEG_PRICE_KEYS:
            sk = f"{k}_source"
            v = _num_or_none(item.get(k))
            if v is not None and item.get(sk) is None:
                item[sk] = "research"
                if isinstance(basis, dict):
                    basis.pop(k, None)
            elif v is None and item.get(sk) is not None:
                item.pop(sk, None)
                if isinstance(basis, dict):
                    basis.pop(k, None)
        if isinstance(basis, dict) and not basis:
            item.pop(LEG_PRICE_BASIS_KEY, None)


def _reconcile_leg_price_sources(
    key_stocks: list[Any] | None, stored_key_stocks: list[Any] | None
) -> list[str]:
    """LLM 写 key_stocks 时**抄回了机器来源标却改了价** ⇒ 改标 research(2026-10-03 升级质量复核 · 原地改 · 返回执句).

    病:`_mark_leg_price_sources` 只认「有价且没带来源键」;而 LLM 整块重写时是先读出原条目、改价再写回 ——
    `forward_sweet_price_source: 'mechanical'` 一起被抄回来 ⇒ 研究改过的价仍标 mechanical ⇒ 当晚 20:03
    `research_layer_fill` 按「上次是机器写的」重算覆盖(周日正研 §6.1 正是整块写 key_stocks)。
    判据:来源标 mechanical ∧ 库里有这条 ∧ 价与库里不同 ⇒ 研究改的;相同 / 新条目 ⇒ 保留 mechanical(20:03 同公式重算即同值)。
    """
    stored = {
        str(k.get("code")): k
        for k in (stored_key_stocks or [])
        if isinstance(k, dict) and k.get("code")
    }
    notes: list[str] = []
    for item in key_stocks or []:
        if not isinstance(item, dict):
            continue
        old = stored.get(str(item.get("code"))) or {}
        basis = item.get(LEG_PRICE_BASIS_KEY)
        for k in LEG_PRICE_KEYS:
            sk = f"{k}_source"
            if item.get(sk) != "mechanical":
                continue
            v_new, v_old = _num_or_none(item.get(k)), _num_or_none(old.get(k))
            if v_new is None or v_old is None or abs(v_new - v_old) <= 1e-6:
                continue  # 库里没有这条(新条目)⇒ 信来源标:20:03 对同票同公式算出的也是这个值
            item[sk] = "research"
            if isinstance(basis, dict):
                basis.pop(k, None)
            notes.append(
                f"{item.get('code')} {k} {v_old}→{v_new}:带着机器来源标改了价 ⇒ 改标 research(否则 20:03 会盖回机器值 · DEC-263 E1)"
            )
        if isinstance(basis, dict) and not basis:
            item.pop(LEG_PRICE_BASIS_KEY, None)
    return notes


def _validate_key_stocks_struct_prices(key_stocks: list[Any] | None) -> None:
    """C6 · key_stocks[].{forward_sweet,breakout_confirm,target,exit}_price 若有必须数值/None."""
    if not key_stocks:
        return
    for item in key_stocks:
        if not isinstance(item, dict):
            continue
        for key in _KEY_STOCK_NUMERIC_KEYS:
            if key in item:
                v = item[key]
                if v is not None and not isinstance(v, (int, float)):
                    raise ValueError(
                        f"key_stocks[].{key} 必须是数值或 None(禁 '129元' 式字符串 · "
                        f"C5 方向健康 job 机器扫此键)· 收到 {v!r}"
                    )


def _row_val(row: Any, idx: int, key: str) -> Any:
    """tuple / dict 两种 row factory 同取(铁律 26 对偶条款:本模块被 MCP tuple 侧与 pool dict 侧双端消费)."""
    if row is None:
        return None
    if isinstance(row, tuple):
        return row[idx]
    return row.get(key)


#: 写口共用的「库内现值」列(`_stored_row` 读 · `upsert_active_direction` RETURNING 同一组)
_STORED_COLS = (
    "status",
    "key_stocks",
    "parallel_sectors",
    "line_relations",
    "relations_as_of",
)


def _stored_row(conn: Any, direction_key: str) -> dict[str, Any] | None:
    """库里现存的 `{status, key_stocks, parallel_sectors, line_relations, relations_as_of}` · 不存在 / 读不到返 None。

    🔴 **2026-09-08 `pending_work #435` / `#437` 治本**:本模块的写入侧早就是**部分更新**
    (`COALESCE(EXCLUDED.x, active_directions.x)`),而**校验与回执仍只看本次 payload**
    ⇒ 两者对同一次调用有两套「这条方向长什么样」的认识:

    - `#437`:只改 `key_stocks` 不传 `parallel_sectors` ⇒ 引用校验看到空分母,
      抛「本方向 parallel_sectors 为空」**把一次合法的部分更新拒掉**,
      于是调用方被迫整块回贴 `parallel_sectors`(含已知伪 concept_code)才写得进 ——
      而整块回贴正是 `ISSUE-0830A` 洗库事故的形状。
    - `#435`:同一根因的另一面 —— 不传 `key_stocks` 时回执报
      「key_stocks 全缺突破确认位」**假告警**,而写后回读证明确认价并不缺。
      危害比拒收更隐蔽:它**诱导下游去硬凑一个确认价**(违 DEC-133)。

    ⇒ 校验一律对**生效值**(payload 给了就用 payload,没给就用库里的)求,与写入侧同一套语义。

    🔴 **2026-09-16 `#589` / `#638` 同根因再进一步**:回执(观察腿 / 四价缺口)**不再对「生效值」求,
    改对写完之后 RETURNING 回来的库内现值求**(见 `upsert_active_direction` 尾段)——
    「生效值」是写前的推算,而 `status` / `cycle_phase` 这两列当时决定观察腿该不该生成(DEC-313 起只看 status),
    此前回执只看本次入参:同一条 parked + distribute 的方向,三分钟内两条相反回执。
    本函数只剩**写前校验**一个用途(`status` 省略时的保留值也从这里取)。
    """
    try:
        row = conn.execute(
            f"SELECT {', '.join(_STORED_COLS)} FROM active_directions WHERE direction_key = %s",
            (direction_key,),
        ).fetchone()
    except Exception as e:  # noqa: BLE001 · 读不到就退回 payload 语义,不因为读失败拒掉一次合法写入
        # 返 None 与「库里没有这一行」同形 ⇒ 必须留一行真错因:读失败后同一事务里的写入若再报
        # `InFailedSqlTransaction`,那是果不是因,因只在这一行(吞异常审计 2026-09-17)
        logger.warning(
            f"active_directions · 写前读库内现值失败 {direction_key} · {type(e).__name__}: {e!s:.160}"
        )
        return None
    if row is None:
        return None
    return {k: _row_val(row, i, k) for i, k in enumerate(_STORED_COLS)}


def _effective(payload: list[Any] | None, stored: list[Any] | None) -> list[Any] | None:
    """生效值 = payload 给了就用它(**含显式空列表**),`None`(没给)才回落库里的值。

    ⚠️ `[]` 与 `None` 语义相反:前者是「写入空」,后者是「保留原值」。
    合并成一个会让「清空一条方向的环节表」这个动作变得不可能表达。
    """
    return stored if payload is None else payload


#: DEC-313 · 这三种关系是对一条具体的市场线说的 ⇒ 必须给簇号;先手(线还没起)/ 独立行情(线退潮或没有线)可不给
_RELATION_NEEDS_LINE: frozenset[str] = frozenset({"resonate", "follow", "detached"})

#: DEC-313 · 方向级段位三格停收的拒收文案(MCP 包装原样贴给模型 · 一句话教它写什么)
DIRECTION_PHASE_RETIRED_MSG = (
    "DEC-313 · 方向一级不判主力周期段(段位只在票级):`cycle_phase` / `cycle_phase_basis` / `game_q` 方向写口已停收 —— "
    "方向答它和市场线的关系:`line_relations=[{cluster_id(主线页簇 id), relation ∈ lead 先手 / resonate 共振 / "
    "follow 跟随补涨 / detached 脱节 / independent 独立行情 / no_line 无市场线, basis=[≥1 条日尺度读数 · 同一行带来源标]}]`,"
    "跨多条线分行写;线的状态看线(生命周期 + 线状态),环节的早晚写在环节上,票的段位写在票上"
    "(例:市场线第 9 天分歧、研究面核心件刚跟上 ⇒ relation=follow,不是方向「拉升早段」)"
)


def _data_day(conn: Any) -> _dt.date:
    """数据日 = 最新主线页那天(关系里引的簇号按这一页认)· 读不到退回 `time_utils.data_day()`."""
    try:
        row = conn.execute(
            "SELECT max(trade_date) AS d FROM market_mainline_daily WHERE trade_date <= %s",
            (today_cn(),),
        ).fetchone()
        d = row[0] if isinstance(row, tuple) else (row or {}).get("d")
        if d is not None:
            return cast(_dt.date, d)
    except Exception as e:  # noqa: BLE001 · 读不到不拒写入,退回日历数据日并留痕
        logger.warning(
            f"active_directions · 数据日读主线页失败 ⇒ 退回 data_day() · {type(e).__name__}: {e!s:.120}"
        )
    return data_day()


# rule:direction.relation
# rule:reading.fact_must_have_happened
def prepare_line_relations(conn: Any, rels: Any) -> list[dict[str, Any]]:
    """`line_relations` 写口校验 + 规范化(DEC-313)· 拒收抛 ValueError(一句话说清改什么).

    每行 {cluster_id?, relation, basis[≥1], note?}:`relation` ∈ `stage_words.RELATION_VALUES`;
    除 `no_line` 外必须给 `cluster_id`,且它在数据日主线页上(落库时补 `line_name`);同一簇不许两行;
    `no_line` 只能单独一行;`basis` ≥1 条且至少 1 条是日尺度读数(`core.evidence_scale` · 关系是盘面事实,不是季报推出来的 ·
    条件 / 推测句不算 · `veto_class.is_hypothetical_reading` · R3 2026-11-12)。
    """
    from src.core.evidence_scale import scale_of
    from src.core.stage_words import RELATION_CN, RELATION_VALUES
    from src.core.veto_class import is_hypothetical_reading

    if not isinstance(rels, list) or not rels:
        raise ValueError(
            "DEC-313 · line_relations 须是非空列表 [{cluster_id, relation, basis[]}] —— 不想改就整个省略(保留旧值)"
        )
    d = _data_day(conn)
    out: list[dict[str, Any]] = []
    seen: set[int] = set()
    for i, r in enumerate(rels, 1):
        if not isinstance(r, dict):
            raise ValueError(
                f"DEC-313 · line_relations 第 {i} 行须是对象 {{cluster_id, relation, basis}}"
            )
        rel = str(r.get("relation") or "").strip()
        if rel not in RELATION_VALUES:
            opts = " / ".join(f"{k} {v}" for k, v in RELATION_CN.items())
            raise ValueError(
                f"DEC-313 · line_relations 第 {i} 行 relation={rel!r} 不认 —— 只收:{opts}"
            )
        basis = r.get("basis")
        if not isinstance(basis, list) or not [
            x for x in basis if isinstance(x, str) and x.strip()
        ]:
            raise ValueError(
                f"DEC-313 · line_relations 第 {i} 行 basis 须 ≥1 条读数(每条同一行带来源标)"
            )
        basis = [x.strip() for x in basis if isinstance(x, str) and x.strip()]
        # R3(2026-11-12):条件 / 推测句(「若明日放量涨停」)不是盘面读数
        if not any(scale_of(x) == "d" and not is_hypothetical_reading(x) for x in basis):
            raise ValueError(
                f"DEC-313 · line_relations 第 {i} 行 basis 至少 1 条日尺度读数(涨停家数 / 封板 / 主力净额 / 席位 …;关键词认不出就在句里标〔d〕)—— "
                "关系是「研究面和市场线今天怎么走」的盘面事实,季报 / 调研读数推不出来"
            )
        row: dict[str, Any] = {"relation": rel, "basis": basis}
        cid = r.get("cluster_id")
        has_cid = str(cid if cid is not None else "").lstrip("-").isdigit()
        if rel == "no_line":
            if len(rels) > 1 or has_cid:
                raise ValueError(
                    "DEC-313 · relation=no_line(无市场线)只能单独一行、不带 cluster_id —— 有对应的线就按线写关系"
                )
        elif not has_cid and rel in _RELATION_NEEDS_LINE:
            raise ValueError(
                f"DEC-313 · line_relations 第 {i} 行 relation={rel} 要给 cluster_id(证据包主线页「簇 id」)—— "
                "共振 / 跟随补涨 / 脱节都是对一条具体的线说的"
            )
        if has_cid:
            cid = int(str(cid))
            if cid in seen:
                raise ValueError(
                    f"DEC-313 · line_relations 里簇 {cid} 出现两行 —— 一条线只写一个关系"
                )
            seen.add(cid)
            hit = conn.execute(
                "SELECT cluster_name FROM market_mainline_daily WHERE trade_date = %s AND cluster_id = %s",
                (d, cid),
            ).fetchone()
            if hit is None:
                raise ValueError(
                    f"DEC-313 · 簇 {cid} 不在数据日 {d} 的主线页上 —— 关系只能对当天页上的线写(线没上页 ⇒ 研究面独强写 independent,"
                    "研究面先动而线未起写 lead 并不带簇号的那条读数写进 basis)"
                )
            row["cluster_id"] = cid
            row["line_name"] = str(hit[0] if isinstance(hit, tuple) else hit["cluster_name"])
        note = r.get("note")
        if isinstance(note, str) and note.strip():
            row["note"] = note.strip()
        out.append(row)
    return out


# ── 写口共用的两条「规范化 + 结构守卫」链(2026-09-16 · `#590` / `#644` 治本时抽出)──────
#
# 🔴 为什么抽成函数而不是各写口各写一遍:整块写口(`upsert_active_direction`)与单元写口
#    (`edit_direction_list_item`)对同一个数组必须**过同一条校验链**,否则窄写口会成为绕过
#    校验的后门(或反过来,窄写口比整块口严,同一格从两个口写进去两种结果)。
#    两条链的顺序与内容照搬 upsert 原文,一个判据不增不减。


def _prepare_key_stocks(key_stocks: list[Any] | None) -> tuple[list[Any] | None, list[str]]:
    """`key_stocks` 写前:campaign_role 拆分规范化 → link_role 词表 → 四价数值型 · 返 `(新列表, 留痕)`."""
    notes: list[str] = []
    if key_stocks:
        key_stocks, notes = normalize_key_stocks_campaign_role(key_stocks)
        notes.extend(campaign_role_length_notes(key_stocks))  # DEC-287 J-4 · 超长只提示(W1-E E.2)
    _validate_key_stocks_link_roles(key_stocks)  # DEC-109 Phase 1d · 链上映射词表守护
    _validate_key_stocks_struct_prices(key_stocks)  # DEC-158 C6 · 结构化价数值型守卫
    _validate_key_stocks_system_eps(key_stocks)  # DEC-144 DRIFT-01 **票级**(2026-09-18 接全)
    _validate_key_stocks_research_layer(
        key_stocks
    )  # DEC-263 E1 · 来源 / below_price / 算不出原因 形状
    _mark_leg_price_sources(
        key_stocks
    )  # DEC-263 E1 · 研究写的腿价标 research(机械兜底标 mechanical 由 20:03 job 写)
    return key_stocks, notes


def _prepare_parallel_sectors(
    conn: Any, parallel_sectors: list[Any] | None
) -> tuple[list[Any] | None, list[str]]:
    """`parallel_sectors` 写前:声明前缀规范化 → 结构守卫 → 概念码机器补码 + 在册校验 · 返 `(新列表, 留痕)`."""
    notes: list[str] = []
    if parallel_sectors:
        from src.db.concept_codes import canonicalize_concept_basis

        parallel_sectors, notes = canonicalize_concept_basis(parallel_sectors)
    _validate_parallel_sectors(parallel_sectors)  # DEC-158 C6 · rotation_status/concept_code 守卫
    # 🔴 DEC-218 D10(2026-09-04)· `concept_code` **必填**,机器先按名补(单一真相 `src.db.concept_codes`),
    #    补不上的**拒收**并把最接近的候选印回去 —— 「THS 没有对应概念」也是合法答案,但必须显式声明
    #    (`concept_code_basis='no_ths_concept:<为什么>'`)。此前半数环节无码 ⇒ D6「映射概念成员」那条边是断的。
    if parallel_sectors:
        from src.db.concept_codes import assert_parallel_sectors_coded, resolve_parallel_sectors

        parallel_sectors, _unresolved = resolve_parallel_sectors(conn, parallel_sectors)
        _cand = {str(u.get("sector")): u.get("candidates") or [] for u in _unresolved}
        for _it in parallel_sectors:
            if isinstance(_it, dict) and str(_it.get("sector")) in _cand:
                _it["_candidates"] = _cand[str(_it.get("sector"))]
        # 🔴 #438(2026-09-08):把「在册码集合」一并传进去 —— 守卫此前只问「填没填」,
        #    任何非空字符串都放行 ⇒ 伪码 / 错源从写口一路进库。取不到索引 ⇒ 传 None(不拦但记账)。
        try:
            from src.db.concept_codes import load_concept_index

            _known = {c for c, _n, _t in load_concept_index(conn)}
        except Exception as _e:  # noqa: BLE001 · 索引读不到不该挡住研判场落库,但不许静默
            logger.warning(
                f"concept_code 在册校验降级(读 ths_concept_index 失败 · 本次只校验「填没填」)· "
                f"{type(_e).__name__}: {_e!s:.120}"
            )
            _known = None
        try:
            assert_parallel_sectors_coded(parallel_sectors, known_codes=_known)
        finally:
            for _it in parallel_sectors:
                if isinstance(_it, dict):
                    _it.pop("_candidates", None)
    return parallel_sectors, notes


def _validate_key_stock_sector_ref(
    key_stocks: list[Any] | None, parallel_sectors: list[Any] | None
) -> None:
    """🔴 `key_stocks[].sector` 必须指向本方向 `parallel_sectors[].sector`(引用完整性 · #117).

    ## 这个字段治的是什么(2026-08-18 ·用户(略))

    实测:`ai_compute_chain` 里光模块(300308/XXXXXX)与组内其余的残差相关中位仅 **N/N**,
    而 PCB-CCL 七只之间是 **0.40~0.51**(差 2-3 倍),**最不相关的三对全部跨簇**;
    `defense_military_chain` 六只中位残差相关 **0.014**,中瓷电子↔中航沈飞 **−0.415 反向**。

    🔑 **但这不是「叙事归类错了」** —— `direction_key` 按**叙事**做机会发现是用户2026-08-16
    定死的,「AI算力产业链」确实是一个故事。真正的缺陷在**另一处**:
    方向**已经知道自己的环节结构**(`parallel_sectors`:光模块CPO / 存储芯片 / 先进封装 …),
    也知道自己的票(`key_stocks`),**但两者之间没有边** ——
    `key_stocks[]` 只带 `link_role`(上下游位置),不带**它属于哪个并列环节**。

    ⇒ 于是「光模块」和「PCB-CCL」两个环节被摊平成一个无差别列表,
    而**任何想问「这个方向的光模块暴露有多少」的东西都算不出来**。
    实测的低相关正是「两个环节被当成一个」该有的形状。

    ## 为什么必须校引用而不是自由文本

    不校 ⇒ 这个字段会长出 `光模块` / `光模块CPO` / `CPO` 三种写法,
    半年后没人能按它聚合 —— 那时它就变成又一个恒空的列(与 `anchor_stale_flag` 同族)。
    **校引用是这个字段有没有用的分界线,不是洁癖。**

    ⚠️ `sector` **可省略**(存量票没有,不阻塞写入);给了就必须对得上。
    """
    if not key_stocks:
        return
    known = {
        str(it.get("sector"))
        for it in (parallel_sectors or [])
        if isinstance(it, dict) and it.get("sector")
    }
    for item in key_stocks:
        if not isinstance(item, dict):
            continue
        sec = item.get("sector")
        if sec is None:
            continue
        if not isinstance(sec, str) or not sec.strip():
            raise ValueError(f"key_stocks[].sector 必须是非空字符串或省略 · 收到 {sec!r}")
        if not known:
            raise ValueError(
                f"key_stocks[].sector={sec!r} 无法校验:本方向 parallel_sectors 为空 · "
                "先写 parallel_sectors 再给个股打环节标(否则这个字段没有分母)"
            )
        if sec not in known:
            raise ValueError(
                f"key_stocks[].sector={sec!r} 不在本方向 parallel_sectors 里 · "
                f"合法值 {sorted(known)} · "
                "禁自由文本(同一环节三种写法 = 半年后没人能按它聚合)"
            )


def _validate_parallel_sectors(parallel_sectors: list[Any] | None) -> None:
    """C6 · parallel_sectors[] 结构守卫:rotation_status 词表 + concept_code/lead_lag_rank 类型."""
    if not parallel_sectors:
        return
    for item in parallel_sectors:
        if not isinstance(item, dict):
            continue
        rs = item.get("rotation_status")
        if rs is not None and rs not in ROTATION_STATUS_VALUES:
            raise ValueError(
                f"parallel_sectors[].rotation_status 必须 ∈ {ROTATION_STATUS_VALUES} 或省略 · "
                f"收到 {rs!r}"
            )
        cc = item.get("concept_code")
        if cc is not None and not isinstance(cc, str):
            raise ValueError(
                f"parallel_sectors[].concept_code 必须是 str(同花顺概念代码映射)或 None · 收到 {cc!r}"
            )
        llr = item.get("lead_lag_rank")
        if llr is not None and not isinstance(llr, int):
            raise ValueError(f"parallel_sectors[].lead_lag_rank 必须是 int 或 None · 收到 {llr!r}")
        # `#519`:true = 这一环映射的概念只喂雷达,成员不计入本方向(点火榜 / 候选面 / 新簇线索)
        ro = item.get("radar_only")
        if ro is not None and not isinstance(ro, bool):
            raise ValueError(f"parallel_sectors[].radar_only 必须是 bool 或省略 · 收到 {ro!r}")


def _validate_key_stocks_link_roles(key_stocks: list[Any] | None) -> None:
    """宽松校验 key_stocks 链上映射 link_role(DEC-109 Phase 1d · 写入端桥守护).

    设计(向后兼容 1b 自由格式 · 不破已 ship 契约):
    - item 是 dict 且**有**非空 `link_role` → 必须 ∈ LINK_ROLE_VALUES(否则 fail-fast ValueError)
    - item 无 link_role / 非 dict(1b 自由格式 / 非链方向)→ 允许(不强制结构)

    完整链图结构校验在 chain.md(src/kb/chain_graph.py)· 此处只守 link_role 词表
    (漏斗1 industry_chain_research 写 active_directions 时,链上映射 link_role 不漂出词表)。
    """
    if not key_stocks:
        return
    for item in key_stocks:
        if isinstance(item, dict):
            role = item.get("link_role")
            if role is not None and role not in LINK_ROLE_VALUES:
                raise ValueError(
                    f"key_stocks[].link_role 必须 ∈ {LINK_ROLE_VALUES} 或省略 · 收到 {role!r}"
                )
            # ⭐ DEC-208 · `campaign_role` **刻意不做 fail-fast 白名单**(与 link_role 相反)。
            #
            # 🔴 理由是一次真实误伤:白名单版本当场清掉了 36 个研判场写的真判断
            #    (已全量还原 · 逐字核对 43/43)。见 `CAMPAIGN_ROLE_VALUES` 上方那段。
            # ⇒ 这里只做**规范值提示**:词表外的自由文本合法且**不告警**
            #    (它们是研究表达,不是错误)。机器要精确匹配的只有 `hot_money_vehicle`
            #    这类规范值,而那由下游读方按等值匹配自取,不需要写入端把别的值杀掉。
            #
            # ⚠️ 唯一真拦的一类:**含换行**的角色位 —— 那会让任何按角色分组的读方炸成一行一个组。
            #    🔴 DEC-287 J-4 · W1-E E.2(2026-10-14):超长(> CAMPAIGN_ROLE_MAX_LEN)**不再拒**,
            #    全文照落 + 回执提示(`campaign_role_length_notes`);它拦的是形态不是内容,而「长」不是坏形态。
            crole = item.get("campaign_role")
            if isinstance(crole, str) and "\n" in crole:
                raise ValueError(
                    f"key_stocks[].campaign_role 含换行({len(crole)} 字符)—— 那是一段备注不是一个角色:"
                    "本格只放角色(规范值或一短句 · 单行 · 过长只提示不拒),依据 / 长说明写进同一项的 `note`;"
                    "写成「<规范值> · <说明>」会被自动拆成规范值 + note,不必重试整包。"
                    f"规范值(可选用,便于机器精确匹配):{CAMPAIGN_ROLE_VALUES}"
                )
            _validate_anchor_stamps(item)


# ── 四价时效戳(批3 B3-4 · 2026-08-09 ·用户拍板)──────────────────────────
# 四价(forward_sweet/breakout_confirm/target/exit_price)本来就是 per-stock typed 且在产
# (@2026-08-09 真数:45 条 key_stocks / 四价齐 33 / 缺 12)。**欠的不是结构,是时效**——
# 「四价沿用 2026-08-05 满血深研 · 未重定」这句只写在方向级 basis 的**中文自由文本**里,
# 机器完全读不到(8/11 方向含「沿用」)。于是段2 会拿 stale target 论证「已越 target ⇒ observe」,
# 系统自己在 08-09 的 basis 里已承认那是**循环论证**,而这正是 08-07 判胜宏 observe 的理由。
# ⇒ 本批只建**容器与戳**;那道「不得单以已越 stale target 判 observe」的闸是决策语义,归批 4。
# ⚠️ 四价键名**复用既有 `_KEY_STOCK_NUMERIC_KEYS`**,不另立一份常量
#    ——「同一概念两套定义」正是本轮在治的病(位置折价 D / 分位量纲都栽在这上面)。


def _validate_anchor_stamps(item: dict[str, Any]) -> None:
    """校验 key_stocks[] 的两个时效戳(向后兼容:不带则放行,只对新写 enforce 类型)

    - `anchor_as_of`:四价的数据时点(ISO 日期串 `YYYY-MM-DD`)· 轻核档继承时**复制上一轮值不改**
    - `target_stale`:布尔 · 缺省由 `anchor_state()` 按 as_of 龄推导
    """
    as_of = item.get("anchor_as_of")
    if as_of is not None and (not isinstance(as_of, str) or not _ISO_DATE_RE.match(as_of)):
        raise ValueError(
            f"key_stocks[].anchor_as_of 必须是 ISO 日期串 YYYY-MM-DD · 收到 {as_of!r}"
            "(四价时点机器可读是批4 stale-target 闸的唯一输入 · 禁写「沿用 08-05」自由文本)"
        )
    stale = item.get("target_stale")
    if stale is not None and not isinstance(stale, bool):
        raise ValueError(f"key_stocks[].target_stale 必须是布尔 · 收到 {stale!r}")


def anchor_state(item: dict[str, Any], today: date | None = None) -> dict[str, Any]:
    """单只 key_stock 的四价时效判定(纯函数 · 供渲染层与批4 的闸共用单一真相)

    返 {has_four, as_of, age_days, stale, why}:
    - `target_stale` 显式为 True → stale(写方说了算)
    - 有四价但**无 as_of 戳** → stale(= 现存 8/11 方向「沿用未重定」的机器可读化)
    - as_of 龄 > `ANCHOR_STALE_DAYS` → stale
    """
    has_four = all(item.get(k) is not None for k in _KEY_STOCK_NUMERIC_KEYS)
    as_of = item.get("anchor_as_of")
    age = None
    if isinstance(as_of, str) and _ISO_DATE_RE.match(as_of):
        try:
            age = ((today or date.today()) - date.fromisoformat(as_of)).days  # noqa: DTZ011
        except ValueError:
            age = None
    if item.get("target_stale") is True:
        return {
            "has_four": has_four,
            "as_of": as_of,
            "age_days": age,
            "stale": True,
            "why": "显式标记",
        }
    if not has_four:
        return {
            "has_four": False,
            "as_of": as_of,
            "age_days": age,
            "stale": True,
            "why": "四价不齐",
        }
    if age is None:
        return {
            "has_four": True,
            "as_of": as_of,
            "age_days": None,
            "stale": True,
            "why": "无 as_of 戳",
        }
    if age > ANCHOR_STALE_DAYS:
        return {
            "has_four": True,
            "as_of": as_of,
            "age_days": age,
            "stale": True,
            "why": f"龄 {age}d",
        }
    return {"has_four": True, "as_of": as_of, "age_days": age, "stale": False, "why": ""}


# ── system_eps_forward typed 子 schema(DEC-144 3a/DRIFT-01 · valuation_anchor 内嵌 · 防字段漂移)──
# valuation_anchor 是 untyped JSONB(expected_profit/fair_value/target_price/exit_price 自由键)·
# DEC-144 1d 起 LLM 可在其中写 system_eps_forward(系统自测 EPS 双栏)· 无 typed 守卫则一会话写
# eps.base、另一会话写 eps_base / system_eps 静默落 null(DEC-133 字段漂移同型坑 · 上次害死 13 研究价)。
# 治本(类比 _validate_key_stocks_link_roles · 写入端桥 fail-fast · 缺键报错非静默)· **向后兼容**:
# 仅当 valuation_anchor 含 system_eps_forward 键才校验(老行/无该键 → 放行 · 只对新写 enforce)。
# ⚠️ DEC-144 3a 钦定(2026-06-20)· 重大变更需用户当场拍板 · 详 docs/decisions/DEC-144-*.md
EPS_FORWARD_METHOD_VALUES: tuple[str, ...] = ("dcf", "earnings", "chain")
_EPS_TRIPLE_KEYS: tuple[str, ...] = ("bear", "base", "bull")


def _validate_valuation_anchor(valuation_anchor: dict[str, Any] | None) -> None:
    """3a/DRIFT-01(DEC-144)· 校验 valuation_anchor.system_eps_forward typed 子 schema(若有).

    向后兼容:无 valuation_anchor / 无 system_eps_forward 键 → 放行(只对新写 enforce · 不破老行)。
    含 system_eps_forward → fail-fast 校验结构(缺键/漂移键报错非静默):
    - system_eps_forward 必须是 dict
    - eps 子 dict 必须含 bear/base/bull 三键 + 数值/None(治 eps.base vs eps_base 顶层漂移核心)
    - fy / as_of 必填(防顶层字段漂移)· method 若有 ∈ {dcf,earnings,chain}
    """
    if not valuation_anchor or not isinstance(valuation_anchor, dict):
        return
    sef = valuation_anchor.get("system_eps_forward")
    if sef is None:
        return  # 向后兼容:无 system_eps_forward → 老格式放行
    if not isinstance(sef, dict):
        raise ValueError(
            f"valuation_anchor.system_eps_forward 必须是 dict(typed 子 schema)· 收到 {type(sef).__name__}"
        )
    eps = sef.get("eps")
    if not isinstance(eps, dict):
        raise ValueError(
            "valuation_anchor.system_eps_forward.eps 必须是 dict 含 bear/base/bull"
            "(DRIFT-01:禁顶层 eps_base/eps_bear 漂移键 · 必须嵌套 eps:{bear,base,bull})"
        )
    missing = [k for k in _EPS_TRIPLE_KEYS if k not in eps]
    if missing:
        raise ValueError(
            f"system_eps_forward.eps 缺键 {missing} · 必须三态齐 bear/base/bull(非单点 · DEC-144 §4.4)"
        )
    for k in _EPS_TRIPLE_KEYS:
        v = eps[k]
        if v is not None and not isinstance(v, (int, float)):
            raise ValueError(f"system_eps_forward.eps.{k} 必须是数值或 None · 收到 {v!r}")
    for req in ("fy", "as_of"):
        if not sef.get(req):
            raise ValueError(
                f"system_eps_forward 缺 {req}(防顶层字段漂移 · fy=财年 / as_of=数据时点 必填)"
            )
    method = sef.get("method")
    if method is not None and method not in EPS_FORWARD_METHOD_VALUES:
        raise ValueError(
            f"system_eps_forward.method 必须 ∈ {EPS_FORWARD_METHOD_VALUES} 或省略 · 收到 {method!r}"
        )


def _validate_key_stocks_system_eps(key_stocks: list[Any] | None) -> None:
    """DEC-144 DRIFT-01 **票级**(2026-09-18用户拍板(略)).

    `key_stocks[].system_eps_forward` 与方向级 `valuation_anchor.system_eps_forward` **同一套 typed 子 schema**
    (`fy` / `as_of` 必填 · `eps:{bear,base,bull}` 嵌套 · `method` ∈ dcf/earnings/chain 可省),校验函数复用
    `_validate_valuation_anchor`,拒收文案前缀 `key_stocks[i](code)` 定位到那一只。
    向后兼容同规:没这个键 / 显式 None ⇒ 放行(「没算」是合法答案;编一个才不是)。

    为什么必须有票级:方向级那一份是**锚票**的数(11 条 active 方向 9 条带,74 只 key_stock 票级 0 只带 · 2026-09-18 现查),
    证据包 seg5 / 方向页同环倍数 / F0 目标价格要的是**每只票自己的**系统自测 —— 券商覆盖 <3 家时的唯一回退;
    没有 typed 守卫,票级会像 ISSUE-0816G 之前那样一会话写 eps.base、另一会话写 eps_base 静默落 null。
    """
    for i, item in enumerate(key_stocks or []):
        if not isinstance(item, dict) or "system_eps_forward" not in item:
            continue
        sef = item.get("system_eps_forward")
        if sef is None:
            continue
        try:
            _validate_valuation_anchor({"system_eps_forward": sef})
        except ValueError as e:
            raise ValueError(
                f"key_stocks[{i}]({item.get('code')}).{str(e).replace('valuation_anchor.', '')}"
                "(DEC-144 DRIFT-01 票级 · 与方向级同一套 typed 子 schema)"
            ) from e


# ---------- 读:code → 方向 tier(DEC-218 D8 / ⑥)----------

_SQL_TIER_BY_CODE = """
SELECT ks->>'code' AS code, ad.tier
FROM active_directions ad, jsonb_array_elements(COALESCE(ad.key_stocks, '[]'::jsonb)) ks
WHERE ad.status = 'active' AND ad.retired_at IS NULL
  AND ad.tier IS NOT NULL AND COALESCE(ks->>'code', '') <> ''
"""


def tier_by_code(conn: psycopg.Connection[Any] | Any) -> dict[str, str]:
    """`{code: tier}` —— 该票所在 active 方向的 `tier`(`main` / `watch`)· DEC-218 D8.

    同一只票落在多条方向里 ⇒ 取最高档(`main` 压过 `watch`)。没写 tier 的方向**不出现**
    (读方按「未定」处理,不猜)。成交优先级默认键第二级(⑥)与方向页共用这一口。
    ⚠️ 只读 `key_stocks` 成员 —— 链图节点 / 概念成员的「方向内」判定在 `direction_members`,
    tier 是方向级属性,给票排序时只认研究层点名的 key_stocks。
    """
    out: dict[str, str] = {}
    rank = {"main": 0, "watch": 1}
    for r in conn.execute(_SQL_TIER_BY_CODE).fetchall():
        code = str(r["code"] if isinstance(r, dict) else r[0])
        tier = str(r["tier"] if isinstance(r, dict) else r[1])
        if code not in out or rank.get(tier, 9) < rank.get(out[code], 9):
            out[code] = tier
    return out


# ---------- 写入 ----------


# rule:direction.tier_by_mainline_review
@transactional(operation="active_directions_upsert")
def upsert_active_direction(
    conn: psycopg.Connection[Any],
    *,
    direction_key: str,
    direction_name: str,
    thesis: str | None = None,
    # 🔴 2026-09-16(`#589` 同批 · 与 `thesis` ISSUE-0903G 同型)· **None = 保留库内现值;新建时 active**。
    #    此前默认 'active' 且 SET 恒覆写 ⇒ 对一条 parked 方向只刷 key_stocks 而漏传 status,
    #    它就静默回到 active(= 重新进候选面),所有读数看起来一切正常 —— 部分更新做了一半。
    status: str | None = None,
    weight: float | None = None,
    valuation_anchor: dict[str, Any] | None = None,
    time_stop_date: _dt.date | None = None,
    consensus_gap: str | None = None,
    key_stocks: list[Any] | None = None,
    parallel_sectors: list[Any] | None = None,  # DEC-112 批5.5 · D-2 Layer2 并列板块(机器可读)
    source_task: str | None = None,
    reasons: list[Any] | None = None,
    # 🔴 DEC-202 v6 扩展 6 字段(migration 0168 · 2026-08-27)——首夜研判场自报
    # 「v6 扩展字段无写入通道」:表有列、spec 要求写、而写口不收 ⇒ 深研结论落不了库,
    # 只能留在 md 里,下游雷达/庭/腿型策略全部读不到。**表建了没人能写**,当晚补通道。
    lifecycle_stage: str | None = None,
    dominant_force: str | None = None,
    campaign_type: str | None = None,
    capital_evidence: dict[str, Any] | None = None,
    kill_conditions: list[Any] | None = None,
    # 🔴 AUDIT-2026-08-31 B-01 · 显式清空通道(不传 = 保留原值,是新的默认语义)
    clear_fields: list[str] | None = None,
    # 🔴 DEC-218 D0 / D8(2026-09-04 · 步 9b)· 三列写口:`cycle_phase` 方向级段位(DEC-313 起停收 · 传了拒收);
    #    研判场跨链裁定写 `tier`(main = 明日主攻 ≤3 · DEC-289 P2 起只许研判场写 main);`retire_review_due` 由 0-LLM `direction_snapshot` 按硬判据机械落,
    #    研判场答完去留后可清(`clear_fields=['retire_review_due']`)。不传 = 保留。
    cycle_phase: str | None = None,
    tier: str | None = None,
    retire_review_due: _dt.date | None = None,
    # 🔴 DEC-252(0275 · 2026-09-27)· 方向级段位依据(DEC-313 起随段位停收 · 传了拒收)
    cycle_phase_basis: list[str] | None = None,
    # 🔴 DEC-262 C6(0282 · 2026-10-02)· 方向级博弈四问(DEC-313 起随段位停收 · 四问是票级参与方的问题)
    game_q: dict[str, Any] | None = None,
    line_relations: list[dict[str, Any]] | None = None,
    # 🔴 `position_budget_pct` 已随 DEC-204 / migration 0190 **撤销**(幽灵闸:零数据零读方,
    #    而 DEC-203 §3.3 对同一个问题裁的是「不拍 cap · 只显形」)。方向级集中度现在走
    #    `evidence_pack_render._direction_exposure_lines()` —— 机器算占比,只报不拦。
) -> dict[str, Any]:
    """active_directions UPSERT · 幂等 ON CONFLICT (direction_key) DO UPDATE(同 key 重研究安全)

    Python 层 fail-fast 校验(镜像 DB CHECK · 早抛清晰 ValueError):
    - direction_key / direction_name / thesis 非空
    - status None(保留 · 新建=active)或 ∈ STATUS_VALUES
    - weight None 或 0-1
    - key_stocks[].link_role(若有)∈ LINK_ROLE_VALUES(DEC-109 Phase 1d · 宽松 · 无则允许)

    retired_at:status='retired' 时写 NOW() · 否则 NULL(re-activate 清空)。
    ⚠️ `status='parked'`(#424 排序截断 · 0227)落 **NULL** —— 它不是退役,只是这周排不进前 10。

    🔴 **2026-09-03 · 返回值从 `None` 换成回执 dict**(PLAN 5.10 / 5.6 · DEC-214):
    `{"direction_key", "four_price_warnings", "ignition_watch_legs", "effective_status",
    "effective_line_relations", "relations_as_of", "normalizations"}` ——
    - `four_price_warnings`:四价**完整性**告警(ISSUE-0831F · **不拒收**,见 `four_price_warnings`)
    - `ignition_watch_legs`:该方向可武装的 **advisory 观察腿**入参(C-1 后半的下注通道)
    - `effective_status` / `effective_line_relations` / `relations_as_of`:**写完之后库里的值**(RETURNING)
    🔴 **2026-09-16(`#589` / `#638` / `#642`)· 回执一律对 RETURNING 回来的库内现值求,不对入参求**:
    观察腿只在 `status='active'` 时生成 —— 与 06:30 `ignition_watch_materialize` 读方向图的谓词**同一条**,
    回执说的是物化**按方向图**会做的;DEC-313 起方向级 distribute 不再挡腿,所属市场线派发确认的票由 06:30 物化方按当天线状态再剔
    (回执不含这一步 —— 线状态是物化当天的读数,写方向图的夜里还不知道)。
    此前只看本次入参 ⇒ 只传 key_stocks 的部分更新对一条库内已是 parked 的方向仍回买入观察腿。
    ⚠️ 现有调用方(`record_decision` 的 MCP 包装)原来就忽略返回值 ⇒ 加返回值不破任何东西;
    MCP 包装同批把这两项贴进回执,**否则算出来没人看得见**(铁律 36.2:放进容器 ≠ 有人消费)。
    """
    if not direction_key or not direction_key.strip():
        raise ValueError("direction_key 必须非空")
    if not direction_name or not direction_name.strip():
        raise ValueError("direction_name 必须非空")
    # 🔴 **`thesis` 省略 = 保留旧值(2026-09-03 · `ISSUE-0903G`)· 但新建仍必填**
    #
    # 其余七项(weight / valuation_anchor / time_stop_date / consensus_gap /
    # key_stocks / parallel_sectors / reasons)2026-08-31 起已是「不传=保留」,
    # **唯 `thesis` 例外仍必填 ⇒ 部分更新做了一半**。
    #
    # 代价是研判场当晚实测到的:想只刷 `lifecycle_stage` + `dominant_force` 两个小格,
    # 却被逼在「回贴整篇论点」与「不刷格」之间二选一 —— 而回贴整篇正是 `ISSUE-0830A`
    # 要治的洗空形态。它选了不刷 ⇒ `updated_at` 没往前走 ⇒
    # **读「研究多久没更新」的读方会读到一个假信号**(研判场重研位当时按 `updated_at` 最旧优先轮转;
    # 2026-10-11 DEC-279 ⑧ 起改按底稿龄 —— 因为普通位每晚写库都刷新它,按它轮转 10-04 后 0 席)。
    #
    # ⚠️ **新建仍必填**:一条没有论点的方向没有意义。⇒ 只在「库里已有」时才允许省。
    # ⚠️ **仍然不许清空**(`clear_fields` 白名单不含 thesis)—— 省略是「保留」,不是「清空」,
    #    两者在数据上相反。原裁定「direction_name / thesis / status 必填项不可清空」不动。
    if thesis is not None and not thesis.strip():
        raise ValueError("thesis 传了就不能是空串 —— 要保留旧值请**整个省略**,不要传 ''")
    if thesis is None:
        # 🔴 **必须把旧论点取出来带进 VALUES,光靠 ON CONFLICT 的 COALESCE 不够** ——
        #    PG 在**构造待插入元组**时就检查 NOT NULL,那一步发生在冲突检测之前
        #    ⇒ 传 NULL 会直接 `NotNullViolation`,根本走不到 `DO UPDATE`。
        #    (2026-09-03 施工时真撞到,如实记:这不是「多此一举的读」。)
        _row = conn.execute(
            "SELECT thesis FROM active_directions WHERE direction_key = %s", (direction_key,)
        ).fetchone()
        if _row is None:
            raise ValueError(
                f"thesis 省略只在**更新已有方向**时合法,而 {direction_key!r} 库里没有 ⇒ "
                "新建一条方向必须给论点(一条没有论点的方向没有意义)"
            )
        thesis = _row[0] if isinstance(_row, tuple) else _row["thesis"]
    if status is not None and status not in STATUS_VALUES:
        raise ValueError(f"status 必须 ∈ {STATUS_VALUES} 或省略(保留) · 收到 {status!r}")
    if weight is not None and not (0.0 <= float(weight) <= 1.0):
        raise ValueError(f"weight 必须 None 或 0-1 · 收到 {weight!r}")
    if any(
        x is not None for x in (cycle_phase, cycle_phase_basis, game_q)
    ):  # rule:scale.no_upward_label
        raise ValueError(DIRECTION_PHASE_RETIRED_MSG)
    _rels = prepare_line_relations(conn, line_relations) if line_relations is not None else None
    if tier is not None and tier not in TIER_VALUES:
        raise ValueError(f"tier 必须 ∈ {TIER_VALUES} 或省略 · 收到 {tier!r}")
    if tier == "main" and str(source_task or "").strip() == "industry_chain_research":
        raise ValueError(
            "DEC-289 P2 · tier='main'(明日主攻)只由每晚研判场写 · industry_chain_research 不定主攻 —— "
            "不传 tier,排序进 weight 与终稿「研究面排序前三」"
        )
    # (DEC-262 C6 方向级博弈四问随方向段位一起停收 · DEC-313:四问是票级参与方的问题,方向一级答关系)
    # 🔴 2026-09-13 · 校验前先做两处**无歧义规范化**(治「写口拒收 → 整包重试」· ICR / 研判场两夜实拒):
    #    ① `key_stocks[].campaign_role='<规范值> · <说明>'` ⇒ 规范值 + 说明入 `note`
    #    ② `parallel_sectors[].concept_code_basis='no_ths_concept · <理由>'` ⇒ `no_ths_concept:<理由>`
    #    机器替人改了字就必须让人看见 ⇒ 留痕进回执 `normalizations`(MCP 包装贴给 LLM)。
    #    ⇒ 两条链与单元写口 `edit_direction_list_item` **共用**(`_prepare_*` · 2026-09-16 抽出)。
    key_stocks, _norm_notes = _prepare_key_stocks(key_stocks)
    for _ks in key_stocks or []:  # 2026-10-07 G1 · below_price 按最新收盘核
        if isinstance(_ks, dict) and _ks.get("code"):
            _verify_below_price_claim(conn, _ks, code=str(_ks["code"]), direction_key=direction_key)
    parallel_sectors, _n = _prepare_parallel_sectors(conn, parallel_sectors)
    _norm_notes.extend(_n)
    # 🔴 #437:引用校验对**生效值**求(payload 没给 ⇒ 用库里的),与写入侧的部分更新同语义。
    _stored = _stored_row(conn, direction_key)
    _stored_ks = _stored.get("key_stocks") if _stored else None
    _stored_ps = _stored.get("parallel_sectors") if _stored else None
    if key_stocks is not None:  # 2026-10-03 升级质量复核:抄回机器来源标却改了价 ⇒ 改标 research
        _norm_notes.extend(_reconcile_leg_price_sources(key_stocks, _stored_ks))
    _validate_key_stock_sector_ref(
        _effective(key_stocks, _stored_ks),
        _effective(parallel_sectors, _stored_ps),
    )  # #117 · 环节引用完整性
    # 🔴 `status` 省略 ⇒ 库里有就保留、没有就 active(与 `thesis` 同一套「读回来带进 VALUES」——
    #    NOT NULL 在构造待插入元组时就查,光靠 ON CONFLICT 的 COALESCE 走不到 DO UPDATE)。
    if status is None:
        status = str(_stored["status"]) if _stored and _stored.get("status") else "active"
    _validate_valuation_anchor(
        valuation_anchor
    )  # DEC-144 3a/DRIFT-01 · system_eps_forward 防字段漂移

    # ══ 🔴 AUDIT-2026-08-31 B-01(ISSUE-0830A)· 部分更新,不再全量覆盖 ══════════════
    #
    # 病:下面这七列原本是 `x = EXCLUDED.x` 硬覆盖 ⇒ **调用方漏传一个字段就把它清成 NULL**。
    # 2026-08-27 夜实测:`precious_metals_chain` 与 `defense_military_chain` 两条生产方向
    # 被洗成只剩 thesis,weight / valuation_anchor / time_stop_date / consensus_gap /
    # key_stocks / parallel_sectors / reasons **全 NULL**;而同批 12 条里 10 条完好
    # ⇒ 不是 schema 迁移,是写方漏传。
    # 放大:被洗空的方向在夜链里**没有任何可下注腿**(庭无四价可武装),而 `direction_health`
    # 因「无票可算」反而判 health='ok' —— **事故不但没报警,还被机器盖了章**(见 0.4 同批修)。
    #
    # 🔑 讽刺的是**同一条 SQL 里已经有正确写法**:v6 那五个扩展列(lifecycle_stage 等)
    # 用的就是 `COALESCE(EXCLUDED.x, active_directions.x)`。有人给新列做了部分更新,
    # 没回头改老列 —— 同一语句里两种语义并存,而只有老列那半会吃人。
    #
    # 新语义:**不传/传 None = 保留原值** · **显式传空值([] / {} / '')= 写入空值**
    #        · **标量列(weight / time_stop_date)要清空走 `clear_fields`**
    #        (沿用本仓已有的 `update_key_stock_prices(clear_prices=[...])` 范式,不发明新写法)。
    _clear = tuple(clear_fields or ())
    _bad = [c for c in _clear if c not in PARTIAL_UPDATE_COLS]
    if _bad:
        raise ValueError(
            f"clear_fields 只允许 ∈ {PARTIAL_UPDATE_COLS} · 收到非法项 {_bad}。"
            "direction_name / thesis / status 是必填项不可清空;"
            "要下线整条方向走 status='retired'(论点死了)或 'parked'(这周排不进前 10),不要靠清字段"
        )
    if _clear:
        # 显式清空是**罕见且危险**的动作(它正是 ISSUE-0830A 事故的外观)⇒ 必须留痕
        logger.warning(
            f"active_directions.upsert · {direction_key} **显式清空** {list(_clear)} "
            f"(by {source_task or '未标 source_task'})· 若非本意请立刻回贴 —— "
            "这与 ISSUE-0830A 的洗空事故在数据上长得一模一样"
        )
    _partial_set = ",\n            ".join(
        f"{c} = NULL" if c in _clear else f"{c} = COALESCE(EXCLUDED.{c}, active_directions.{c})"
        for c in PARTIAL_UPDATE_COLS
    )

    sql = """
        INSERT INTO active_directions (
            direction_key, direction_name, status, thesis, weight, valuation_anchor,
            time_stop_date, consensus_gap, key_stocks, parallel_sectors, source_task, reasons,
            lifecycle_stage, dominant_force, campaign_type, capital_evidence,
            kill_conditions, tier, retire_review_due,
            line_relations, relations_as_of, lifecycle_as_of,
            created_by,
            created_at, updated_at, retired_at
        ) VALUES (
            %(direction_key)s, %(direction_name)s, %(status)s, %(thesis)s, %(weight)s,
            %(valuation_anchor)s, %(time_stop_date)s, %(consensus_gap)s, %(key_stocks)s,
            %(parallel_sectors)s, %(source_task)s, %(reasons)s,
            %(lifecycle_stage)s, %(dominant_force)s, %(campaign_type)s,
            %(capital_evidence)s, %(kill_conditions)s,
            %(tier)s, %(retire_review_due)s,
            COALESCE(%(line_relations)s, '[]'::jsonb), %(relations_as_of)s, %(lifecycle_as_of)s,
            %(source_task)s,
            NOW(), NOW(), CASE WHEN %(status)s = 'retired' THEN NOW() ELSE NULL END
        )
        ON CONFLICT (direction_key) DO UPDATE SET
            direction_name = EXCLUDED.direction_name,
            status = EXCLUDED.status,
            -- `ISSUE-0903G`:省略 ⇒ 保留旧值(与其余七项对齐)· 清空仍走 clear_fields 白名单(不含它)
            -- ⚠️ 这里**不能**把 COALESCE 当机制 —— NOT NULL 在构造待插入元组时就检查,
            --    根本走不到 DO UPDATE。真正承重的是上面「省略时把旧论点读回来」那一段
            --    (2026-09-03 反向自测:拆掉那一段 ⇒ 正向用例转红;拆掉 COALESCE ⇒ 全绿)。
            thesis = EXCLUDED.thesis,
            -- 🔴 `source_task` 照旧覆写 —— 它答的是「**最后一个写方**」,这个语义是有用的
            --    (今晚是谁在维护这条方向)。病不在它会变,病在它被当成了立项者。
            -- 🔴 **`created_by` 不在这张 SET 表里,而且必须永远不在**(`pending_work #498` · 0239):
            --    「这条方向是谁立的项」只有 INSERT 那一刻答得出;每晚研判场 upsert 一次就覆写一次
            --    ⇒ 现查 11 条 active 的 `source_task` 全是 `mainline_review`、7 条 retired 全是
            --    `industry_chain_research`,差别不是立项者不同,是**最后写方**不同。
            --    ⇒ 「周日正研立的项 vs 每晚研判场新簇位立的项」两条通道的产出因此无法分开度量
            --    (DEC-218 D8 方向预判记分卡要按通道看)。
            --    ⚠️ 用**语句形状**保证不可覆写(这里根本没有那一行),不靠 COALESCE 也不靠注释守。
            source_task = EXCLUDED.source_task,
            __PARTIAL_SET__,
            lifecycle_stage = COALESCE(EXCLUDED.lifecycle_stage, active_directions.lifecycle_stage),
            dominant_force = COALESCE(EXCLUDED.dominant_force, active_directions.dominant_force),
            campaign_type = COALESCE(EXCLUDED.campaign_type, active_directions.campaign_type),
            capital_evidence = COALESCE(EXCLUDED.capital_evidence, active_directions.capital_evidence),
            kill_conditions = COALESCE(EXCLUDED.kill_conditions, active_directions.kill_conditions),
            -- 🔴 DEC-313:关系不传 = 保留(列 NOT NULL ⇒ VALUES 里已 COALESCE 成 [],这里按「本次给没给」分)
            line_relations = CASE WHEN %(rel_given)s THEN EXCLUDED.line_relations
                                  ELSE active_directions.line_relations END,
            relations_as_of = CASE WHEN %(rel_given)s THEN EXCLUDED.relations_as_of
                                   ELSE active_directions.relations_as_of END,
            lifecycle_as_of = COALESCE(EXCLUDED.lifecycle_as_of, active_directions.lifecycle_as_of),
            updated_at = NOW(),
            -- 2026-09-16:已退役的再写一次(含 status 省略=保留)**不重置退役时刻** —— 它答的是
            --   「这条链什么时候被判死」,只有第一次有意义;re-activate 仍清空。
            retired_at = CASE WHEN EXCLUDED.status = 'retired'
                              THEN COALESCE(active_directions.retired_at, NOW()) ELSE NULL END
        RETURNING status, key_stocks, parallel_sectors, line_relations, relations_as_of
    """
    # `_partial_set` 由上面按白名单 `_PARTIAL_COLS` 拼出,不含任何调用方字符串 ⇒ 无注入面
    sql = sql.replace("__PARTIAL_SET__", _partial_set)
    _ret = conn.execute(
        sql,
        {
            "direction_key": direction_key,
            "direction_name": direction_name,
            "status": status,
            "thesis": thesis,
            "weight": weight,
            "valuation_anchor": Jsonb(valuation_anchor) if valuation_anchor is not None else None,
            "time_stop_date": time_stop_date,
            "consensus_gap": consensus_gap,
            "key_stocks": Jsonb(key_stocks) if key_stocks is not None else None,
            "parallel_sectors": Jsonb(parallel_sectors) if parallel_sectors is not None else None,
            "source_task": source_task,
            # 跟 valuation_anchor/key_stocks 一致:None → SQL NULL(非 []· 防 round-trip 不对称)
            "reasons": Jsonb(reasons) if reasons is not None else None,
            "lifecycle_stage": lifecycle_stage,
            "dominant_force": dominant_force,
            "campaign_type": campaign_type,
            "capital_evidence": Jsonb(capital_evidence) if capital_evidence is not None else None,
            "kill_conditions": Jsonb(kill_conditions) if kill_conditions is not None else None,
            # DEC-313:方向段位三格(cycle_phase / cycle_phase_basis / game_q)不再写(上面已拒收)· 残留值走 clear_fields 清
            "tier": tier,
            "retire_review_due": retire_review_due,
            # DEC-313 · 关系 + 两格判断日期(数据日 = 最新主线页日 · 与关系里引的簇号同一天)
            "line_relations": Jsonb(_rels) if _rels is not None else None,
            "rel_given": _rels is not None,
            "relations_as_of": _data_day(conn) if _rels is not None else None,
            "lifecycle_as_of": _data_day(conn) if lifecycle_stage is not None else None,
        },
    ).fetchone()
    _after = {k: _row_val(_ret, i, k) for i, k in enumerate(_STORED_COLS)}
    # 🔴 机械后置步(DEC-202 · 2026-08-27 补):写了 lifecycle_stage 就**自动**落一行逐日序列。
    # 不做成「spec 要求 LLM 另外调一次写序列表」——那正是 v6 全案在治的形态
    # (铁律 43.2:高频 + 低注意力 + 零机器面 ⇒ 漏是必然的)。
    # 表本身在 0168 建好却零引用(纯孤儿),病根就是「建了表没建通道」。
    # 幂等:UNIQUE(trade_date, direction_key) + DO UPDATE ⇒ 同日多次重研安全。
    # 🔴 日期口径 = **庭日 `court_day()`**,不是 `CURRENT_DATE`(2026-09-16 · `#630` 真因):
    #    研判场 00:30 写的是「D 晚」的段,`CURRENT_DATE` 却把它落成 D+1 行 ⇒ 快照表凭空多出一个
    #    只有这一条链的 D+1 日,`stage_streaks` 满格后其余链在 D+1 全是缺行(= 断)⇒ streak 归零,
    #    而 16:10 快照要到当天下午才把 D+1 补齐。庭日对齐后同一晚的写全落 D 行(16:10 那行已存在)。
    if lifecycle_stage is not None:
        conn.execute(
            """
            INSERT INTO direction_stage_daily
                (trade_date, direction_key, lifecycle_stage, dominant_force, note, stage_fresh)
            VALUES (%(d)s, %(k)s, %(ls)s, %(df)s, %(note)s, TRUE)
            ON CONFLICT (trade_date, direction_key) DO UPDATE SET
                lifecycle_stage = EXCLUDED.lifecycle_stage,
                stage_fresh = TRUE,  -- DEC-313 · 当晚重判过 ⇒ 这一天的标签新鲜(D8 计数)
                dominant_force = COALESCE(EXCLUDED.dominant_force, direction_stage_daily.dominant_force),
                note = COALESCE(EXCLUDED.note, direction_stage_daily.note)
            """,
            {
                "d": court_day(),
                "k": direction_key,
                "ls": lifecycle_stage,
                "df": dominant_force,
                "note": f"by {source_task}" if source_task else None,
            },
        )
    # 🔴 5.10 / 5.6(DEC-214 · 2026-09-03)· 写完之后把两件事一起回执给庭:
    #    ① 四价完整性缺口(**不拒收** · ISSUE-0831F 【修】①)
    #    ② 这条方向可武装的 advisory 观察腿(C-1 后半 = 研究层的下注通道)
    #    ⚠️ 观察腿在这里只**算入参不落库**:武装动作归写口(`manage_trigger` / 庭),
    #       本函数是方向图的写口,替它武装腿会让「谁在武装」多出一个入口(DEC-211 A-1)。
    # 🔴 #435 → #589(2026-09-16):回执对**写后库内现值**(RETURNING)求 —— 不传 key_stocks 的
    #    部分更新此前会报「key_stocks 全缺突破确认位」假告警;不传 cycle_phase / status 的部分更新
    #    此前会对一条已是 distribute / parked 的方向回买入观察腿。两个病同一根:回执读的不是库。
    _eff_ks = _after.get("key_stocks")
    _eff_status = str(_after.get("status") or "")
    _warnings = four_price_warnings(_eff_ks, direction_key=direction_key)
    for _w in _warnings:
        logger.warning(f"active_directions · {_w}")
    # 🔴 `#612`(2026-09-17)· **移出 key_stocks 的票若也不在链图 ⇒ 它从研究面上消失了**(advisory · 不拒收)。
    #    spec 句「移出前核链图」是人的动作;这里是它的机器面:被移出的 code 用本方向链图(`chain_member_candidates`
    #    · 异名 / 母文档锚同一套规则)核一遍,不在 ⇒ 回执 `research_face_lost` + WARNING。链图不存在 ⇒ 每只都报
    #    (没有第二个研究面能接住它)。席位若真要它出研究面,回执让它看见自己做了什么。
    _face_lost = research_face_lost(direction_key, _stored_ks, key_stocks)
    for _w in _face_lost:
        logger.warning(f"active_directions · research_face_lost · {_w}")

    # 🔴 **`sync_coverage_universe(conn)` 已于 2026-08-29 撤下(pending_work#268)**
    #
    # 这条线 2026-08-17 建时是对的:那时产能读 `coverage_universe`,而它与
    # `key_stocks` 之间没有任何东西(下面那段原始理由完整保留,它没有过时,
    # 只是**它治的那个断点已经用另一种方式治好了**)。
    #
    # DEC-202 之后 `coverage_universe` 退役,四个读方陆续改直读 `key_stocks`:
    #   `chip_persona.select_persona_universe`(v6-C 已切)
    #   `intraday_bars_backfill._UNIVERSE_SQL`(v6-C 已切)
    #   `dossier_jobs.fetch_scan_scope`(**2026-08-29 本轮切**)
    #   `evidence_pack_render._SQL_METRICS.universe_n`(**2026-08-29 本轮切**)
    # ⇒ 四个全部直读源表之后,这条同步线**没有任何消费方** —— 再同步下去就是
    #   「写方还在动一张已退役的表」,而下一个人会以为那张表是活的。
    #
    # ⚠️ 撤的顺序不能反:先切读方、后撤写方。反过来会让事件扫描面**静默缩到只剩持仓**
    #   (实测旧口径 50 只 / 新口径 260 只 / 切换丢失 0)。
    # ⚠️ 表**不删** —— 112 行历史(含冷启动 32 行人工名单)是研究名单的历史证据,
    #   删了就没了;它从此是只读归档。

    _name_check = free_text_code_name_mismatches(
        conn,
        {
            "thesis": thesis or "",
            "consensus_gap": consensus_gap or "",
            "reasons": " ".join(str(x) for x in (reasons or [])),
        },
    )
    return {
        "direction_key": direction_key,
        "four_price_warnings": _warnings,
        "name_check_warnings": _name_check,  # `#722` · 自由文本码名软核(空 = 未见可疑对)
        # 与 `ignition_watch_materialize._SQL_DIRECTIONS` 同谓词:只有 active 方向进物化面;
        # 所属市场线派发确认的票由物化方按线状态剔除(DEC-313 · 不再按方向级段位整条不挂)
        "ignition_watch_legs": ignition_watch_legs(_eff_ks) if _eff_status == "active" else [],
        "effective_status": _eff_status,
        # DEC-313 · 写后库内现值(关系 + 判断日期)· 方向级段位已停收,不再回执
        "effective_line_relations": _after.get("line_relations") or [],
        "relations_as_of": str(_after.get("relations_as_of") or "") or None,
        "normalizations": _norm_notes,  # 2026-09-13 · 写口替人改过的字(空 = 原样落库)
        "research_face_lost": _face_lost,  # `#612` · 移出 key_stocks 且不在链图的 code(advisory)
    }


@transactional(operation="parallel_sector_status_update")
def update_parallel_sector_status(
    conn: psycopg.Connection[Any],
    *,
    direction_key: str,
    sector: str,
    rotation_status: str | None = None,
    lead_lag_rank: int | None = None,
    radar_only: bool | None = None,
) -> dict[str, Any]:
    """窄更新一条方向里**某一个环节**的 `rotation_status` / `lead_lag_rank` / `radar_only`。

    返回 `{"direction_key", "sector", "updated", "rotation_status", "lead_lag_rank",
    "radar_only", "index"}`。
    找不到该方向或该环节 ⇒ 抛 `ValueError`(**不静默创建** —— 凭一个拼错的环节名
    在数组尾部长出一条新环节,是这个字段变成垃圾场的最快路径)。
    `radar_only`(`#519`):true = 这一环映射的概念只喂雷达,成员不计入本方向。
    """
    if not direction_key or not direction_key.strip():
        raise ValueError("direction_key 必须非空")
    if not sector or not str(sector).strip():
        raise ValueError("sector 必须非空 —— 它是定位那一项的键")
    if rotation_status is None and lead_lag_rank is None and radar_only is None:
        raise ValueError(
            "至少给 rotation_status / lead_lag_rank / radar_only 之一,否则这次调用什么也没做"
        )
    if radar_only is not None and not isinstance(radar_only, bool):
        raise ValueError(f"radar_only 必须是 bool · 收到 {radar_only!r}")
    if rotation_status is not None and rotation_status not in ROTATION_STATUS_VALUES:
        raise ValueError(
            f"rotation_status 必须 ∈ {ROTATION_STATUS_VALUES} · 收到 {rotation_status!r}"
        )
    if lead_lag_rank is not None and not isinstance(lead_lag_rank, int):
        raise ValueError(f"lead_lag_rank 必须是 int · 收到 {lead_lag_rank!r}")

    row = conn.execute(
        "SELECT parallel_sectors FROM active_directions WHERE direction_key = %s",
        (direction_key,),
    ).fetchone()
    if row is None:
        raise ValueError(f"方向 {direction_key!r} 不存在")
    sectors = (row[0] if isinstance(row, tuple) else row.get("parallel_sectors")) or []
    idx = next(
        (
            i
            for i, it in enumerate(sectors)
            if isinstance(it, dict) and str(it.get("sector")) == str(sector)
        ),
        None,
    )
    if idx is None:
        known = [str(it.get("sector")) for it in sectors if isinstance(it, dict)]
        raise ValueError(
            f"环节 {sector!r} 不在 {direction_key} 的 parallel_sectors 里 · 现有 {known} · "
            "**不自动新建** —— 要加环节走 edit_direction_list_item("
            "field='parallel_sectors', operation='add', item={...})"
        )
    patch: dict[str, Any] = {}
    if rotation_status is not None:
        patch["rotation_status"] = rotation_status
    if lead_lag_rank is not None:
        patch["lead_lag_rank"] = lead_lag_rank
    if radar_only is not None:
        patch["radar_only"] = radar_only
    # `jsonb_set(col, '{i}', col->i || patch)` —— 只合并被点名那一项,其余下标原样
    conn.execute(
        "UPDATE active_directions "
        "SET parallel_sectors = jsonb_set(parallel_sectors, %(path)s, "
        "    (parallel_sectors -> %(idx)s) || %(patch)s::jsonb), "
        "    updated_at = now() "
        "WHERE direction_key = %(k)s",
        {
            "path": "{" + str(idx) + "}",
            "idx": idx,
            "patch": _json.dumps(patch, ensure_ascii=False),
            "k": direction_key,
        },
    )
    merged = {**sectors[idx], **patch}
    return {
        "direction_key": direction_key,
        "sector": sector,
        "index": idx,
        "updated": sorted(patch),
        "rotation_status": merged.get("rotation_status"),
        "lead_lag_rank": merged.get("lead_lag_rank"),
        "radar_only": bool(merged.get("radar_only") is True),
    }


# ── `#590` / `#644` · 三个 JSONB 数组字段的**单元级窄写口**(2026-09-16)────────────────
#
# 🔴 病(与 `#423` 同一个病的第三面):`key_stocks` / `parallel_sectors` / `kill_conditions`
#    三列只有「整块读 + 整块覆盖」—— 读口 compact 截条数(kill 7→5)、全文档被 deltas 撑到
#    7~14 万字符超工具上限;写口要求 LLM 手里握着全数组。⇒ 沙箱席位要么读不全、要么不敢写:
#    09-11 席位显式不传 kill_conditions(传值即整块覆盖会静默丢后 2 条);ICR 09-13 定好的
#    两格(#600 / #601)因此三档没落库。
#
# 🔑 治法是**一个**同型口,不是三个各异的工具:`field` 选列 · `operation` ∈ add / replace / remove ·
#    `match` 定位那一项(key_stocks 按 code · parallel_sectors 按 sector · kill_conditions 按
#    逐字 / 唯一子串 / 下标)· `item` 是新格。机器在**行锁事务**内做读-改-写,LLM 永远不握全数组;
#    改完的整列走与整块写口**同一条校验链**(`_prepare_*` + 引用完整性),窄口不是校验后门。
#    add 不许撞已有键、replace / remove 找不到就抛 —— 拼错一个名字就在尾部长出新格,是这些字段
#    变成垃圾场的最快路径(与 `update_parallel_sector_status` 同一条纪律)。

LIST_FIELDS = ("key_stocks", "parallel_sectors", "kill_conditions")
LIST_EDIT_OPS = ("add", "replace", "patch", "remove")
_LIST_MATCH_KEY: dict[str, str | None] = {
    "key_stocks": "code",
    "parallel_sectors": "sector",
    "kill_conditions": None,  # 条款是字符串,按逐字 / 唯一子串 / 下标定位
}


def _kill_text(it: Any) -> str:
    """一条 kill 条款的条款文本(纯函数):纯文字项 = 它自己;结构化项 = `cond`;别的形状 = 空串."""
    if isinstance(it, str):
        return it
    if isinstance(it, dict):
        return str(it.get("cond") or "")
    return ""


def _locate_list_item(field: str, items: list[Any], match: Any) -> int | None:
    """在 `items` 里找 `match` 指的那一项 · 返下标;找不到返 None;多于一项 ⇒ ValueError(不猜)."""
    key = _LIST_MATCH_KEY[field]
    if key is not None:
        m = str(match)
        hits = [i for i, it in enumerate(items) if isinstance(it, dict) and str(it.get(key)) == m]
    elif isinstance(match, bool):
        raise ValueError(
            "kill_conditions 的 match 必须是下标 int、条款的 key 名或条款文本 str · 收到 bool"
        )
    elif isinstance(match, int):
        return match if 0 <= match < len(items) else None
    else:
        m = str(match)
        # 结构化条款({key, cond, …} · DEC-202)先按 key 名逐字认 —— 原先只认纯文字项,按 key 名永远找不到
        # (台账 #1359:研判场 `match=<key 名>` 改条款两次被拒,只好写进 note 绕过)
        hits = [
            i
            for i, it in enumerate(items)
            if isinstance(it, dict) and str(it.get("key") or "").strip() == m
        ]
        if not hits:  # 条款文本逐字(纯文字项 = 它自己 · 结构化项 = `cond`)
            hits = [i for i, it in enumerate(items) if _kill_text(it) == m]
        if not hits:  # 逐字不中 ⇒ 唯一子串
            hits = [i for i, it in enumerate(items) if m and m in _kill_text(it)]
    if len(hits) > 1:
        raise ValueError(
            f"match={match!r} 在 {field} 里命中 {len(hits)} 项(下标 {hits})· 不猜 —— "
            "给更长的子串,或直接给下标 int"
        )
    return hits[0] if hits else None


def _is_kill_item(item: Any) -> bool:
    """kill 条款合法形状(纯函数):非空字符串,或 dict 且 `cond` / `key` 任一非空(DEC-202 结构化条款)."""
    if isinstance(item, str):
        return bool(item.strip())
    if isinstance(item, dict):
        return bool(str(item.get("cond") or "").strip() or str(item.get("key") or "").strip())
    return False


@transactional(operation="active_directions_edit_list_item")
def edit_direction_list_item(
    conn: psycopg.Connection[Any],
    *,
    direction_key: str,
    field: str,
    operation: str,
    reason: str,
    match: Any = None,
    item: Any = None,
) -> dict[str, Any]:
    """对一条方向的某个 JSONB 数组字段做**单元级**增 / 换 / 删(行锁 · 同整块写口一条校验链).

    - `field` ∈ `LIST_FIELDS` · `operation` ∈ `LIST_EDIT_OPS` · `reason` ≥ 10 字(反偷懒轻量闸 · 不落库)
    - `add`:`item` 必给、`match` 不许给;dict 字段的 item 必带定位键(code / sector)且不得与已有项撞
    - `replace`:`match` + `item` 都给;整格替换(不是合并 —— 只改一两格用 `update_parallel_sector_status`
      / `update_key_stock_prices`);dict 字段 item 缺定位键时从 match 补
    - `patch`(2026-10-04 · 全链演练小问题 F10):`match` + `item` 都给,**只合并 item 里出现的键**
      (值为 None = 删掉该键),其余键与 note 原样保留 —— 治「改一格只能整格替换会丢备注」
      (创新药方向累积 7 只 hot_money_vehicle,ICR 因怕丢 note 不敢收敛);只对 dict 项生效
    - `remove`:只给 `match`;删 parallel_sectors 一环时若仍有 key_stock 引用它 ⇒ 拒(先给票改环节),
      其余环节 `peer_sectors` 里对它的引用**自动剔除**并在回执 `peer_refs_stripped` 列明
    返回 `{direction_key, field, operation, index, before, after, n_before, n_after, normalizations,
    peer_refs_stripped, four_price_warnings, reason}`。
    """
    if not direction_key or not direction_key.strip():
        raise ValueError("direction_key 必须非空")
    if field not in LIST_FIELDS:
        raise ValueError(f"field 必须 ∈ {LIST_FIELDS} · 收到 {field!r}")
    if operation not in LIST_EDIT_OPS:
        raise ValueError(f"operation 必须 ∈ {LIST_EDIT_OPS} · 收到 {operation!r}")
    if not reason or len(reason.strip()) < _REPRICE_REASON_MIN_LEN:
        raise ValueError(
            f"reason 必填且 ≥ {_REPRICE_REASON_MIN_LEN} 字(改方向图必须给一行依据 · 反偷懒)· 收到 {reason!r}"
        )
    key = _LIST_MATCH_KEY[field]
    if operation == "add":
        if match is not None:
            raise ValueError("add 不接受 match(它定位的是既有项;要换既有项用 replace)")
        if item is None:
            raise ValueError("add 必须给 item")
    elif operation in ("replace", "patch"):
        if match is None or item is None:
            raise ValueError(f"{operation} 必须同时给 match(定位)与 item(新格 / 要改的键)")
        if operation == "patch" and not isinstance(item, dict):
            raise ValueError("patch 的 item 必须是 dict(只列要改的键 · 值 None = 删该键)")
    elif match is None or item is not None:
        raise ValueError("remove 只给 match,不给 item")
    if item is not None:
        if key is not None:
            if not isinstance(item, dict):
                raise ValueError(f"{field} 的 item 必须是 dict · 收到 {type(item).__name__}")
            if operation in ("replace", "patch") and not item.get(key):
                item = {key: str(match), **item}
            if not str(item.get(key) or "").strip():
                raise ValueError(f"{field} 的 item 必带定位键 `{key}`(非空)")
            if operation in ("replace", "patch") and str(item.get(key)) != str(match):
                raise ValueError(
                    f"replace 的 item.{key}={item.get(key)!r} 与 match={match!r} 不一致 —— "
                    "改定位键 = 删旧加新两步,别在一次 replace 里换键"
                )
        elif operation != "patch" and not _is_kill_item(item):  # patch 合并后再核(见下)
            raise ValueError(
                "kill_conditions 的 item 必须是非空字符串,或带非空 `cond`(或 `key`)的 dict"
                "(结构化条款 {key, cond, ref, as_of, implies} · `#721`)"
            )

    with conn.execute(
        "SELECT status, key_stocks, parallel_sectors, kill_conditions FROM active_directions "
        "WHERE direction_key = %(k)s FOR UPDATE",
        {"k": direction_key},
    ) as cur:
        row = cur.fetchone()
    if row is None:
        raise ValueError(f"方向 {direction_key!r} 不存在(先 record_active_direction 建方向)")
    stored = {
        "status": _row_val(row, 0, "status"),
        "key_stocks": _row_val(row, 1, "key_stocks"),
        "parallel_sectors": _row_val(row, 2, "parallel_sectors"),
        "kill_conditions": _row_val(row, 3, "kill_conditions"),
    }
    items = stored.get(field)
    if isinstance(items, str):  # 防御:jsonb 偶返 str
        items = json.loads(items)
    items = list(items or [])
    n_before = len(items)

    idx = None if operation == "add" else _locate_list_item(field, items, match)
    if operation != "add" and idx is None:
        known = (
            [str(it.get(key)) for it in items if isinstance(it, dict)]
            if key
            else [f"[{i}] {str(it)[:40]}" for i, it in enumerate(items)]
        )
        raise ValueError(
            f"match={match!r} 不在 {direction_key} 的 {field} 里 · 现有 {known} · **不自动新建 / 不静默跳过**"
        )
    if operation == "add" and key is not None:
        dup = _locate_list_item(field, items, item[key])
        if dup is not None:
            raise ValueError(
                f"{field} 里已有 {key}={item[key]!r}(下标 {dup})· 要改它用 replace,不许重复加"
            )
    before = None if operation == "add" else items[idx]  # type: ignore[index]
    idx = (
        -1 if idx is None else int(idx)
    )  # add 分支下面重赋 len(items);replace / remove 此前已定位到非 None
    if operation == "add":
        new_items = [*items, item]
        idx = len(items)
    elif operation == "replace":
        new_items = [*items[:idx], item, *items[idx + 1 :]]  # type: ignore[misc]
    elif operation == "patch":
        if not isinstance(before, dict):
            raise ValueError(
                f"patch 只对 dict 项生效 · {field}[{idx}] 是 {type(before).__name__}(用 replace)"
            )
        merged = dict(before)
        for _k, _v in item.items():
            if _v is None:
                merged.pop(_k, None)
            else:
                merged[_k] = _v
        if field == "kill_conditions" and not _is_kill_item(merged):
            raise ValueError("patch 后的 kill_conditions 项必须仍带非空 `cond`(或 `key`)")
        item = merged
        new_items = [*items[:idx], merged, *items[idx + 1 :]]  # type: ignore[misc]
    else:
        new_items = [*items[:idx], *items[idx + 1 :]]  # type: ignore[misc]

    notes: list[str] = []
    peer_stripped: list[str] = []
    warnings: list[str] = []
    if field == "key_stocks":
        prepared, notes = _prepare_key_stocks(new_items)
        new_items = list(prepared or [])
        notes.extend(_reconcile_leg_price_sources(new_items, stored.get("key_stocks")))
        if operation != "remove":
            _assert_price_ordering(
                new_items[idx], code=str(new_items[idx].get("code")), direction_key=direction_key
            )  # DEC-173 · 与 update_key_stock_prices 同一道序关守卫
            _verify_below_price_claim(
                conn,
                new_items[idx],
                code=str(new_items[idx].get("code")),
                direction_key=direction_key,
            )  # 2026-10-07 G1
            warnings = four_price_warnings([new_items[idx]], direction_key=direction_key)
        _validate_key_stock_sector_ref(new_items, stored.get("parallel_sectors"))  # #117
    elif field == "parallel_sectors":
        if operation == "remove":
            gone = str(before.get("sector")) if isinstance(before, dict) else str(match)
            # 引用完整性两面:key_stocks 指着它 ⇒ 拒;别的环节 peer_sectors 指着它 ⇒ 自动剔除并留痕
            _validate_key_stock_sector_ref(stored.get("key_stocks"), new_items)
            for it in new_items:
                if (
                    isinstance(it, dict)
                    and isinstance(it.get("peer_sectors"), list)
                    and gone in it["peer_sectors"]
                ):
                    it["peer_sectors"] = [p for p in it["peer_sectors"] if p != gone]
                    peer_stripped.append(str(it.get("sector")))
        prepared, notes = _prepare_parallel_sectors(conn, new_items)
        new_items = list(prepared or [])
        _validate_key_stock_sector_ref(
            stored.get("key_stocks"), new_items
        )  # #117(改名 / 换格后仍要对得上)
    else:
        # `#721`(2026-09-20 研判场实测):库内 kill 行早已是 {key, cond, ref, as_of, implies} dict(DEC-202 结构化条款),
        #   旧判据「每一项必须是非空字符串」把**既有** 6 行全判非法 ⇒ 任何单元级 add / replace 都被自己的库挡住。
        bad = [i for i, it in enumerate(new_items) if not _is_kill_item(it)]
        if bad:
            raise ValueError(
                f"kill_conditions 每一项必须是非空字符串或带非空 `cond`/`key` 的 dict · 下标 {bad} 不合法"
            )

    # `field` 来自白名单 `LIST_FIELDS` ⇒ 无注入面;只动这一列 + updated_at(治全行回贴清空)
    conn.execute(
        f"UPDATE active_directions SET {field} = %(v)s, updated_at = NOW() WHERE direction_key = %(k)s",
        {"v": Jsonb(new_items), "k": direction_key},
    )
    return {
        "direction_key": direction_key,
        "field": field,
        "operation": operation,
        "index": idx,
        "before": before,
        "after": None if operation == "remove" else new_items[idx],  # type: ignore[index]
        "n_before": n_before,
        "n_after": len(new_items),
        "normalizations": notes,
        "peer_refs_stripped": peer_stripped,
        "four_price_warnings": warnings,
        "reason": reason,
        "updated": True,
    }



#: 本线写入 `coverage_universe` 时的署名 —— 软删只认这个值,**绝不碰另外三个写入方**
#: (冷启动名单 / 持仓覆盖 / 裁决庭 `pre_bet_gate` 点名)。
COVERAGE_ADDED_BY = "direction_key_stocks"

#: 新入名单的默认档位。🔴 一律 `A_light`,不按 `link_role='leader'` 给 full ——
#: full ≈ 2 份 light 的产能,而 full 的目的是 **core 轨的下注资格**,不是「它是龙头」。
#: 升 full 走 `upgrade_to_full`(判为 core 轨 ∧ 够格 ∧ 进过 F0/已建仓),数量由真要下注的票决定。
COVERAGE_DEFAULT_TIER = "A_light"

_SYNC_UNIVERSE_SQL = """
WITH ks AS (
    SELECT DISTINCT e->>'code' AS code
      FROM active_directions, jsonb_array_elements(key_stocks) e
     WHERE status = 'active' AND e->>'code' IS NOT NULL
),
ins AS (
    INSERT INTO coverage_universe (code, tier, added_by, note, added_at)
    SELECT ks.code, %(tier)s, %(added_by)s,
           '方向地图 key_stocks 自动接线(R1)', NOW()
      FROM ks
     WHERE NOT EXISTS (
         SELECT 1 FROM coverage_universe cu
          WHERE cu.code = ks.code AND cu.removed_at IS NULL)
    RETURNING code
),
del AS (
    UPDATE coverage_universe cu SET removed_at = NOW()
     WHERE cu.removed_at IS NULL
       AND cu.added_by = %(added_by)s
       AND NOT EXISTS (SELECT 1 FROM ks WHERE ks.code = cu.code)
    RETURNING code
)
SELECT (SELECT count(*) FROM ins) AS added, (SELECT count(*) FROM del) AS removed
"""


def sync_coverage_universe(conn: psycopg.Connection[Any]) -> dict[str, int]:
    """把 active 方向的 `key_stocks` 全量同步进研究名单(**同事务** · 幂等).

    - **进**:key_stocks 里、名单上没有的 → 入名单(`added_by='direction_key_stocks'`)
    - **出**:名单上、已不属任何 active 方向的 → `removed_at` **软删**
      🔴 **只软删本线自己加的那批**(`added_by = COVERAGE_ADDED_BY`)——
      冷启动的 32 行、持仓覆盖、裁决庭点名进来的,一行都不碰。
      这条限制不是保守,是正确性:那三个写入方各有自己的进出规则,
      本线没有权限替它们做「该不该留」的判断。
    - **不重复入**:某 code 已由别的写入方在册(如持仓)⇒ 不再插一行,
      它本来就在产能视野里了(`_SCOPE_UNIVERSE_SQL` 不按 `added_by` 过滤)。

    全量重算而不是增量 diff:`active_directions` 只有十几行,一条 SQL 走完;
    增量 diff 需要知道「改之前是什么」,而 upsert 是全行替换,那个信息已经没了。
    """
    with conn.cursor() as cur:
        cur.execute(
            _SYNC_UNIVERSE_SQL, {"tier": COVERAGE_DEFAULT_TIER, "added_by": COVERAGE_ADDED_BY}
        )
        row = cur.fetchone()
    if row is None:
        return {"added": 0, "removed": 0}
    added, removed = (row[0], row[1]) if isinstance(row, tuple) else (row["added"], row["removed"])
    out = {"added": int(added or 0), "removed": int(removed or 0)}
    if out["added"] or out["removed"]:
        logger.info(f"coverage_universe 同步 · 入 {out['added']} · 软删 {out['removed']}")
    return out


# ── DEC-161 C2(2026-07-11)· 锚价日更窄更新端点 · anchor_daily_recalib(北京 17:30)专用 ──
# ⚠️ DEC-161 C2 钦定(2026-07-11)· 重大变更需用户当场拍板
# 背景(§1.4 · 写于 2026-07-11):upsert_active_direction 当时是 **全行替换**(key_stocks/
# thesis/parallel_sectors 全从 EXCLUDED 覆盖)· 锚价日更 LLM 若走 upsert 必须回贴全行否则清空字段。
# 🔴 **2026-08-31 订正(AUDIT B-01 / ISSUE-0830A)**:上面那个前提**已不成立** ——
#    upsert 的七个可选列已改**部分更新**(`COALESCE(EXCLUDED.x, 原值)`),漏传不再清空。
#    ⚠️ **但本窄更新端点不因此废弃**:它治的是另一件事 —— 只动指定 code 的四价、
#    不碰同一 JSONB 里该 key_stock 的其它字段(COALESCE 是**列级**的,救不了 JSONB **内部**
#    的整块覆盖)。⇒ 日更四价仍走这里,别改回 upsert。
# 治本:窄更新函数只改 key_stocks JSONB 内**指定 code 的四价字段** + updated_at · 逐字段合并 ·
# 保留该 key_stock 其它字段与 thesis/parallel_sectors 原样(只 UPDATE key_stocks + updated_at 两列)。
# 日更的**只是价格结构参数**(forward_sweet/breakout_confirm/target/exit)· 产业判断(thesis/链图/
# weight)永远周频(C1/C5 全量深研)· 防追涨杀跌。r1_leader(18:35 实时读)/ B2 幂等链零改造自动承接。
# 详见 docs/proposals/DEC-161-PLAN-execution-conversion-overhaul-2026-07-11.md §4 C2
_REPRICE_REASON_MIN_LEN = 10  # 变价理由最小长度(反偷懒轻量闸 · 一行依据 · LLM 必须给理由)
_PRICE_CHANGE_ALERT_PCT = 15.0  # 单日某价改幅 >此值 → 大幅变价告警(surface 给执行卡 · 需理由)


def _reprice_change_pct(old: Any, new: Any) -> float | None:
    """单价改幅 %(|new/old - 1|×100)· old 非正数/None → None(新锚非变价 · 不告警)."""
    if not isinstance(old, (int, float)) or isinstance(old, bool):
        return None
    if old <= 0:
        return None
    return abs(float(new) / float(old) - 1.0) * 100.0


@transactional(operation="active_directions_update_key_stock_prices")
def update_key_stock_prices(
    conn: psycopg.Connection[Any],
    *,
    direction_key: str,
    code: str,
    reason: str,
    forward_sweet_price: float | None = None,
    breakout_confirm_price: float | None = None,
    target_price: float | None = None,
    exit_price: float | None = None,
    clear_prices: list[str] | None = None,
    anchor_as_of: str | None = None,
    change_alert_pct: float = _PRICE_CHANGE_ALERT_PCT,
    below_price: bool | None = None,
) -> dict[str, Any]:
    """DEC-161 C2 · 只改指定方向指定 code 的四价 + updated_at(不碰 thesis/parallel_sectors).

    🔴 DEC-263 E1(2026-10-03):`below_price=True` = 研究明示「目标在现价之下(已透支)照写」⇒ 序关闸对「确认 < 目标」放行;
    不传 = 保留库内旧值(机器 20:03 按现价重标)。改甜点 / 确认 ⇒ 来源标 `research`,清腿价 ⇒ 来源与机器依据一并清。

    参数:
    - direction_key / code:定位(code 必须已在该方向的 key_stocks 内 · 不存在 fail-fast)。
    - reason:变价理由(必填 · ≥ _REPRICE_REASON_MIN_LEN 字 · 反偷懒轻量闸 · 不落库 · 仅返回给卡/日志)。
    - 四价(forward_sweet/breakout_confirm/target/exit):**None = 保持原值不动**(不是清空)·
      提供非 None 才逐字段合并写入(只重估 · 缺价不派生)。至少提供一价(全 None → ValueError)。
    - clear_prices(**DEC-173 新增** ·用户2026-08-06 拍板升(略)):要**置空**的价名列表。
      原设计里 None 的语义被「保持原值」占满,于是**没有任何入参能把一个已失效的价清掉** ——
      日更员面对「估值锚已被股价涨穿、确认价失去意义」时只剩两条路:硬凑一个数(违 DEC-133)
      或原样留着带病锚价。诚实标注「当前体系下无法定价」这条正解在 DB 层做不出来。
      与四价互斥:同一价既传值又列进 clear_prices → ValueError。
    - anchor_as_of(**`pending_work #468` 新增 · 2026-09-08**):四价的**数据时点** ISO 日期串。
      不传 ⇒ **只要本次真给了价(`provided` 非空)就自动刷成数据日 `data_day()`**(≤ 庭日的最近交易日),同时把显式
      `target_stale` 落回 False。🔴 2026-10-27 起不再是 `today_cn()`:夜链凌晨写价时那是 D+1,而四价按 D 收盘定
      (研判场 10-26 终稿实证 innovative 戳成 10-27)⇒ 盖掉 D+1 的披露、漏折 D+1 的除权(`time_utils.data_day` 头注)。
      🔴 **为什么必须自动、不能只加一个入参**:本函数在此之前**没有任何入参能动 `anchor_as_of`** ——
      写侧 `new_item = {**old_item, **provided}` 把它从旧值原样继承下来。⇒ 一只票**真重定完四价**,
      时点戳仍是上一轮日期,龄一过 `ANCHOR_STALE_DAYS` 就**永久 stale**;
      而读方(证据包段2 `anchor_state()`)会给它打 🕗,同页还写着
      「**带 🕗 的票不得单以「已越 target」判 observe**」⇒ **假 stale 会堵掉一条合法的判读路径**。
      实证:研判场 2026-09-07 终稿 §N 点名 `000725` 是假 stale。
      ⚠️ **只传 `clear_prices` 不刷时点** —— 清掉一个定不出的价不等于重估(那时四价本就不齐,
      `anchor_state` 会按 `has_four=False` 判,时点戳不参与)。
      ⚠️ 传了 `anchor_as_of` 而一个价都没给 ⇒ **忽略并在回执 `ignored` 里说明**(2026-09-13 起;
      此前 ValueError —— ICR 09-13 清 301526 目标价时按轻核「四价继承走戳」的习惯带了戳,被拒一次。
      意图无歧义、多余入参无害,拒收只换来一次整包重试;时点戳仍不动,语义未变)。
    - change_alert_pct:单价改幅告警阈值(默认 15%)· 超阈的价进 large_change_prices(供执行卡标注)。

    行级 FOR UPDATE 锁 read-modify-write(防并发丢更新)· 只 UPDATE key_stocks + updated_at 两列 ·
    保留该 key_stock 其它字段 + 全表其它 key_stock + thesis/parallel_sectors 原样。
    C6 数值守卫复用 _validate_key_stocks_struct_prices(禁 '129元' 式字符串静默落库)。

    返回 {direction_key, code, updated_prices, changed, large_change_prices, updated}。
    """
    if not direction_key or not direction_key.strip():
        raise ValueError("direction_key 必须非空")
    if not code or not code.strip():
        raise ValueError("code 必须非空")
    if not reason or len(reason.strip()) < _REPRICE_REASON_MIN_LEN:
        raise ValueError(
            f"reason 必填且 ≥ {_REPRICE_REASON_MIN_LEN} 字(变价必须给一行依据 · 反偷懒)· "
            f"收到 {reason!r}"
        )

    # 提供的四价(None = 不动 · 只收非 None)· 数值型早校验(禁字符串)
    provided: dict[str, Any] = {}
    for key, val in (
        ("forward_sweet_price", forward_sweet_price),
        ("breakout_confirm_price", breakout_confirm_price),
        ("target_price", target_price),
        ("exit_price", exit_price),
    ):
        if val is not None:
            if isinstance(val, bool) or not isinstance(val, (int, float)):
                raise ValueError(f"{key} 必须是数值或 None(禁 '129元' 式字符串)· 收到 {val!r}")
            provided[key] = val
    # DEC-173 · 置空清单(与四价互斥 · 名字必须在四价白名单内)
    to_clear: list[str] = []
    for name in clear_prices or []:
        key = str(name).strip()
        if key not in _KEY_STOCK_NUMERIC_KEYS:
            raise ValueError(
                f"clear_prices 含未知价名 {key!r} · 只允许 {sorted(_KEY_STOCK_NUMERIC_KEYS)}"
            )
        if key in provided:
            raise ValueError(f"{key} 同时出现在传值与 clear_prices 中(要改还是要清?)· 二选一")
        to_clear.append(key)

    if not provided and not to_clear:
        raise ValueError(
            "至少提供一个价格(forward_sweet_price/breakout_confirm_price/target_price/exit_price)"
            "或 clear_prices · 全 None = 无变更(结构未变应『维持』不调本工具)"
        )

    # `pending_work #468` · 四价时点戳:传了就校验,没传且真给了价就自动取数据日(≤ 庭日的最近交易日)
    ignored: dict[str, str] = {}
    if anchor_as_of is not None and not provided:
        # 2026-09-13 · 只清价却带了戳:忽略不拒(时点戳描述的是四价,没重估就没有新时点 —— 戳不动)
        ignored["anchor_as_of"] = (
            f"只清价没有重估 ⇒ 时点戳不动(仍为库内原值)· 传来的 {anchor_as_of!r} 已忽略;"
            "真给了价时才会写(不传则自动刷数据日)"
        )
        anchor_as_of = None
    if anchor_as_of is not None and not (
        isinstance(anchor_as_of, str) and _ISO_DATE_RE.match(anchor_as_of)
    ):
        raise ValueError(f"anchor_as_of 必须是 ISO 日期串 YYYY-MM-DD · 收到 {anchor_as_of!r}")
    new_as_of = (anchor_as_of or data_day().isoformat()) if provided else None

    # 行级锁 read-modify-write(FOR UPDATE · 防并发窄更新丢更新)
    with conn.execute(
        "SELECT key_stocks FROM active_directions WHERE direction_key = %(k)s FOR UPDATE",
        {"k": direction_key},
    ) as cur:
        row = cur.fetchone()
    if row is None:
        raise ValueError(
            f"direction_key {direction_key!r} 不存在(先 record_active_direction 建方向)"
        )

    key_stocks = cast(dict, row).get("key_stocks")
    if isinstance(key_stocks, str):  # 防御:jsonb 偶返 str
        try:
            key_stocks = json.loads(key_stocks)
        except (ValueError, TypeError) as e:
            raise ValueError(f"key_stocks 无法解析为 JSON · {e}") from e
    if not isinstance(key_stocks, list) or not key_stocks:
        raise ValueError(f"direction {direction_key!r} 无 key_stocks(无标的可重估)")

    # 定位目标 code(第一条匹配 · key_stocks PK 语义单 code 单行)
    target_idx: int | None = None
    for i, item in enumerate(key_stocks):
        if isinstance(item, dict) and str(item.get("code")) == code:
            target_idx = i
            break
    if target_idx is None:
        raise ValueError(
            f"code {code!r} 不在 direction {direction_key!r} 的 key_stocks 中 · "
            "锚价日更只重估既有链上标的(新增标的走周频 record_active_direction)"
        )

    old_item = cast(dict, key_stocks[target_idx])
    changed: dict[str, Any] = {}
    large_change_prices: list[dict[str, Any]] = []
    for key, new_v in provided.items():
        old_v = old_item.get(key)
        pct = _reprice_change_pct(old_v, new_v)
        changed[key] = {"old": old_v, "new": new_v, "change_pct": round(pct, 1) if pct else None}
        if pct is not None and pct > change_alert_pct:
            large_change_prices.append(
                {"key": key, "old": old_v, "new": new_v, "change_pct": round(pct, 1)}
            )

    for key in to_clear:  # DEC-173 · 置空(显式记 old→None,不静默)
        changed[key] = {"old": old_item.get(key), "new": None, "change_pct": None}

    # 不可变构造:新 item(仅四价字段合并 · 其它字段原样)+ 新 list(其它 item 原样)
    new_item = {**old_item, **provided}
    for key in to_clear:
        new_item[key] = None
    # DEC-263 E1 · 研判场改腿价 ⇒ 来源标 research 并删掉机器那句依据;清腿价 ⇒ 来源与依据一并清(20:03 机器重新兜底)
    _basis = (
        dict(new_item.get(LEG_PRICE_BASIS_KEY) or {})
        if isinstance(new_item.get(LEG_PRICE_BASIS_KEY), dict)
        else {}
    )
    for key in LEG_PRICE_KEYS:
        if key in provided:
            new_item[f"{key}_source"] = "research"
            _basis.pop(key, None)
        elif key in to_clear:
            new_item.pop(f"{key}_source", None)
            _basis.pop(key, None)
    if _basis:
        new_item[LEG_PRICE_BASIS_KEY] = _basis
    else:
        new_item.pop(LEG_PRICE_BASIS_KEY, None)
    if below_price is not None:
        changed["below_price"] = {
            "old": old_item.get("below_price"),
            "new": bool(below_price),
            "change_pct": None,
        }
        new_item["below_price"] = bool(below_price)
    if new_as_of is not None:
        # 🔴 时点戳与「显式 stale」必须同批落 —— 只刷时点戳会留下第二道门:
        #   `anchor_state()` 里 `target_stale is True` 是**第一个**分支(写方说了算),
        #   不落回就等于「重估过了,但那个人当时说过它 stale」永久成立(同一个病换个门)。
        changed["anchor_as_of"] = {
            "old": old_item.get("anchor_as_of"),
            "new": new_as_of,
            "change_pct": None,
        }
        new_item["anchor_as_of"] = new_as_of
        if old_item.get("target_stale") is True:
            changed["target_stale"] = {"old": True, "new": False, "change_pct": None}
            new_item["target_stale"] = False
    new_key_stocks = [*key_stocks[:target_idx], new_item, *key_stocks[target_idx + 1 :]]
    _validate_key_stocks_struct_prices(new_key_stocks)  # DEC-158 C6 · 数值型守卫复用
    _assert_price_ordering(new_item, code=code, direction_key=direction_key)  # DEC-173
    _verify_below_price_claim(conn, new_item, code=code, direction_key=direction_key)  # G1

    # 只 UPDATE key_stocks + updated_at 两列 → thesis/parallel_sectors/weight 等原样(治全行回贴清空)
    conn.execute(
        "UPDATE active_directions SET key_stocks = %(ks)s, updated_at = NOW() "
        "WHERE direction_key = %(k)s",
        {"ks": Jsonb(new_key_stocks), "k": direction_key},
    )
    # `#734`(2026-09-22 · 600640 国脉文化同挂 ip_economy_anime_goods / metaverse_concept_cluster):同一只票在
    #   多条方向各存一份四价、互不同步 ⇒ 只改一份,另一份的旧确认价次日 06:30 会被 0-LLM 物化成「一挂即触发」的观察腿。
    #   写口不替人决定另一份该不该改(两条方向的论点可以不同),但**必须让改的人看见**它们此刻不一致。
    same_code_elsewhere = same_code_price_diffs(conn, direction_key, code, new_item)
    return {
        "direction_key": direction_key,
        "code": code,
        "updated_prices": sorted(provided.keys()),
        "changed": changed,
        "large_change_prices": large_change_prices,
        "same_code_elsewhere": same_code_elsewhere,
        "same_code_warning": (
            f"⚠️ {code} 还挂在 {len(same_code_elsewhere)} 条别的活方向上且四价不一致 —— "
            "是同一个价位判断就一并 update_key_stock_prices,不是就在 note 里写清为什么两份不同"
            if same_code_elsewhere
            else None
        ),
        # 🔴 PLAN 5.10:改完四价立刻回执还缺什么 —— 窄更新是**日更四价的主路**,
        #    只在整块 upsert 上报告等于对日更这条路失明(ISSUE-0831F 的 4 只正是日更来的)。
        "four_price_warnings": four_price_warnings([new_item], direction_key=direction_key),
        "reason": reason,
        "ignored": ignored,  # 2026-09-13 · 被忽略的多余入参(空 = 全部生效)
        "updated": True,
    }


#: `#722` · 自由文本里「6 位码 + 紧邻的中文名样 token」
_CODE_NAME_RE = re.compile(
    r"(?<!\d)(\d{6})(?:\.(?:SZ|SH|BJ))?\s*[·:]?\s*([\u4e00-\u9fa5*A-Z]{2,8})"
)
#: 码后面常见的**不是名字**的词头(散文接续词)—— 命中即跳过,不当名字核
_NAME_STOPWORDS_PREFIX = (
    "的",
    "在",
    "是",
    "为",
    "与",
    "和",
    "或",
    "及",
    "被",
    "已",
    "未",
    "将",
    "把",
    "从",
    "到",
    "对",
    "等",
    "这",
    "那",
    "涨停",
    "跌停",
    "涨幅",
    "跌幅",
    "放量",
    "缩量",
    "连板",
    "首板",
    "二板",
    "三板",
    "封板",
    "炸板",
    "断板",
    "回踩",
    "突破",
    "站上",
    "跌破",
    "主力",
    "资金",
    "净流",
    "龙虎",
    "席位",
    "公告",
    "研报",
    "快讯",
    "预案",
    "腿",
    "止损",
    "目标",
    "甜点",
    "确认",
    "四价",
    "锚",
    "距",
    "距点火",
    "点火",
    "观察",
    "买入",
    "卖出",
    "持仓",
    "仓位",
    "今日",
    "昨日",
    "本周",
    "上周",
    "近",
    "前",
    "后",
    "同",
    "另",
    "两",
    "三",
    "四",
    "五",
    "一",
    "板",
    "只",
)


def _looks_like_name(tok: str) -> bool:
    return bool(tok) and not tok.startswith(_NAME_STOPWORDS_PREFIX)


def free_text_code_name_mismatches(
    conn: psycopg.Connection[Any] | None, texts: dict[str, str]
) -> list[dict[str, str]]:
    """自由文本里「码 + 紧邻名」与 `stocks.name` 不符的可疑对(`#722` · 软核 · 读失败返 []).

    只报**名样 token 与真名完全不同、且不是真名的前缀 / 简称**的对;码后跟散文接续词(「的」「涨停」…)不核。
    """
    pairs: list[tuple[str, str, str]] = []
    for field, text in (texts or {}).items():
        for m in _CODE_NAME_RE.finditer(str(text or "")):
            code, tok = m.group(1), m.group(2)
            if _looks_like_name(tok):
                pairs.append((field, code, tok))
    if not pairs or conn is None:
        return []
    codes = sorted({c for _, c, _ in pairs})
    try:
        # 铁律 26 对偶:本模块被 tuple 连接(MCP 直连)与 dict_row(scheduler pool)双端消费 ⇒ cursor 级 row_factory 收口
        with conn.cursor(row_factory=dict_row) as cur:
            rows = cur.execute(
                "SELECT code, name FROM stocks WHERE code = ANY(%(c)s)", {"c": codes}
            ).fetchall()
    except Exception as e:  # noqa: BLE001
        logger.warning(
            f"upsert_active_direction · 码名软核读 stocks 失败 · {type(e).__name__}: {e!s:.100}"
        )
        return []
    true_names = {str(r["code"]): str(r["name"] or "") for r in rows}
    out: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for field, code, tok in pairs:
        true = true_names.get(code)
        if not true or (code, tok) in seen:
            continue
        norm_true = true.replace("*", "").replace("ST", "").replace(" ", "")
        norm_tok = tok.replace("*", "").replace("ST", "")
        if (
            norm_tok == norm_true
            or norm_true.startswith(norm_tok)
            or norm_tok.startswith(norm_true)
        ):
            continue
        # 名样 token 可能只是名字的前两字 + 散文(「华勤技术在」被截成「华勤技术在」…)⇒ 真名是 token 的前缀也放过
        seen.add((code, tok))
        out.append(
            {
                "field": field,
                "code": code,
                "written": tok,
                "stocks_name": true,
                "hint": f"{code} 的名录名是「{true}」,文本写成「{tok}」—— 价对名错会被下游当原文引用,请当场订正",
            }
        )
    return out


_SQL_SAME_CODE_ELSEWHERE = """
SELECT ad.direction_key, ks
FROM active_directions ad, jsonb_array_elements(ad.key_stocks) ks
WHERE ad.status = 'active'  -- 读方一律正向判据(parked 不算「别处活着的同码」· 本文件头注)
  AND ad.direction_key <> %(k)s AND ks->>'code' = %(code)s
"""


def price_diffs(mine: dict[str, Any], other: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """两份 key_stock 的四价差异(纯函数)· 只列不相等的价 · 双方都空不算差."""
    out: dict[str, dict[str, Any]] = {}
    for key in sorted(_KEY_STOCK_NUMERIC_KEYS):
        a, b = mine.get(key), other.get(key)
        if a is None and b is None:
            continue
        try:
            same = a is not None and b is not None and abs(float(a) - float(b)) < 1e-9
        except (TypeError, ValueError):
            same = False
        if not same:
            out[key] = {"mine": a, "other": b}
    return out


def same_code_price_diffs(
    conn: psycopg.Connection[Any], direction_key: str, code: str, mine: dict[str, Any]
) -> list[dict[str, Any]]:
    """同一 code 在别的活方向上四价不一致的清单(`#734`)· 读失败返 [] 但留痕(核对是辅助,不阻断写入)."""
    try:
        rows = conn.execute(_SQL_SAME_CODE_ELSEWHERE, {"k": direction_key, "code": code}).fetchall()
    except Exception as e:  # noqa: BLE001
        logger.warning(
            f"update_key_stock_prices · 同码跨方向核对读失败 · {type(e).__name__}: {e!s:.120}"
        )
        return []
    out: list[dict[str, Any]] = []
    for r in rows:
        row = cast(dict, r)
        other = row.get("ks")
        if isinstance(other, str):
            try:
                other = json.loads(other)
            except (TypeError, ValueError):
                continue
        if not isinstance(other, dict):
            continue
        diffs = price_diffs(mine, other)
        if diffs:
            out.append(
                {
                    "direction_key": row.get("direction_key"),
                    "anchor_as_of": other.get("anchor_as_of"),
                    "diffs": diffs,
                }
            )
    return out


# ---------- 只读查询(空表/不存在 → [] / None · DB 错传播 · MCP 工具 wrap ToolError L6)----------


# DEC-154 compact:仅截断 thesis 长散文(决策必读列 valuation_anchor/key_stocks/parallel_sectors 全保)
_THESIS_COMPACT_LEN = 200
# ⚠️ DEC-172 钦定(2026-08-04)· INCIDENT-20260803 R2 治本 · 重大变更需用户当场拍板
# 根因:compact=True 只截 thesis,而 consensus_gap / reasons / valuation_anchor.basis 三个
# **更长**的字段完全不截 —— 7 条活跃方向单次返回约 15,000 tokens,是 08-03 三次
# 「Connection closed mid-response」里把会话上下文一次性抬到高位的最大单笔贡献。
# 上下文是长任务唯一不可回收的资源:这 15k 之后每一轮都被重放,后面任何一条普通消息
# 都可能成为压垮的那一条(第三次断流时主会话消息只有约 40 字符,照样断)。
# compact 的承诺是「轻量编排够用」,不是「只截最显眼的那个字段」。
# 详见 docs/decisions/DEC-172-v4-firstday-gaps.md
_CONSENSUS_GAP_COMPACT_LEN = 300
_ANCHOR_BASIS_COMPACT_LEN = 200
_REASONS_COMPACT_N = 3
#: DEC-204 · 方向级 kill 条款条数上限(compact 档)· 与 reasons 同量级
_KILL_COMPACT_N = 5
#: DEC-204 · `capital_evidence` 每个值的字符上限(键全保 · 键名本身就是证据面的清单)
_CAPITAL_EVIDENCE_VAL_LEN = 120
# 🔴 ISSUE-0816K 治本(2026-08-17)· **同一个病,晚一个字段复发**
# DEC-172 上面那段说的正是「compact 只截最显眼的那个字段」,而它自己新加的
# `provisional_deltas` 又没进 compact —— 2026-08-16 真核:11 条 active、compact=True
# 仍 87,384 字符,其中 **34 条未消化 deltas 占 44,792 字符 = 51%**(单条 ai_compute_chain
# 一列就 21,095)。周日大研第一件事就是全量读方向库,直接超单次工具返回上限被落盘,
# 而落盘文件在沙箱 mount 里不可见 ⇒ 只能多派一个 sub-agent 重查(约 13 万 token)。
_DELTA_TEXT_COMPACT_LEN = 200
_DELTA_EVIDENCE_COMPACT_LEN = 150


def _compact_text(value: Any, cap: int, ellipsis: bool = True) -> tuple[Any, bool]:
    """长字符串截断 · 返 (值, 是否截断过)· ellipsis=False 保 DEC-154 thesis 原契约(恰好 cap 字)."""
    if isinstance(value, str) and len(value) > cap:
        return (value[:cap] + "…" if ellipsis else value[:cap]), True
    return value, False


def _compact_direction_row(row: dict[str, Any]) -> dict[str, Any]:
    """compact=True:四处长文本一并压缩(thesis / consensus_gap / reasons / anchor.basis).

    全文永远走 get_active_direction(direction_key)(DB 层 · MCP 面 = `query_active_directions(
    direction_keys=[key], compact=False)`,**没有叫 get_active_direction 的 MCP 工具**)—— compact 只保证「够判断」,
    不保证「够引用」;需要逐字引用的场景取全文那一条,而不是把 7 条全量拉进上下文。
    """
    out = dict(row)
    truncated: list[str] = []
    # thesis 保 DEC-154 原契约(恰好 200 字 · 不加省略号 · thesis_truncated 是它的标记)
    out["thesis"], hit = _compact_text(out.get("thesis"), _THESIS_COMPACT_LEN, ellipsis=False)
    if hit:
        truncated.append("thesis")
        out["thesis_truncated"] = True  # 向后兼容旧读方(DEC-154 契约字段不删)
    out["consensus_gap"], hit = _compact_text(out.get("consensus_gap"), _CONSENSUS_GAP_COMPACT_LEN)
    if hit:
        truncated.append("consensus_gap")
    reasons = out.get("reasons")
    if isinstance(reasons, list) and len(reasons) > _REASONS_COMPACT_N:
        out["reasons"] = reasons[:_REASONS_COMPACT_N]
        out["reasons_total_n"] = len(reasons)
        truncated.append(f"reasons({len(reasons)}→{_REASONS_COMPACT_N})")
    anchor = out.get("valuation_anchor")
    if isinstance(anchor, dict) and isinstance(anchor.get("basis"), str):
        anchor = dict(anchor)
        anchor["basis"], hit = _compact_text(anchor["basis"], _ANCHOR_BASIS_COMPACT_LEN)
        out["valuation_anchor"] = anchor
        if hit:
            truncated.append("valuation_anchor.basis")
    # 🔴 DEC-204 · v6 两个**无界**列进 compact 截断链 —— 不进就是把 DEC-172 治过的病种回来
    #
    # DEC-172 的全部理由是「`query_active_directions` 单次返回逾 4 万字符,是当晚断流的
    # 最大单笔上下文贡献」。本批把 `capital_evidence`(jsonb 自由结构)与
    # `kill_conditions`(list)接进 `_SELECT_COLS` ⇒ **两个新的无界字段**。
    # 只接读口不接截断链,等于「接线做对了,但把上下文预算又打爆了」——
    # **代码对 ≠ 逻辑对**(2026-08-30用户立为审计纪律)。
    # 口径与 reasons 一致:**条数截、结构全保**;要全文走 `get_active_direction`。
    kills = out.get("kill_conditions")
    if isinstance(kills, list) and len(kills) > _KILL_COMPACT_N:
        out["kill_conditions"] = kills[:_KILL_COMPACT_N]
        out["kill_conditions_total_n"] = len(kills)
        truncated.append(f"kill_conditions({len(kills)}→{_KILL_COMPACT_N})")
    ce = out.get("capital_evidence")
    if isinstance(ce, dict) and ce:
        # jsonb 自由结构:逐值截字符串,**键全保**(键名本身是「看了哪些资金面」的证据)
        _ce: dict[str, Any] = {}
        _hit = False
        for k, v in ce.items():
            if isinstance(v, str):
                _ce[k], h = _compact_text(v, _CAPITAL_EVIDENCE_VAL_LEN)
                _hit = _hit or h
            else:
                _ce[k] = v
        out["capital_evidence"] = _ce
        if _hit:
            truncated.append("capital_evidence.*")
    # ISSUE-0816K:deltas 是 compact 下最大的单笔(51%)· 逐条截 text/evidence,条数与结构全保
    deltas = out.get("provisional_deltas")
    if isinstance(deltas, list) and deltas:
        new_deltas: list[Any] = []
        n_cut = 0
        for d in deltas:
            if not isinstance(d, dict):
                new_deltas.append(d)
                continue
            d2 = dict(d)
            d2["text"], h1 = _compact_text(d2.get("text"), _DELTA_TEXT_COMPACT_LEN)
            d2["evidence"], h2 = _compact_text(d2.get("evidence"), _DELTA_EVIDENCE_COMPACT_LEN)
            n_cut += 1 if (h1 or h2) else 0
            new_deltas.append(d2)
        out["provisional_deltas"] = new_deltas
        if n_cut:
            truncated.append(f"provisional_deltas({n_cut}/{len(deltas)} 条截断)")
    if truncated:
        out["compact_truncated"] = truncated
    return out


# ISSUE-0816K · summary 档保留列(周度全量对照专用 · 只答「有哪些方向 / 各多重 / 多新 / 有多少待消化」)
_SUMMARY_COLS = (
    "direction_key",
    "direction_name",
    "status",
    "weight",
    "time_stop_date",
    "updated_at",
    # DEC-204 · 这两列是**点名级**信息(「这条链现在什么阶段 / 谁在主导」),
    # 不是判断级长文本 ⇒ 属于 summary 档。周日全量对照要靠它们看出哪条链停在哪一相。
    "lifecycle_stage",
    "dominant_force",
    # DEC-218 D8 · 同为点名级:主攻 / 观察 · 去留判断到期日 · DEC-313 两格判断日期(关系本身由下面压成簇号 + 关系)
    "tier",
    "retire_review_due",
    "relations_as_of",
    "lifecycle_as_of",
)


def _summary_direction_row(row: dict[str, Any]) -> dict[str, Any]:
    """summary=True:骨架 + 计数 · 长文本一律不返(全文/细节走 compact 或 direction_keys 精准取).

    ⚠️ 它**不是**「更狠的 compact」——compact 保证「够判断」,summary 只保证「够点名」:
    拿它做方向层判断会缺 thesis/估值锚/共识差,判断必须回 compact 或全文那一档。
    """
    ks = row.get("key_stocks")
    deltas = row.get("provisional_deltas")
    anchor = row.get("valuation_anchor")
    out: dict[str, Any] = {k: row.get(k) for k in _SUMMARY_COLS}
    out["key_stocks_n"] = len(ks) if isinstance(ks, list) else 0
    out["key_stock_codes"] = (
        [str(s.get("code")) for s in ks if isinstance(s, dict) and s.get("code")]
        if isinstance(ks, list)
        else []
    )
    out["provisional_deltas_n"] = len(deltas) if isinstance(deltas, list) else 0
    out["has_valuation_anchor"] = bool(anchor)
    # DEC-313 · 关系只留点名级(簇号 + 线名 + 关系 · 依据长文本走 compact / fields=['line_relations'])
    rels = row.get("line_relations")
    out["line_relations"] = [
        {k: r.get(k) for k in ("cluster_id", "line_name", "relation") if r.get(k) is not None}
        for r in (rels if isinstance(rels, list) else [])
        if isinstance(r, dict)
    ]
    out["summary_mode"] = True  # 显式标记:读到这个字段就知道自己拿的是骨架,不是判断面
    return out


def query_active_directions(
    include_retired: bool = False,
    limit: int | None = None,
    compact: bool = False,
    direction_keys: list[str] | None = None,
    include_consumed_deltas: bool = False,
    summary: bool = False,
    fields: list[str] | None = None,
) -> list[dict[str, Any]]:
    """活跃主线方向(日漏斗读多行)· weight 倒序(NULL 最后)· 默认只 active.

    ⭐ **`fields=[...]` 列投影(2026-09-16 · `#590` / `#644`)= 第四档「够逐字引用某一列」**:
    只返 `direction_key` + 点名的列,**全文不截断、不套 compact / summary**(两者被忽略)。
    要 kill 条款全文 ⇒ `fields=['kill_conditions']`(单条 1~4K 字符);要整份 key_stocks
    而不被 7~14 万字符的 `provisional_deltas` 撑爆 ⇒ `fields=['key_stocks']`。
    非法列名拒收(合法名 = `SELECT_COL_NAMES`)。**改一格走 `edit_direction_list_item`,不再整块回写。**

    include_retired=True 时返全部(active + retired)· 给复盘/退役审计用。

    ⚠️ DEC-154 钦定(2026-06-25 ·用户拍板 · 风险最低项)· **默认决策语义不变**:
    - limit → 默认 None(不限 · 业务量天然小 2-3 行)· 仅作逃生上限(clamp [1,100])
    - compact → False(默认全列原样 · key_stocks/valuation_anchor/parallel_sectors 决策必读全保)·
      True 压缩四处长文本(DEC-172 补齐 consensus_gap/reasons/anchor.basis · 原只截 thesis)·
      全文走 get_active_direction(direction_key)。**不砍任何决策 JSONB 结构**。
    - ⭐ DEC-172 新增 direction_keys=[...] · 只取需要的方向(08-03 实证:任务只需 2 条却拉了
      7 条全量 —— 精准取数比压缩更省,且不损信息)。
    - ⭐ DEC-172 新增 provisional_deltas(0112):默认只回未消化条目(consumed_at IS NULL);
      include_consumed_deltas=True 时回全部(审计用 · 便签由研判场普通位当晚消化、ICR 核漏 · DEC-279 ⑤)。
    - ⭐ ISSUE-0816K 新增 summary=True(2026-08-17):骨架 + 计数(见 `_summary_direction_row`)·
      **专供周度全量对照** —— DEC-172 的上下文纪律说「只需某几条时传 direction_keys 精准取」,
      而周日大研的定义就是要看全部,纪律与场景直接冲突 ⇒ 补第三档而不是让它去违反纪律。
      同批把 provisional_deltas 也纳入 compact(它是 compact 下最大的单笔 · 51%)。
      三档语义:summary=够点名 / compact=够判断 / 全量=够引用。summary 与 compact 同传时 summary 胜。
    空表自然返 [] · DB 错**传播**(MCP 工具 wrap MCPServerError · L6 不裸返 []伪造"无方向")。
    """
    clauses: list[str] = []
    params: dict[str, Any] = {}
    if not include_retired:
        clauses.append("status = 'active'")
    if direction_keys:
        clauses.append("direction_key = ANY(%(keys)s)")
        params["keys"] = [str(k) for k in direction_keys]
    where = f"WHERE {' AND '.join(clauses)} " if clauses else ""
    select_cols = _SELECT_COLS
    if fields:
        bad = [f for f in fields if f not in SELECT_COL_NAMES]
        if bad:
            raise ValueError(f"fields 含非法列 {bad} · 合法列 {SELECT_COL_NAMES}")
        # 白名单校验过 ⇒ 无注入面;direction_key 永远带上(否则多行分不出谁是谁)
        select_cols = ", ".join(dict.fromkeys(["direction_key", *fields]))
    sql = (
        f"SELECT {select_cols} FROM active_directions {where}"
        "ORDER BY weight DESC NULLS LAST, updated_at DESC"
    )
    if limit is not None:
        sql += " LIMIT %(limit)s"
        params["limit"] = max(1, min(int(limit), 100))
    with db_session() as conn, conn.execute(sql, params) as cur:
        rows = [_serialize_row(cast(dict, r)) for r in cur.fetchall()]
    if not include_consumed_deltas:
        for r in rows:
            deltas = r.get("provisional_deltas")
            if isinstance(deltas, list):
                r["provisional_deltas"] = [
                    d for d in deltas if isinstance(d, dict) and not d.get("consumed_at")
                ]
    # 🔴 W1-17(2026-09-11 · `#568` 真因 N16):全仓此前 **0 处写 `consumed_at`**(DEC-172「周日消化」从未实现),
    #    12 条方向累计 351 条未消化、行体 35K–113K,compact 单条 115K 字符 —— 研判场重研位取不到全量。
    #    compact 档只回**最近 `_COMPACT_DELTAS_MAX` 条**未消化增量(全量走 compact=False 或 get_active_direction);
    #    消化写口 `consume_direction_deltas`(ICR 周日重排时调)。
    if fields:
        return rows  # 列投影 = 够逐字引用那一列:不截、不压、不摘要
    if compact and not summary:
        for r in rows:
            deltas = r.get("provisional_deltas")
            if isinstance(deltas, list) and len(deltas) > _COMPACT_DELTAS_MAX:
                r["provisional_deltas"] = deltas[-_COMPACT_DELTAS_MAX:]
                r["provisional_deltas_omitted_n"] = len(deltas) - _COMPACT_DELTAS_MAX
    if summary:
        return [_summary_direction_row(r) for r in rows]
    return [_compact_direction_row(r) for r in rows] if compact else rows


#: W1-17 · compact 档最多回多少条未消化增量(最近的在后 · 取尾)
_COMPACT_DELTAS_MAX = 20


#: `before_ts` 容许领先服务器时钟的余量(会话现读到调用之间的时延 + 两端时钟微差)。
_BEFORE_TS_FUTURE_SLACK = _dt.timedelta(minutes=2)
_CN_TZ = _dt.timezone(_dt.timedelta(hours=8))


def _parse_iso_aware(v: Any) -> _dt.datetime | None:
    """ISO 字符串 → 带时区的 datetime;不带时区按北京时间(会话侧口径)· 读不出返 None."""
    if not v:
        return None
    s = str(v).strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        t = _dt.datetime.fromisoformat(s)
    except ValueError:
        return None
    return t if t.tzinfo is not None else t.replace(tzinfo=_CN_TZ)


@transactional(operation="active_directions_consume_deltas")
def consume_direction_deltas(
    conn: psycopg.Connection[Any],
    *,
    direction_key: str,
    consumed_by: str,
    before_ts: str | None = None,
) -> dict[str, Any]:
    """把一条方向的未消化增量标 `consumed_at`(W1-17 · DEC-172「周日消化」的写口 · 2026-09-11 补).

    - 只动 `provisional_deltas` 一列的 `consumed_at` / `consumed_by`,**不删任何条目**(留痕);
    - `before_ts`(ISO)给了就只消化 `at <= before_ts` 的(重排时刻之后新来的留给下一周);
    - 幂等:已消化的不再动。返 {direction_key, consumed_n, remaining_n}。
    ICR 周日重排读过全量后调它;研判场 / 庭不调(它们只读未消化)。
    """
    if not consumed_by or not str(consumed_by).strip():
        raise ValueError("consumed_by 必填(谁消化的 · 血缘)")
    cutoff = _parse_iso_aware(before_ts) if before_ts else None
    if before_ts and cutoff is None:
        raise ValueError(f"before_ts={before_ts!r} 不是 ISO 时刻(例 2026-10-04T11:05:00+08:00)")
    if cutoff is not None and cutoff > _dt.datetime.now(_dt.UTC) + _BEFORE_TS_FUTURE_SLACK:
        raise ValueError(
            f"before_ts={before_ts!r} 晚于服务器当前时刻(未来时刻)· 禁写估算时刻:"
            "用 `TZ=CST-8 date -Iseconds` 或 health_ping.beijing_time 现读后再调"
        )
    stamp = _dt.datetime.now(_dt.UTC).astimezone().isoformat(timespec="seconds")
    with conn.cursor() as cur:
        cur.execute(
            "SELECT provisional_deltas FROM active_directions WHERE direction_key = %s FOR UPDATE",
            (direction_key,),
        )
        row = cur.fetchone()
        if row is None:
            raise ValueError(f"direction_key={direction_key!r} 不存在")
        raw = row[0] if isinstance(row, tuple) else cast(dict, row).get("provisional_deltas")
        deltas = raw if isinstance(raw, list) else []
        consumed_n = 0
        remaining_n = 0
        new_list: list[Any] = []
        for d in deltas:
            if not isinstance(d, dict):
                new_list.append(d)
                continue
            if d.get("consumed_at"):
                new_list.append(d)
                continue
            if cutoff is not None:
                at = _parse_iso_aware(d.get("at"))
                # 时刻读不出的条目按「新来的」留给下一周(保守:宁可晚消化,不误消化)
                if at is None or at > cutoff:
                    remaining_n += 1
                    new_list.append(d)
                    continue
            new_list.append({**d, "consumed_at": stamp, "consumed_by": str(consumed_by)})
            consumed_n += 1
        cur.execute(
            "UPDATE active_directions SET provisional_deltas = %s, updated_at = NOW() "
            "WHERE direction_key = %s",
            (Jsonb(new_list), direction_key),
        )
    return {
        "direction_key": direction_key,
        "consumed_n": consumed_n,
        "remaining_n": remaining_n,
        "consumed_by": consumed_by,
        "before_ts": before_ts,
    }


@transactional(operation="active_directions_append_delta")
def append_direction_delta(
    conn: psycopg.Connection[Any],
    *,
    direction_key: str,
    delta_type: str,
    text: str,
    source_task: str,
    evidence: str | None = None,
) -> dict[str, Any]:
    """方向增量 append(DEC-172 · PATCH 语义 · 物理上碰不到 thesis/weight/key_stocks).

    段3「三禁」(不出买入建议 / 不改方向权重 / 不动候选池优先级)从此由 schema 保证:
    本函数只 append `provisional_deltas` 一列,别的列的 UPDATE 语句根本不存在。
    转正(改 thesis/权重)权仍在周日正研的 upsert_active_direction。
    """
    delta_type = str(delta_type).strip()
    allowed = {"kill_hit", "sweet_touch", "capital_shift", "thesis_crack", "new_evidence", "note"}
    if delta_type not in allowed:
        raise ValueError(f"delta_type 必须 ∈ {sorted(allowed)} · 收到 {delta_type!r}")
    if len((text or "").strip()) < 10:
        raise ValueError("text ≥10 字(一句话说清增量是什么 · 反偷懒)")
    if not source_task:
        raise ValueError("source_task 必填(血缘:哪个任务产的增量)")
    item = {
        "at": _dt.datetime.now(_dt.UTC).astimezone().isoformat(timespec="seconds"),
        "source_task": source_task,
        "delta_type": delta_type,
        "text": text.strip(),
        "evidence": (evidence or "").strip() or None,
        "consumed_at": None,
        "consumed_by": None,
    }
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE active_directions SET "
            "provisional_deltas = COALESCE(provisional_deltas,'[]'::jsonb) || %s::jsonb, "
            "updated_at = NOW() "
            "WHERE direction_key = %s RETURNING jsonb_array_length(provisional_deltas)",
            (Jsonb([item]), direction_key),
        )
        row = cur.fetchone()
    if row is None:
        raise ValueError(
            f"direction_key={direction_key!r} 不存在(方向增量只挂已建方向 · "
            "新方向立项走周日正研 record_active_direction)"
        )
    n = int(row[0] if isinstance(row, tuple) else cast(dict, row).get("jsonb_array_length") or 0)
    return {"direction_key": direction_key, "delta_type": delta_type, "deltas_n": n}


def get_active_direction(direction_key: str) -> dict[str, Any] | None:
    """指定 direction_key · 不存在自然返 None · DB 错传播(L6)."""
    with (
        db_session() as conn,
        conn.execute(
            f"SELECT {_SELECT_COLS} FROM active_directions WHERE direction_key = %(k)s",
            {"k": direction_key},
        ) as cur,
    ):
        row = cur.fetchone()
        if row is None:
            return None
        return _serialize_row(cast(dict, row))


def count_total() -> int:
    """active_directions 总行数(真测 verify 用)· DB 错传播."""
    with (
        db_session() as conn,
        conn.execute("SELECT COUNT(*) AS n FROM active_directions") as cur,
    ):
        row = cur.fetchone()
        return int(cast(dict, row).get("n") or 0) if row else 0


__all__ = [
    "CAMPAIGN_ROLE_VALUES",
    "COVERAGE_ADDED_BY",
    "COVERAGE_DEFAULT_TIER",
    "LINK_ROLE_VALUES",
    "ROTATION_STATUS_VALUES",
    "update_parallel_sector_status",
    "STATUS_VALUES",
    "count_total",
    "get_active_direction",
    "query_active_directions",
    "sync_coverage_universe",
    "update_key_stock_prices",
    "upsert_active_direction",
]
