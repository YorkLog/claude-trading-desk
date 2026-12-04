"""持仓 kill 条件机械预核(v6 组T · T2-③ · 2026-08-27 · 红旗门的持仓侧对偶 · 0-LLM)

⚠️ v6 拍板钦定(2026-08-27 · 00-PLAN §5(略))· 契约见 INTERFACES §2 [T]

## 干什么

每晚 **20:14**(PLAN 2.8 从 20:10 挪 · 避开 20:08 证据包 / 20:10 sector_state 同分钟)
对全部活跃持仓的 `holding_thesis.kill_conditions` 逐条做机械比对
(昨日/当日 EOD 真数),产预核包供裁决庭直读:
- **ratio 型**(条款带 `metric_ref` · ISSUE-0823C2 · 2026-09-18):当日收盘 ÷ 当日分母读数(筹码成本五列 /
  本账户 WAC / N 日均线 · 词表与语法在 `src/analytics/kill_dynamic_refs`)得无量纲比值,与 `threshold` 比 → hit/clear;
  分母当日无读数 ⇒ **no_data 不报 clear**(点名缺的是哪个分母);复合词照 price 型规则归庭。
  阈值不随时间漂 —— 这是 300395「收盘跌破 cost_50pct 88.80」那类冻结条款的治法。
- **price 型**(metric ∈ 价格族 + threshold 数值 + 方向可解析):收盘价 vs 阈值 → hit/clear;
  条款含复合词(量比/放量/连续/且/同时)→ 价格部分照算出数,verdict=llm_required
  (复合裁定归庭——XXXXXX kill②「放量(量比≥N)收盘跌破 N」型)。
- 🔴 **capital 型已整类退役**(DEC-212 §1.2 / DEC-210 E-2 · 2026-09-02用户拍板)——
  见 `_classify` 上方的删除疫苗。卖出侧只认三类:价格结构 / 论点·公告·一致预期 / 目标位兑现。
- **announcement 型**(命中 kill_materialize._WATCH_VOCAB 词表):
  🔴 **主源 = 巨潮正式披露**(`ths_report_query` 逐票 45 日区间 · `pending_work #476` 2026-09-08 治本),
  **增量 = cls_telegraph 快讯**(两源并集 —— 快讯有时比公告早,那是它的价值)。
  盯词扫标题 → 有命中 llm_required(附标题,语义归庭)/ 零命中 clear /
  **正式源取数失败 ⇒ llm_required 并标明「本轮公告面不完整」**(绝不报 clear:
  「查了没有」与「没查到」在 kill 面上是两件事)。
  ⚠️ 主源与增量原来是**反的** —— 只有快讯(它自己写着「非全量保证」)⇒ 一条只走正式公告
  的 exclude 类事件(减持/定增/立案/预亏/诉讼)会整片漏掉而预核包照报 clear。
  实测 XXXXXX @09-07:正式公告 **8 条**,本地快讯源 **0 条**。
- **logic 型**(其余):llm_required,原文上桌。
- one_shot 已 satisfied/void 条款跳过(与 kill_materialize 同规则,ISSUE-32 疫苗)。

产物:PG `mechanical_precheck_daily(scope='kill_evening')`(权威)+
`var/outputs/kill_precheck-<YYYYMMDD>.md`(庭读物渲染)。

**留给 LLM 的是什么**:逻辑证伪类条款的裁定、公告语义判断、复合条件(AND 量比等)
裁定、advisory 推翻(推翻必附反证)。本 job 只把「机械可核的事实」核完上桌,
把「LLM 必须亲自看的」点名标出来——就绪包渲染的核对项是**机械已核过的结论**,
不是「请 LLM 核对」的作业单。

06:05 哨兵预核复用本模块 `evaluate_kill_items`(比对面=隔夜可核数据,scope 不同)。

## 🔴 同批第三件(DEC-263 E2 ② · 2026-10-03):持仓「卖方弃守」读数 `scope='sellside_abandon'`

每仓读博弈行 `sellside_stale_ratio`(近 180 日覆盖券商里最近一份 >60 日的占比)≥0.5 ⇒ hit;覆盖 <3 家 ⇒ no_data。
「不再更新」比「下修」早 —— 得罪上市公司的卖方不写卖出,它只是不再写(round3 §1.2 ②)。只摆读数,加不加 kill 条款归持仓法庭。

## 🔴 同批还跑一件别的事:预案存活核复跑(DEC-211 §1.3 · PLAN 2.8)

`run_plan_survival_check` 一天跑两轮(15:25 `plan_eod_sweep` 段⑩ + 本 job)。放在这里是因为
**红旗 20:05 才出当晚批、方向快照 16:10 才落** —— 15:25 那轮判的是昨晚的旗、且判不了轮出。
不新建 job(铁律 36.3)。存活核失败不拖垮 kill 预核,但会如实进返回值 `plan_survival`。
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import psycopg
from psycopg.rows import dict_row

from src.analytics.kill_dynamic_refs import (
    CHIP_REF_COLS,
    MA_WINDOWS,
    RATIO_CHECK_KIND,
    evaluate_metric_ref,
    parse_metric_ref,
    ratio_note,
)
from src.core.logging import get_logger
from src.core.reading_calibers import CHIP_READ_LOOKBACK_DAYS
from src.core.time_utils import now_cn, today_cn
from src.db.mechanical_precheck import replace_precheck
from src.db.pool import transactional
from src.fetch.kill_materialize import (
    _PRICE_METRICS,
    _infer_direction,
    _num,
    extract_watch_keywords,
)
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

_ROOT = Path(__file__).resolve().parents[2]
_OUTPUTS_DIR = _ROOT / "var" / "outputs"

_COMPOUND_WORDS = ("量比", "放量", "连续", "同时", "且", "并且", "缩量", "两日", "两个交易日")


#: 中文方向词(_infer_direction 词表的去符号子集 · 复合条款专用)
_CJK_BELOW = ("跌破", "失守", "下破", "低于", "跌至", "降至", "降到", "回落至")
_CJK_ABOVE = ("站上", "突破", "升破", "高于", "超过", "涨至")


def _cjk_only_direction(condition_text: str, threshold_raw: str) -> str | None:
    """复合条款的价格腿方向:只认中文方向词(≥/≤ 属附加条件,排除)· 阈值近旁优先."""

    def _uniq(text: str) -> str | None:
        below = any(w in text for w in _CJK_BELOW)
        above = any(w in text for w in _CJK_ABOVE)
        if below == above:
            return None
        return "below" if below else "above"

    text = condition_text or ""
    pos = text.find(str(threshold_raw).strip())
    if pos >= 0 and (near := _uniq(text[max(0, pos - 15) : pos + 15])) is not None:
        return near
    return _uniq(text)


def _classify(item: dict[str, Any]) -> str:
    """kill 条款**四**分类:ratio / price / announcement / logic(纯函数).

    🔴 DEC-212 §1.2:原四分类里的 `capital` 已整类退役(见上方删除疫苗)。
    资金类历史条款现落 `logic` —— 原文照上桌由庭裁,**不再有机械资金真数**。
    """
    # ISSUE-0823C2(2026-09-18)· 比值表达优先:带 `metric_ref` 的条款不管 metric 写什么,都按当日分母求值
    if str(item.get("metric_ref") or "").strip():
        return "ratio"
    metric = str(item.get("metric") or "").strip()
    if metric in _PRICE_METRICS:
        return "price"
    if extract_watch_keywords(item):
        return "announcement"
    return "logic"


def _evaluate_ratio_item(
    code: str,
    k: dict[str, Any],
    item_key: str,
    detail: dict[str, Any],
    *,
    close_price: float | None,
    volume_ratio: float | None,
    refs: Mapping[str, Any] | None,
    ref_dates: Mapping[str, Any] | None,
) -> dict[str, Any]:
    """比值条款一条(ISSUE-0823C2)· 纯函数:当日 close ÷ 当日分母读数 vs 无量纲阈值.

    🔴 分母缺读数 ⇒ `no_data`(点名缺哪个分母),**绝不报 clear** —— 「查了没有」与「没查到」是两件事;
    写口已拒收的形态(语法错 / 无方向 / 阈值非数)在存量里若仍出现 ⇒ `llm_required` 原文上桌,不猜。
    """
    cond = str(k.get("condition") or "")
    base = {"code": code, "check_kind": RATIO_CHECK_KIND, "item_key": item_key}
    try:
        ref = parse_metric_ref(k.get("metric_ref"))
    except ValueError as e:
        return {
            **base,
            "verdict": "llm_required",
            "detail": {
                **detail,
                "metric_ref": str(k.get("metric_ref")),
                "why": f"metric_ref 解析失败(写口应已拒收 · 存量条款请改写):{e}",
            },
        }
    threshold = _num(k.get("threshold"))
    if threshold is None and ref.value is not None:
        threshold = ref.value
    _dir = k.get("direction")
    direction = str(_dir) if _dir in ("above", "below") else ref.direction
    detail = {**detail, "metric_ref": ref.canonical, "threshold": threshold, "direction": direction}
    if threshold is None or threshold <= 0 or direction is None:
        return {
            **base,
            "verdict": "llm_required",
            "detail": {**detail, "why": "比值阈值非正数或方向缺(写口应已拒收 · 机器不替人判)"},
        }
    ratio, why = evaluate_metric_ref(ref, close_price, refs)
    if ratio is None:
        return {**base, "verdict": "no_data", "detail": {**detail, "why": why}}
    den_val = (refs or {}).get(ref.denominator)
    den_asof = (ref_dates or {}).get(ref.denominator)
    hit = ratio < threshold if direction == "below" else ratio > threshold
    detail.update(
        {
            "close": close_price,
            "denominator": ref.denominator,
            "denominator_value": den_val,
            "denominator_as_of": str(den_asof) if den_asof else None,
            "ratio": round(ratio, 4),
            "price_leg_hit": hit,
            "buffer_pct": round((ratio - threshold) / threshold * 100, 2),
            "note": ratio_note(ref, ratio, den_val, den_asof, threshold),
        }
    )
    compound = [w for w in _COMPOUND_WORDS if w in cond]
    if compound:
        detail["compound_words"] = compound
        if volume_ratio is not None:
            detail["volume_ratio"] = volume_ratio
        return {
            **base,
            "verdict": "llm_required",
            "detail": {**detail, "why": "复合条款:比值腿已机械核出,AND 裁定归庭"},
        }
    return {**base, "verdict": "hit" if hit else "clear", "detail": detail}


def holding_ratio_refs(
    md: Mapping[str, Any], cost_price: Any, as_of: date
) -> tuple[dict[str, Any], dict[str, Any]]:
    """一仓的比值分母读数 `(refs, ref_dates)`:code 级(筹码五列 / 均线 · `_load_market_data` 备好)+ 本账户 WAC.

    🔴 `#884`(2026-10-12):20:14 `kill_evening` 与 06:45 `sentinel_am` **两处调用方都必须走这里**。
    此前只有晚间那处并了 `wac`,哨兵那处根本没传 `refs` ⇒ `close/wac` 条款在 sentinel_am 段**恒 no_data**
    (XXXXXX kill① 09-21 起每个早盘都是「分母 wac 当日无读数」,而 holdings.cost_price=438 一直有值)——
    两份手抄的取数,抄漏一份就静默失效。WAC 是 (account, code) 级,不进 code 级的 `_load_market_data`。
    """
    refs = dict(md.get("refs") or {})
    ref_dates = dict(md.get("ref_dates") or {})
    refs["wac"] = float(cost_price) if cost_price is not None else None
    ref_dates["wac"] = as_of
    return refs, ref_dates


def evaluate_kill_items(
    code: str,
    kills: list[dict[str, Any]],
    *,
    close_price: float | None,
    volume_ratio: float | None,
    ann_hits: list[str],
    ann_formal_error: str | None = None,
    refs: Mapping[str, Any] | None = None,
    ref_dates: Mapping[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """逐条机械比对(纯函数 · 数据由调用方备好)→ precheck 行列表.

    返回行:{code, check_kind, item_key, verdict, detail}。
    `refs` / `ref_dates`(ISSUE-0823C2):比值条款的当日分母读数 `{name: value}` 与各自日期,
    由 `_load_market_data` 备好(筹码五列 + 均线)+ `run_kill_precheck` 并入本账户 `wac`;不传 ⇒ 比值条款一律 no_data。
    🔴 DEC-212 §1.2:入参 `main_net_inflow_5d_yi` 已删(资金类整类退役 · 见模块内删除疫苗)。
    """
    rows: list[dict[str, Any]] = []
    for i, k in enumerate(kills or []):
        status = str(k.get("status") or "pending")
        if status != "pending":
            continue  # satisfied/void 不再上桌(ISSUE-32 疫苗)
        kind = _classify(k)
        cond = str(k.get("condition") or "")
        item_key = f"kill#{i}"
        detail: dict[str, Any] = {
            "condition": cond[:200],
            "metric": str(k.get("metric") or ""),
            "threshold": k.get("threshold"),
            "kind_tag": str(k.get("kind") or "persistent"),
        }
        if kind == "ratio":
            rows.append(
                _evaluate_ratio_item(
                    code,
                    k,
                    item_key,
                    detail,
                    close_price=close_price,
                    volume_ratio=volume_ratio,
                    refs=refs,
                    ref_dates=ref_dates,
                )
            )
            continue
        if kind == "price":
            threshold = _num(k.get("threshold"))
            compound = [w for w in _COMPOUND_WORDS if w in cond]
            direction = _infer_direction(cond, str(k.get("threshold") or ""))
            if direction is None and compound:
                # 复合条款里 ≥/≤ 符号属于附加条件(量比≥1.2),会把 _infer_direction
                # 判成「不唯一」;预核不挂腿,只需把价格腿真数核给庭 ⇒ 复合场景退一步
                # 只认**中文**方向词(符号排除)——仍不唯一才归 llm_required 不带真数。
                direction = _cjk_only_direction(cond, str(k.get("threshold") or ""))
            if threshold is None or direction is None:
                rows.append(
                    {
                        "code": code,
                        "check_kind": "kill_price",
                        "item_key": item_key,
                        "verdict": "llm_required",
                        "detail": {**detail, "why": "阈值非数值或方向不唯一(机器不替人判)"},
                    }
                )
                continue
            if close_price is None:
                rows.append(
                    {
                        "code": code,
                        "check_kind": "kill_price",
                        "item_key": item_key,
                        "verdict": "no_data",
                        "detail": {**detail, "why": "无收盘价"},
                    }
                )
                continue
            price_hit = close_price < threshold if direction == "below" else close_price > threshold
            detail.update(
                {
                    "close": close_price,
                    "direction": direction,
                    "price_leg_hit": price_hit,
                    "buffer_pct": round((close_price - threshold) / threshold * 100, 2),
                }
            )
            if compound:
                detail["compound_words"] = compound
                if volume_ratio is not None:
                    detail["volume_ratio"] = volume_ratio
                rows.append(
                    {
                        "code": code,
                        "check_kind": "kill_price",
                        "item_key": item_key,
                        "verdict": "llm_required",
                        "detail": {**detail, "why": "复合条款:价格腿已机械核出,AND 裁定归庭"},
                    }
                )
            else:
                rows.append(
                    {
                        "code": code,
                        "check_kind": "kill_price",
                        "item_key": item_key,
                        "verdict": "hit" if price_hit else "clear",
                        "detail": detail,
                    }
                )
        elif kind == "announcement":
            watch = extract_watch_keywords(k)
            detail["watch_keywords"] = watch
            hit_titles = [t for t in ann_hits or [] if any(w in t for w in watch)]
            if hit_titles:
                detail["hit_titles"] = hit_titles[:5]
                verdict = "llm_required"
                detail["why"] = "公告面(巨潮正式披露 + 快讯增量)盯词命中,语义判断归庭"
            elif ann_formal_error:
                # 🔴 `#476`:正式披露源没取到 ⇒ **不许报 clear**。
                # 「查了没有」与「没查到」在 kill 面上是两件事:前者是结论,后者是缺位。
                # 报 clear 等于用一次取数失败换来一条「今天没有 kill 公告」的假结论。
                detail["ann_formal_error"] = ann_formal_error
                verdict = "llm_required"
                detail["why"] = (
                    "🔴 正式披露源取数失败 ⇒ 公告面**本轮不完整**(仅剩快讯单源 · 非全量)"
                    "—— 这不是「零命中」,是没核成,请人工/庭补跑 search_announcement"
                )
            else:
                verdict = "clear"
                detail["why"] = (
                    "公告面零命中 · 主源=巨潮正式披露(ths_report_query 逐票 45d 区间)"
                    "+ 增量=cls_telegraph 快讯 45d"
                )
            rows.append(
                {
                    "code": code,
                    "check_kind": "kill_announcement",
                    "item_key": item_key,
                    "verdict": verdict,
                    "detail": detail,
                }
            )
        else:
            rows.append(
                {
                    "code": code,
                    "check_kind": "kill_logic",
                    "item_key": item_key,
                    "verdict": "llm_required",
                    "detail": {**detail, "why": "逻辑证伪类,机械不可判(保持 LLM 清单)"},
                }
            )
    return rows


def _load_market_data(
    conn: psycopg.Connection[Any], codes: list[str], d: date
) -> dict[str, dict[str, Any]]:
    """备好逐票比对数据:最新收盘 / 量比 / 近 45 日公告标题.

    🔴 DEC-212 §1.2:原来还取「近 5 日主力净额」喂 kill 资金腿 —— 那一腿已整类退役,
    取数同批删(**参数删 ⇒ 取数删**,不留「查了不用」的中间态)。
    """
    out: dict[str, dict[str, Any]] = {c: {} for c in codes}
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT DISTINCT ON (code) code, close, trade_date
            FROM daily_quotes WHERE code = ANY(%s) AND trade_date <= %s
            ORDER BY code, trade_date DESC
            """,
            (codes, d),
        )
        for r in cur.fetchall():
            out[str(r["code"])]["close"] = float(r["close"]) if r["close"] else None
            out[str(r["code"])]["quote_date"] = r["trade_date"]
        cur.execute(
            """
            SELECT DISTINCT ON (code) code, volume_ratio
            FROM daily_basic_daily WHERE code = ANY(%s) AND trade_date <= %s
            ORDER BY code, trade_date DESC
            """,
            (codes, d),
        )
        for r in cur.fetchall():
            out[str(r["code"])]["volume_ratio"] = (
                float(r["volume_ratio"]) if r["volume_ratio"] is not None else None
            )
        # ISSUE-0823C2(2026-09-18)· 比值条款分母读数(当日或最近一日 · 与 close 同一条「≤ d 取最新」规则):
        #   筹码八列走 `chip_cost_tushare_daily`(2026-11-06 换源 · tushare cyq_perf 单写 · 列 = `RATIO_DENOMINATORS` 筹码那几键)·
        #   窗口 = `CHIP_READ_LOOKBACK_DAYS`(那张表 2019 起 900 万行 · 超窗 ⇒ 该分母 no_data)· N 日均线由原价收盘算;
        #   本账户 `wac` 由 `run_kill_precheck` 按持仓行并入(它是 (account, code) 级,不是 code 级)。
        cur.execute(
            f"""
            SELECT DISTINCT ON (code) code, trade_date, {", ".join(CHIP_REF_COLS)}
            FROM chip_cost_tushare_daily
            WHERE code = ANY(%s) AND trade_date <= %s
              AND trade_date >= %s::date - {CHIP_READ_LOOKBACK_DAYS}
            ORDER BY code, trade_date DESC
            """,  # noqa: S608 · 列名 / 窗口来自模块常量
            (codes, d, d),
        )
        for r in cur.fetchall():
            c = str(r["code"])
            refs = out[c].setdefault("refs", {})
            dates = out[c].setdefault("ref_dates", {})
            for col in CHIP_REF_COLS:
                v = r.get(col)
                refs[col] = float(v) if v is not None else None
                dates[col] = r["trade_date"]
        cur.execute(
            """
            SELECT code, trade_date, close FROM (
                SELECT code, trade_date, close,
                       row_number() OVER (PARTITION BY code ORDER BY trade_date DESC) AS rn
                FROM daily_quotes WHERE code = ANY(%s) AND trade_date <= %s AND close IS NOT NULL
            ) t WHERE rn <= %s ORDER BY code, trade_date DESC
            """,
            (codes, d, max(MA_WINDOWS)),
        )
        _closes: dict[str, list[float]] = {}
        _last: dict[str, Any] = {}
        for r in cur.fetchall():
            c = str(r["code"])
            _closes.setdefault(c, []).append(float(r["close"]))
            _last.setdefault(c, r["trade_date"])
        for c, seq in _closes.items():
            refs = out[c].setdefault("refs", {})
            dates = out[c].setdefault("ref_dates", {})
            for n in MA_WINDOWS:
                # 不够 N 根不凑均线(新股 / 长停):缺 ⇒ 该分母 no_data,不是「近似值」
                refs[f"ma{n}"] = round(sum(seq[:n]) / n, 4) if len(seq) >= n else None
                dates[f"ma{n}"] = _last[c]
        cur.execute(
            """
            SELECT title, matched_codes FROM cls_telegraph
            WHERE publish_ts >= %s AND matched_codes && %s::text[]
            """,
            (d - timedelta(days=45), codes),
        )
        for r in cur.fetchall():
            for c in r["matched_codes"] or []:
                if c in out:
                    out[c].setdefault("ann_titles", []).append(str(r["title"] or ""))
    _attach_formal_announcements(out, codes, d)
    return out


