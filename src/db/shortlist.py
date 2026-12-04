"""F0 入围名单落库(`shortlist_daily` · 0139 · 阶段 2 线B 首项 · 2026-08-16)

## 这张表存在的理由(一句话)

`build_shortlist()` 每晚 20:08 算出夜链裁决段(机会法庭)的排序面 —— 包含 `p` / 赔率 / EV /
**机械目标权重 `size_hint`** —— 然后**只把它渲染成一个 markdown 文本表**。
PG 里没有任何结构化副本。

⇒ 后果不是「`record_decision` 没接线」(那是 `pending_work#118` 的原描述),
   而是 **任何下游想用这些数,都只能去正则解析 markdown**。
   2026-08-16 做病因量化时正是这么做的 —— 那次解析本身就是这张表该存在的证据。

⇒ 连带后果:`quality_tier` 里 25 个 `shortlist.*` 字段声明了 `consumers`,
   却**没有物理载体**可供 `gen_system_map` 契约校验(线B 第二项)对账。

## 幂等语义

同一 `trade_date` 重跑 build ⇒ 整日覆盖(先 DELETE 当日再批量 INSERT)。
**不做逐行 upsert** —— 重跑时上游名单本身会变(源命中变、档案门变、一票多轨变),
逐行 upsert 会把上一次的残行留在表里,而那些行**看不出是残的**。整日覆盖没有这个失败模式。

## 唯一键含 NULL 的处理

`track` 可以是 NULL(判不出轨 —— 无档案 / 档案没写 affinity ⇒ 如实报,不猜)。
PG 默认 `NULL <> NULL` ⇒ 唯一索引拦不住无轨行重复,故 0139 用 PG15+ 的
`UNIQUE ... NULLS NOT DISTINCT`。整日覆盖已经让这一条基本用不上,留着是第二道。

⚠️ 铁律 26 对偶条款:本模块**双端消费** —— `evidence_pack_render` 走 pool(dict_row)、
   `record_decision` 走 `psycopg.connect`(tuple)。⇒ 读函数一律在 **cursor 级**
   指定 `row_factory=dict_row` 收口,不依赖连接侧的 row factory。

⚠️ 0139 配套 · 重大变更需用户当场拍板 · 不允许凭感觉删除
详见 docs/decisions/DEC-185-size-hint-on-decision-row-2026-08-16.md
"""

from __future__ import annotations

from datetime import date as date_type
from typing import Any

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Json

from src.core.const_probe import probe_value
from src.core.logging import get_logger

logger = get_logger("db")


def _dumps(obj: Any) -> str:
    """JSONB 列序列化:日期 / 时刻落 ISO 串(JSONB 只存得下串)· 2026-10-14 催化行带 date 让整张 F0 表落库失败."""
    import json

    return json.dumps(
        obj,
        ensure_ascii=False,
        default=lambda v: v.isoformat() if hasattr(v, "isoformat") else str(v),
    )


