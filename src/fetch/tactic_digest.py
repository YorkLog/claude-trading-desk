"""盘中读数进执行官例行(DEC-287 F-1 / D-3 · 2026-10-13 用户拍板)—— `#901` 战术事件摘要行 + `#902~#910` 读数指针行.

**全部已在算,只接不算**(零新调用):
- `#901` 摘要 = 成员表 `line_member_tick` 最新一拍(盯盘面 · W2a 写:每只票的线 · 角色 · 五个形态格 · `form_detail` 里战术事件引擎
  那一拍的整套读数 —— range_pos · 均价上方占比 · 低点以来上涨量 / 下跌量 · 维科夫两读数)+ `intraday_readings_5min` 最近两档
  (涨停池 Δ · 炸板率 · 簇家数 · 大单翻向 · 十档压力)· 🔴 W2b(DEC-338):原读战术事件摘要行(对象是夜里的清单 ∪ 梯队)。
- `#902~#910` = 指针:每张读数**在哪 / 用哪个读口取**(执行官要细看时去取 · 本行不复制数)。
- 竞价快照(L11 追加「`get_auction_snapshot` 进就绪包」)= `auction_snapshot_daily`(09:26 落库 · 与 MCP `get_auction_snapshot` 同一事实)。
- 🆕 例外一处:「盘中人气 · 东财」段(W2-5 · DEC-287 F-3)是**新增的现抓**(AKShare 东财人气榜 · DEC-230 单源例外只为人气榜开),
  与上一段同花顺名次并排;拥挤读数 · 只进仓位与止损 · 不定段;独立成段、失败互不拖累。

🔑 **字段名与 W1-A `discretion` 四样读数对齐**(`desk_act(op='directive', basis_kind='discretion')` 必带四样 · 每样一句):
`tape_absorb`(分时承接)· `big_order_dir`(大单方向)· `sector_strength`(板块强度)· `order_book`(十档)。
每票一行按这四个键印,执行官写裁量指令时可直接引用本行原文。

载体:三份就绪包(09:15 / 09:55 / 13:55 · `readiness_packs_job._battle_plan_block` 末尾)+ 作战台事件流每 15 分钟 PATROL
(`scripts/desk/desk_events.py` 在 PATROL 钟点追加 `READINGS` 行)。读失败如实印「缺 / 没读成」,不猜。
「宽基脉搏」段(`#948` · 2026-10-16)= `broad_pulse` 最近一拍摘要行原样(国家队七只旗舰 ETF 5 分钟量能倍数 · 沪深300 分时 ·
护盘读数滚动 · 七只上一份额日净申赎 · 上一交易日宽基事件)。
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from psycopg.rows import dict_row

from src.core.logging import get_logger
from src.core.time_utils import as_cn

logger = get_logger("fetch")

#: `#902~#910` 读数指针(编号沿用 10-13 下午场盘中数据缺口清单 G2~G10 · 每条 = 实时读口 + 执行官 spec 里在哪一步读)
#: 🔴 2026-10-14 订正:原 #902 指向 16:30 才落的表(盘中无)、#904 / #906 两条互相指错(#904 是概念宽度
#:    `get_theme_sentiment` / `get_sector_rotation`,#906 是问财涨跌停全池 `get_board_trade`,原写成人气榜 = 17:15 才有)、
#:    #908 指向快讯原文而缺口说的是按票编码流 `intraday_catalyst_feed`、#905 漏 A50 且基差是 16:10 日频 ⇒ 按缺口清单原文逐条改正
POINTERS: tuple[tuple[str, str, str], ...] = (
    (
        "#902",
        "DEC-026 大单 3 秒档(主动买 / 卖股数)",
        "MCP get_large_orders(主动买卖差 · 内外盘 · 盘中实时 · 与 get_large_order_tick 主动净额 / 读数表 big_net 三套口径不互证 · 主力方向只读 big_net)· spec A.4",
    ),
    (
        "#903",
        "S0 逐轮(八指数 · 板块前 5 · 涨速榜)",
        "MCP query_intraday(task_id='s0_readings_5min', limit=2) 比上一轮 · spec 巡检 ①",
    ),
    (
        "#904",
        "主线簇宽度(概念 / 二级行业实时涨跌家数 + 领涨)",
        "MCP get_theme_sentiment / get_sector_rotation(新股领涨不算)· spec A.4",
    ),
    (
        "#905",
        "期指分钟 + A50",
        "MCP get_futures_minute_quotes(IM / IF 近月 · 进行中 bar 量不可信)· get_global_futures_spot(keyword='A50')"
        "(取「A50期指当月连续」行 · 默认各品种连续合约一行)· spec A.4",
    ),
    (
        "#906",
        "问财涨跌停 / 炸板全池(封单额 · 首末封 · 开板次数 · 原因)",
        "MCP get_board_trade(新封票 limit_times=0 以 up_stat 为准)· spec §3 第 3 步",
    ),
    (
        "#907",
        "竞价撤单率",
        "就绪包「竞价快照」段 = auction_snapshot_daily.cancel_rate(09:26)· MCP get_auction_cancel_rate · spec §2.0",
    ),
    (
        "#908",
        "快讯按票编码流(tier · 关键词 · 硬利空剔除)",
        "MCP query_intraday(task_id='intraday_catalyst_feed', limit=1) 按持仓 ∪ 盯盘面的码过滤 · spec 巡检 ②",
    ),
    (
        "#909",
        "14:33 市场熔断(踩踏 L1/L2 · 护盘 A/B/C · 宽基 ETF 成交分位)",
        "表 market_fuse_daily(slot='intraday_1433' · adhoc_readonly_sql 现读 · 13:55 包早于它)· spec §4",
    ),
    (
        "#910",
        "15 分钟梯队封单比(2 板以上)",
        "MCP query_intraday(task_id='fetch_limit_up_15min', category='limit_up')· spec §3 第 3 步",
    ),
    (
        "#911",
        "筹码与资金意图卡(指令 basis_readings.intent 的底稿 · DEC-303 B1)",
        "MCP query_quick_review 的 money 段(强手成本带 · 买卖方 20 日 · 画像 · 一致看多形态)"
        "+ 本行四样读数里今天的大单与承接 · spec §1(买入必答)",
    ),
)

#: 成员表最新一拍(盯盘面 · W2a 写 · W0-SPEC §1.4)
_SQL_MEMBERS = """
SELECT m.tick_ts, m.code, m.line_key, m.role, m.surface_reason, m.form_reseal, m.form_absorb, m.form_weak_to_strong,
       m.form_breakout, m.form_tail, m.form_detail, s.name
  FROM line_member_tick m LEFT JOIN stocks s ON s.code = m.code
 WHERE m.trade_date = %s
   AND m.tick_ts = (SELECT max(tick_ts) FROM line_member_tick WHERE trade_date = %s)
 ORDER BY m.line_key NULLS LAST, m.code