#: kill 公告面回看窗(与快讯同窗 · 两个源并集)
_ANN_LOOKBACK_DAYS = 45


def _attach_formal_announcements(out: dict[str, dict[str, Any]], codes: list[str], d: date) -> None:
    """把**巨潮正式披露**并进公告面(`pending_work #476` 治本 · 2026-09-08)。

    ## 为什么非做不可(主源与增量原来是反的)

    原来 kill 公告类的判据源**只有** `cls_telegraph`(财联社快讯),而它自己那一行就写着
    「非全量保证」。⇒ **一条只走正式公告、不上快讯的 exclude 类事件(减持计划 / 定增摊薄 /
    立案调查 / 业绩预亏 / 重大诉讼),会整片漏掉**,而预核包照样报 `clear`。

    **实测(2026-09-08)**:XXXXXX 某股 09-07 有 **8 条**正式公告(限制性股票激励计划首次授予 /
    第三次临时股东会决议 / 内幕知情人自查报告 …),本地快讯源返 **0 条**;
    XXXXXX 某股 cninfo 2 条 vs 本地源 1 条。
    **真调核过(2026-09-08 · `ths_report_query(['XXXXXX','XXXXXX','XXXXXX'],
    '2026-09-07','2026-09-08')` 返 11 行,XXXXXX 的 8 条一条不少)。**

    ⇒ 正式披露升为**主源**,快讯降为**增量**(两者并集,不互相替代 ——
    快讯有时比公告早,那是它的价值)。

    ⚠️ **失败必须看得见,不许静默退回快讯**:取不到就在该票上落 `ann_formal_error`,
    下游据此把 verdict 从 `clear` 降成 `llm_required` 并如实说明。
    **「没查到」与「查了没有」在 kill 面上是两件事** —— 这正是本轮全批在治的那台机器。
    """
    if not codes:
        return
    begin = (d - timedelta(days=_ANN_LOOKBACK_DAYS)).isoformat()
    end = d.isoformat()  # ⚠️ 日期格式必须 YYYY-MM-DD:写 YYYYMMDD 报 -4204(真调 2026-09-08)
    try:
        from src.fetch.ifind_http import ths_report_query
        from src.fetch.ifind_supplement import _from_ths_code, _to_ths_code

        rows = ths_report_query([_to_ths_code(c) for c in codes], begin, end)
    except Exception as e:  # noqa: BLE001 · 取不到 ⇒ 逐票留痕,由 verdict 侧降级(绝不静默)
        logger.warning(
            f"kill_precheck · 正式公告源取数失败(公告面降级为快讯单源)· "
            f"{type(e).__name__}: {e!s:.160}"
        )
        for c in codes:
            out.setdefault(c, {})["ann_formal_error"] = f"{type(e).__name__}: {e!s:.120}"
        return
    for r in rows:
        code = _from_ths_code(str(r.get("thscode") or ""))
        if code in out:
            out[code].setdefault("ann_titles", []).append(str(r.get("reportTitle") or ""))
            out[code]["ann_formal_ok"] = True
    for c in codes:
        out.setdefault(c, {}).setdefault("ann_formal_ok", True)