#: 落库列序 —— 与 `build_shortlist()` 返回的 row dict 键一一对应(契约校验的锚)
COLUMNS: tuple[str, ...] = (
    "trade_date",
    "code",
    "name",
    "sources",
    "gate",
    "industry",
    "industry_basis",
    "same_industry_pct",
    # 🔴 DEC-203(2026-08-29)· `track` / `track_affinity` / `multi_track` / `rank_in_track`
    #    **已从写入面移除**:轨是「这一笔」的属性,F0 在庭判断之前填不出来。
    #    四列的 DROP 在 0178(必须等 Cowork 重启 · 铁律 35 contract 段),不是「标退役」。
    "p",
    "p_basis",
    "odds_win",
    "odds_loss",
    "odds_basis",
    "anchor_premium_pct",
    "d",
    "ev",
    "ev_raw",
    "score",
    "is_holding",
    "size_hint",
    "sizing_basis",
    "sizing_reason",
    "sizing_binding",
    # ⭐ 0201 / AUDIT-2026-08-31 A-06 · **独立仓位**(建议侧的那个数)——
    #   `size_hint` 是「今天装得下多少」(组合注记),`solo_size` 是「该买多大」(建议侧)。
    #   庭抄的是后者;0139 下偏闸的对照锚也换成了后者。
    "solo_size",
    "solo_binding",
    # ⭐ 0141 / DEC-193 P3 · **决定仓位的分母必须落库** —— 此前它只是局部变量,
    #    「这只票为什么是这个仓位」事后答不出(真跑估算时因此读出错的数)。
    "atr20_pct",
    "stop_distance_pct",
    "ev_flip_on_realized_odds",  # DEC-198 起停写恒 NULL(列保留 · 历史行可读)
    # ⭐ 0161 / DEC-198(2026-08-21)· RR 四件(RR 闸随 DEC-218 D7 退役后只印卡面):rr 与 target_ref **必须建列**
    #   (目标价来自方向地图/档案锚快照,不在本表其他列里,不存就真的算不回来);
    #   entry_ref = 当日收盘(RR 复算的第三价);rr_basis = 目标价溯源。
    #   ⚠️ **`breakeven_p` 刻意不建列**:p* = 1/(1+rr) 纯派生,可精确复算(建列=复制数字会漂)。
    "rr",
    "rr_basis",
    "entry_ref",
    # ⭐ 0202 / DEC-208 ① · **现价从哪来**(pack/quotes/none)—— 解耦后包缺位会回落
    #   `daily_quotes`,而「有七段深页」与「只有几何」对庭是两种票,不能在库里长得一样。
    "px_basis",
    "target_ref",
    # ⭐ 0177 / DEC-203 三档窗口带(F0 不赋轨 · 三档全摆)
    #   `bands` 是**全量**;`rr/size_hint/stop_distance_pct/sizing_*` 那几个扁平列
    #   = **窗口上限那一档**的读数(派生几何事实,不是「该按这个窗口买」的主张)。
    "t_max_td",
    "t_max_state",
    "bands",
    "friction_share_pct",
    "realize_clues",
    # ⭐ 0177 · 在途下注承诺(**回填自 decisions,不是 F0 判断** · 见 0177 列注释)
    "realize_window_td",
    "realize_basis",
    "realize_deadline",
    # 🔴 旧概率/EV 列(p/p_basis/odds_win/odds_loss/odds_basis/ev/ev_raw/
    #   ev_flip_on_realized_odds)自 DEC-198 起**停写(落 NULL)**,列保留 = 历史行可读
    #   (expand-only · 删列走 expand/contract 另批)。判据是「能不能从已存的列复算」。
)

_INSERT_SQL = f"""
INSERT INTO shortlist_daily ({", ".join(COLUMNS)})
VALUES ({", ".join(f"%({c})s" for c in COLUMNS)})
"""


def _probe_same_industry(v: Any) -> Any:
    """ISSUE-0817C 轨2:`industry.SAME_INDUSTRY_CAP` 刻意为 None(不夹取),注册表要看的是同业占比分布**长出来没有**
    —— 落库那一刻记一笔,值原样透传(不改写)."""
    try:
        if v is not None:
            probe_value("industry.SAME_INDUSTRY_CAP", value=round(float(v) * 100.0, 3))
    except (TypeError, ValueError):
        pass
    return v