"""
_SQL_READINGS = """
SELECT code, ts, mkt_limit_up_cnt, mkt_blowup_rate, dir_limit_cnt, big_net_5m, buy_sell_ratio,
       ask_pressure, bid_support, price, vwap, amt_30m, amt_prev_30m, lvl_day_high, lvl_prev_close
FROM (
  SELECT r.*, row_number() OVER (PARTITION BY code ORDER BY ts DESC) AS rn
  FROM intraday_readings_5min r WHERE trade_date = %s AND code = ANY(%s)
) t WHERE rn <= 2 ORDER BY code, ts DESC
"""
_SQL_AUCTION = """
SELECT code, gap_pct, amt_ratio, cancel_rate FROM auction_snapshot_daily
WHERE trade_date = %s AND code = ANY(%s)
"""


def _f(v: Any) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def big_order_dir(latest: Any, prev: Any) -> str:
    """大单方向(纯函数):最近一档 5 分钟大单净额的号 · 与上一档反号 ⇒ 「翻向」."""
    a, b = _f(latest), _f(prev)
    if a is None:
        return "缺"
    now = "流入" if a > 0 else ("流出" if a < 0 else "持平")
    if b is not None and a * b < 0:
        return f"{now}(翻向 · 上档{'流入' if b > 0 else '流出'})"
    return now


def tape_absorb(r: dict[str, Any]) -> str:
    """分时承接(纯函数):均价上方占比 · 低点以来上涨量 / 下跌量 · range_pos · 维科夫两读数."""
    share = _f(r.get("above_vwap_share"))
    up, dn = _f(r.get("up_vol_since_low")), _f(r.get("down_vol_since_low"))
    rp = _f(r.get("range_pos"))
    wy = r.get("wyckoff") or {}
    ratio = f"{up / dn:.2f}" if up is not None and dn is not None and dn != 0.0 else "—"
    wy_txt = (
        "/".join(
            lab
            for k, lab in (("effort_no_result", "放量不涨"), ("quiet_pullback", "缩量回踩"))
            if wy.get(k)
        )
        or "无"
    )
    return (
        f"均价上方 {f'{share:.0%}' if share is not None else '—'} · 低点以来涨量/跌量 {ratio}"
        f" · range_pos {f'{rp:.2f}' if rp is not None else '—'} · 维科夫 {wy_txt}"
    )


def order_book(row: dict[str, Any] | None) -> str:
    if not row:
        return "缺"
    return (
        f"买卖比 {row.get('buy_sell_ratio') if row.get('buy_sell_ratio') is not None else '—'}"
        f" · 卖压 {row.get('ask_pressure') if row.get('ask_pressure') is not None else '—'}"
        f" · 买撑 {row.get('bid_support') if row.get('bid_support') is not None else '—'}"
    )


def sector_strength(row: dict[str, Any] | None) -> str:
    if not row:
        return "缺"
    return f"簇内涨停 {row.get('dir_limit_cnt') if row.get('dir_limit_cnt') is not None else '—'}"


def fail_b_text(latest: dict[str, Any] | None) -> str:
    """DEC-289 P7-2 / W6 · 盘中失效 ⓑ(放量收均价下 / 长上影)一段 · 命中印标签与读数,判不了如实印(纯函数)."""
    if not latest:
        return ""
    from src.analytics.consensus import intraday_fail_b

    try:
        r = intraday_fail_b({**latest, "code": latest.get("code")})
    except Exception:  # noqa: BLE001 · 读数段不许打塌整行
        return " · 失效ⓑ:没读成"
    if r is None:
        return " · 失效ⓑ:判不了(读数缺 · 开盘头 30 分钟无可比量)"
    return f" · 失效ⓑ:{'🔴 ' if r['hit'] else ''}{r['label']}({r['why']})"


_ROLE_TAG = {"leader": "龙头", "front": "前排", "core": "中军", "follower": "补涨"}
_FORM_CN = {
    "form_reseal": "回封",
    "form_absorb": "承接",
    "form_weak_to_strong": "弱转强",
    "form_breakout": "突破",
    "form_tail": "尾盘",
}


def member_tag(row: dict[str, Any]) -> str:
    """一只票在盯盘面里是谁(纯函数):持仓 · 点名 · 线内角色."""
    if row.get("surface_reason") == "holding":
        return "持"
    if row.get("surface_reason") == "named":
        return "点名"
    return _ROLE_TAG.get(str(row.get("role") or ""), "线成员")


def forms_text(row: dict[str, Any]) -> str:
    """五个形态格里成立的几样(纯函数 · 判不出的单列)."""
    yes = [cn for k, cn in _FORM_CN.items() if row.get(k) == "yes"]
    unk = [cn for k, cn in _FORM_CN.items() if row.get(k) in (None, "unknown")]
    return ("形态 " + "/".join(yes) if yes else "形态 无") + (
        f"(判不出 {'/'.join(unk)})" if unk else ""
    )


def _surface_rank(row: dict[str, Any]) -> tuple[int, str, str]:
    """盯盘面排序键(纯函数 · W2b 回修 3):持仓最前 → 点名 → 其余按线 · 码."""
    sr = row.get("surface_reason")
    return (
        0 if sr == "holding" else 1 if sr == "named" else 2,
        str(row.get("line_key") or "~"),
        str(row.get("code")),
    )


def tactic_parts(conn: Any, d: date) -> tuple[list[str], list[str], list[str], list[str]]:
    """`#901` 盯盘面摘要拆四段:(表头, 持仓行, 其余票行, 市场行)· 持仓排最前(巡检附行截字时持仓不被挤掉)."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_MEMBERS, (d, d))
        mem = sorted((dict(r) for r in cur.fetchall()), key=_surface_rank)
    if not mem:
        return (
            [
                "## #901 盯盘面摘要 · 缺(成员表 line_member_tick 本日还没有一拍 · 读数作业 09:31 起每 5 分钟)"
            ],
            [],
            [],
            [],
        )
    codes = sorted({str(r["code"]) for r in mem})
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_READINGS, (d, codes))
        rd: dict[str, list[dict[str, Any]]] = {}
        for r in cur.fetchall():
            rd.setdefault(str(r["code"]), []).append(dict(r))
    ts = mem[0].get("tick_ts")
    hm = as_cn(ts).strftime("%H:%M") if isinstance(ts, datetime) else str(ts or "")[11:16]
    head = [f"## #901 盯盘面摘要 · 截点 {hm}(成员表 · 0-LLM · 只印读数不判成立)"]
    holds: list[str] = []
    others: list[str] = []
    market: list[str] = []
    mk: dict[str, Any] | None = None
    for x in mem:
        c = str(x["code"])
        rs = rd.get(c) or []
        latest, prev = (rs[0] if rs else None), (rs[1] if len(rs) > 1 else None)
        mk = mk or latest
        reading = ((x.get("form_detail") or {}).get("reading")) or {}
        (holds if x.get("surface_reason") == "holding" else others).append(
            f"- {c} {x.get('name') or ''}({member_tag(x)}"
            + (f" · {x['line_key']}" if x.get("line_key") else "")
            + f")· {forms_text(x)} · tape_absorb:{tape_absorb(reading)}"
            f" · big_order_dir:{big_order_dir((latest or {}).get('big_net_5m'), (prev or {}).get('big_net_5m'))}"
            f" · sector_strength:{sector_strength(latest)} · order_book:{order_book(latest)}"
            + fail_b_text(latest)
        )
    if mk:
        # 涨停池 Δ 用同一只票的两档(市场级列每票同值)
        _mrows = rd.get(str(mk["code"])) or []
        prev_m = _mrows[1] if len(_mrows) > 1 else None
        dlt = (
            int(mk["mkt_limit_up_cnt"]) - int(prev_m["mkt_limit_up_cnt"])
            if prev_m
            and mk.get("mkt_limit_up_cnt") is not None
            and prev_m.get("mkt_limit_up_cnt") is not None
            else None
        )
        br = _f(mk.get("mkt_blowup_rate"))
        market.append(
            f"- 市场:涨停 {mk.get('mkt_limit_up_cnt') if mk.get('mkt_limit_up_cnt') is not None else '—'}"
            f"(Δ {f'{dlt:+d}' if dlt is not None else '—'} · 5 分钟)· 炸板率 {f'{br:.0%}' if br is not None else '—'}"
        )
    return head, holds, others, market


