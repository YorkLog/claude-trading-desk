"""方向图论点 → advisory 观察腿的 **0-LLM 物化**(2026-09-08 · 治 DEC-214 §1.5 的验收判据没达成)

## 病:研究层的下注通道结构上断着,而没有任何东西会说

DEC-214 §1.5 的验收判据原文:
「方向图每条 T>10 论点有 advisory 观察腿 —— **没有它研究层就真的没有下注通道**」。

**2026-09-08 现查:52 只 active key_stocks 有 `breakout_confirm_price`,而挂上观察腿的只有 6 只
(11.5%),缺 46 只 —— 其中 45 只不是持仓 = 45 条纯研究层论点点火了也不会被推上庭。**

## 真根因是载体错配,不是谁偷懒(铁律 43.1 / 43.2)

`record_active_direction` 把可武装的腿**以文字形式返给 LLM**,`next_action` 写着
「🔴 N 条 advisory 观察腿待武装:逐条 `manage_trigger(...)`」——
这条交接边**高危三特征全中**:跨载体(工具返值 → LLM 逐条调用)· **中间有人工动作** ·
**断了不报错**(少挂几条,方向照样 recorded=True,所有检查全绿)。

铁律 43.2 的判据:「高频 + 低注意力 + 零机器面 ⇒ **漏是必然的,不是偶然的**;
此时再加一条纪律只是把责任转移给下一个人 —— **正解是给它一个机器面**」。

## 它为什么允许是 0-LLM(红线 8 边界)

**值全部来自 LLM 自己已经记下的 `breakout_confirm_price`,本模块不产生任何新判断**——
与 `kill_materialize` / `unlock_materialize` 两个既有 0-LLM 产腿口同款(DEC-171:
纯规则 job 可做状态转移与预案物化,**永不产生新判断、永不下单**)。

## 三条硬纪律

1. **tier 恒 `advisory`,不接受入参覆盖** —— executable 会成为第三条武装路径
   (DEC-211 A-1「载体唯一」)。观察腿只把论点推上庭,**不预授权任何买卖**。
2. **没有 `breakout_confirm_price` ⇒ 不产腿**,不拿甜点价顶替 ——
   顶替出来的腿会在**回调时**误报点火,而那正是研究层最不该被惊动的时刻
   (与 `active_directions.ignition_watch_legs` 同一条纪律,那里是唯一真源)。
3. **同一只票在多条方向上有不同确认位 ⇒ 取最低价并 log** ——
   最低价 = 最早被推上庭 = 「宁可早看一眼,不可漏掉」;冲突必须可见,不静默择一。
"""

from __future__ import annotations

from datetime import date
from typing import Any

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.core.logging import get_logger
from src.core.time_utils import today_cn
from src.db import trigger_ledger as tl_db
from src.db.active_directions import (
    EXRIGHT_AS_OF_KEY,
    IGNITION_WATCH_ACTION,
    _assert_price_ordering,
    exright_rescale_key_stock,
    ignition_watch_legs,
)
from src.db.pool import db_session
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

#: 本武装方标识 —— `replace_for_armer` 只动自己的行,他方武装与 fired 历史不碰
ARMED_BY = "ignition_watch_materialize"