def _render_md(d: date, per_code: dict[str, list[dict[str, Any]]]) -> str:
    icon = {"hit": "🔴", "clear": "✅", "no_data": "⚪", "llm_required": "🟡"}
    lines = [
        f"# 持仓 kill 机械预核 · {d.isoformat()}(20:10 · 0-LLM · kill_precheck)",
        "",
        "> 权威数据在 PG `mechanical_precheck_daily(scope='kill_evening')`;本文件为庭读物渲染。",
        "> ✅=机械已核未命中 🔴=机械已核命中 🟡=需庭裁(复合/公告语义/逻辑证伪)⚪=无数据。",
        "> **🟡 与 ⚪ 是庭必须亲自看的;✅ 行机械已核过,不必重算。**",
        "> 🔴 **DEC-212 §1.2(2026-09-02用户拍板):资金流不再是 kill 类别** —— 卖出侧只认"
        "价格结构 / 论点·公告·一致预期 / 目标位兑现三类。下面若还出现「主力…净流出」型条款,"
        "那是**待改写的历史条款**(落 `kill_logic` · 不带机械资金真数),**不是可裁的 kill**:"
        "正确处置是改写该条款,不是按它减仓。依据 L11 F-04:资金流出类 37 笔与其余 150 笔"
        "t5/t10/t20 差值全在 MDE 内,且其 t20 中位 **+10.6**(多数一个月后跑赢)。",
        "",
    ]
    for code, rows in sorted(per_code.items()):
        n_hit = sum(1 for r in rows if r["verdict"] == "hit")
        lines.append(f"## {code}(条款 {len(rows)} · 机械命中 {n_hit})")
        for r in rows:
            det = r["detail"]
            extra = ""
            if r["check_kind"] == "kill_price" and "close" in det:
                extra = f" · 收 {det['close']} vs 阈 {det.get('threshold')}(缓冲 {det.get('buffer_pct')}%)"
            elif r["check_kind"] == RATIO_CHECK_KIND and det.get("note"):
                extra = f" · {det['note']}"
            elif r["check_kind"] == "kill_announcement" and det.get("hit_titles"):
                extra = f" · 命中:{det['hit_titles'][0][:40]}"
            lines.append(
                f"- {icon[r['verdict']]} {r['item_key']} [{r['check_kind']}] "
                f"{det.get('condition', '')[:80]}{extra}"
                + (f" · {det.get('why')}" if det.get("why") else "")
            )
        lines.append("")
    lines.append(f"_generated_at={now_cn().isoformat()}_")
    return "\n".join(lines)