def auction_lines(conn: Any, d: date, codes: list[str]) -> list[str]:
    if not codes:
        return []
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_AUCTION, (d, codes))
        rows = {str(r["code"]): dict(r) for r in cur.fetchall()}
    if not rows:
        return ["## 竞价快照 · 缺(auction_snapshot_daily 09:26 落库 · 09:15 包里本就没有)"]
    out = ["## 竞价快照(09:26 · auction_snapshot_daily = MCP get_auction_snapshot 同一事实)"]
    for c in codes:
        r = rows.get(c)
        if not r:
            out.append(f"- {c}:不在覆盖集")
            continue
        out.append(auction_row_line(c, r))
    return out


def auction_row_line(code: str, r: dict[str, Any]) -> str:
    """一只票的竞价行(纯函数)· D.12 L3:`amt_ratio` = 竞价额 ÷ **昨日全天成交额**(`auction_archiver.compute_amt_ratio`)
    —— 不是交易所「量比」(那是分钟均量比 5 日均)⇒ 印成百分比并写明分母,别让 0.03 读成「量比 0.03 = 极度缩量」."""
    g, a, cr = _f(r.get("gap_pct")), _f(r.get("amt_ratio")), _f(r.get("cancel_rate"))
    return (
        f"- {code}:竞价涨幅 {f'{g:+.2f}%' if g is not None else '—'}"
        f" · 竞价额占昨日全天成交 {f'{a:.1%}' if a is not None else '—'}"
        f" · 撤单率 {f'{cr:.0%}' if cr is not None else '—'}"
    )