_SQL_DIRECTIONS = """
SELECT direction_key, key_stocks
FROM active_directions
WHERE status = 'active' AND jsonb_array_length(COALESCE(key_stocks, '[]'::jsonb)) > 0
"""
#: W1-8 ①(DEC-228 ② · N6):近 5 个交易日庭已否的 code —— `candidate_verdict=reject` 或
#: 腿 `court_ruling_kind='dispose'`。600150 09-10 夜 VETO 后 09-11 06:30 仍被挂并 09:30 推卡 = 反例。
_SQL_COURT_VETOED = """
WITH td5 AS (
  SELECT trade_date AS since FROM trade_calendar
   WHERE is_trading_day AND trade_date < CURRENT_DATE
   ORDER BY trade_date DESC OFFSET 4 LIMIT 1
)
SELECT DISTINCT d.stock_code AS code
  FROM decisions d, td5
 WHERE d.decision_class = 'candidate_verdict' AND d.action_type = 'reject'
   AND d.decision_date >= td5.since
UNION
SELECT DISTINCT g.code
  FROM trigger_ledger g, td5
 WHERE g.court_ruling_kind = 'dispose' AND g.court_ruling_at >= td5.since
"""
#: W1-8 ②(DEC-228 ② · N7):昨收(今日之前最近一根日线)—— 昨收 ≥ 触发价 ⇒ 不挂,记「已到达」(庭当晚写票卡判断栏或给观察 / 否即清除 · 不裁买入 · DEC-338)
_SQL_PREV_CLOSE = """
SELECT DISTINCT ON (code) code, close
  FROM daily_quotes
 WHERE code = ANY(%(codes)s) AND trade_date < CURRENT_DATE AND close IS NOT NULL
 ORDER BY code, trade_date DESC
"""


# ══ `#575`(2026-09-17)· 方向图四价的除权折算(0-LLM · 06:30 挂腿前先对账)══════════════════
#
# 病:603456 09-11 除息,本 job 仍按 09-05 定的 `above 16.60` 挂腿而现价 14.51 —— 预案腿有
#   `plan_triggers` 防呆 #5(偏离 >1.5L 判 exright_suspect),观察腿没有 ⇒ 除权日误响 / 永不响。
# 治(坐标平移是机械事实,不是新判断 · 与 `position_guard` 除权成本锚重置同款):
#   两条腿(与 `position_guard._latest_ex_date` 同一对源 · 「两条腿只会发现更多除权,不会漏掉对方的」):
#   ① **因子腿**:`daily_quotes.adj_factor` 在锚日与今日之间跳变 ⇒ `P' = P × f(锚日)/f(今日)`
#      (送转 / 现金分红一视同仁 · 精确;但除权日那根日线要收盘后才落库 ⇒ 除权当天 06:30 看不见);
#   ② **公告腿**:`dividend_events.ex_date = 今日 ∧ div_proc='实施'` 且今日日线未落 ⇒ 按交易所
#      前收盘调整公式 `P' = (P − 现金红利[税前]) / (1 + 送转)` —— 补①在除权当天早上的盲区。
#   锚日 = `exright_as_of`(上次折算到的坐标日)∨ `anchor_as_of`(研判场定锚日);两者都没有 ⇒ 不折
#   (不知道四价在哪个坐标系里,猜 = 硬凑)。折算后落 `exright_as_of`,**`anchor_as_of` 不动**
#   (折算 ≠ 重估);次晨因子腿以 `exright_as_of` 为锚重算 ⇒ 比值恒 1,不会二次折算。
#   序关校验失败(脏数据)⇒ 该票跳过并报,不硬写。
# ⚠️ 同型核过:`holding_thesis.kill_conditions` 的价格条款**没有时点戳** ⇒ 不知道在哪个坐标系,
#   不能机械折算;持仓侧除权由 `position_guard` 重置成本锚 + 持仓法庭当晚重裁(DEC-213)承接。
_SQL_DIRECTIONS_FOR_UPDATE = """
SELECT direction_key, key_stocks
FROM active_directions
WHERE status = 'active' AND jsonb_array_length(COALESCE(key_stocks, '[]'::jsonb)) > 0
ORDER BY direction_key
FOR UPDATE
"""
_SQL_FACTOR_PAIR = """
SELECT
  (SELECT adj_factor FROM daily_quotes
     WHERE code = %(code)s AND trade_date <= %(base)s::date AND adj_factor IS NOT NULL
     ORDER BY trade_date DESC LIMIT 1) AS f_base,
  q.adj_factor AS f_now, q.trade_date AS now_date
FROM daily_quotes q
WHERE q.code = %(code)s AND q.trade_date <= %(today)s::date AND q.adj_factor IS NOT NULL
ORDER BY q.trade_date DESC LIMIT 1
"""
_SQL_EX_TODAY = """
SELECT cash_div_tax, cash_div, stk_div FROM dividend_events
WHERE code = %(code)s AND ex_date = %(today_compact)s AND div_proc = '实施'
ORDER BY ann_date DESC NULLS LAST LIMIT 1
"""