def _run_survival_recheck(conn: psycopg.Connection[Any], d: date) -> dict[str, Any]:
    """存活核当晚复跑(DEC-211 §1.3 / PLAN 2.8)· 与 kill 预核同批,**同一个函数**两处调用.

    🔴 **为什么复跑一次**:15:25 那轮判的是**昨晚**那批红旗(`redflag_daily` 20:05 才出当晚批),
    且 `direction_stage_daily` 今日快照 16:10 才落 ⇒ 那一轮判不了「昨在今不在」。
    本轮(20:14)两样都齐了。回执按轮追加,18:20 日报读合并读数。

    ⚠️ 存活核失败**不拖垮 kill 预核**(两件事各自独立);但失败要留痕并进返回值
    —— 一个「没跑成」的存活核与「跑了 0 张」在账面上长得一模一样(43.1 最毒形态)。
    """
    try:
        from src.fetch.plan_survival import run_plan_survival_check

        return run_plan_survival_check(conn, d)
    except Exception as e:  # noqa: BLE001 · 模块缺失 / 判据异常 ⇒ 如实标,不静默
        logger.error(f"[kill_precheck] 存活核复跑失败(kill 预核不受影响)· {type(e).__name__}: {e}")
        return {"status": "error", "reason": f"{type(e).__name__}: {str(e)[:160]}"}