def _flatten(row: dict[str, Any], trade_date: date_type) -> dict[str, Any]:
    """`build_shortlist()` 的 row dict → 落库行.

    只做两件事:拆 `odds` 元组为两列、把 `sources` 集合展平成串。
    **其余字段原样落** —— 落库不是重新加工的机会,加工会让表与卡面对不上。
    """
    src = row.get("sources")
    if isinstance(src, (set, frozenset, list, tuple)):
        src = "+".join(sorted(str(s) for s in src))
    return {
        "trade_date": trade_date,
        "code": str(row.get("code")),
        "name": row.get("name"),
        "sources": src,
        "gate": row.get("gate"),
        "industry": row.get("industry"),
        "industry_basis": row.get("industry_basis"),
        "same_industry_pct": _probe_same_industry(row.get("same_industry_pct")),
        # DEC-198:旧概率/EV 列停写落 NULL(row dict 已不产这些键 · .get 天然返 None)
        "p": row.get("p"),
        "p_basis": row.get("p_basis"),
        "odds_win": None,
        "odds_loss": None,
        "odds_basis": row.get("odds_basis"),
        "anchor_premium_pct": row.get("anchor_premium_pct"),
        "d": row.get("d"),
        "ev": row.get("ev"),
        "ev_raw": row.get("ev_raw"),
        "score": row.get("score"),
        "is_holding": bool(row.get("is_holding")),
        "size_hint": row.get("size_hint"),
        "sizing_basis": row.get("sizing_basis"),
        "sizing_reason": row.get("sizing_reason"),
        "sizing_binding": row.get("sizing_binding"),
        "solo_size": row.get("solo_size"),
        "solo_binding": row.get("solo_binding"),
        "atr20_pct": row.get("atr20_pct"),
        "stop_distance_pct": row.get("stop_distance_pct"),
        "ev_flip_on_realized_odds": row.get("ev_flip_on_realized_odds"),
        # ⭐ DEC-198 · RR 四件(只印卡面 · RR 闸已随 DEC-218 D7 退役)
        "rr": row.get("rr"),
        "rr_basis": row.get("rr_basis"),
        "entry_ref": row.get("entry_ref"),
        "px_basis": row.get("px_basis"),  # 0202/DEC-208 ① · 降级可见
        "target_ref": row.get("target_ref"),
        # ⭐ DEC-203 三档窗口带 + 线索 + 在途承诺(dict/JSONB 走 Json 包装,不靠隐式适配)
        "t_max_td": row.get("t_max_td"),
        "t_max_state": row.get("t_max_state"),
        "bands": Json(row.get("bands"), dumps=_dumps) if row.get("bands") is not None else None,
        "friction_share_pct": row.get("friction_share_pct"),
        "realize_clues": (
            Json(row.get("realize_clues"), dumps=_dumps)
            if row.get("realize_clues") is not None
            else None
        ),
        "realize_window_td": row.get("realize_window_td"),
        "realize_basis": row.get("realize_basis"),
        "realize_deadline": row.get("realize_deadline"),
    }


def persist_shortlist(
    conn: psycopg.Connection[Any] | Any,
    trade_date: date_type,
    rows: list[dict[str, Any]],
) -> int:
    """整日覆盖写 F0 入围表 · 返回落库行数.

    `conn` 允许是 Connection 或 Cursor(`render_pack_file` 手上是 cursor · 与
    `build_shortlist` 同款转手),两者都有 `.execute` / `.executemany`。
    """
    cur: Any = conn.cursor() if hasattr(conn, "cursor") else conn
    # 🔴 v6-C(2026-08-27 主持裁定 · A 组实测 bug):DELETE 剔除 `sources='mechanical'` 行 ——
    #   那是 A 组通道②机械发现面提名(拍板 #11 · 每晚 20:07 job 幂等自管),渲染整日覆盖
    #   会把它清零。分工:渲染只管通道①行,mechanical 行生命周期完全归 A 的 job。
    cur.execute(
        "DELETE FROM shortlist_daily WHERE trade_date = %s AND sources IS DISTINCT FROM 'mechanical'",
        (trade_date,),
    )
    if not rows:
        return 0
    # 🔴 **同一条分工必须在 INSERT 侧也执行**(2026-08-29 · DEC-203 第 2 步现查抓到)
    #
    # 病:上面的 DELETE 保住了 mechanical 行,而 INSERT 侧**没有对应的排除** ⇒ 主表若命中
    # 同一只票,`uq_shortlist_daily_key (trade_date, code)` 当场 `UniqueViolation`,
    # 而 `persist_shortlist` 是**整批 executemany** ⇒ **一只票的冲突让当天整张 F0 表落不了库**。
    #
    # 为什么以前没炸:那个唯一索引是 2026-08-29 第 1 步才建的(建之前一票多行是允许的),
    # ⇒ 这是**新索引与旧写入路径之间的一个潜伏冲突**,不是老 bug。
    # 真核 @2026-08-28:mechanical 8 只,与主表交集 **1 只(002179)** —— 交集不为空是常态,
    # 只是那天渲染跑在机械 job 之前所以没撞上。**靠时序躲开的不是安全,是运气。**
    #
    # 处置 = 按已写明的分工:该 code 归 mechanical 那一侧,主表版本**跳过并报数**
    # (no silent drop —— 静默跳过会让「表里少一只票」变成查不出来的事)。
    cur.execute(
        "SELECT code FROM shortlist_daily  WHERE trade_date = %s AND sources = 'mechanical'",
        (trade_date,),
    )
    _fetched = cur.fetchall()
    owned_by_mech = {str(r["code"] if isinstance(r, dict) else r[0]) for r in _fetched}
    keep = [r for r in rows if str(r.get("code")) not in owned_by_mech]
    skipped = [str(r.get("code")) for r in rows if str(r.get("code")) in owned_by_mech]
    if skipped:
        logger.warning(
            f"persist_shortlist · {trade_date} 跳过 {len(skipped)} 只已归机械发现面的票 "
            f"{sorted(skipped)} —— 该 code 的行由 20:07 机械 job 幂等自管(v6-C 分工),"
            "渲染侧不覆盖。⚠️ 它们仍在证据包 markdown 表里,只是 `shortlist_daily` 用机械那一版。"
        )
    if not keep:
        return 0
    payload = [_flatten(r, trade_date) for r in keep]
    cur.executemany(_INSERT_SQL, payload)
    return len(payload)