def _head(xs: list[str], n: int = 10) -> str:
    """日志里列码:超 n 只截断时说破还剩几只(11-06 实证:「已到达等庭不挂 11 只」后面只列了 10 个码)."""
    return f"{xs[:n]}" + (f" …另 {len(xs) - n} 只" if len(xs) > n else "")


def _f(v: Any) -> float | None:
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def exright_params_for(
    conn: psycopg.Connection[Any], *, code: str, base_as_of: str, today: date
) -> dict[str, Any] | None:
    """一只票的除权折算参数(两条腿 · 纯读)· 无需折算 ⇒ None.

    返 {leg: 'factor'|'announcement', as_of, factor_ratio | cash_div+stk_div, why}。
    """
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            _SQL_FACTOR_PAIR, {"code": code, "base": base_as_of, "today": today.isoformat()}
        )
        row = cur.fetchone() or {}
    f_base, f_now = _f(row.get("f_base")), _f(row.get("f_now"))
    now_date = row.get("now_date")
    if f_base and f_now and abs(f_base - f_now) > 1e-9:
        ratio = f_base / f_now
        return {
            "leg": "factor",
            "as_of": now_date.isoformat() if now_date else today.isoformat(),
            "factor_ratio": ratio,
            "why": f"复权因子 {f_base:g}@≤{base_as_of} → {f_now:g}@{now_date} ×{ratio:.4f}",
        }
    # 公告腿:今天除权而日线未落(因子腿结构上看不见)· 锚日必须早于今天(同日已折过 / 已按新坐标定锚)
    if base_as_of >= today.isoformat() or (now_date is not None and now_date >= today):
        return None
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_EX_TODAY, {"code": code, "today_compact": today.strftime("%Y%m%d")})
        ex = cur.fetchone()
    if not ex:
        return None
    cash = _f(ex.get("cash_div_tax"))
    if cash is None:
        cash = _f(ex.get("cash_div"))
    stk = _f(ex.get("stk_div")) or 0.0
    cash = cash or 0.0
    if cash <= 0 and stk <= 0:
        return None
    return {
        "leg": "announcement",
        "as_of": today.isoformat(),
        "cash_div": cash,
        "stk_div": stk,
        "why": f"今日除权(公告 · 现金 {cash:g}/股 · 送转 {stk:g}/股)",
    }