def _run_verdict_falsifier(conn: psycopg.Connection[Any], d: date) -> dict[str, Any]:
    """DEC-262 C1 · 候选裁决证伪求值与 kill 预核同班(20:14)· 失败留痕不拖垮 kill 预核."""
    try:
        from src.fetch.verdict_falsifier_eval import run_verdict_falsifier_eval

        return run_verdict_falsifier_eval(conn, d)
    except Exception as e:  # noqa: BLE001
        logger.error(
            f"[kill_precheck] 候选裁决证伪求值失败(kill 预核不受影响)· {type(e).__name__}: {e}"
        )
        return {"status": "error", "reason": f"{type(e).__name__}: {str(e)[:160]}"}


def _run_sellside_abandon(conn: psycopg.Connection[Any], d: date) -> dict[str, Any]:
    """DEC-263 E2 ②(2026-10-03)· 持仓「卖方弃守」机械读数 → `mechanical_precheck_daily(scope='sellside_abandon')`.

    读本票博弈行(≤ d 最近一行)`sellside_stale_ratio`(近 180 日覆盖券商里最近一份 >60 日的占比):
    ≥ `SELLSIDE_ABANDON_RATIO` ⇒ hit(卖方弃守 · 比下修更早的卖方信号 · round3 §1.2 ②)· 有读数未达 ⇒ clear ·
    覆盖 <3 家 / 无博弈行 ⇒ no_data(点名缺什么)。只摆读数不替庭判:持仓法庭读预核页决定要不要加 kill 条款。
    失败留痕不拖垮 kill 预核。
    """
    try:
        from src.db.game_state import stock_state_map_leq
        from src.fetch.game_state import SELLSIDE_ABANDON_RATIO, SELLSIDE_STALE_MIN_COV

        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute("SELECT DISTINCT code FROM holdings WHERE closed_at IS NULL")
            codes = sorted(str(r["code"]) for r in cur.fetchall())
        rows: list[dict[str, Any]] = []
        if codes:
            gmap = stock_state_map_leq(d, codes)
            for code in codes:
                g = gmap.get(code) or {}
                parts = g.get("sellside_parts") or {}
                ratio = g.get("sellside_stale_ratio")
                if not g:
                    verdict, why = "no_data", "无博弈行(19:57 未落或不在宇宙)"
                elif ratio is None:
                    verdict = "no_data"
                    why = f"近 180 日覆盖 {parts.get('cov180', 0)} 家 <{SELLSIDE_STALE_MIN_COV} ⇒ 停更率不成立"
                elif float(ratio) >= SELLSIDE_ABANDON_RATIO:
                    verdict = "hit"
                    why = f"覆盖停更率 {float(ratio):.0%} ≥ {SELLSIDE_ABANDON_RATIO:.0%}(180 日 {parts.get('cov180')} 家 · 停更 {parts.get('stale_n')} 家)⇒ 卖方弃守"
                else:
                    verdict = "clear"
                    why = f"覆盖停更率 {float(ratio):.0%}(180 日 {parts.get('cov180')} 家 · 停更 {parts.get('stale_n')} 家)"
                rows.append(
                    {
                        "code": code,
                        "check_kind": "sellside_abandon",
                        "item_key": f"sellside_abandon:{code}",
                        "verdict": verdict,
                        "detail": {
                            "why": why,
                            "stale_ratio": float(ratio) if ratio is not None else None,
                            "cov180": parts.get("cov180"),
                            "stale_n": parts.get("stale_n"),
                            "cov_90d": g.get("sellside_cov_90d"),
                            "stage": g.get("sellside_stage"),
                            "game_date": str(g.get("trade_date") or ""),
                        },
                    }
                )
        n = replace_precheck(conn, trade_date=d, scope="sellside_abandon", rows=rows)
        hits = sum(1 for r in rows if r["verdict"] == "hit")
        return {"status": "ok", "rows": n, "hits": hits}
    except Exception as e:  # noqa: BLE001
        logger.error(
            f"[kill_precheck] 卖方弃守读数失败(kill 预核不受影响)· {type(e).__name__}: {e}"
        )
        return {"status": "error", "reason": f"{type(e).__name__}: {str(e)[:160]}"}