def pointer_lines() -> list[str]:
    return ["## #902~#910 读数指针(要细看时去取 · 本行不复制数)"] + [
        f"- {k} {name}:{where}" for k, name, where in POINTERS
    ]


_SQL_A50_OVERNIGHT = """
SELECT detail ->> 'a50_pct' AS pct, detail ->> 'a50_name' AS name FROM mechanical_precheck_daily
WHERE trade_date = %s AND code = '_MARKET_' AND check_kind = 'us_shock'
ORDER BY 1 LIMIT 1
"""


def a50_line_text(overnight: Any, now: Any, name: str | None) -> str:
    """A50 一行(纯函数 · 只印读数 · 不参与降档 / 档位)."""

    def _p(v: Any) -> str:
        try:
            return f"{float(v):+.2f}%"
        except (TypeError, ValueError):
            return "—"

    day = None
    try:
        day = float(now) - float(overnight)
    except (TypeError, ValueError):
        day = None
    return (
        f"- A50 期指({name or '当月连续'} · 东财 · 涨跌幅相对新加坡昨结):隔夜 06:45 {_p(overnight)} · 现在 {_p(now)}"
        + (f"(06:45 以来约 {day:+.2f}pp)" if day is not None else "")
        + " —— 读数 · 不参与降档与档位;隔夜那格是「今天开盘整体偏多还是偏空」的先行读数"
        "(09-18~10-13 共 12 个交易日与沪深 300 开盘方向 11 天同号),判个股竞价时先扣掉这个整体偏移"
    )