def reconcile_key_stock_exright(
    conn: psycopg.Connection[Any], *, today: date | None = None, dry_run: bool = False
) -> dict[str, Any]:
    """扫全部 active 方向的 key_stocks,除权的按参数折算四价并回写(FOR UPDATE · 幂等).

    返 {rescaled: [人可读行], transforms: {code: 公告腿参数}(供同一次运行折算昨收),
        skipped: [序关失败 / 读失败], n_checked};`dry_run=True` 只算不写。
    """
    today = today or today_cn()
    rescaled: list[str] = []
    skipped: list[str] = []
    transforms: dict[str, dict[str, float]] = {}
    n_checked = 0
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_DIRECTIONS_FOR_UPDATE)
        rows = [dict(r) for r in cur.fetchall()]
    for r in rows:
        dk = str(r.get("direction_key") or "")
        ks = r.get("key_stocks") or []
        if not isinstance(ks, list):
            continue
        new_ks: list[Any] = []
        dirty = False
        for item in ks:
            if not isinstance(item, dict) or not str(item.get("code") or "").strip():
                new_ks.append(item)
                continue
            code = str(item["code"]).strip()
            base = item.get(EXRIGHT_AS_OF_KEY) or item.get("anchor_as_of")
            if not isinstance(base, str) or len(base) < 10:
                new_ks.append(item)
                continue
            n_checked += 1
            try:
                params = exright_params_for(conn, code=code, base_as_of=base[:10], today=today)
            except Exception as e:  # noqa: BLE001 · 读失败 ⇒ 这只不折(不猜),但不许静默
                logger.warning(
                    f"exright · {dk}/{code} 除权参数读失败(本晨不折)· "
                    f"{type(e).__name__}: {e!s:.100}"
                )
                skipped.append(f"{dk}/{code} 读失败 {type(e).__name__}")
                new_ks.append(item)
                continue
            if params is None:
                new_ks.append(item)
                continue
            try:
                new_item, changed = exright_rescale_key_stock(
                    item,
                    as_of=str(params["as_of"]),
                    cash_div=float(params.get("cash_div") or 0.0),
                    stk_div=float(params.get("stk_div") or 0.0),
                    factor_ratio=float(params.get("factor_ratio") or 1.0),
                    why=str(params["why"]),
                )
                if changed:
                    _assert_price_ordering(new_item, code=code, direction_key=dk)
            except ValueError as e:
                skipped.append(f"{dk}/{code} 折算后序关失败 · {e!s:.120}")
                logger.warning(f"exright · {dk}/{code} 折算跳过 · {e!s:.160}")
                new_ks.append(item)
                continue
            if not changed:
                new_ks.append(item)
                continue
            new_ks.append(new_item)
            dirty = True
            rescaled.append(
                f"{code} {dk} · {params['why']} · "
                + " / ".join(f"{k.split('_')[0]} {o:g}→{n:g}" for k, (o, n) in changed.items())
            )
            if params["leg"] == "announcement":
                transforms[code] = {
                    "cash_div": float(params["cash_div"]),
                    "stk_div": float(params["stk_div"]),
                }
        if dirty and not dry_run:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE active_directions SET key_stocks = %(ks)s, updated_at = NOW() "
                    "WHERE direction_key = %(k)s",
                    {"ks": Jsonb(new_ks), "k": dk},
                )
    if rescaled or skipped:
        logger.warning(
            f"exright_reconcile · 折算 {len(rescaled)} 只{'(dry-run 未写)' if dry_run else ''} "
            f"{rescaled[:6]} · 跳过 {len(skipped)} {skipped[:4]}"
        )
    return {
        "rescaled": rescaled,
        "transforms": transforms,
        "skipped": skipped,
        "n_checked": n_checked,
        "dry_run": dry_run,
    }


def apply_exright_to_prev_close(
    prev_close: dict[str, float], transforms: dict[str, dict[str, float]]
) -> dict[str, float]:
    """今晨按公告腿折过四价的票,昨收也要换到同一坐标系再比「已到达」(纯函数).

    否则 10 送 10 那天:四价折半、昨收还是旧坐标 ⇒ 昨收 ≥ 触发价恒真 ⇒ 全部误判「已到达等庭」。
    """
    out = dict(prev_close)
    for code, t in transforms.items():
        c = out.get(code)
        if c is None:
            continue
        cash = float(t.get("cash_div") or 0.0)
        stk = float(t.get("stk_div") or 0.0)
        out[code] = round((float(c) - cash) / (1.0 + stk), 4)
    return out


def court_vetoed_codes(conn: psycopg.Connection[Any]) -> set[str]:
    """近 5 个交易日庭已否的 code(reject / dispose)· 读失败返空集并 warning(少一道过滤,不阻断)."""
    try:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(_SQL_COURT_VETOED)
            return {str(r["code"]) for r in cur.fetchall() if r.get("code")}
    except Exception as e:  # noqa: BLE001
        logger.warning(
            f"ignition_watch · 庭否决集读取失败(本晚不过滤)· {type(e).__name__}: {e!s:.100}"
        )
        return set()