@transactional(operation="kill_precheck_run")
def run_kill_precheck(conn: psycopg.Connection[Any]) -> dict[str, Any]:
    d = today_cn()
    survival = _run_survival_recheck(conn, d)
    verdict_eval = _run_verdict_falsifier(conn, d)  # DEC-262 C1 · 同班 · 桥在后面读它的命中行
    sellside = _run_sellside_abandon(conn, d)  # DEC-263 E2 ② · 同班 · 持仓卖方弃守读数
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            """
            SELECT ht.code, ht.account_id, ht.kill_conditions, h.cost_price
            FROM holding_thesis ht
            JOIN holdings h ON h.code = ht.code AND h.account_id = ht.account_id
            WHERE ht.status='active' AND h.closed_at IS NULL
            """
        )
        theses = cur.fetchall()
    if not theses:
        logger.info("[kill_precheck] 无活跃持仓论点,零行产出(如实)")
        replace_precheck(conn, trade_date=d, scope="kill_evening", rows=[])
        _write_pending_rulings_bridge(
            conn, d
        )  # 无持仓论点时桥也要产(verdict_falsified 等项不依赖持仓)
        return {
            "status": "no_theses",
            "rows": 0,
            "plan_survival": survival,
            "verdict_falsifier": verdict_eval,
            "sellside_abandon": sellside,
        }

    codes = sorted({str(t["code"]) for t in theses})
    market = _load_market_data(conn, codes, d)
    all_rows: list[dict[str, Any]] = []
    per_code: dict[str, list[dict[str, Any]]] = {}
    for t in theses:
        code = str(t["code"])
        md = market.get(code, {})
        # ISSUE-0823C2 · 比值分母:code 级(筹码 / 均线)+ 本账户 WAC(持仓行 · 加减仓后自动跟)
        _refs, _ref_dates = holding_ratio_refs(md, t.get("cost_price"), d)
        rows = evaluate_kill_items(
            code,
            list(t["kill_conditions"] or []),
            close_price=md.get("close"),
            volume_ratio=md.get("volume_ratio"),
            ann_hits=md.get("ann_titles", []),
            ann_formal_error=md.get("ann_formal_error"),
            refs=_refs,
            ref_dates=_ref_dates,
        )
        all_rows.extend(rows)
        per_code[code] = rows
    replace_precheck(conn, trade_date=d, scope="kill_evening", rows=all_rows)
    _OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
    out = _OUTPUTS_DIR / f"kill_precheck-{d.strftime('%Y%m%d')}.md"
    out.write_text(_render_md(d, per_code), encoding="utf-8")
    _write_pending_rulings_bridge(conn, d)
    n_hit = sum(1 for r in all_rows if r["verdict"] == "hit")
    n_llm = sum(1 for r in all_rows if r["verdict"] == "llm_required")
    logger.info(
        f"[kill_precheck] {len(codes)} 票 {len(all_rows)} 条款 · 机械命中 {n_hit} · 需庭裁 {n_llm} → {out.name}"
    )
    return {
        "status": "ok",
        "codes": len(codes),
        "rows": len(all_rows),
        "hits": n_hit,
        "llm_required": n_llm,
        "file": str(out),
        "plan_survival": survival,
        "verdict_falsifier": verdict_eval,  # DEC-262 C1
        "sellside_abandon": sellside,  # DEC-263 E2 ②
    }