def a50_lines(conn: Any, d: date) -> list[str]:
    """就绪包 A50 段:06:45 预核存的隔夜读数 + 现在的读数(东财 `futures_global_spot_em` · 与哨兵同一读法)."""
    from psycopg.rows import dict_row

    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_A50_OVERNIGHT, (d,))
        r = cur.fetchone() or {}
    try:
        from src.fetch.readiness_sentinel_job import _fetch_us_futures

        now = _fetch_us_futures()
    except Exception as e:  # noqa: BLE001 · 外部接口挂了只少「现在」那格
        now = {"ok": False, "why": type(e).__name__}
    return [
        "## A50 期指(只读数)",
        a50_line_text(r.get("pct"), now.get("a50_pct"), now.get("a50_name") or r.get("name")),
    ]


def hot_rank_of(row: dict[str, Any]) -> int | None:
    """问财热度名次(纯函数):`热门N股票` 返「个股热度排名名次」+「n/基数」串;按代码查只返「个股热度排名」整数 —— 两种都收."""
    for k in ("个股热度排名名次", "个股热度排名"):
        v = row.get(k)
        if v is None:
            continue
        t = str(v).split("/", 1)[0].strip()
        try:
            return int(float(t))
        except ValueError:
            continue
    return None


def hot_rank_lines(conn: Any, d: date, codes: list[str] | None = None) -> list[str]:
    """盘中人气(#913 · iFinD 问财 · 与 17:15 `fetch_hot_rank_ifind` 同源 ⇒ 不需要 DEC-230 例外):
    热度前 10 + 持仓逐只名次(夜里不再出买单 · DEC-338)。**拥挤读数 · 只进仓位与止损,不定段**(DEC-253 · 哲学 7)。

    2026-10-14 真调:`热门20股票` 返当天(20261014)实时热度,第一名雪人集团 = 当天冰雪线涨停票;按代码查返整数名次。
    额度:每份包两次问财 ≈ 30 行(周池 15,000 · 一天三份 < 1%)。
    """
    from src.fetch.ifind_http import ths_wc

    top, td = ths_wc("热门10股票", caller="readiness_hot_rank")
    out = [f"## 盘中人气(问财热度 · 数据日 {td or '—'} · 拥挤读数:只进仓位与止损,不定段)"]
    out.append(
        "- 前 10:"
        + " · ".join(
            f"{hot_rank_of(r) or '—'}. {str(r.get('股票代码') or '')[:6]} {r.get('股票简称') or ''}"
            for r in top[:10]
        )
    )
    cs = [c for c in (codes or []) if c]
    if cs:
        rows, _ = ths_wc(" ".join(cs) + " 个股热度排名", caller="readiness_hot_rank")
        by = {str(r.get("股票代码") or "")[:6]: r for r in rows}
        out.append(
            "- 持仓:"
            + " · ".join(
                f"{c} {by.get(c, {}).get('股票简称') or ''} 第 {hot_rank_of(by.get(c, {})) or '—'} 名"
                for c in cs
            )
        )
    return out