def partition_watch_legs(
    legs_by_code: dict[str, dict[str, Any]],
    *,
    vetoed: set[str],
    prev_close: dict[str, float],
) -> tuple[dict[str, dict[str, Any]], list[str], list[str]]:
    """两条纪律的纯函数(DEC-228 ②)· 返 (要挂的, 庭已否的, 已到达等庭的).

    - 庭已否(近 5 个交易日 reject / dispose)⇒ 不挂(优先于「已到达」计入,一码只报一类)
    - 昨收 ≥ 触发价 ⇒ 不挂、不抬价、不重挂同价 —— 记「已到达」,由
      `query_pending_rulings.ignition_reached_await_court` 端上庭(庭写票卡判断栏 · 不裁买入 · DEC-338);昨收缺 ⇒ 判不出 ⇒ 照挂(不猜)
    """
    kept: dict[str, dict[str, Any]] = {}
    out_vetoed: list[str] = []
    out_reached: list[str] = []
    for code in sorted(legs_by_code):
        leg = legs_by_code[code]
        if code in vetoed:
            out_vetoed.append(code)
            continue
        close = prev_close.get(code)
        try:
            val = float(leg["value"])
        except (TypeError, ValueError, KeyError):
            kept[code] = leg
            continue
        if close is not None and float(close) >= val:
            out_reached.append(code)
            continue
        kept[code] = leg
    return kept, out_vetoed, out_reached


def collect_watch_legs(
    rows: list[dict[str, Any]], *, blocked_codes: set[str] | None = None
) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """方向行 → `{code: leg}` + 冲突说明(纯函数 · 单测可钉)。

    同一只票出现在多条方向上且确认位不同 ⇒ **取最低价**(最早被推上庭)并记一条冲突说明。
    `blocked_codes` = 所属市场线派发确认的票(DEC-313 · 按线判,不按方向级段位整条不挂)。
    """
    best: dict[str, dict[str, Any]] = {}
    seen: dict[str, list[tuple[str, float]]] = {}
    for r in rows:
        dk = str(r.get("direction_key") or "")
        # DEC-313:派发确认的线上的票不挂向上买入观察腿(原 W1-19 按方向级段位整条不挂 · 方向是研究单位)
        for leg in ignition_watch_legs(r.get("key_stocks"), blocked_codes=blocked_codes):
            code = str(leg["code"])
            val = float(leg["value"])
            seen.setdefault(code, []).append((dk, val))
            cur = best.get(code)
            if cur is None or val < float(cur["value"]):
                best[code] = leg
    conflicts = [
        f"{code}:" + " / ".join(f"{d}@{v:g}" for d, v in sorted(vs, key=lambda x: x[1]))
        for code, vs in seen.items()
        if len({round(v, 4) for _, v in vs}) > 1
    ]
    return best, conflicts


def unaccounted_codes(
    rows: list[dict[str, Any]], *, armed: set[str], excused: set[str]
) -> list[str]:
    """有确认价的要点票 − 库里真有 above·buy 腿在挂 / 已响的 − 有名目不挂的(让位 / 派发确认 / 庭已否 / 已到达)(纯函数 · 审计 F11)."""
    wanted = {str(leg["code"]) for r in rows for leg in ignition_watch_legs(r.get("key_stocks"))}
    return sorted(wanted - armed - excused)