def _write_pending_rulings_bridge(conn: psycopg.Connection[Any], d: date) -> Path | None:
    """庭必办桥 `var/outputs/pending_rulings-<YYYYMMDD>.json`(2026-09-18 · postflight 检查 19 的读源).

    与 DEC-158 B4 的 fired 快照同构:把 `LEDGER_CHECKS(queue=True)` 当晚的行(code / check_key / details)
    落成沙箱也读得到的文件,庭终稿收尾时 `postflight_check.py` 逐行核「code 在不在终稿」——
    09-17 实证:`rearm_court_escalate` 卡说 XXXXXX 复位第 7 次仍未成交进庭必办,庭终稿零字。
    只核提及不核处置质量(与检查 9 同一诚实边界);产不出不阻断本 job(桥缺 = 检查跳过并写明)。
    """
    import json as _json

    from src.db.pending_rulings import QUEUED_LEDGER_CHECKS, ledger_check_sql
    from src.db.trade_plans import TERMINAL_STATUS_SQL_IN

    items: list[dict[str, Any]] = []
    try:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT code, left(plan_id::text, 8) AS pid, side, ring_count, expiry "
                "FROM trade_plans WHERE status NOT IN (" + TERMINAL_STATUS_SQL_IN + ") "
                "AND coalesce(ring_count, 0) >= 3 ORDER BY code"
            )
            for r in cur.fetchall():
                items.append(
                    {
                        "code": str(r.get("code") or ""),
                        "check_key": "rearm_court_escalate",
                        "details": (
                            f"{r.get('side')} · plan {r.get('pid')} · 单级第 {r.get('ring_count')} 次响仍未成交 · "
                            f"到期 {r.get('expiry')} · 庭三选一:维持有效写 note / supersede 出新单 / court_dispose"
                        ),
                    }
                )
            for key in QUEUED_LEDGER_CHECKS:
                try:
                    cur.execute(ledger_check_sql(key))
                    for r in cur.fetchall():
                        items.append(
                            {
                                "code": str(r.get("code") or ""),
                                "check_key": key,
                                "details": str(r.get("details") or "")[:300],
                            }
                        )
                except Exception as e:  # noqa: BLE001 · 单项 SQL 失败不拖整桥,但要留痕
                    items.append(
                        {
                            "code": "",
                            "check_key": key,
                            "details": f"SQL_ERROR {type(e).__name__}: {e!s:.120}",
                        }
                    )
        _OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
        out = _OUTPUTS_DIR / f"pending_rulings-{d.strftime('%Y%m%d')}.json"
        out.write_text(
            _json.dumps(
                {"date": d.isoformat(), "generated_at": now_cn().isoformat(), "items": items},
                ensure_ascii=False,
                indent=1,
            ),
            encoding="utf-8",
        )
        logger.info(f"[kill_precheck] 庭必办桥 {out.name} · {len(items)} 行")
        return out
    except Exception as e:  # noqa: BLE001 · 桥产不出不阻断预核主链
        logger.warning(f"[kill_precheck] 庭必办桥未产 · {type(e).__name__}: {e!s:.160}")
        return None