def em_hot_rank_lines(conn: Any, d: date, codes: list[str] | None = None) -> list[str]:
    """盘中人气 · 东财(DEC-287 F-3 · W2-5 · AKShare 单源例外):前 10 + 持仓逐只名次,**与上段同花顺并排**.

    **拥挤读数 · 只进仓位与止损,不定段**;东财 / 同花顺是两套榜(东财 5574 只 / 同花顺 5000 只),名次不互换不相减。
    现抓(`ak_call` 限频 1.5s/次 · 单包单票口总预算 `em_hot_rank.LIVE_BUDGET_SEC`),任一步失败只少那一步并如实印「没读成」。
    独立成段(不并进 `hot_rank_lines`):同花顺段读失败时东财段照出,反之亦然 —— 两个来源的失败互不拖累。
    """
    from src.fetch.em_hot_rank import live_rank_lines, stock_names

    cs = [c for c in (codes or []) if c]
    return live_rank_lines(cs, stock_names(conn, cs), name_lookup=lambda xs: stock_names(conn, xs))


def _third_friday(y: int, m: int) -> date:
    first = date(y, m, 1)
    return date(y, m, 1 + (4 - first.weekday()) % 7 + 14)


def index_future_months(d: date) -> tuple[str, str]:
    """股指期货当月 / 次月合约月份 `YYMM`(纯函数 · 中金所月合约第三个周五交割:过了交割日当月 = 下个月)."""
    y, m = d.year, d.month
    if d > _third_friday(y, m):
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    ny, nm = (y + 1, 1) if m == 12 else (y, m + 1)
    return f"{y % 100:02d}{m:02d}", f"{ny % 100:02d}{nm:02d}"


#: 期指 → 对应现货指数(iFinD 代码)
_FUT_INDEX = (("IF", "000300.SH", "沪深300"), ("IM", "000852.SH", "中证1000"))


def basis_line_text(prefix: str, idx_name: str, idx_px: Any, legs: list[tuple[str, Any]]) -> str:
    """期指基差一行(纯函数):每个合约 现价 · 基差点数 · 基差 %(负 = 贴水)· 缺数印「—」."""

    def _f(v: Any) -> float | None:
        try:
            return float(v)
        except (TypeError, ValueError):
            return None

    ix = _f(idx_px)
    parts = []
    for code, px in legs:
        fp = _f(px)
        if fp is None or ix is None or ix <= 0:
            parts.append(f"{code} —")
            continue
        b = fp - ix
        parts.append(f"{code} {fp:.1f}(基差 {b:+.1f} 点 · {b / ix * 100:+.2f}%)")
    return f"- {prefix} 对 {idx_name} {ix if ix is not None else '—'}:" + " · ".join(parts)


def futures_basis_lines(conn: Any, d: date) -> list[str]:
    """#912 V2(2026-10-14 交易时段真调定合约):IF / IM 当月与次月实时基差 + 沪深 300 期权次月平值隐含波动率(iFinD ths_rq).

    指标名用**逗号**分隔(`latest,preClose`)—— 分号写法 iFinD 报 -4001「no data」,10-13 盘点把它当成「不可得」的一半原因在此。
    读数 · 不进档位与闸;贴水加深 / 平值 IV 抬升 = 市场在买保护(与 A50、环境档一起读)。
    """
    from src.fetch.ifind_http import ths_rq

    near, nxt = index_future_months(d)
    codes = [c for p, ix, _n in _FUT_INDEX for c in (f"{p}{near}.CFE", f"{p}{nxt}.CFE", ix)]
    from src.fetch.quote_emergency import or_emergency, rq_or_emergency

    # 2026-10-15 夜:行情池烧穿(-4302)⇒ 指数腿走新浪 · 期指 `.CFE` 无应急源(rt_fut_min 无权限)⇒ 基差如实「—」
    raw, _emergency = rq_or_emergency(
        lambda: ths_rq(sorted(set(codes)), "latest,preClose"), sorted(set(codes))
    )
    rows = {str(r.get("thscode")): r for r in raw}
    out = [f"## 期指基差 · 期权波动(iFinD 实时 · 当月 {near} / 次月 {nxt} · 只读数)"]
    for p, ix, nm in _FUT_INDEX:
        out.append(
            basis_line_text(
                p,
                nm,
                (rows.get(ix) or {}).get("latest"),
                [(f"{p}{m}", (rows.get(f"{p}{m}.CFE") or {}).get("latest")) for m in (near, nxt)],
            )
        )
    hs = (rows.get("000300.SH") or {}).get("latest")
    try:
        if hs is None:
            raise ValueError("沪深 300 现价缺")
        k = int(round(float(hs) / 50.0) * 50)
        # 行情池烧穿期间期权无应急源 ⇒ 空表 ⇒ 下面如实印「—(没取到)」
        opt, _ = or_emergency(
            lambda: ths_rq(
                [f"IO{nxt}-C-{k}.CFE", f"IO{nxt}-P-{k}.CFE"], "latest,impliedVolatility"
            ),
            lambda: [],
        )
        ivs = [float(r["impliedVolatility"]) for r in opt if r.get("impliedVolatility") is not None]
        out.append(
            f"- 沪深 300 期权 次月平值 {k}:隐含波动率 "
            + (
                f"{sum(ivs) / len(ivs) * 100:.1f}%(认购 / 认沽均值 · n={len(ivs)})"
                if ivs
                else "—(没取到)"
            )
        )
    except (TypeError, ValueError):
        out.append("- 沪深 300 期权平值隐含波动率:—(现货价缺 · 定不了平值行权价)")
    return out