# rule:direction.relation
def run_ignition_watch_materialize(conn: psycopg.Connection[Any]) -> dict[str, Any]:
    """物化观察腿(幂等 · 每晚重扫)· 返如实清单(**空也如实报,不静默**)。"""
    # 🔴 `#575`:挂腿之前先把除权的四价折到今日坐标(否则整晚的腿都在旧坐标里等价)
    try:
        exright = reconcile_key_stock_exright(conn)
    except Exception as e:  # noqa: BLE001 · 对账失败不阻塞挂腿,但回执与日志必须看得见
        logger.warning(
            f"ignition_watch · 除权对账整体失败(按库内四价挂腿)· {type(e).__name__}: {e!s:.120}"
        )
        exright = {
            "rescaled": [],
            "transforms": {},
            "skipped": [f"整体失败 {type(e).__name__}"],
            "n_checked": 0,
        }
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_DIRECTIONS)
        rows = [dict(r) for r in cur.fetchall()]
        # 分母:有 key_stock 但**缺确认位**的那几只 —— 它们不产腿是对的,但必须看得见
        cur.execute(
            "SELECT count(*) n FROM active_directions, "
            "jsonb_array_elements(COALESCE(key_stocks,'[]'::jsonb)) ks "
            "WHERE status='active' AND COALESCE(ks->>'code','') <> '' "
            "  AND COALESCE(ks->>'breakout_confirm_price','') = ''"
        )
        r0 = cur.fetchone()
        no_confirm = int(r0["n"]) if r0 else 0

    # 🔴 DEC-313(2026-10-29):所属市场线派发确认的票不挂(DEC-312 线状态 · 同夜闸 / 预裁一把尺);
    #    原按方向级段位整条不挂 —— 10-29 现查 6 个停放方向的「派发」停在 09-23 / 09-25、依据 0 条
    blocked: set[str] = set()
    try:
        from src.core.time_utils import today_cn
        from src.fetch.direction_phase_leg_guard import load_split_states

        _codes = {
            str(ks.get("code"))
            for r in rows
            for ks in (r.get("key_stocks") or [])
            if isinstance(ks, dict) and ks.get("code")
        }
        # 保存点:线状态一连十几条 SQL,任一条报错不许把整个物化事务带进 aborted(后面的昨收 / 武装照跑)
        with conn.transaction(), conn.cursor(row_factory=dict_row) as cur:
            _rows, _q, _states = load_split_states(cur, today_cn(), _codes)
        for _members, _why, _cid in (_states.get("distribute") or {}).values():
            blocked |= set(_members) & _codes
    except Exception as e:  # noqa: BLE001 · 读不到线状态 ⇒ 照挂(观察腿是 advisory · 买入仍过写口 / 快核的线状态底线)并留痕
        logger.warning(
            f"ignition_watch · 线状态读取失败(派发确认的线不剔除)· {type(e).__name__}: {e!s:.120}"
        )
    legs_by_code, conflicts = collect_watch_legs(rows, blocked_codes=blocked)

    vetoed = court_vetoed_codes(conn)
    prev_close: dict[str, float] = {}
    if legs_by_code:
        try:
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(_SQL_PREV_CLOSE, {"codes": sorted(legs_by_code)})
                prev_close = {
                    str(r["code"]): float(r["close"])
                    for r in cur.fetchall()
                    if r.get("close") is not None
                }
        except Exception as e:  # noqa: BLE001 · 昨收读不到 ⇒ 判不出到达 ⇒ 照挂(不猜)
            logger.warning(
                f"ignition_watch · 昨收读取失败(不判到达)· {type(e).__name__}: {e!s:.100}"
            )
    # `#575`:今晨按公告腿折过四价的票,昨收换到同一坐标系再比(送转日不然全判「已到达」)
    prev_close = apply_exright_to_prev_close(prev_close, exright.get("transforms") or {})
    legs_by_code, court_vetoed, reached = partition_watch_legs(
        legs_by_code, vetoed=vetoed, prev_close=prev_close
    )
    if court_vetoed or reached:
        logger.info(
            f"ignition_watch_materialize · 庭已否不挂 {len(court_vetoed)} 只 {_head(court_vetoed)} · "
            f"已到达等庭不挂 {len(reached)} 只 {_head(reached)}(DEC-228 ②)"
        )

    # 🔴 **他方已武装同标同向 ⇒ 本 job 让位,绝不再挂一条**(DEC-211 A-1「载体唯一」)。
    #    首版没有这一道,当场在生产上造出 3 只票各两条 `above|buy` advisory 腿
    #    (`research_court` 手动挂过的那几只)—— 而 `replace_for_armer` 只看自己的行,
    #    结构上看不见别人已经挂了。**同标同向多腿的代价不是「多几行」**:
    #    哨兵按 playbook 批量转 armed 时会撞 `uq_trigger_ledger_armed_identity`,
    #    一条冲突整条事务回滚(`pending_rulings.orphan_leg` 的 `why` 段写的正是这个)。
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT DISTINCT code FROM trigger_ledger "
            "WHERE status = 'armed' AND trigger_type = 'above' AND arm_side = 'buy' "
            "  AND armed_by <> %s",
            (ARMED_BY,),
        )
        others = {str(r["code"]) for r in cur.fetchall()}
        # 本 job 自己当前挂着的(要么刷新,要么因让位而退役 —— 不能只是不管它)
        cur.execute(
            "SELECT DISTINCT code FROM trigger_ledger WHERE armed_by = %s AND status = 'armed'",
            (ARMED_BY,),
        )
        mine = {str(r["code"]) for r in cur.fetchall()}
    yielded = sorted(set(legs_by_code) & others)
    for code in yielded:
        legs_by_code.pop(code, None)
    # 🔴 **报真数不报循环次数**:首版 `armed` 数的是 for 循环跑了几次,于是键名写错、
    #    一条都没挂进去的那一版照样报「挂腿 52 只」。`replace_for_armer` 返的 `armed`
    #    才是真进库的条数;差额 = **他方已武装同标同向**(DEC-211 A-1 载体唯一,
    #    唯一键 `uq_trigger_ledger_armed_identity` 挡住重复)⇒ 那是**已覆盖**不是失败。
    armed = 0
    retired_codes = 0
    # 自己挂着但今晚不该再挂的(让位给他方 / 方向图撤了这只票)⇒ 传空组令其退役,
    # 不留幽灵腿(`replace_for_armer` 空组 = 整组 replaced)
    for code in sorted(mine - set(legs_by_code)):
        tl_db.replace_for_armer(conn, code=code, armed_by=ARMED_BY, triggers=[])
        retired_codes += 1
    for code, leg in sorted(legs_by_code.items()):
        _r = tl_db.replace_for_armer(
            conn,
            code=code,
            armed_by=ARMED_BY,
            triggers=[
                {
                    # 🔴 键名是 `type` **不是** `trigger_type` —— `replace_for_armer` 读的是
                    #    `trig.get("type")`,写成 `trigger_type` 会让它**静默什么都不挂**:
                    #    首版就是这么写的,job 报「挂腿 52 只」而库里 **0 行**、不抛任何异常
                    #    (`active_directions.ignition_watch_legs` 的返回用的是 `trigger_type`,
                    #     那是给 LLM 看的 `manage_trigger` 入参名,两套键名长得几乎一样)。
                    "type": "above",
                    "value": leg["value"],
                    # 🔴 硬编码 advisory · 不接受入参覆盖(见模块 docstring 纪律 1)
                    "tier": "advisory",
                    "action_on_fire": IGNITION_WATCH_ACTION,
                }
            ],
        )
        armed += int(_r.get("armed") or 0)
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE trigger_ledger SET tier = 'advisory' "
            "WHERE armed_by = %s AND status = 'armed' AND tier <> 'advisory'",
            (ARMED_BY,),
        )
    # 🔴 审计 F11(2026-11-05):自报「有确认价、该挂没挂、又不在任何例外里」的票 —— ISSUE-0825F 的回归判据原是一条
    #    手抄本 job 例外的 SQL,四次漏抄后假报回归(10-11 物化时点 · 10-15 庭已否 / 已到达 · 11-01 周末窗 ·
    #    11-04 DEC-313 派发确认不挂)⇒ 判据改读本 job 自报(例外只在这里写一次)· 非空 = 真回归 ⇒ ERROR 进 errors.db
    # 「挂上」读库里的实况(任一方在挂 / 已响的 above·buy 腿),不读本班意图 —— 0825F 的原始病根正是
    # `replace_for_armer` 静默一条没挂(合入评审 MED · 2026-11-05)
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT DISTINCT code FROM trigger_ledger WHERE trigger_type = 'above' AND arm_side = 'buy' "
            "AND status IN ('armed', 'fired') AND code = ANY(%s)",
            (sorted(legs_by_code),),
        )
        live = {str(r["code"]) for r in cur.fetchall()}
    unaccounted = unaccounted_codes(
        rows,
        armed=live,
        excused=set(yielded) | blocked | set(court_vetoed) | set(reached),
    )
    if unaccounted:
        logger.error(
            f"ignition_watch_materialize · 有确认价却没挂腿、也不在任何例外里 {len(unaccounted)} 只 "
            f"{_head(unaccounted)} ⇒ 疑似回归(ISSUE-0825F)"
        )
    out: dict[str, Any] = {
        "unaccounted": unaccounted,
        "directions": len(rows),
        "candidates": len(legs_by_code),
        "armed_rows": armed,
        # 他方(如 `research_court` 手动)已挂同标同向 ⇒ 本 job **让位**,那是**已覆盖**不是失败
        "yielded_to_other": len(yielded),
        "retired_codes": retired_codes,
        "no_confirm_price": no_confirm,
        "conflicts": conflicts[:10],
        "line_distribute_blocked": sorted(
            blocked
        ),  # DEC-313 · 所属线派发确认、本夜不挂的票(如实报)
        "conflicts_n": len(conflicts),
        # W1-8 · DEC-228 ②:两类不挂的如实报(空也报)
        "court_vetoed": court_vetoed,
        "reached_await_court": reached,
        # `#575`:除权折算行(空也报 · 折过的票当天的腿已在新坐标)
        "exright_rescaled": exright.get("rescaled") or [],
        "exright_skipped": exright.get("skipped") or [],
    }
    logger.info(
        f"ignition_watch_materialize · 方向 {len(rows)} · 候选 {len(legs_by_code)} 只 · "
        f"真挂 {armed} 行 · 让位他方 {len(yielded)} 只 · 退役自己 {retired_codes} 只 · "
        f"缺确认位 {no_confirm} 只(不产腿是对的)· 多方向价冲突 {len(conflicts)} · "
        f"庭已否不挂 {len(court_vetoed)} · 已到达等庭不挂 {len(reached)} · "
        f"除权折算 {len(out['exright_rescaled'])} 只"
    )
    return out