@scheduled_job(
    trigger="cron",
    operation="kill_precheck",
    # 🔴 pending_work #454(用户2026-09-07 拍板 B):庭周日照开,本预核此前 mon-fri + 交易日闸 ⇒ 周日庭首行标
    #    `DEP_MISSING: mechanical_precheck_daily(kill_evening)`、段 A 全量自查;改庭日闸(周六不跑)。
    trading_day_only=False,
    day_of_week="*",
    hour=20,
    # 🔴 PLAN 2.8 / DEC-211 §1.3:20:10 → **20:14**。原时点与 20:08 证据包 build、
    #   20:10 sector_state 同分钟(lane-L6 方向 4 时序约束②);而本 job 现在还带着存活核
    #   复跑,它要读 20:05 落库的当晚红旗批 —— 挤在同一分钟上跑,读到半批的风险不必要。
    minute=14,
)
def job_kill_precheck() -> dict[str, Any]:
    """开庭夜 20:14 · 持仓 kill 机械预核 + 预案存活核复跑 + 候选裁决证伪求值(DEC-262 C1)→ PG + 庭读物(20:20 night_readiness 会核到它).

    开庭夜 = 次一日历日是交易日(DEC-239 D11 · `time_utils.is_council_night` 单一真相 · 周五夜 / 节前夜 / 假日夜不跑)。
    """
    from src.fetch.night_chain_jobs import _is_council_night

    d = today_cn()
    if not _is_council_night(d):
        logger.info(f"[kill_precheck] {d} 非开庭夜(次一日历日非交易日 · DEC-239 D11)· skip")
        return {"status": "not_council_night", "trade_date": str(d)}
    return run_kill_precheck()