def readings_block(conn: Any, d: date, codes: list[str] | None = None) -> list[str]:
    """就绪包用:#901 + 竞价快照 + 指针 · 每段独立降级."""
    from src.fetch.evidence_pack_render import _savepoint

    out: list[str] = []
    for title, fn, args in (
        ("#901 盯盘面摘要", tactic_lines, (conn, d)),
        ("宽基脉搏", broad_lines, (conn, d)),
        ("竞价快照", auction_lines, (conn, d, codes or [])),
        ("A50 期指", a50_lines, (conn, d)),
        ("盘中人气", hot_rank_lines, (conn, d, codes or [])),
        ("盘中人气 · 东财", em_hot_rank_lines, (conn, d, codes or [])),
        ("期指基差 · 期权波动", futures_basis_lines, (conn, d)),
    ):
        try:
            # D.12 M5:每段保存点 —— 一段 SQL 抛错只回滚这一段,不让就绪包后续 SQL 全 aborted
            with _savepoint(conn):
                seg = fn(*args)
            out += seg
        except Exception as e:  # noqa: BLE001
            logger.warning(f"tactic_digest · {title} 读取失败 · {type(e).__name__}: {e!s:.120}")
            out.append(f"## {title} · 本段没读成({type(e).__name__})—— 不是没有")
    return [*out, *pointer_lines()]


_SQL_SHADOW_TODAY = """
SELECT s.code, s.signal_kind, s.round_no, to_char(s.ts AT TIME ZONE 'Asia/Shanghai', 'HH24:MI') AS hhmm, s.trigger_px
FROM shadow_t_signals s WHERE s.trade_date = %s ORDER BY s.ts
"""
_SQL_SHADOW_REGIME = "SELECT regime, hs300_pct_1000, regime_pm, hs300_pct_pm FROM shadow_t_regime_daily WHERE trade_date = %s"
_SHADOW_KIND_CN = {
    "t1_sell": "T1 冲高卖",
    "t1_rebuy": "T1 接回",
    "t2_buy": "T2 急跌买",
    "t2_sell": "T2 卖底仓",
    "sell_high": "S 冲高卖",
    "rebuy_low": "S 接回",
    "breakout_no_t": "突破勿做T",
    "event_blowup": "D 炸板兑现",
}


def shadow_t_line(conn: Any, d: date) -> str:
    """影子做T 机器读数一行(DEC-288 ② · 停卡后它只以读数进巡检行 · 执行官自己定做不做T):市场势 + 当日机器信号."""
    from psycopg.rows import dict_row

    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_SHADOW_REGIME, (d,))
        rg = cur.fetchone() or {}
        cur.execute(_SQL_SHADOW_TODAY, (d,))
        sigs = [dict(r) for r in cur.fetchall()]
    r10, rpm = rg.get("regime"), rg.get("regime_pm")
    p10, ppm = rg.get("hs300_pct_1000"), rg.get("hs300_pct_pm")

    def _pc(x: Any) -> str:
        return "" if x is None else f"({float(x):+.2f}%)"

    if r10 and rpm:
        reg_txt = f"势 十点 {r10}{_pc(p10)} → 13:20 {rpm}{_pc(ppm)}" + (
            " · 🔄 翻转" if rpm != r10 else " · 未变"
        )
    elif r10:
        reg_txt = f"势 十点 {r10}{_pc(p10)}(13:20 前未复判)"
    else:
        reg_txt = "势 未定(10:00 前)"
    sig_txt = (
        " · ".join(
            f"{s['code']} {_SHADOW_KIND_CN.get(str(s['signal_kind']), s['signal_kind'])}@{s['trigger_px']} {s['hhmm']}"
            for s in sigs[-6:]
        )
        or "今日无机器信号"
    )
    return f"影子做T(机器读数 · 不是指令 · 做不做你定):{reg_txt} · {sig_txt}"


