"""盘后「主动买卖差(内外盘)」尾盘那一半的取数 job(原名「盘后大单」· A-6 阶段 5 · Round 2 D1 · DEC-026)

## 2026-11-06 换源后它是什么(用户11-06(略)+「就这样」· 审计 `docs/audits/AUDIT-2026-11-06-data-fetch-inventory.md` §3.2 / C1)

唯一决策读方 = 就绪包(09:15 / 09:55 / 13:55)每票一格「昨主动买卖差(内外盘)」(`readiness_packs_job.money_t1_cell`)。
这格两半分开来源(读口 `large_order_flow.t1_active_diff`):
- **全天** ← tushare 内外盘 `tdx_stock_daily`(19:40 全市场 · 本 job 不管)
- **尾盘 30 分** ← 本 job:对**盯盘面**(`print_universe` · 见下)取 iFinD 3 秒快照 → `large_order_flow_5m`;
  iFinD 行情池烧穿 ⇒ 腾讯 3 秒窗自动兜底(`ifind_adapter.fetch_large_orders` 应急路 · 行标 `tx_tick_emergency`)。
  原宇宙「持仓 ∪ 候选池」约 600 只、每周约 4,300 万点(行情池 29%)而就绪包只印约 47 只 ⇒ 11-06 收窄到就绪包要印的票
  (`intraday_jobs._load_holdings` 被别的作业共用,语义不动 · 本 job 另用 `print_universe`)。

## 🔴 2026-11-09 取数面扩到盯盘面(Q1 ·用户11-09(略))

11-06 那次收窄(DEC-329 #4)只为省行情池额度,把取数面压到就绪包要印的约 47 ~ 69 只 ⇒ 执行官盘中盯着的线内成员、冒头线的票
读不到昨天尾盘主动买卖。额度既然不作取舍理由,就按「执行官明天会看谁」取 —— **盯盘面只有一个定义**(`src/fetch/watch_surface.py`
· 分钟盯盘 / 战术事件 / 竞价撤单率同一个面 · 本 job 不另写一套):
`print_universe(d)` = **基础宇宙**(持仓 ∪ 活的卖出腿 ∪ `d` 那天作战计划的持仓剧本 · `_SQL_BASE_UNIVERSE`)
∪ **`watch_surface.load_surface` 的面**(当下最强的若干条线的成员 ∪ 有持仓的线的成员 ∪ 持仓 ∪ 执行官当天点名的票 ∪
面里每条线映射的行业 ETF —— 不由夜里的名单定 · 来源与取法以那个模块为准 · 传进去的作战计划它不读)。16:30 那班取的是**当日最后一拍**
成员表上的面;开盘前补跑(`d` = 新的一天)当天还没有成员表,面 = 最近一个交易日最后一拍的面(notes 写明)。
**面取不到**(`load_surface` 抛错)⇒ 只用基础宇宙并记一行 warning。
🪦 W5j(2026-11-23 · 重大修复「夜里不再出买单」):基础宇宙里的作战清单 items / 每条线的清单与梯队 / armed **买**腿,
与退路 SQL 的授权线成员(主线页同号行)∪ 冒头槽 picks 已随 DEC-338 退役一并摘掉 —— 盯盘面要谁归 `watch_surface` 一处(本 job 不另写一套)。
🔴 集成评审(2026-11-10 · 铁律 43.1 第 3 问「断了会不会有人知道」):这一班用的面如实进汇总行 `analysis_layer` ——
`universe_source` ∈ `surface` / `fallback_sql` · `surface_notes`(`load_surface` 报的缺了哪几类来源 · 没缺为空)· `universe`(人话标签随之如实:
退回时写「盯盘面取不到 · 只取基础宇宙」· 缺来源时标「缺 N 类来源」)· 读方:就绪包那一格「尾盘 30 分 缺(不在昨日取数面)」后面跟一句当班面窄了
(`large_order_flow.t1_active_diff` · 合并 16:30 与开盘前补跑两行的 `universe_notes`)。

## 🔴 开盘前补跑退腾讯(台账 #1148 · 2026-11-09)

11-09 08:30 补 31 只:沪市 21 只成功,深市 10 只全败(iFinD「有成交而 buyVolume / sellVolume 全空」7 只 · 「返 0 行」3 只)⇒ 作战台当天
读不到这 10 只的 T 日尾盘;腾讯兜底原只在行情池烧穿时启用。08:33 实测 `tx_tick.windows('002436', day=11-06)` 给 4,741 窗带买卖方向 ⇒
真调 2026-11-09 08:30:`ths_snap_shot('<码>.SZ', 'volume,amount,buyVolume,sellVolume', '2026-11-06 09:24:00', '2026-11-06 15:01:00')`
深市 10 只抛 IfindError(root_cause「…有成交(N 档)而 buyVolume/sellVolume 全空」7 只 ·「snap_shot 返 0 行」3 只)⇒
**开盘前补跑**(只有这一班)对这两类失败的**非北交所**票直接退腾讯(请求日 = 被补的那个交易日 = 开盘前腾讯的最近交易日 · 不是就抛错不冒充)·
行标 `tx_tick_preopen`(照实:那天 iFinD 没烧穿)· 腾讯也取不到 ⇒ `failed` 里两家原因并写。
全失败时汇总行原先因 `citations` 为空被 `_build_meta_layer` 拒收(`ValueError: meta_layer.citations 必非空`)⇒ 就绪包读不到「为什么缺」;
现 citations 照实写「取数失败 N 只」(`summary_citations`)。

## 时机:T 日 16:30 不知道 T+1 要印谁 ⇒ 两班(设计理由)

- 就绪包印的是 T+1 当天的持仓 ∪ armed 腿(∪ 13:55 那份的当日资格单前 30);T+1 作战计划夜里才定(`battle_plan_daily.created_at`
  现查 10-20 ~ 11-06:01:34 ~ 03:05 为主 · 最晚 10-22 05:31 / 10-29 07:46 / 11-05 08:18),overnight 还会新武装腿(06:30 / 06:50 等)。
- 3 秒档主动方向只给**最近一个交易日**(iFinD:09-10 收盘后查 09-09 全空 · 10-12 开盘前查上一交易日 10-09 有值;
  腾讯:时段表只给最近一个交易日)⇒ T 日的数当天不取、T+1 开盘前还能取,开盘后就永久补不回。
- ⇒ **16:30(T)** 取 `print_universe(T)`(持仓 ∪ armed 腿 ∪ T 日作战计划 · 大多数延续到 T+1);
  **T+1 08:30 开盘前补跑** `job_large_orders_tail_preopen`:`print_universe(T+1)` 里 T 日还没取到的票(新武装 / 新上计划 / 16:30 失败的)补 T 日;
  **09:05 再补一次**(计划晚落 / 08:30 瞬时失败)· 只补仍缺的。
- 取不到(源已换新一天 / 北交所烧穿日 / 都失败)⇒ 汇总行 `failed` 逐只写原因,就绪包格里写「尾盘 30 分 缺 · 原因」—— 不静默、不拿更早的一天顶。
- 13:55 那份的「当日资格单前 30」盘中才出(`t1_qualifier_daily.computed_at` 09:17 起)⇒ 结构上取不到 T 日尾盘,格里如实写「不在昨日取数面」;全天那一半照有。

## 口径(不变 · DEC-026)

- 阈值读 `config/hot_money_thresholds.yaml`(DEC-026)· pydantic 校验 · 一行 = 一个 L1 3 秒快照档且额 ≥ 50 万 ∨ 量 ≥ N 股 ·
  整档额归 side(规则 `reading.active_diff_not_big_order`:3 秒档对活跃票几乎档档过线 ⇒ 量的是全盘内外盘差,不是大单)
- 🆕 DEC-283 第二档 G10(2026-10-12 · 迁移 0296):同一批 3 秒档按 5 分钟槽聚合落 `large_order_flow_5m`
  (`src/fetch/large_order_flow.py` · 不新增取数 · 整票整日替换 · 写失败只进汇总行 `analysis_layer.flow_5m`,不拖垮汇总)
- **供数源逐票照实写**(审计 B3 · 2026-11-06:烧穿日 624 只腾讯数曾被汇总行写成 `{"ifind": 624}`、5 分钟表 28,687 行全标 ifind):
  汇总行 `per_stock[].vendor` / `vendors` 与 `large_order_flow_5m.source_vendor` 都照返回行的 `source`
- **北交所烧穿日缺**(审计 B5):腾讯不给北交所 ⇒ iFinD 断时北交所如实缺,汇总行 `bj_missing` + 说明句「缺北交所 N 只(腾讯不覆盖)」,
  18:20 日报【烧穿日应急源】段照印(`ops_digest._emergency_coverage_lines`)

不在本阶段范围:尾盘集中度阈值判定 / Hook 63 消费 / 换手率异常倍数 / 席位推断 · T+1 龙虎榜(DEC-013)/ 写 `actions` 表 + 飞书告警。

反偷懒:阈值硬编码默认值作为 schema 兜底 · yaml 缺失/损坏 raise ConfigSchemaError · 单股失败不阻塞全局(逐只记原因)。
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any, cast

import yaml
from pydantic import ValidationError

from config.schemas.hot_money_thresholds_schema import HotMoneyThresholdsSchema
from src.core.exceptions import ConfigSchemaError
from src.core.logging import get_logger
from src.core.time_utils import today_cn
from src.fetch.adapter import LargeOrderRow
from src.fetch.ifind_adapter import BJ_TX_GAP, get_ifind
from src.fetch.large_order_flow import (
    EOD_TASK_ID,
    PREOPEN_TASK_ID,
    SUMMARY_TASK_IDS,
    aggregate_5m,
    merge_summaries,
    parity_ok,
    prev_trading_day_of,
    write_flow_5m_safe,
)
from src.fetch.tx_tick import SOURCE_TX, SOURCE_TX_PREOPEN, is_bj
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

ROOT = Path(__file__).resolve().parents[2]
THRESHOLDS_YAML = ROOT / "config" / "hot_money_thresholds.yaml"

#: 汇总行与日志里的取数面人话名(「宇宙 N 只」后面那半句)
UNIVERSE_LABEL = "盯盘面(持仓 ∪ 活的卖出腿 ∪ 持仓剧本 ∪ watch_surface 的面)"
#: 面取不到、退回本模块 SQL 时的人话名(集成评审 · 汇总行如实)
UNIVERSE_LABEL_FALLBACK = "持仓 ∪ 活的卖出腿 ∪ 持仓剧本(盯盘面取不到 · 只取基础宇宙)"
#: 汇总行 `analysis_layer.universe_source` 的两个值
UNIVERSE_SOURCE_SURFACE = "surface"
UNIVERSE_SOURCE_FALLBACK = "fallback_sql"

#: 基础宇宙 = 持仓 ∪ 活的卖出腿(`trigger_ledger` armed ∧ `arm_side='sell'`)∪ 某日作战计划的持仓剧本 `holdings_scripts`;
#: 其余盯盘面由 `watch_surface.load_surface` 给(盯盘面只有一个定义 · 模块头)。
#: 🪦 W5j(2026-11-23):清单 items · 每条线的 items / 梯队 bench · armed 买腿三路摘掉(夜里不再出买单)
_SQL_BASE_UNIVERSE = """
WITH p AS (SELECT holdings_scripts FROM battle_plan_daily WHERE plan_date = %(d)s)
SELECT DISTINCT code FROM (
    SELECT code FROM holdings WHERE closed_at IS NULL
    UNION SELECT code FROM trigger_ledger WHERE status = 'armed' AND arm_side = 'sell'
    UNION SELECT x->>'code' FROM p,
        jsonb_array_elements(CASE WHEN jsonb_typeof(p.holdings_scripts) = 'array' THEN p.holdings_scripts ELSE '[]'::jsonb END) x
) u
WHERE code ~ '^[0-9]{6}$'
ORDER BY code
"""

#: 🪦 W5j(2026-11-23):退路 SQL(`universe_sql` · `_SQL_PRINT_UNIVERSE(_TMPL)` · `_SQL_EMERGENT_UNION` · `_SQL_HAS_EMERGENT`
#: = 基础宇宙 ∪ 授权线成员〔主线页同号行〕∪ 冒头槽 picks)已删(DEC-338)—— 它多出来的两路正是要摘的;面取不到 ⇒ 只取基础宇宙

_SQL_SUMMARIES = """
SELECT date, stock_codes, analysis_layer->'per_stock' AS per_stock, analysis_layer->'failed' AS failed
FROM intraday_analysis
WHERE task_id = ANY(%(ts)s::text[]) AND date = %(d)s
ORDER BY created_at
"""


def load_thresholds() -> HotMoneyThresholdsSchema:
    """读 + pydantic 校验 · 阈值配置

    抛 ConfigSchemaError:文件缺失 / yaml 损坏 / 字段非法
    """
    if not THRESHOLDS_YAML.exists():
        raise ConfigSchemaError(
            component="fetch/large_orders",
            operation="load_thresholds",
            root_cause=f"{THRESHOLDS_YAML} 不存在",
        )
    try:
        data = yaml.safe_load(THRESHOLDS_YAML.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        raise ConfigSchemaError(
            component="fetch/large_orders",
            operation="load_thresholds",
            root_cause=f"yaml parse error: {e}",
        ) from e
    try:
        return HotMoneyThresholdsSchema(**data)
    except ValidationError as e:
        raise ConfigSchemaError(
            component="fetch/large_orders",
            operation="load_thresholds",
            root_cause=str(e),
        ) from e


def _codes(rows: Any) -> list[str]:
    return [str(r["code"] if isinstance(r, dict) else r[0]) for r in rows]


def print_universe(plan_date: date, *, info: dict[str, Any] | None = None) -> list[str]:
    """盯盘面 = 基础宇宙(持仓 ∪ 活的卖出腿 ∪ `plan_date` 那天的持仓剧本)∪ `watch_surface.load_surface` 的面(Q1 · 模块头)· 6 位码升序.

    基础宇宙读失败照抛(job 记 error);面取不到 ⇒ 只取基础宇宙并记一行 warning(W5j 起退路 SQL 已删)。
    `info`(给了就填):`universe_source`(`surface` / `fallback_sql`)· `surface_notes`(缺了哪几类来源 · 没缺为空)·
    `error`(退回时面为什么取不到)—— 进这一班汇总行(集成评审 · 面变窄要看得见)。"""
    import re

    from src.db.pool import db_session

    six = re.compile(r"^[0-9]{6}$")
    meta: dict[str, Any] = {"universe_source": UNIVERSE_SOURCE_SURFACE, "surface_notes": []}
    with db_session() as conn:
        base = _codes(conn.execute(_SQL_BASE_UNIVERSE, {"d": plan_date}).fetchall())
        try:
            from src.db.battle_plan import read_plan
            from src.fetch.watch_surface import load_surface

            with conn.transaction():
                plan = read_plan(conn, plan_date)
            surf, notes = load_surface(conn, plan_date, plan)
            extra = [str(c) for c in surf]
            meta["surface_notes"] = [str(n) for n in notes or []]
            if notes:
                logger.warning(
                    f"large_orders · 盯盘面 {plan_date} 缺 {len(notes)} 类来源(只少那几类):{notes[:4]}"
                )
        except Exception as e:  # noqa: BLE001 · 面取不到 ⇒ 退回本模块自己的 SQL(记一行 · 进汇总行)
            logger.warning(
                f"large_orders · 盯盘面 {plan_date} 取不到(watch_surface · {type(e).__name__}: {e!s:.120})"
                " ⇒ 只取基础宇宙(持仓 ∪ 活的卖出腿 ∪ 持仓剧本)"
            )
            meta = {
                "universe_source": UNIVERSE_SOURCE_FALLBACK,
                "surface_notes": [],
                "error": f"{type(e).__name__}: {e!s:.120}",
            }
            extra = []
    if info is not None:
        info.update(meta)
    return sorted({c for c in [*base, *extra] if six.match(c)})


def universe_label(info: dict[str, Any] | None) -> str:
    """这一班取数面的人话名(纯函数 · 如实:退回 ⇒ 退回那句 · 面缺来源 ⇒ 标缺几类 · 没给 info ⇒ 默认名)."""
    i = info or {}
    if i.get("universe_source") == UNIVERSE_SOURCE_FALLBACK:
        return UNIVERSE_LABEL_FALLBACK
    notes = [str(n) for n in i.get("surface_notes") or []]
    if notes:
        return f"{UNIVERSE_LABEL} · 缺 {len(notes)} 类来源({'; '.join(notes[:3])[:120]})"
    return UNIVERSE_LABEL


def fetched_codes(day: date) -> set[str]:
    """`day` 这一天已经取到的票(16:30 / 开盘前补跑汇总行的 `per_stock` 并集)· 读失败 ⇒ 空集(宁可多补一遍)."""
    try:
        from src.db.pool import db_session

        with db_session() as conn:
            rows = conn.execute(_SQL_SUMMARIES, {"ts": list(SUMMARY_TASK_IDS), "d": day}).fetchall()
        merged = merge_summaries(dict(r) for r in rows).get(day) or {}
        return {str(p.get("code")) for p in merged.get("per_stock") or [] if isinstance(p, dict)}
    except Exception as e:  # noqa: BLE001
        logger.warning(f"large_orders · 读已取清单失败 ⇒ 按全缺补 · {type(e).__name__}: {e!s:.100}")
        return set()


def _aggregate_by_side(rows: list[LargeOrderRow]) -> dict[str, float | int]:
    """按 side 聚合大单 · 返回净买 / 买额 / 卖额 / 笔数

    side 值:'buy' / 'sell' / 'neutral'(neutral 不计入净买)
    """
    buy_amount = 0.0
    sell_amount = 0.0
    neutral_amount = 0.0
    count = len(rows)
    for r in rows:
        side = r.get("side", "")
        amt = float(r.get("amount", 0.0))
        if side == "buy":
            buy_amount += amt
        elif side == "sell":
            sell_amount += amt
        else:
            neutral_amount += amt
    return {
        "count": count,
        "buy_amount": buy_amount,
        "sell_amount": sell_amount,
        "neutral_amount": neutral_amount,
        "net_buy": buy_amount - sell_amount,
    }


def row_vendor(rows: list[LargeOrderRow]) -> str:
    """一只票这批行的实际供数源(纯函数 · 行上 `source` · 混了就并列)· 空表 ⇒ 看应急闩(烧穿中 = 腾讯 · 否则 iFinD)."""
    srcs = sorted({str(r.get("source")) for r in rows if r.get("source")})
    if srcs:
        return "+".join(srcs)
    try:
        from src.fetch.quote_emergency import is_burned

        return SOURCE_TX if is_burned() else "ifind"
    except Exception:  # noqa: BLE001
        return "ifind"


def failure_reason(e: BaseException) -> str:
    """取数异常 → 汇总行 `failed` 里那一句(纯函数 · 北交所腾讯缺位单列成固定句,日报按它数)."""
    msg = str(e)
    if BJ_TX_GAP in msg:
        return BJ_TX_GAP
    return f"{type(e).__name__}: {msg[:140]}"


def bj_gap_note(bj_missing: list[str]) -> str:
    """「缺北交所 N 只(腾讯不覆盖)」· 没缺 ⇒ 空串(纯函数 · 汇总行 reasoning 与日报同一句)."""
    return f"缺北交所 {len(bj_missing)} 只(腾讯不覆盖)" if bj_missing else ""


#: 开盘前补跑退腾讯认的两类 iFinD 失败(#1148 · 句子出自 `IfindAdapter.fetch_large_orders` 的 root_cause ·
#: 守卫 `tests/unit/fetch/test_large_orders_preopen_tx.py` 钉住两边同字)
TX_FALLBACK_MARKERS: tuple[str, ...] = ("buyVolume/sellVolume 全空", "返 0 行")


def wants_tx_fallback(code: str, e: BaseException) -> bool:
    """这次 iFinD 失败该不该退腾讯(纯函数):非北交所 ∧ 失败是「有成交而方向全空」或「返 0 行」(腾讯不覆盖北交所 · 别的失败照记)."""
    if is_bj(code):
        return False
    msg = str(e)
    return any(m in msg for m in TX_FALLBACK_MARKERS)


def summary_citations(rows_by_vendor: dict[str, int], n_failed: int) -> dict[str, int]:
    """汇总行 `meta_layer.citations`(纯函数):各供数源的过线档条数;一只都没取到 ⇒ 照实写「取数失败 N 只」
    (原先空 dict 被 `_build_meta_layer` 拒收 ⇒ 全失败那班汇总行写不进库 · #1148)."""
    cites = {f"{v}_large_order_windows": n for v, n in rows_by_vendor.items()}
    return cites or {"large_order_fetch_failed_stocks": int(n_failed)}


def run_large_orders(
    day: date,
    codes: list[str],
    *,
    task_id: str,
    label: str,
    tx_fallback: bool = False,
    universe_info: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """取 `day` 这一天 `codes` 的 3 秒档 → 汇总 + 5 分钟槽落库(两班共用 · 单股隔离 · 逐只记失败原因).

    `tx_fallback=True`(只开盘前补跑传 · #1148):iFinD「有成交而方向全空」/「返 0 行」的非北交所票退腾讯 3 秒窗
    (请求日 = `day` · 腾讯最近交易日不是它 ⇒ 抛错照记,不拿别日冒充)· 行标 `SOURCE_TX_PREOPEN`。"""
    try:
        cfg = load_thresholds()
    except ConfigSchemaError as e:
        logger.error(f"large_orders · 阈值配置错: {e}")
        return {"error": str(e), "processed": 0}

    th = cfg.hook_63_thresholds
    min_amount = th.single_order_amount
    min_shares = th.single_order_shares

    router = get_ifind()
    per_stock: list[dict[str, object]] = []
    failed: dict[str, str] = {}
    # DEC-283 第二档 G10 · 5 分钟槽序列(同一批行 · 不新增取数):票 → 槽;整票不写的票与原因;对账不等的票
    flow_by_code: dict[str, dict] = {}
    vendor_by_code: dict[str, str] = {}
    flow_skipped: dict[str, str] = {}
    flow_dropped: dict[str, int] = {}
    flow_parity_bad: list[str] = []
    tx_used: list[str] = []
    for code in codes:
        try:
            rows = router.fetch_large_orders(
                code, day, min_amount=min_amount, min_shares=min_shares
            )
        except Exception as e:
            if not (tx_fallback and wants_tx_fallback(code, e)):
                logger.error(f"large_orders · {day} {code} failed: {type(e).__name__}: {e!s:.160}")
                failed[code] = failure_reason(e)
                continue
            # 🔴 #1148 · 开盘前补跑:iFinD 这只票上一交易日方向全空 / 返 0 行(`wants_tx_fallback`)⇒ 腾讯 3 秒窗
            #    (开盘前它的最近交易日仍是 `day` · 真调证据见模块头「开盘前补跑退腾讯」)
            try:
                from src.fetch import tx_tick

                rows = cast(
                    list[LargeOrderRow],
                    tx_tick.large_orders(
                        code, min_amount, min_shares, day=day, source=SOURCE_TX_PREOPEN
                    ),
                )
                tx_used.append(code)
                logger.info(
                    f"large_orders · {day} {code} · iFinD 方向全空 / 返 0 行({failure_reason(e)[:60]})"
                    f" ⇒ 腾讯 3 秒窗 {len(rows)} 档"
                )
            except Exception as e2:  # noqa: BLE001 · 两家都取不到 ⇒ 原因并写
                logger.error(
                    f"large_orders · {day} {code} failed(iFinD + 腾讯): {type(e2).__name__}: {e2!s:.120}"
                )
                failed[code] = (
                    f"{failure_reason(e)} · 退腾讯也失败:{type(e2).__name__}: {str(e2)[:100]}"
                )
                continue

        agg_nums = _aggregate_by_side(rows)
        net_buy = float(agg_nums["net_buy"])
        agg_out: dict[str, object] = dict(agg_nums)
        agg_out["code"] = code
        # 行级留痕:实际供数源(iFinD / 烧穿日腾讯 · 审计 B3 · 不再写死 ifind)
        vendor = row_vendor(rows)
        agg_out["vendor"] = vendor
        vendor_by_code[code] = vendor
        per_stock.append(agg_out)
        # G10 · 槽聚合(纯函数 · 时刻解析不了 ⇒ 整票不写 · 任何异常只少这一票的序列,不碰汇总)
        try:
            agg5 = aggregate_5m(rows, day, min_amount=min_amount, min_shares=min_shares)
            if agg5["bad_time"]:
                flow_skipped[code] = f"bad_time:{agg5['bad_time']}"
            else:
                flow_by_code[code] = agg5["slots"]
                if agg5["dropped_non_dec026"]:
                    flow_dropped[code] = int(agg5["dropped_non_dec026"])
                if not parity_ok(agg5["slots"], agg_out):
                    flow_parity_bad.append(code)
        except Exception as e:  # noqa: BLE001
            flow_skipped[code] = type(e).__name__
        if net_buy >= th.daily_net_buy_large:
            logger.info(
                f"large_orders · {code} 主动买卖差(内外盘 · 过线档)净买 {net_buy:.0f} 元 "
                f"≥ {th.daily_net_buy_large} · 不是大单(规则 reading.active_diff_not_big_order)"
            )

    # B5:烧穿日北交所没有应急源(腾讯不覆盖)⇒ 单独数出来;北交所别的原因失败(iFinD 当日报错)照常进 failed
    bj_missing = sorted(c for c, why in failed.items() if why == BJ_TX_GAP and is_bj(c))
    errors = len(failed)
    logger.info(
        f"large_orders · {task_id} · 数据日 {day} · 宇宙 {len(codes)} 只({label}) · "
        f"processed={len(per_stock)} errors={errors}"
        + (f" · {bj_gap_note(bj_missing)}" if bj_missing else "")
    )

    # G10 · 5 分钟槽落 `large_order_flow_5m`(写口自带兜底:失败只进这里,汇总照写)· 先写后汇总 ⇒ 汇总行带得出写入结果
    flow_5m: dict[str, object] = {"codes": 0, "rows": 0}
    if flow_by_code:
        flow_5m = dict(
            write_flow_5m_safe(
                day,
                flow_by_code,
                min_amount=min_amount,
                min_shares=min_shares,
                vendor_by_code=vendor_by_code,
            )
        )
    flow_5m.update(
        {
            "skipped": flow_skipped,
            "dropped_non_dec026": flow_dropped,
            "parity_mismatch": flow_parity_bad,
        }
    )
    if flow_parity_bad:
        logger.warning(
            f"large_orders · 5 分钟槽 Σ ≠ 汇总 {len(flow_parity_bad)} 只 {flow_parity_bad[:5]} "
            f"(取数端筛线与 DEC-026 谓词漂了 · 见 dropped_non_dec026)"
        )

    # 按供数源汇总(只数 / 过线档数)
    codes_with_orders = sum(1 for s_ in per_stock if int(cast(int, s_.get("count") or 0)) > 0)
    total_order_rows = sum(int(cast(int, s_.get("count") or 0)) for s_ in per_stock)
    vendors: dict[str, int] = {}
    rows_by_vendor: dict[str, int] = {}
    for s_ in per_stock:
        v_ = str(s_.get("vendor") or "unknown")
        vendors[v_] = vendors.get(v_, 0) + 1
        rows_by_vendor[v_] = rows_by_vendor.get(v_, 0) + int(cast(int, s_.get("count") or 0))
    if per_stock and codes_with_orders == 0:
        logger.warning(
            f"large_orders · 宇宙 {len(codes)} 只全部无过线档"
            f"(阈值 {min_amount} 元 / {min_shares} 股)· 落库行会是空覆盖,不是「今天没主动买卖」"
        )
    # ⚠️ DEC-068 P0 第 1 项(2026-05-14)起写 PG · category=anomaly · scope=individual · L1 freshness
    # 取数面全部失败也写一行(failed 逐只原因 · 就绪包读它说「尾盘缺 · 为什么」)
    if codes:
        try:
            from src.core.time_utils import now_cn
            from src.fetch.intel_jobs import _build_meta_layer, insert_local_fetch

            bj_note = bj_gap_note(bj_missing)
            insert_local_fetch(
                date=day,
                task_id=task_id,
                category="anomaly",
                scope="individual",
                stock_codes=codes,
                data_layer={
                    "source": "mcp_real",
                    "fetched_at": now_cn().isoformat(),
                    "via": (
                        "ifind snap_shot(IfindAdapter.fetch_large_orders)· 行情池烧穿 ⇒ 腾讯 3 秒窗(tx_tick · 无北交所)"
                        + (
                            " · 开盘前补跑:iFinD 方向全空 / 返 0 行的非北交所票 ⇒ 腾讯 3 秒窗(tx_tick_preopen)"
                            if tx_fallback
                            else ""
                        )
                    ),
                    # 每只票各是哪家供的 ⇒ `per_stock[].vendor`;这里是汇总(只数)
                    "vendors": vendors,
                    "min_amount_threshold": min_amount,
                    "min_shares_threshold": min_shares,
                    "raw_count": total_order_rows,
                },
                analysis_layer={
                    # 🔴 三个计数语义互不相同,别混(pending_work #383 · 2026-09-08 治本):
                    #    stocks_count    = 取数面大小(2026-11-06 起 = 就绪包要印的票 · 见 universe)
                    #    processed_count = 取数成功的只数(含 count=0 的那些)
                    #    codes_with_orders = **真有过线档的只数**
                    #    此前 reasoning 把 processed_count 念成「N 股有大单」⇒ 309 vs 当时真值 6(2026-09-07 原病)。
                    "universe": label,
                    # 集成评审 · 这一班用的面(`print_universe(info=)`)· 没给 ⇒ None(手动入口 / 旧调用)
                    "universe_source": (universe_info or {}).get("universe_source"),
                    "surface_notes": list((universe_info or {}).get("surface_notes") or []),
                    "stocks_count": len(codes),
                    "processed_count": len(per_stock),
                    "codes_with_orders": codes_with_orders,
                    "order_rows_total": total_order_rows,
                    "errors": errors,
                    "failed": failed,
                    "bj_missing": bj_missing,
                    "vendors": vendors,
                    # #1148 · 开盘前补跑退了腾讯的票(iFinD 那只票上一交易日方向全空 / 返 0 行)
                    "tx_fallback": tx_used,
                    "per_stock": per_stock,
                    "thresholds": {
                        "min_amount": min_amount,
                        "min_shares": min_shares,
                    },
                    # G10 · 5 分钟槽序列写入结果(codes / rows / error · skipped / dropped_non_dec026 / parity_mismatch)
                    "flow_5m": flow_5m,
                },
                meta_layer=_build_meta_layer(
                    reasoning=(
                        f"主动买卖差(内外盘)尾盘那一半取数 · 数据日 {day} · 宇宙 {len(codes)} 只({label})· "
                        f"取到 {len(per_stock)} 只 · 真有过线档 {codes_with_orders} 只 · 过线档合计 {total_order_rows} 条 · "
                        f"供数 {vendors}"
                        + (f" · {bj_note}" if bj_note else "")
                        + (f" · 退腾讯 {len(tx_used)} 只" if tx_used else "")
                        + (f" · 失败 {errors} 只" if errors else "")
                    ),
                    falsification=(
                        "单股取数失败 logger.error 跳过并记进 analysis_layer.failed(逐只原因);"
                        "iFinD 行情池烧穿 ⇒ 当日走腾讯 3 秒窗(per_stock[].vendor = tx_tick_emergency · 北交所无应急源如实缺 · bj_missing);"
                        "阈值由 config/hot_money_thresholds.yaml pydantic 校验后载入"
                    ),
                    citations=summary_citations(rows_by_vendor, errors),
                ),
                data_freshness="L1",
            )
        except Exception as e:  # noqa: BLE001
            logger.error(
                f"large_orders · {task_id} · PG insert_local_fetch failed · "
                f"{type(e).__name__}: {e!s:.150}"
            )

    return {
        "date": day.isoformat(),
        "processed": len(per_stock),
        "stocks": len(codes),
        "errors": errors,
        "failed": failed,
        "bj_missing": bj_missing,
        "vendors": vendors,
        "tx_fallback": tx_used,
        "per_stock": per_stock,
        "thresholds": {
            "min_amount": min_amount,
            "min_shares": min_shares,
        },
        "flow_5m": flow_5m,
    }


@scheduled_job(
    trigger="cron",
    operation="fetch_large_orders_eod",
    trading_day_only=True,
    hour=16,
    minute=30,
    day_of_week="mon-fri",
)
def job_large_orders_eod() -> dict[str, object]:
    """盘后 16:30 · 当日主动买卖差(内外盘)3 秒档 · 取数面 = 就绪包要印的票(`print_universe(今天)`)· 一行 = 一个 L1 3 秒快照档.

    ⚠️ **落库三个计数语义互不相同**(pending_work #383):`stocks_count` 取数面 / `processed_count` 取数成功(含 count=0)/
    **`codes_with_orders` 真有过线档**。
    **为什么不降阈值**:50 万是 `config/hot_money_thresholds.yaml` 里 DEC-026 定的档线,降它 = 改口径(要用户拍板)。
    """
    today = today_cn()  # DEC-065 砍 Hook · UTC+8 工具沿用 src/core/time_utils.py(原 DEC-047 D-5)
    info: dict[str, Any] = {}
    try:
        codes = print_universe(today, info=info)
    except Exception as e:  # noqa: BLE001 · 取数面读不到 = 今天这班没法跑(照实报 error · 软失败告警)
        logger.error(f"large_orders_eod · 取数面读失败: {type(e).__name__}: {e!s:.150}")
        return {"error": f"print_universe: {type(e).__name__}: {e!s:.150}", "processed": 0}
    if not codes:
        logger.info("large_orders_eod skip · 取数面为空(无持仓 / armed 腿 / 作战计划)")
        return {"processed": 0, "skipped_reason": "empty-universe"}
    return run_large_orders(
        today, codes, task_id=EOD_TASK_ID, label=universe_label(info), universe_info=info
    )


def run_tail_preopen(today: date | None = None) -> dict[str, Any]:
    """开盘前补跑:今天就绪包要印、而上一交易日还没取到的票 ⇒ 补上一交易日的 3 秒档(源只给最近一个交易日 ⇒ 开盘前还取得到)."""
    d = today or today_cn()
    day = prev_trading_day_of(d)
    info: dict[str, Any] = {}
    try:
        universe = print_universe(d, info=info)
    except Exception as e:  # noqa: BLE001
        logger.error(f"large_orders_preopen · 取数面读失败: {type(e).__name__}: {e!s:.150}")
        return {"error": f"print_universe: {type(e).__name__}: {e!s:.150}", "processed": 0}
    done = fetched_codes(day)
    todo = [c for c in universe if c not in done]
    if not todo:
        logger.info(f"large_orders_preopen · 今日要印 {len(universe)} 只全部已有 {day} 的数 ⇒ 不补")
        return {
            "date": day.isoformat(),
            "processed": 0,
            "skipped_reason": "all-fetched",
            "universe": len(universe),
        }
    logger.info(
        f"large_orders_preopen · 今日要印 {len(universe)} 只 · {day} 缺 {len(todo)} 只 ⇒ 补"
    )
    return run_large_orders(
        day,
        todo,
        task_id=PREOPEN_TASK_ID,
        label=f"开盘前补跑 · {d:%m-%d} 盯盘面里 {day:%m-%d} 缺的票 · {universe_label(info)}",
        tx_fallback=True,  # #1148 · 只这一班退腾讯(开盘前腾讯的最近交易日仍是被补那天)
        universe_info=info,
    )


@scheduled_job(
    trigger="cron",
    operation="fetch_large_orders_preopen",
    trading_day_only=True,
    hour=8,
    minute=30,
    day_of_week="mon-fri",
)
def job_large_orders_tail_preopen() -> dict[str, Any]:
    """北京 08:30 交易日 · 开盘前补上一交易日尾盘那一半(作战计划多在 01:30~03:00 落 · 最晚见过 08:18 · 09:15 首个就绪包之前)."""
    return run_tail_preopen()


@scheduled_job(
    trigger="cron",
    operation="fetch_large_orders_preopen_retry",
    trading_day_only=True,
    hour=9,
    minute=5,
    day_of_week="mon-fri",
)
def job_large_orders_tail_preopen_retry() -> dict[str, Any]:
    """北京 09:05 交易日 · 同 08:30 那班,只补仍缺的(计划晚落 / 08:30 瞬时失败)· 09:15 集合竞价开始后源就换新一天."""
    return run_tail_preopen()


__all__ = [
    "TX_FALLBACK_MARKERS",
    "UNIVERSE_LABEL",
    "UNIVERSE_LABEL_FALLBACK",
    "UNIVERSE_SOURCE_FALLBACK",
    "UNIVERSE_SOURCE_SURFACE",
    "bj_gap_note",
    "failure_reason",
    "fetched_codes",
    "job_large_orders_eod",
    "job_large_orders_tail_preopen",
    "job_large_orders_tail_preopen_retry",
    "load_thresholds",
    "print_universe",
    "row_vendor",
    "run_large_orders",
    "run_tail_preopen",
    "summary_citations",
    "universe_label",
    "wants_tx_fallback",
]