@scheduled_job(
    trigger="cron",
    operation="ignition_watch_materialize",
    trading_day_only=True,
    hour="6",
    minute="30",
    day_of_week="mon-fri",
)
def job_ignition_watch_materialize() -> dict[str, Any]:
    """每交易日**早 06:30** · 方向图观察腿物化(0 LLM)。

    🔴 **时点是这个 job 唯一容易搞错的地方,首版就错了一次(2026-09-08 ·用户追问
    「以后 Cowork 那边会自动挂吗」时现查抓到)**:

    首版排 **23:50**,理由写的是「必须晚于研判场(20:30)与裁决庭」。听起来对,而**现查全错**——
    `active_directions.updated_at` 实测落在**北京 00:24 ~ 03:36**(夜链跑完的凌晨),
    也就是**次日凌晨**。⇒ 23:50 那一班跑在当晚写入**之前**,拿到的永远是**上一轮**的方向图;
    凌晨 03:36 写下的新点火位要等到当天 23:50 才挂上腿,
    **而那一整个交易日(09:30~15:00)那些票是没有腿的** —— 正好错过它们最可能点火的时段。

    ⇒ 改 **06:30**:晚于夜链写入(实测最迟 03:36 · `night_chain_status` 08:50 也按「此时已完成」核),
    早于哨兵第一槽(`TASKS.md` 现查 · 卡一执行封装读得到)与 09:26 竞价扳机。

    ⚠️ **`trading_day_only=True` 不是漏洞**:周日正研写的方向图在周一凌晨落库,
    周一 06:30 这一班照样吃得到(周一是交易日)。
    """
    with db_session() as conn:
        return run_ignition_watch_materialize(conn)


if __name__ == "__main__":  # pragma: no cover
    # 手工干跑(只算不写):uv run python -m src.fetch.ignition_watch_materialize [--today YYYY-MM-DD]
    import argparse
    import json as _json

    ap = argparse.ArgumentParser(description="#575 除权折算干跑(只算不写)")
    ap.add_argument("--today", default=None, help="模拟的「今天」(ISO)· 缺省北京今日")
    ns = ap.parse_args()
    _today = date.fromisoformat(ns.today) if ns.today else None
    with db_session() as _conn:
        _res = reconcile_key_stock_exright(_conn, today=_today, dry_run=True)
        _conn.rollback()
    print(_json.dumps(_res, ensure_ascii=False, indent=1, default=str))