_SQL_BROAD = """
SELECT analysis_layer->>'line' AS line FROM intraday_analysis
WHERE task_id = 'broad_pulse' AND category = 'summary' AND date = %s ORDER BY created_at DESC LIMIT 1
"""


def broad_line(conn: Any, d: date) -> str:
    """宽基脉搏最近一拍的一行(`#948` · `broad_pulse` 每分钟写 · 原样引 · 零新调用)."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_BROAD, (d,))
        r = cur.fetchone()
    if not r or not r.get("line"):
        return "宽基脉搏 · 本日还没有读数(broad_pulse 交易时段 09:31 起每分钟)"
    return str(r["line"])


def broad_lines(conn: Any, d: date) -> list[str]:
    return [
        "## 宽基脉搏(#948 · 国家队七只旗舰 ETF 量能 · 沪深300 拐点 · 护盘读数滚动 · 0-LLM · 只印读数)",
        f"- {broad_line(conn, d)}",
    ]


def tactic_lines(conn: Any, d: date) -> list[str]:
    """`#901` 盯盘面摘要(每票一行 · 四样读数键 · 读成员表最新一拍 · 持仓最前)+ 市场一行."""
    head, holds, others, market = tactic_parts(conn, d)
    return head + holds + others + market


#: 巡检附行里盯盘面那一段的字数上限(持仓与市场行不计入 · 只截其余票)
PATROL_READINGS_MAX = 1800


def patrol_readings(head: list[str], holds: list[str], others: list[str], market: list[str]) -> str:
    """巡检附行的读数段(纯函数 · W2b 回修 3 · 评审 L.1):持仓永远排最前、不被截;截的是后面的其余票(写明截了几只)."""

    def _j(xs: list[str]) -> str:
        return " ∥ ".join(x.lstrip("-# ").strip() for x in xs)

    fixed = _j(head + holds + market)
    room = PATROL_READINGS_MAX - len(fixed)
    kept: list[str] = []
    used = 0
    for x in others:
        t = x.lstrip("-# ").strip()
        if used + len(t) + 3 > room:
            break
        kept.append(x)
        used += len(t) + 3
    cut = len(others) - len(kept)
    tail = [*kept, *([f"(其余 {cut} 只截掉 · 全量见 #901)"] if cut else [])]
    return "READINGS " + _j(head + holds + market + tail)


def patrol_line(conn: Any, d: date) -> str:
    """作战台事件流 PATROL 钟点追加的一行(压成一行 · 事件流一行 = 一次唤醒)."""
    from src.fetch.evidence_pack_render import _savepoint

    try:
        parts = tactic_parts(conn, d)
    except Exception as e:  # noqa: BLE001
        return f"READINGS 没读成({type(e).__name__})"
    try:
        with _savepoint(conn):
            b_line = broad_line(conn, d)
    except Exception as e:  # noqa: BLE001 · 宽基读挂只少这一段
        b_line = f"宽基脉搏没读成({type(e).__name__})"
    try:
        st_line = shadow_t_line(conn, d)
    except Exception as e:  # noqa: BLE001 · 影子读数读挂只少这一段
        st_line = f"影子做T 读数没读成({type(e).__name__})"
    return patrol_readings(*parts) + " ∥ " + b_line[:600] + " ∥ " + st_line[:400]


__all__ = [
    "POINTERS",
    "a50_line_text",
    "a50_lines",
    "basis_line_text",
    "em_hot_rank_lines",
    "futures_basis_lines",
    "hot_rank_lines",
    "index_future_months",
    "hot_rank_of",
    "auction_lines",
    "auction_row_line",
    "big_order_dir",
    "broad_line",
    "broad_lines",
    "fail_b_text",
    "forms_text",
    "patrol_readings",
    "tactic_parts",
    "member_tag",
    "order_book",
    "patrol_line",
    "shadow_t_line",
    "pointer_lines",
    "readings_block",
    "sector_strength",
    "tactic_lines",
    "tape_absorb",
]