_SIZE_HINT_SQL = """
SELECT size_hint, sizing_basis, sizing_binding, sizing_reason,
       solo_size, solo_binding,
       bands, t_max_td, t_max_state
FROM shortlist_daily
WHERE trade_date = %(d)s AND code = %(code)s
LIMIT 1
"""


def fetch_size_hint(
    conn: psycopg.Connection[Any],
    trade_date: date_type,
    code: str,
    window_td: int | None,
) -> dict[str, Any] | None:
    """查当日该票**在给定兑现窗口那一档**的机械目标权重 · 查不到返 None(不猜、不回退别的日期).

    ## 🔴 DEC-203:入参从 `track` 换成 `window_td`

    旧签名按轨查,而**轨是 F0 填不出来的东西** —— F0 现在一票一行、
    几何按窗口带存在 `bands` 里(🔴 DEC-218 ⑦ 起只有一档 `bet` T1-10;历史行仍可能带
    `short|mid` 键,按庭填的窗口读不到那一档时如实回退)。裁决庭填的 `realize_window_td`
    决定读哪一档(现在恒为 `bet`),**那才是决定仓位的那个变量**。

    `window_td=None`(非买入类,或裁决没给窗口)/ 该档在行里不存在 ⇒ 退回扁平列
    (🔴 DEC-218 ⑦ 起 = 唯一档 `bet` 的读数;T_max 已随 RR 线停产,`t_max_td / t_max_state`
    列冻结 NULL),并把 `band='flat_fallback'` 一起返回,让「对照的是哪一档」可见。

    返回键固定含 `band`(`bet` / `flat_fallback`)⇒ 调用方能把它写进 advisory。

    ⚠️ cursor 级 `row_factory=dict_row` 收口(铁律 26 对偶条款):
       本函数的调用方 `record_decision` 走 `psycopg.connect` = tuple row factory。
    """
    from src.analytics.realization import band_of_window

    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SIZE_HINT_SQL, {"d": trade_date, "code": code})
        row = cur.fetchone()
    if not row:
        return None
    out = dict(row)
    bands = out.pop("bands", None) or {}
    band = band_of_window(window_td)
    cell = bands.get(band) if band else None
    if cell:
        # 该窗口那一档的真值覆盖扁平列(扁平列是短档,不一定是庭填的这一档)
        for k in (
            "size_hint",
            "sizing_basis",
            "sizing_binding",
            "sizing_reason",
            "solo_size",
            "solo_binding",
        ):
            out[k] = cell.get(k)
        out["band"] = band
        out["rr_at_band"] = cell.get("rr")
    else:
        # 🔴 窗口缺 / 该档无数据 ⇒ 如实标 `flat_fallback`,**不假装它就是庭要的那一档**
        out["band"] = "flat_fallback"
        out["rr_at_band"] = None
    return out
