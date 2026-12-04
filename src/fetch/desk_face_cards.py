"""三张手机卡(DEC-287 L-5 · 2026-10-13用户拍板 · W7b 2026-11-23 换对象)· 0-LLM 机械骨架 + 终稿判断句并排 · 全部第 ① 档(手机).

| 卡 | `alert_key` | 何时 | 谁推 | 数字从哪来 | 判断句从哪来 |
|---|---|---|---|---|---|
| 🗺 晨间底图 | `battle_face:<交易日>`(键沿用 · 去重与分档的键) | 哨兵终稿 DONE 推出时(≈07:50);哨兵缺席 ⇒ 09:00 `sentinel_card_guard` 推机械版 | `scripts/cowork_outputs_pusher.py` / `src/fetch/council_watchdog.py` | `battle_plan_snapshot`(档位 · 持仓剧本 · 底线)+ 夜里产物形态(`night_base_map.night_form` · 行为表二 · 夜版账户卡恐慌半仓一格)+ 打法表 / 落对象两段(`night_base_map.playbook_lines` / `catalyst_lines`)+ 线卡要点(`object_card_night` 机器栏 ⋈ `card_judgement` 判断栏)+ 两张榜上的对象(`night_base_map.board_object_rows` · 状态 机器初判 ‖ 模型裁定)+ 每仓两种止损 · 复核点 · 次日预期表三支(`night_base_map.holding_exits`)+ `accounts`(实仓)+ 净值自高点回撤 | 研判场线卡判断栏 · 庭终稿段 A `PORTFOLIO_LINE:`(账户一行)· 哨兵终稿 `## 首屏` |
| 🧭 研判场线卡首屏 | `mainline_headline:<庭日>` | 研判场终稿 DONE 推出时 | 推送器 | `card_judgement`(几条线有判断栏 · 主攻的线与各自一句)· 首屏缺时退到终稿结论段 | 研判场线卡判断栏 |
| 📕 收盘一页 | `close_page:<交易日>` | 15:10 交易日 | 本模块 `job_close_page` | 第一屏 = 机会账(`opportunity_ledger_daily` 四格 · `opportunity_baseline_daily` 四条基线 · 未扣费,是上界)· `desk_directives` 指令账(**机器代卖** = `task_id='desk_unruled_auto_sell'`)· `desk_arrival_pending.facts.rehand_of`(**暂不卖再交**)· 现金账本当日成交(含用户自己买卖的)· 底线 | —(纯机械) |

卡面长度:行数(晨间卡 60 / 收盘页 40)与正文字节(24KB · 飞书单卡 30KB 硬上限另含标题指引)两道上限,超了 ⇒ 从第一条放不下的
明细行起换成一行「…另 N 行未上卡 · 全文见 <面板 / 终稿>」,首屏判断 / 底线 / 口径 / 计划版本这些必留行不挪(`fit_card_lines`)。

🔴 首屏只许写判断与引用;**数字一律由本模块从 PG 印**(L3 §4.1)。首屏缺 / 槽名不对 ⇒ 印机械骨架并如实一行
「终稿未写 `## 首屏`」—— 不退回「前 6 行」。读失败一律如实印「缺 / 读取失败」,不猜、不毁整卡。
🔴 随对象退场(DEC-338 夜里不再出买单 · 清单段 · 本线确认门 · 冒头预案 · 线级最强票去向 · 主攻线梯队 · 计划外码核 · 清单决策号);
买入由执行官盘中按五行当场判,这三张卡不再印任何夜里的买单。
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any

from src.core.logging import get_logger
from src.core.time_utils import _CN_TZ, today_cn
from src.db.action_semantics import SELL_SIDE_ACTIONS
from src.db.desk_fill import UNRULED_SELL_TASK_ID
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

_ROOT = Path(__file__).resolve().parents[2]
_OUTPUTS = _ROOT / "var" / "cowork_outputs"

FACE_KEY = "battle_face"
HEADLINE_KEY = "mainline_headline"
CLOSE_KEY = "close_page"
COUNCIL_KEY = "council_headline"


# ════════════════════════════════════════════════════════════════
# 小工具(纯函数为主)
# ════════════════════════════════════════════════════════════════


def _pct(v: Any, nd: int = 1) -> str:
    try:
        x = float(v) * 100
    except (TypeError, ValueError):
        return "—"
    if x != x:
        return "—"
    s = f"{x:.{nd}f}"
    # 🔴 2026-10-14:只在有小数点时去尾零 —— 原写法 `_pct(0.7, 0)` = "70".rstrip("0") = "7" ⇒ 作战面印「上限 7%」
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return f"{s}%"


def read_final(task: str, ymd: str, *, root: Path | None = None, suffix: str = "") -> str | None:
    """`<task>-<ymd>[-<suffix>]-final.md`(根目录优先,其次 `archived/<YYYY-MM>/`)· 没有 ⇒ None."""
    base = root or _OUTPUTS
    name = f"{task}-{ymd}{'-' + suffix if suffix else ''}-final.md"
    for p in (base / name, base / "archived" / f"{ymd[:4]}-{ymd[4:6]}" / name):
        try:
            if p.exists():
                return p.read_text(encoding="utf-8", errors="replace")
        except OSError as e:
            logger.warning(f"desk_face_cards · 读终稿失败 {p.name} · {type(e).__name__}: {e}")
    return None


def _no_script_holdings_line(conn: Any) -> str:
    """没有持仓剧本时照实写持仓(11-04 noplan 面写「持仓 0 只」而实际 2 只 · 审计 F2)· 读失败只说没剧本."""
    try:
        rows = conn.execute(
            "SELECT code FROM holdings WHERE closed_at IS NULL AND account_id = 'main' ORDER BY code"
        ).fetchall()
        codes = [str(r["code"] if isinstance(r, dict) else r[0]) for r in rows]
    except Exception as e:  # noqa: BLE001 · 读不到不毁作战面
        logger.warning(f"desk_face_cards · 持仓读取失败 · {type(e).__name__}: {e!s:.100}")
        return "(无持仓剧本)"
    if not codes:
        return "(无持仓)"
    nm = _names(conn, codes)
    shown = " / ".join(f"{c} {nm.get(c, '')}".strip() for c in codes)
    return f"(无持仓剧本 · 实际持仓 {len(codes)} 只:{shown} · 照昨晚之前的剧本与保护腿)"


def _names(conn: Any, codes: list[str]) -> dict[str, str]:
    codes = [c for c in codes if c]
    if not codes:
        return {}
    try:
        from psycopg.rows import dict_row

        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute("SELECT code, name FROM stocks WHERE code = ANY(%s)", (codes,))
            return {str(r["code"]): str(r["name"] or "") for r in cur.fetchall()}
    except Exception as e:  # noqa: BLE001 · 名字缺只少两个字,不毁整卡
        logger.warning(f"desk_face_cards · 读名失败 · {type(e).__name__}: {e!s:.100}")
        return {}


# rule:env.gear_system_new_only
def position_readings(conn: Any, cap_pct: float | None) -> dict[str, Any]:
    """实仓 / 今日可装下 / 净值自高点回撤(纯读 · 失败返 None 字段).

    可装下走**全系统唯一算式** `position_sizing.headroom_pct`(与快核同一把尺);回撤读 `nav_eod_snapshot.drawdown_pct`
    (flow-aware 净值 · 与庭第 0 格同源)。🔴 DEC-332 §5.3(2026-11-11):全部持仓都是系统管的仓 ⇒ DEC-287 H-2「系统仓 /
    自主仓」拆分退役,档位管全部实仓。
    """
    out: dict[str, Any] = {
        "equity": None,
        "pos_pct": None,
        "room_pct": None,
        "dd_pct": None,
        "basis": None,
    }
    try:
        from src.analytics.position_sizing import headroom_pct
        from src.db import holdings as _hdb

        expo = _hdb.active_exposure()
        if expo.get("equity"):
            out["equity"] = float(expo["equity"])
            used = float(expo.get("total_pct") or 0.0)
            out["pos_pct"] = used
            out["basis"] = "total"
            if cap_pct is not None:
                out["room_pct"] = headroom_pct(used, float(cap_pct))
    except Exception as e:  # noqa: BLE001
        logger.warning(f"desk_face_cards · 实仓读取失败 · {type(e).__name__}: {e!s:.100}")
    try:
        row = conn.execute(
            "SELECT drawdown_pct FROM nav_eod_snapshot WHERE account_id = 'main' "
            "ORDER BY snapshot_date DESC LIMIT 1"
        ).fetchone()
        dd = row["drawdown_pct"] if isinstance(row, dict) else (row[0] if row else None)
        if dd is not None:
            out["dd_pct"] = float(dd) / 100.0
    except Exception as e:  # noqa: BLE001
        logger.warning(f"desk_face_cards · 净值回撤读取失败 · {type(e).__name__}: {e!s:.100}")
    # DEC-332 §5.6:峰值回撤加「自 2026-11-12 起」口径(直接成交期 · 旧序列 dd_pct 留着并排)
    try:
        from src.db.exposure_series import nav_drawdown_since

        out["dd_since_pct"] = nav_drawdown_since(conn)
    except Exception as e:  # noqa: BLE001
        out["dd_since_pct"] = None
        logger.warning(
            f"desk_face_cards · 自 11-12 起回撤读取失败 · {type(e).__name__}: {e!s:.100}"
        )
    return out


def decide_first_line(
    *,
    gear_label: str,
    cap_pct: float | None,
    pos: dict[str, Any],
    portfolio_line: str | None,
) -> tuple[str, str]:
    """首屏前两行(纯函数):① 档位 / 顺势账预算 / 实仓 / 顺势账还能装 ② 账户一行(环境档只管顺势账 · 逆向 / 事件账不受档位锁 · 包 A).

    ② 优先读庭段 A 的账户回撤格(L-8 · 判断归庭 · 调用方先取 `battle_plan_daily.portfolio_line` 列、再取终稿 `PORTFOLIO_LINE:` 行 · W1-E E.4);
       缺 ⇒ 机械句:实仓 ≥ 上限 ⇒「不先腾出,新开仓与加仓一笔也装不下」(10-13 那天全天绕着转的那件事 · L3 §0-3),否则「可装下 X」。
    🔴 W7b(DEC-338 · 夜里不再出买单):机械句不再说「清单买不进 / 清单按名次执行」—— 买不买、买哪只、减哪只都由执行官盘中当场判
       (DEC-289 P8 · 盘中 AI 执行官 = 交易员);用户可随时在作战台提意见(执行官先自己判断 · 一致即执行 · 分歧先说建议 ·用户坚持即照办)。
    """
    room = pos.get("room_pct")
    # DEC-332 §5.3:全部持仓都是系统管的仓(档位管全部实仓 · 与快核同一把尺)
    occ = f"实仓 {_pct(pos.get('pos_pct'))}"
    l1 = (
        f"🎚 档位 {gear_label or '缺'} · 顺势账预算 {_pct(cap_pct, 0)} · {occ}"
        f" ⇒ 顺势账今日还能装 **{_pct(room)}**(含现金线 · 逆向 / 事件账不受档位锁)"
        + (f" · 净值自高点 {_pct(pos.get('dd_pct'))}" if pos.get("dd_pct") is not None else "")
        + (
            f"(自 11-12 起 {_pct(pos.get('dd_since_pct'))})"
            if pos.get("dd_since_pct") is not None
            else ""
        )
    )
    if portfolio_line:
        return (
            l1,
            f"❗ 账户一行(庭段 A):{portfolio_line} —— 减哪只由执行官按持仓剧本定 · 要提意见在作战台说",
        )
    if room is None:
        return (
            l1,
            "❗ 先看:实仓 / 档位读不全 —— 以 `query_battle_plan` 与面板为准(庭段 A 未写 PORTFOLIO_LINE)",
        )
    if room <= 0.0:
        return (
            l1,
            "❗ 先看:**顺势账预算或现金已用完 ⇒ 不先腾出,顺势账新开仓与加仓一笔也装不下**"
            "(DEC-332 §5.3:全部持仓都算 · 减哪只由执行官按持仓剧本定 · 庭段 A 未写 PORTFOLIO_LINE · 本句为机械判)",
        )
    return (
        l1,
        f"✅ 顺势账还能装 {_pct(room)} · 买不买、买哪只由执行官盘中按五行当场判"
        "(夜里不出买单 · 庭段 A 未写 PORTFOLIO_LINE · 本句为机械判)",
    )


# ════════════════════════════════════════════════════════════════
# 🪦 梯队转正条件的人话(DEC-338 起夜里不再出梯队 · 晨间底图卡不再印梯队段)——
#    只为文件集外的读方留着(`src/desk_panel/view.py` · `src/feishu/dash_endgame_data.py` 读历史行 · 规则登记表
#    `bench.conversion_strong_path` 的执行点钉着 `strong_text`)⇒ 留给接缝清扫删(W7b 回执)
# ════════════════════════════════════════════════════════════════


def holding_line(h: dict[str, Any], names: dict[str, str]) -> str:
    """持仓一行一只(纯函数):动作 + 触发价(剧本原文前两条)· 止损."""
    code = str(h.get("code") or "")
    sp = [str(x) for x in (h.get("sell_plan") or []) if str(x).strip()]
    auc = h.get("auction") or {}
    act = " / ".join(sp[:2]) or (
        f"竞价不及 {auc.get('miss')}" if auc.get("miss") else "—(剧本未写)"
    )
    flag = "" if h.get("thesis_holds", True) else " · 🔴 持有理由不成立"
    # 2026-10-18 · 持仓研究链格:研究层与本仓剧本打架时首屏就要看见(一致 / 无判断不占首屏)
    _rv = h.get("research_view")
    rv: dict[str, Any] = _rv if isinstance(_rv, dict) else {}
    if rv.get("stance") == "conflict":
        who = {"research": "听研究链", "script": "听剧本"}.get(
            str(rv.get("follows") or ""), "未写听谁"
        )
        flag += f" · ⚔️ 研究链冲突({who})"
    return f"持 {code} {names.get(code, '')} · {act} · 止损 {h.get('stop') or '—'}{flag}"


def holding_lines(
    h: dict[str, Any],
    names: dict[str, str],
    ex: dict[str, Any] | None,
    *,
    today: date,
    panic_codes: frozenset[str] = frozenset(),
) -> list[str]:
    """晨间底图卡持仓一只几行(纯函数 · WO-F F1-4):① 卖出剧本前两条 + 论点 / 研究链旗 ② 两种止损 · 复核点(生效日 · 先碰到哪条)
    ③ 次日预期表三支(编没编成机器可判)④ 恐慌半仓那只另一行(上一交易日尾盘按恐慌格买了一半).

    `ex` = `night_base_map.holding_exits(...)[码]`(读不到 ⇒ 两种止损写「没有活着的 … 腿」· 预期表写「没写」· 不拿别的价顶);
    旧剧本只写了竞价三档 ⇒ 折成三支(`night_base_map.legacy_expect`)并标「旧剧本折算」。"""
    from src.feishu.dash_cards import expect_lines, stops_text
    from src.feishu.night_base_map import PANIC_POSITION_NOTE, legacy_expect

    code = str(h.get("code") or "")
    sp = [str(x) for x in (h.get("sell_plan") or []) if str(x).strip()]
    act = " / ".join(sp[:2]) or "—(剧本没写卖出档)"
    flag = "" if h.get("thesis_holds", True) else " · 🔴 持有理由不成立"
    _rv = h.get("research_view")
    rv: dict[str, Any] = _rv if isinstance(_rv, dict) else {}
    if rv.get("stance") == "conflict":
        who = {"research": "听研究链", "script": "听剧本"}.get(
            str(rv.get("follows") or ""), "未写听谁"
        )
        flag += f" · ⚔️ 研究链冲突({who})"
    e = ex or {}
    stop = f" · 剧本止损 {h['stop']}" if h.get("stop") is not None else ""
    out = [f"持 {code} {names.get(code, '')} · {act}{stop}{flag}"]
    out.append(
        "　两种止损:"
        + stops_text(e.get("structure"), e.get("disaster"), review=e.get("review"), today=today)
    )
    exp, comp, note = e.get("expect"), e.get("compiled"), ""
    if exp and e.get("expect_source") == "fill":
        note = "(成交钩子存的第一版)"
    if not exp:
        exp, comp = legacy_expect(h), None
        note = "(旧剧本竞价三档折算 · 只能人读)" if exp else ""
    out.append("　次日预期:" + " ∣ ".join(expect_lines(exp, comp)) + note)
    if code in panic_codes:
        out.append(f"　🧯 {PANIC_POSITION_NOTE}")
    return out


def panic_half_lines(
    panic: list[dict[str, Any]] | None, why: str | None, names: dict[str, str]
) -> list[str]:
    """恐慌半仓一段(纯函数 · 夜版账户卡 `account.panic_half` · 主会话 2026-11-27):有 ⇒ 段头 + 逐只;空 ⇒「没有恐慌半仓」;
    读不到 ⇒ 写原因(不让整段消失 · 不画成「没有」)."""
    from src.feishu.dash_cards import panic_exit_text
    from src.feishu.night_base_map import NO_PANIC_HALF_TEXT, PANIC_POSITION_NOTE

    if panic is None:
        return [
            f"🧯 恐慌半仓:读不到({why or '账户卡没有这一格'})—— 不是「没有」,现查 `query_object_card(kind='account')`"
        ]
    if not panic:
        return [f"🧯 {NO_PANIC_HALF_TEXT}"]
    out = [f"── {PANIC_POSITION_NOTE.split(' · 最晚')[0]} · {len(panic)} 只 ──"]
    for x in panic:
        c = str(x.get("code") or "?")
        sh = x.get("shares")
        px = x.get("bought_price")
        out.append(
            f"🧯 {c} {names.get(c) or x.get('name') or ''}".rstrip()
            + (f" · {float(sh):,.0f} 股" if sh is not None else " · 股数 —")
            + f" · 买于 {x.get('bought_on') or '—'}"
            + (f" @{float(px):.3f}" if px is not None else "")
            + f" · {panic_exit_text(x)}"
        )
    return out


#: 飞书单卡 JSON ≤30KB(`cards.CARD_CONTENT_MAX_BYTES`)· 标题 / 指引 / 动作块另占 ⇒ 信息层正文留 24KB
CARD_INFO_MAX_BYTES = 24 * 1024
#: 晨间底图卡 / 收盘一页的行数上限(沿用原 `lines[:60]` / 40 行)
FACE_MAX_LINES = 60
CLOSE_MAX_LINES = 40


def fit_card_lines(
    lines: list[str],
    *,
    keep: set[int],
    pointer: str,
    max_lines: int,
    max_bytes: int = CARD_INFO_MAX_BYTES,
) -> list[str]:
    """卡面超长(行数 ∨ 字节)⇒ 从第一条放不下的明细行起换成一行指针(纯函数 · 不静默丢行).

    `keep` = 必留行的下标(负数从尾数 · 首屏判断 / 底线 / 口径 / 计划版本这类);其余按原顺序能放就放,第一条放不下的那行起
    (之后的非必留行一并)不上卡,原位置插一行「…另 N 行未上卡 · 全文见 <pointer>」。没超限 ⇒ 原样返回。
    """

    def nbytes(xs: list[str]) -> int:
        return len("\n".join(xs).encode("utf-8"))

    if len(lines) <= max_lines and nbytes(lines) <= max_bytes:
        return list(lines)
    n = len(lines)
    pin = {i if i >= 0 else n + i for i in keep} & set(range(n))
    pinned = [lines[i] for i in sorted(pin)]
    room_lines = max_lines - len(pinned) - 1
    room_bytes = max_bytes - nbytes(pinned) - 400  # 指针行自己的位置
    out: list[str] = []
    cut_at: int | None = None
    used_l = used_b = dropped = 0
    for i, s in enumerate(lines):
        if i in pin:
            out.append(s)
            continue
        if cut_at is None:
            b = len(s.encode("utf-8")) + 1
            if used_l + 1 <= room_lines and used_b + b <= room_bytes:
                out.append(s)
                used_l += 1
                used_b += b
                continue
            cut_at = len(out)
        dropped += 1
    if cut_at is None:  # 全是必留行仍超限 ⇒ 没有可挪的明细,原样(渲染层 30KB 硬上限另拦)
        return out
    out.insert(cut_at, f"…另 {dropped} 行未上卡(卡面长度上限)· 全文见 {pointer}")
    return out


# ════════════════════════════════════════════════════════════════
# 🗺 晨间底图卡(卡键沿用 `battle_face` · 去重与分档的键,不是给人看的名字)
# ════════════════════════════════════════════════════════════════


_OVERNIGHT_SQL = """
SELECT detail FROM mechanical_precheck_daily
WHERE scope = 'sentinel_am' AND code = '_MARKET_' AND check_kind = 'us_shock' AND trade_date <= %(d)s
ORDER BY trade_date DESC, created_at DESC LIMIT 1
"""


def overnight_line(detail: dict[str, Any] | None) -> str:
    """纯函数:预核包市场行 ⇒ 「🌏 隔夜外盘」一行(缺 ⇒ 如实写未核 · 不省略这一行)."""
    if not detail:
        return "🌏 隔夜外盘:未核(06:57 预核包没有市场行)—— 不是「没冲击」"
    bits: list[str] = []
    spot = detail.get("spot") or {}
    q = spot.get("quotes") or {}
    if q:
        bits.append(
            " · ".join(f"{k} {float(v):+.2f}%" for k, v in q.items() if v is not None)
            + (f"({str(spot.get('date'))[5:]} 收)" if spot.get("date") else "")
        )
    else:
        # 🔴 2026-10-23(iFinD 烧穿):现货没读到时,期货涨跌对的是收盘后的结算价 ⇒ 只剩盘后波动、看不见美股当天涨跌
        #    (10-22 美股纳指 −2.57% · 费城半导体 −6.7%,卡上却印「期货最差 −0.03% · 冲击档 无」)⇒ 明写,不写成「无冲击」
        #    证据:2026-10-23 03:11 `THS_RQ(美股指数现货)` / 03:12 `THS_HQ(…)` 返 errorcode=-4302(QuotesDataStat 池烧穿)⇒ 应急日线末根停在 10-21;
        #    「期货看不见当天涨跌」是口径的结构性边界(涨跌基准 = 最近结算价 · 06:00 后它已是美股收盘那一刻),不是哪个源的能力缺口
        bits.append(
            "⚠️ 美股现货未读到"
            + (f"({str(spot.get('why'))[:60]})" if spot.get("why") else "")
            + " · 下面期货口径只含收盘后波动,不代表美股当天涨跌 —— 以哨兵首屏为准"
        )
    if detail.get("futures_worst_pct") is not None:
        bits.append(f"期货最差 {float(detail['futures_worst_pct']):+.2f}%")
    if detail.get("a50_pct") is not None:
        bits.append(f"A50 {float(detail['a50_pct']):+.2f}%")
    band = str(detail.get("shock_band") or "")
    if band in ("", "none"):
        bits.append("冲击档 无" if q else "冲击档 只按期货判(现货缺)")
    else:
        bits.append(f"🔴 冲击档 {band}")
    try:
        from src.fetch.us_gap_beta import DIRECTION_LABEL

        gaps = [
            f"{DIRECTION_LABEL.get(k, k)} {float(v['expected_gap_pct']):+.2f}%"
            for k, v in (detail.get("direction_beta") or {}).items()
            if isinstance(v, dict) and v.get("expected_gap_pct") is not None and k != "other"
        ]
    except Exception:  # noqa: BLE001 · 方向标签读不到只少一格
        gaps = []
    if gaps:
        bits.append("方向预期跳空 " + " / ".join(gaps))
    return "🌏 隔夜外盘:" + " · ".join(bits)


def read_overnight_detail(conn: Any, d: date) -> dict[str, Any] | None:
    try:
        with conn.cursor() as cur:
            cur.execute(_OVERNIGHT_SQL, {"d": d})
            row = cur.fetchone()
    except Exception as e:  # noqa: BLE001 · 读不到 ⇒ 卡上写未核
        logger.warning(f"desk_face_cards · 外盘行读取失败 · {type(e).__name__}: {e!s:.100}")
        return None
    if not row:
        return None
    v = row["detail"] if isinstance(row, dict) else row[0]
    return v if isinstance(v, dict) else None


def _night_form_safe(
    conn: Any, plan_date: date, plan: dict[str, Any] | None
) -> tuple[dict[str, Any] | None, str | None]:
    """夜里产物形态(`night_base_map.night_form` · 包保存点 · 读挂 ⇒ (None, 原因) · 不画成「齐」)."""
    from src.feishu.night_base_map import night_form
    from src.fetch.evidence_pack_render import _savepoint

    try:
        with _savepoint(conn):
            return night_form(conn, plan_date, plan=plan), None
    except Exception as e:  # noqa: BLE001 · 只少这一段,不毁晨间卡
        logger.warning(f"desk_face_cards · 夜里产物形态读取失败 · {type(e).__name__}: {e!s:.100}")
        return None, type(e).__name__


def _line_cards_safe(conn: Any, plan_date: date) -> tuple[list[dict[str, Any]] | None, str | None]:
    """线卡(机器栏 ⋈ 判断栏 · `night_base_map.line_cards` · 读挂 ⇒ (None, 原因) · 不画成 0 条)."""
    from src.feishu.night_base_map import line_cards
    from src.fetch.evidence_pack_render import _savepoint

    try:
        with _savepoint(conn):
            return line_cards(conn, plan_date), None
    except Exception as e:  # noqa: BLE001
        logger.warning(f"desk_face_cards · 线卡读取失败 · {type(e).__name__}: {e!s:.100}")
        return None, type(e).__name__


def _exits_safe(
    conn: Any, codes: list[str], plan_date: date
) -> tuple[dict[str, dict[str, Any]], str | None]:
    """每仓两种止损 · 复核点 · 次日预期表(`night_base_map.holding_exits` · 包保存点 · 读挂 ⇒ ({}, 原因) · 卡上写读取失败)."""
    from src.feishu.night_base_map import holding_exits
    from src.fetch.evidence_pack_render import _savepoint

    if not codes:
        return {}, None
    try:
        with _savepoint(conn):
            return holding_exits(conn, codes, today=plan_date, expect_day=plan_date), None
    except Exception as e:  # noqa: BLE001 · 只少这几行,不毁晨间卡
        logger.warning(f"desk_face_cards · 两种止损读取失败 · {type(e).__name__}: {e!s:.100}")
        return {}, type(e).__name__


def _board_objects_safe(conn: Any, plan_date: date) -> list[str]:
    """两张榜上的对象一段(`night_base_map.board_object_rows` · 前一交易日 15:00 那一拍 · 包保存点 · 读挂 ⇒ 一行原因)."""
    from src.feishu.night_base_map import board_object_lines, board_object_rows, close_as_of
    from src.fetch.evidence_pack_render import _savepoint

    try:
        with _savepoint(conn):
            at = close_as_of(conn, plan_date)
            if at is None:
                return [f"── 两张榜上的对象:{plan_date} 的前一交易日判不出(交易日历缺)──"]
            return board_object_lines(board_object_rows(conn, at))
    except Exception as e:  # noqa: BLE001 · 只少这一段
        logger.warning(f"desk_face_cards · 两张榜读取失败 · {type(e).__name__}: {e!s:.100}")
        return [
            f"── 两张榜上的对象:读取失败({type(e).__name__})—— 不是没有,现查 `query_object_card` ──"
        ]


def _base_receipts_line(conn: Any) -> str:
    """机器底图也缺时:夜版卡两个作业最近一条回执的状态(行为表二 · 缺卡的同时说作业跑没跑)."""
    from src.db.job_receipts import latest_receipt
    from src.fetch.evidence_pack_render import _savepoint

    bits: list[str] = []
    for job in ("object_cards_night", "object_cards_morning"):
        try:
            with _savepoint(conn):
                r = latest_receipt(conn, job)
        except Exception as e:  # noqa: BLE001
            bits.append(f"{job} 回执读不到({type(e).__name__})")
            continue
        if r is None:
            bits.append(f"{job} 从没跑过(没有回执)")
        else:
            at = r.get("ended_at") or r.get("started_at")
            bits.append(
                f"{job} {r.get('status') or '?'}"
                + (f" @{str(at)[5:16]}" if at else "")
                + (f" · 覆盖到 {r.get('covers_date')}" if r.get("covers_date") else "")
            )
    return "　└ 夜版卡作业:" + " · ".join(bits)


def line_card_lines(cards: list[dict[str, Any]]) -> list[str]:
    """线卡要点(纯函数):主攻 / 观察(有判断栏)逐条一句判断 + 机器栏;没有判断栏的线一行「机器底图 · 夜里没判」+ 机器栏.

    全部线的收盘五格缺得都是同一个原因 ⇒ 原因只在这一段的第一行印一遍,每条线只印「收盘读数没采到」(工单 2026-11-24 第二轮 R12-b ·
    卡 #5391 同一句重复约 75 遍);一条线内 ≥2 格同因缺 ⇒ 合成一句(R12-a · `line_head_text`)。
    """
    from src.feishu.night_base_map import (
        NO_JUDGEMENT_TEXT,
        line_head_text,
        line_judgement_text,
        shared_close_reason,
        shared_close_reason_line,
    )

    out: list[str] = []
    shared = shared_close_reason(cards)
    if shared is not None:
        out.append(f"　{shared_close_reason_line(shared)}(下面各线同此 · 不再逐格重复)")
    # N1:主攻 → 观察 → 只有机器栏(卡面装不下时 `fit_card_lines` 从后往前让 ⇒ 先让只有机器栏的线)
    order = sorted(
        cards,
        key=lambda c: (
            0 if c.get("judgement") and c.get("attack") else (1 if c.get("judgement") else 2)
        ),
    )
    for c in order:
        j = c.get("judgement")
        lk = str(c.get("line_key") or "?")
        head = (
            line_head_text(c.get("cells") or {}, shared=shared)
            if c.get("has_card")
            else "夜版线卡没有这条线"
        )
        if j:
            tag = "⚔ 主攻" if c.get("attack") else "👁 观察"
            out.append(f"{tag} {lk} · {line_judgement_text(j)}")
            out.append(f"　└ 机器栏:{head}")
        else:
            out.append(f"· {lk} · {NO_JUDGEMENT_TEXT} · {head}")
    return out


def _str_list(v: Any) -> list[str]:
    """写口的数组字段(`why` / `sell_plan`)→ 逐条文本 · 旧行是一句字符串也照收 · 空的丢."""
    if isinstance(v, (list, tuple)):
        return [str(x).strip() for x in v if str(x).strip()]
    return [str(v).strip()] if v is not None and str(v).strip() else []


def battle_face_payload(
    conn: Any,
    plan_date: date,
    *,
    sentinel_md: str | None = None,
    council_md: str | None = None,
    mechanical: bool = False,
    extra_lines: list[str] | None = None,
) -> Any:
    """🗺 晨间底图卡(W7b · DEC-338 夜里不再出买单)· 卡键沿用 `battle_face`(去重与分档的键).

    留:档位与可装下 · 账户一行 · 外盘 · 集中度 · 无计划红行 · 持仓剧本 · 底线;加:夜里产物形态(行为表二)·
    线卡要点(判断栏的主攻 / 观察 · 没判断栏写「机器底图 · 夜里没判」)· 剧本日期;
    WO-F F1-4(2026-11-27):打法表 / 落对象两段印全 · 两张榜上的对象(簇 / 板块 / 没入簇的线 · 状态 机器初判 ‖ 模型裁定)·
    持仓每只三行(两种止损 · 复核点 · 次日预期表三支)· 恐慌半仓一段(夜版账户卡那一格 · 计划行旧列不再读);
    删(DEC-338 · 清单段 · 本线确认门 · 冒头预案 · 线级最强票去向 · 主攻线梯队 · 计划外码核 · 清单决策号)。
    """
    from src.analytics.env_gear import GEAR_CAP_PCT
    from src.db.battle_plan import battle_plan_snapshot, read_plan
    from src.feishu.cards import CardPayload
    from src.feishu.headline import SLOT_KEYS, parse_headline, parse_portfolio_line

    snap = battle_plan_snapshot(conn, plan_date)
    g = snap.get("gear") or {}
    hs = list(snap.get("holdings_scripts") or [])
    plan: dict[str, Any] | None = None
    try:
        plan = read_plan(conn, plan_date)
    except Exception as e:  # noqa: BLE001 · 只少版本号 / 庭日两个字
        logger.warning(f"desk_face_cards · 作战计划行读取失败 · {type(e).__name__}: {e!s:.100}")
    form, form_err = _night_form_safe(conn, plan_date, plan)
    cards, cards_err = _line_cards_safe(conn, plan_date)
    names = _names(
        conn,
        [str(x.get("code")) for x in hs]
        + [str(x.get("code")) for x in (form or {}).get("panic_half") or [] if isinstance(x, dict)]
        + list((form or {}).get("holdings") or []),
    )
    exits, exits_err = _exits_safe(
        conn,
        sorted({str(x.get("code")) for x in hs} | set((form or {}).get("holdings") or [])),
        plan_date,
    )
    # 有效档:计划行定了档 ⇒ 用它;计划行不在 ⇒ 机器锚(行为表二 · 与快核同一个函数 `desk_floors.effective_gear_of`)
    gear_label = str(g.get("effective_label") or "")
    cap = g.get("cap_pct")
    if not g.get("effective") and (form or {}).get("gear_source") == "machine_anchor":
        gear_label = f"{(form or {}).get('gear_label')}(取机器锚)"
        cap = GEAR_CAP_PCT.get(str((form or {}).get("gear") or ""))
    pos = position_readings(conn, cap)
    if council_md is None:
        cd0 = (plan or {}).get("court_day")
        if cd0:
            council_md = read_final(
                "daily_council",
                f"{cd0:%Y%m%d}" if hasattr(cd0, "strftime") else str(cd0).replace("-", ""),
            )
    # W1-E E.4(迁移 0304):账户一行优先读 `battle_plan_daily.portfolio_line`(record_battle_plan 落列),
    #   列空再退回庭终稿 `PORTFOLIO_LINE:` 行(两处都没有 ⇒ 机械句 · decide_first_line)
    _pl_col = str(snap.get("portfolio_line") or "").strip() or None
    l1, l2 = decide_first_line(
        gear_label=gear_label,
        cap_pct=cap,
        pos=pos,
        portfolio_line=_pl_col or parse_portfolio_line(council_md or ""),
    )
    lines = [l1, l2, overnight_line(read_overnight_detail(conn, plan_date))]
    # 必留行(卡面超长时不挪 · `fit_card_lines`):首屏判断 · 账户一行 · 外盘 · 形态 · 哨兵首屏 · 底线 · 计划版本
    keep: set[int] = {0, 1, 2}
    try:
        from src.fetch.ops_digest import read_hedge_triggers

        _h = read_hedge_triggers() or {}
        if _h.get("concentration_unjudgeable"):
            keep.add(len(lines))
            lines.append(
                f"❗ 先看:**组合集中度本轮判不了**(口径={_h.get('exposure_basis')} · 查 holdings 现金 / 股数 / 现价哪项缺)"
            )
    except Exception as e:  # noqa: BLE001 · 读不到不毁晨间卡
        logger.warning(f"desk_face_cards · 集中度读取失败 · {type(e).__name__}: {e!s:.100}")
    # 夜里产物形态(行为表二 · 研判场 / 庭 / 哨兵各自缺席是独立的格子)
    keep.add(len(lines))
    lines.append(
        form["text"]
        if form
        else f"🌙 夜里产物:读取失败({form_err})—— 不是「齐」,现查 `query_object_card`"
    )
    if not snap.get("has_plan"):
        keep.add(len(lines))
        lines.append(
            f"🔴 **{plan_date} 没有作战计划**(battle_plan_daily 无行 · 庭没收工?)⇒ "
            + (
                f"环境档取机器锚 {(form or {}).get('gear_label')}(行为表二 · 买入照常按五行核 · 卖出 / 机器代卖照常)"
                if (form or {}).get("gear_source") == "machine_anchor"
                else "环境档读不到(机器锚也缺)⇒ 快核按未知态拒买入 · 卖出 / 机器代卖照常"
            )
        )
    if form and form.get("base_missing"):
        keep.add(len(lines))
        lines.append(
            "🔴 **机器底图也缺**:object_card_night 服务今天的四类卡一张都没有(account:_ / market:_ / line:* / stock:*)"
            " ⇒ 执行官用读口现查;档位读不到时买入拒(未知态)· 卖出照常"
        )
        lines.append(_base_receipts_line(conn))
    # 打法表 / 落对象两段(派工单 D 的读法 · 形态那一句只摘段头 ⇒ 这里印全 · 段头必留)
    for seg in ("playbook_lines", "catalyst_lines"):
        seg_lines = list((form or {}).get(seg) or [])
        if seg_lines:
            keep.add(len(lines))
            lines += seg_lines
    # 线卡要点(夜里判断栏 · 主攻与观察的线:怎样算强、怎样算坏 · 没有判断栏 ⇒「机器底图 · 夜里没判」)
    if cards is None:
        lines.append(
            f"── 线卡要点:读取失败({cards_err})—— 不是没有线卡,现查 `query_object_card` ──"
        )
    else:
        n_att = sum(1 for c in cards if c.get("judgement") and c.get("attack"))
        n_obs = sum(1 for c in cards if c.get("judgement") and not c.get("attack"))
        n_raw = sum(1 for c in cards if not c.get("judgement"))
        lines.append(
            f"── 线卡要点 · 夜里判断栏(主攻 {n_att} · 观察 {n_obs} · 只有机器底图 {n_raw})──"
        )
        lines += line_card_lines(cards) or [
            "(今晚没有线卡 · 判断栏也没有 —— 以盘面认线 · 当下最强的线看面板)"
        ]
    # 两张榜上的对象(簇 / 板块 / 没入簇的原因词线 · 前一交易日收盘那一拍 · 状态两栏并排 · 被拦另列)
    lines += _board_objects_safe(conn, plan_date)
    # N1(W7b 回修):恐慌半仓与持仓剧本进必留集 —— 持仓侧优先,装不下先让只有机器栏的线卡行
    _pin_from = len(lines)
    panic = (form or {}).get("panic_half") if form else None
    lines += panic_half_lines(
        panic,
        (form or {}).get("panic_half_why") if form else f"夜里产物形态读取失败({form_err})",
        names,
    )
    panic_codes = frozenset(str(x.get("code")) for x in panic or [] if isinstance(x, dict))
    lines.append(
        f"── 持仓剧本 {len(hs)} 只(剧本日期 {plan_date if snap.get('has_plan') else '—'})"
        + (f" · 两种止损 / 预期表读取失败({exits_err})" if exits_err else "")
        + "──"
    )
    lines += [
        x
        for h in hs
        for x in holding_lines(
            h, names, exits.get(str(h.get("code") or "")), today=plan_date, panic_codes=panic_codes
        )
    ] or [_no_script_holdings_line(conn)]
    # 行为表二「缺持仓剧本」:当晚计划行没有这只的剧本 ⇒ 照最近一份(往回至多 5 个交易日)· 剧本日期印出来
    have = {str(h.get("code") or "") for h in hs}
    for c in (form or {}).get("holdings") or []:
        if c in have:
            continue
        fb = ((form or {}).get("scripts") or {}).get(c)
        lines.append(
            f"持 {c} {names.get(c, '')} · 当晚计划行没有这只的剧本 ⇒ "
            + (
                f"照 {fb['plan_date']:%m-%d} 那份(保护腿沿用 · 止损只收紧)"
                if fb
                else "往回 5 个交易日都没有剧本 ⇒ 执行官先答论点还在不在"
            )
        )
        lines += holding_lines(
            {"code": c, **(fb or {})}, names, exits.get(c), today=plan_date, panic_codes=panic_codes
        )[1:]
    keep |= set(range(_pin_from, len(lines)))
    head = parse_headline(sentinel_md or "")
    if head:
        for k in SLOT_KEYS:
            if k in head:
                keep.add(len(lines))
                lines.append(f"🛡 哨兵{k}:{head[k]}")
    elif mechanical:
        keep.add(len(lines))
        lines.append(
            "⚠️ 哨兵缺席 · 本卡为 09:00 机械版(隔夜四类白名单未经哨兵核对 · 见下方兜底明细)"
        )
    elif sentinel_md is not None:
        keep.add(len(lines))
        lines.append("· 哨兵终稿未写 `## 首屏`(判断句缺 · 数字照印)")
    f = snap.get("floors") or {}
    keep.add(len(lines))
    lines.append(
        f"🧱 底线:当日 {_pct(f.get('day_pnl_pct'), 2)}(−5% 停新开仓与加仓 · DEC-314 A-4)· 本周停手 {'⛔ 已触发' if f.get('week_stop_active') else '未触发'}"
        + (
            " · 🧊 市场亏钱闸开盘锁着(相邻两拍亏钱信号 0 个机器放)"
            if f.get("ice_lock_active")
            else ""
        )
    )
    keep.add(len(lines))
    lines.append(
        f"计划 v{(plan or {}).get('version') or '—'} · 庭日 {(plan or {}).get('court_day') or '—'} · 服务 {plan_date}"
    )
    lines += list(extra_lines or [])
    # 原 `lines[:60]` 静默切尾 ⇒ 超长时明细换成一行指针(行数 / 字节两道上限)
    lines = fit_card_lines(
        lines,
        keep=keep,
        pointer="本地作战面板 / 09:15 就绪包(`query_object_card` · `query_battle_plan` 现查)",
        max_lines=FACE_MAX_LINES,
    )
    urgent = (
        pos.get("room_pct") == 0.0
        or not snap.get("has_plan")
        or form is None
        or bool((form or {}).get("base_missing"))
    )
    # 🔴 全盘复盘 12-03 路 D(D-2):卡片 2.0 版面 —— 第一屏市场三行 + 顺势账预算余量 · 两张表(线 / 板块 · 每只持仓)· 折叠;原文行一字不删进折叠
    from src.feishu import face_views as fv

    _codes = sorted(
        {str(x.get("code")) for x in hs if x.get("code")} | set((form or {}).get("holdings") or [])
    )
    _bf_view = None
    try:
        _bf_view = fv.battle_face_view(
            plan_date=plan_date,
            snap=fv.market_snapshot(conn, plan_date),
            room_pct=pos.get("room_pct"),
            codes=_codes,
            hs={**fv.holdings_snapshot(conn, _codes, plan_date), "exits": exits},
            names=names,
            catalyst_lines=list((form or {}).get("catalyst_lines") or []),
            playbook_lines=list((form or {}).get("playbook_lines") or []),
            mechanical=mechanical,
        )
    except Exception as e:  # noqa: BLE001 · 版面读挂 ⇒ 通用版面照推(原文行全在)
        logger.warning(
            f"desk_face_cards · 晨间底图版面失败(退通用版面)· {type(e).__name__}: {e!s:.120}"
        )
    return CardPayload(
        view=_bf_view,
        template="H",
        urgency="urgent" if urgent else "normal",
        title=f"🗺 晨间底图 · {plan_date}" + (" · 机械版" if mechanical else ""),
        info_lines=lines,
        guidance=[
            "首屏:档位 / 可装下 · 账户一行 · 隔夜外盘(无冲击也印)· 夜里产物形态 · 打法表 · 落对象 · 线卡要点 · 两张榜上的对象 · "
            "恐慌半仓 · 持仓剧本(两种止损 · 复核点 · 次日预期表三支)· 底线;全文在面板与 09:15 就绪包",
            "数字由机器从计划行 / 对象卡 / 判断栏印 · 判断句来自研判场线卡判断栏 / 庭段 A / 哨兵首屏;"
            "夜里不出买单,买入由执行官盘中按五行当场判(DEC-338)",
        ],
        project_action_block="🗺 晨间底图(0-LLM 骨架)· 现查 `query_object_card` / `query_battle_plan`",
        priority="urgent",
    )


def with_full_link(payload: Any, full_url: str | None) -> Any:
    """卡上「看全文」按钮指向终稿网页的云盘链接(路 D · D-3)· 没有链接 ⇒ 原样;已挂版面的卡只补链接."""
    if not full_url:
        return payload
    view = dict(payload.view or {"layout": "generic"})
    view["links"] = {**dict(view.get("links") or {}), "full": full_url}
    return payload.model_copy(update={"view": view})


def push_battle_face(
    plan_date: date,
    *,
    sentinel_md: str | None = None,
    mechanical: bool = False,
    extra_lines: list[str] | None = None,
    full_url: str | None = None,
) -> str:
    """推一张今日作战面(第 ① 档)· 失败只返 `failed:<异常>` 不抛 · `full_url` = 哨兵终稿网页的云盘链接(「看全文」)."""
    try:
        from src.db.pool import db_session
        from src.feishu.alerts import send_card_with_history

        with db_session() as conn:
            payload = battle_face_payload(
                conn,
                plan_date,
                sentinel_md=sentinel_md,
                mechanical=mechanical,
                extra_lines=extra_lines,
            )
        payload = with_full_link(payload, full_url)
        # D.12 M2:哨兵版 `:sentinel` / 机械版 `:mech` 各自一个 key(09:00 机械版先到、哨兵晚到时哨兵版照样进手机);
        #    同版本此前失败 ⇒ 加 `:r<n>` 重推(同 key 同日会被 `_safe_send` 降频成 digest_only)
        # 🔴 2026-10-14 监控会话:key 再带**作战计划版本**(`:v<n>` / 无计划 `:noplan`)——
        #    夜链早上补跑的日子,07:30 哨兵先跑(读不到庭 ⇒ 卡印「没有作战计划」并送达),庭 09:xx 才落计划;
        #    旧 key 只分 sentinel / mech ⇒ 庭后补跑的哨兵版返 `already_delivered`,手机上**只剩那张无计划的卡**。
        #    卡印的是计划,计划换了版本就是另一张卡;同版本重推照旧去重。
        from src.feishu.tiers import attempts_today

        try:
            from src.db.battle_plan import read_plan

            with db_session() as conn:
                _ver = (read_plan(conn, plan_date) or {}).get("version")
        except Exception as e:  # noqa: BLE001 · 读不到版本 ⇒ 按无计划记(宁多一张不漏一张)
            logger.warning(
                f"desk_face_cards · {plan_date} 作战计划版本读失败 ⇒ 去重键落 :noplan,"
                f"当日若已有 noplan 卡送达则这张会被判已送达不再推 · {type(e).__name__}: {e!s:.100}"
            )
            _ver = None
        base = (
            f"{FACE_KEY}:{plan_date.isoformat()}:{'mech' if mechanical else 'sentinel'}"
            f":{f'v{_ver}' if _ver else 'noplan'}"
        )
        ok, n = attempts_today(base)
        if ok:
            return "already_delivered"
        return send_card_with_history(payload, base if n == 0 else f"{base}:r{n + 1}")
    except Exception as e:  # noqa: BLE001
        logger.error(f"desk_face_cards · 今日作战面推送失败 · {type(e).__name__}: {e!s:.150}")
        return f"failed:{type(e).__name__}"


def battle_face_pushed_today(d: date) -> bool:
    """今日作战面已**送达**(任一版本 · 台账结局 ∈ 送达 / 在途)⇒ True —— 判据读送达账,不读终稿文件(G-3 · D.12 M2:失败行不算)."""
    from src.feishu.tiers import attempts_today

    ok, _n = attempts_today(f"{FACE_KEY}:{d.isoformat()}")
    return ok


# ════════════════════════════════════════════════════════════════
# 🧭 研判场线卡首屏(W7b · 原「研判场结论首屏」三槽「主攻 / 最强票 / 建议进庭」→ 线卡首屏)
# ════════════════════════════════════════════════════════════════

#: 首屏卡正文行数上限(原 `lines[:20]` 静默切尾 ⇒ 改成超长换一行指针 · 不按数量截断)
HEADLINE_MAX_LINES = 30


def headline_slot_line(label: str, text: str) -> str:
    """首屏一槽上卡:原文开头已自带本槽名(「明日主攻 …」)⇒ 原样,否则加「名:」.

    10-26 夜实发卡三行全是「最强票:最强票 —— …」这种双标签 —— 研判场 spec 让首屏句以槽名起头,卡面又统一加前缀。
    只看前几个字(槽名 + 「明日」这类修饰),句中别处出现同一词不算。
    """
    s = str(text or "").strip()
    if label in s[: len(label) + 3]:
        return s
    return f"{label}:{s}"


def headline_line_card_lines(cards: list[dict[str, Any]] | None, err: str | None) -> list[str]:
    """线卡首屏的判断句(纯函数):几条线有判断栏 · 主攻的线与各自一句(怎样算强 / 怎样算坏 · 最强反方)· 观察的线同样逐条.

    `cards=None` ⇒ 读取失败(不画成 0 条);只有机器底图没有判断栏的线只数个数(逐条机器栏在晨间底图卡与研判场页)。
    """
    from src.feishu.night_base_map import line_judgement_text

    if cards is None:
        return [f"🧭 线卡判断栏:读取失败({err})—— 不是 0 条,现查 `query_object_card`"]
    judged = [c for c in cards if c.get("judgement")]
    att = [c for c in judged if c.get("attack")]
    obs = [c for c in judged if not c.get("attack")]
    raw = len(cards) - len(judged)
    out = [
        f"🧭 线卡判断栏 {len(judged)} 条(主攻 {len(att)} · 观察 {len(obs)})"
        + (f" · 只有机器底图 {raw} 条" if raw else "")
    ]
    for tag, rows in (("⚔ 主攻", att), ("👁 观察", obs)):
        out += [f"{tag} {c['line_key']} · {line_judgement_text(c['judgement'])}" for c in rows]
    if not judged:
        out.append("· 今晚研判场没写线卡判断栏 ⇒ 明早晨间底图卡只印机器底图(以盘面认线)")
    return out


def _line_cards_for_court_day(
    court_day: str,
) -> tuple[list[dict[str, Any]] | None, str | None, Any]:
    """庭日 ⇒ 服务日(庭日之后第一个交易日)的线卡 · 返 (行, 读失败原因, 服务日)."""
    try:
        from src.db.pool import db_session
        from src.feishu.night_base_map import line_cards
        from src.fetch.object_cards import next_service_date

        with db_session() as conn:
            sd = next_service_date(conn, date.fromisoformat(court_day))
            if sd is None:
                return None, "服务日判不出(交易日历取不到)", None
            return line_cards(conn, sd), None, sd
    except Exception as e:  # noqa: BLE001 · 读不到 ⇒ 卡上如实一行,不毁卡
        logger.warning(f"desk_face_cards · 线卡首屏读取失败 · {type(e).__name__}: {e!s:.100}")
        return None, type(e).__name__, None


def mainline_headline_payload(
    md: str,
    court_day: str,
    *,
    cards: list[dict[str, Any]] | None = None,
    cards_err: str | None = None,
    service_date: Any = None,
    snap: Mapping[str, Any] | None = None,
    pools_lines: list[str] | None = None,
) -> Any:
    """🧭 研判场线卡首屏(纯排版):判断栏读数从 PG(`card_judgement` · 调用方传入)· 终稿只取首屏① 一句(主攻).

    `cards` 没传也没有 `cards_err` ⇒ 当作读取失败(不画成 0 条)。判断栏一条都没有 ⇒ 退到终稿首屏① / 结论段前几行。
    """
    from src.feishu.cards import CardPayload
    from src.feishu.headline import is_conclusion_header, is_machine_line, parse_headline

    if cards is None and cards_err is None:
        cards_err = "没取"
    lines = headline_line_card_lines(cards, cards_err)
    keep: set[int] = {0}
    head = parse_headline(md)
    judged = bool(cards) and any(c.get("judgement") for c in cards or [])
    if head.get("①"):
        keep.add(len(lines))
        lines.append("研判场首屏①:" + headline_slot_line("主攻", head["①"]))
    elif not judged:
        # 退路:结论段前 6 行(认 `## 一 · 结论`)· 机器标记永不上卡
        tail, inside = [], False
        for raw in md.splitlines():
            s = raw.strip()
            if is_conclusion_header(s):
                inside = True
                continue
            if inside and (s.startswith("## ") or s.startswith("# ")):
                break
            if inside and s and not is_machine_line(s):
                tail.append(s)
            if len(tail) >= 6:
                break
        lines.append("· 研判场终稿未写 `## 首屏` · 下面是结论段前几行")
        lines += tail or ["(结论段也没找到 —— 看终稿全文)"]
    # DEC-287 M-3(W1-F F.3)· 读方 ④:板块吸筹前 5 行机械骨架(只印数字 · 读失败如实一行 · 不毁卡)
    try:
        from src.fetch.sector_accumulation import accumulation_card_lines

        lines.extend(accumulation_card_lines(court_day))
    except Exception as e:  # noqa: BLE001
        lines.append(f"💰 板块吸筹:读取失败({type(e).__name__})")
    keep.add(len(lines))
    lines.append(
        f"📎 终稿全文在本机 `var/cowork_outputs/` · 线卡逐格(机器栏 + 判断栏)在研判场页 · "
        f"明早「晨间底图」(庭日 {court_day} · 服务 {service_date or '—'})"
    )
    lines = fit_card_lines(
        lines,
        keep=keep,
        pointer="研判场页线卡块(`query_object_card` kind=line 现查)",
        max_lines=HEADLINE_MAX_LINES,
    )
    from src.feishu import face_views as fv

    state_line = next(
        (ln.strip(" -") for ln in md.splitlines() if "市场状态" in ln and len(ln.strip()) > 6), None
    )
    return CardPayload(
        view=fv.mainline_headline_view(
            court_day=court_day,
            service_date=service_date,
            snap=snap or {},
            cards=cards,
            pools_lines=list(pools_lines or []),
            state_line=state_line,
        ),
        template="C",
        urgency="normal",
        title=f"🧭 研判场线卡首屏 · 庭日 {court_day}",
        info_lines=lines,
        guidance=[
            "几条线有判断栏 · 主攻的线与各自一句(怎样算强 / 怎样算坏 · 机器可判 · 次日收盘后夜里结算)· 最强反方;"
            "线内角色与机器栏逐格在研判场页"
        ],
        project_action_block="🧭 研判场线卡首屏(DEC-287 L-5 · DEC-338)· 判断句 = 线卡判断栏(card_judgement)",
    )


def _night_snap(service_date: Any) -> tuple[dict[str, Any], list[str]]:
    """夜里卡的市场三行与打法表(候选池那几行)· 只读会话 · 读挂 ⇒ 空(卡照推 · 那几格印「—」)."""
    if not service_date:
        return {}, []
    try:
        from src.db.pool import db_session
        from src.feishu import face_views as fv
        from src.feishu.night_base_map import playbook_lines

        sd = (
            service_date
            if isinstance(service_date, date)
            else date.fromisoformat(str(service_date))
        )
        with db_session() as conn:
            conn.execute("SET TRANSACTION READ ONLY")
            snap = fv.market_snapshot(conn, sd)
            try:
                with conn.transaction():
                    pools = playbook_lines(conn, sd)
            except Exception:  # noqa: BLE001
                pools = []
        return snap, pools
    except Exception as e:  # noqa: BLE001
        logger.warning(f"desk_face_cards · 夜卡市场三行读取失败 · {type(e).__name__}: {e!s:.100}")
        return {}, []


def push_mainline_headline(md: str, court_day: str, *, full_url: str | None = None) -> str:
    try:
        from src.feishu.alerts import send_card_with_history

        cards, err, sd = _line_cards_for_court_day(court_day)
        snap, pools = _night_snap(sd)
        return send_card_with_history(
            with_full_link(
                mainline_headline_payload(
                    md,
                    court_day,
                    cards=cards,
                    cards_err=err,
                    service_date=sd,
                    snap=snap,
                    pools_lines=pools,
                ),
                full_url,
            ),
            f"{HEADLINE_KEY}:{court_day}",
        )
    except Exception as e:  # noqa: BLE001
        logger.error(f"desk_face_cards · 研判场首屏推送失败 · {type(e).__name__}: {e!s:.150}")
        return f"failed:{type(e).__name__}"


# ════════════════════════════════════════════════════════════════
# ⚖️ 庭结论卡(D.12 M6 · W0 定:庭终稿保一张手机卡 = `## 结论` 十秒摘要 + 作战计划几行 · 全文进文件)
# ════════════════════════════════════════════════════════════════


def conclusion_lines(md: str, *, limit: int = 6) -> list[str]:
    """终稿结论段前 `limit` 行(认 `## 结论` / `## 一 · 结论`)· 机器标记永不上卡 · 没有该段 ⇒ []."""
    from src.feishu.headline import is_conclusion_header, is_machine_line

    out: list[str] = []
    inside = False
    for raw in str(md or "").splitlines():
        s = raw.strip()
        if is_conclusion_header(s):
            inside = True
            continue
        if inside and (s.startswith("## ") or s.startswith("# ")):
            break
        if inside and s and not is_machine_line(s):
            out.append(s)
        if len(out) >= limit:
            break
    return out


def plan_lines(
    plan: dict[str, Any] | None,
    court_day: str,
    names: dict[str, str] | None = None,
    panic_half: list[dict[str, Any]] | None = None,
) -> list[str]:
    """作战计划几行(纯函数 · W7b):环境档与理由 · 每只持仓的剧本一句 · 恐慌半仓有无 —— 数字从 PG 计划行印,不从终稿抄.

    恐慌半仓(WO-F · 2026-11-27):`panic_half` = 恐慌格那天尾盘买了一半、明天 09:25:40 要答补不补的宽基(`night_base_map.panic_positions`
    · 与夜版账户卡同一个函数)· None = 调用方没读到(卡上写读不到)· 计划行旧列 `panic_legs` 不再读。

    DEC-338 起夜里不出买单 ⇒ 不再印清单码 / 资金优先序 / 首笔合计。计划行没有 ⇒ 如实一行(环境档白天取机器锚 · 行为表二)。
    """
    from src.analytics.env_gear import GEAR_CAP_PCT, gear_label

    nm = names or {}
    if not plan:
        return [
            f"🗺 作战计划:**缺**(庭日 {court_day} 没落 record_battle_plan ⇒ 明天环境档取机器锚 · 持仓剧本照最近一份)"
        ]
    g = str(plan.get("gear_effective") or plan.get("gear") or "")
    reasons = [str(x) for x in (plan.get("gear_reasons") or []) if str(x or "").strip()]
    out = [
        f"🗺 作战计划 {plan.get('plan_date') or '—'} v{plan.get('version') or '—'}:环境档 {gear_label(g)}"
        + (
            f"(顺势账预算 {_pct(GEAR_CAP_PCT.get(g), 0)})"
            if GEAR_CAP_PCT.get(g) is not None
            else ""
        )
        + (" · 理由:" + " / ".join(reasons) if reasons else " · 理由:—(庭没写)")
    ]
    hs = [h for h in plan.get("holdings_scripts") or [] if isinstance(h, dict)]
    out.append(f"持仓剧本 {len(hs)} 只" + ("" if hs else "(没有持仓剧本)"))
    out += [holding_line(h, nm) for h in hs]
    out += panic_half_lines(
        panic_half, "庭卡没读到恐慌半仓(明早晨间底图卡照印)" if panic_half is None else None, nm
    )
    return out


def council_headline_payload(
    md: str,
    court_day: str,
    plan: dict[str, Any] | None,
    names: dict[str, str] | None = None,
    panic_half: list[dict[str, Any]] | None = None,
    extras: Mapping[str, Any] | None = None,
) -> Any:
    from src.feishu.cards import CardPayload

    lines = conclusion_lines(md) or ["(结论段没找到 —— 看终稿全文)"]
    _pl = plan_lines(plan, court_day, names, panic_half)
    # N1(W7b 回修):作战计划一行 · 持仓剧本 · 恐慌半仓整段必留(持仓侧优先 · 装不下先让结论段明细)
    keep = {len(lines) + i for i in range(len(_pl))}
    lines += _pl
    lines.append(
        f"📎 庭终稿全文在本机 `var/cowork_outputs/`(+ `_render/` HTML)· 持仓法庭 / 票卡判断栏 / 五件套在全文(庭日 {court_day})"
    )
    lines = fit_card_lines(
        lines,
        keep=keep | {len(lines) - 1},
        pointer="庭终稿全文 / 庭页持仓块(`query_battle_plan` 现查)",
        max_lines=HEADLINE_MAX_LINES,
    )
    from src.feishu import face_views as fv
    from src.feishu.final_pages import md_bullets, md_section
    from src.feishu.headline import LINE_PICK_KINDS, parse_strongest_picks

    ex = extras or {}
    seg_c: list[str] = []
    on = False
    for ln in md.splitlines():
        if ln.startswith("### ") or ln.startswith("# "):
            on = "段 C" in ln
            continue
        if on and ln.strip():
            seg_c.append(ln.strip())
    return CardPayload(
        view=fv.council_headline_view(
            court_day=court_day,
            plan=plan,
            hs=ex.get("hs") or {},
            names=names or {},
            cap=ex.get("cap"),
            heat=ex.get("heat"),
            picks=[p for p in parse_strongest_picks(md) if p.get("pick_kind") in LINE_PICK_KINDS],
            hard_facts=md_bullets(md_section(md, "硬事实", "上行证伪") or "")[:20],
            seg_c=seg_c[:30],
        ),
        template="C",
        urgency="normal",
        title=f"⚖️ 庭结论 · 庭日 {court_day}",
        info_lines=lines,
        guidance=[
            "十秒摘要 + 作战计划(环境档与理由 · 每只持仓的剧本一句 · 恐慌半仓有无);明早「晨间底图」印线卡要点与持仓逐只"
        ],
        project_action_block="⚖️ 庭结论卡(DEC-287 G-1③ · W0 定 M6)· 判断句 = 终稿结论段原文",
    )


def read_plan_by_court_day(conn: Any, court_day: date) -> dict[str, Any] | None:
    from psycopg.rows import dict_row

    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT * FROM battle_plan_daily WHERE court_day = %s ORDER BY plan_date DESC LIMIT 1",
            (court_day,),
        )
        row = cur.fetchone()
    return dict(row) if row else None


def _council_extras(conn: Any, plan: Mapping[str, Any] | None) -> dict[str, Any]:
    """庭结论卡版面要的读数:每仓两种止损 · 篮子 · 只数上限 · 组合热度(读挂只少那一格)."""
    out: dict[str, Any] = {}
    pd_ = (plan or {}).get("plan_date")
    if not pd_:
        return out
    try:
        from src.feishu import face_views as fv
        from src.feishu.night_base_map import account_night_cells, holdings_cap

        sd = pd_ if isinstance(pd_, date) else date.fromisoformat(str(pd_))
        codes = [
            str(h.get("code"))
            for h in (plan or {}).get("holdings_scripts") or []
            if isinstance(h, dict) and h.get("code")
        ]
        out["hs"] = fv.holdings_snapshot(conn, codes, sd)
        with conn.transaction():
            cells = account_night_cells(conn, sd)
        out["heat"] = (cells.get("account.portfolio_heat") or {}).get("v")
        eq = (cells.get("account.equity") or {}).get("v")
        cap = (cells.get("account.gear_cap_pct") or {}).get("v")
        with conn.transaction():
            out["cap"] = holdings_cap(conn, sd, codes, eq, cap)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"desk_face_cards · 庭卡版面读数失败 · {type(e).__name__}: {e!s:.100}")
    return out


def push_council_headline(md: str, court_day: str, *, full_url: str | None = None) -> str:
    try:
        from src.db.pool import db_session
        from src.feishu.alerts import send_card_with_history

        plan: dict[str, Any] | None = None
        names: dict[str, str] = {}
        panic_half: list[dict[str, Any]] | None = None
        extras: dict[str, Any] = {}
        try:
            with db_session() as conn:
                plan = read_plan_by_court_day(conn, date.fromisoformat(court_day))
                if plan and plan.get("plan_date"):
                    from src.feishu.night_base_map import panic_positions

                    try:
                        with conn.transaction():
                            panic_half = panic_positions(conn, plan["plan_date"])
                    except Exception as e:  # noqa: BLE001 · 恐慌半仓读不到 ⇒ 卡上写读不到
                        logger.warning(
                            f"desk_face_cards · 庭卡恐慌半仓读取失败 · {type(e).__name__}"
                        )
                names = _names(
                    conn,
                    [
                        str(h.get("code"))
                        for h in (plan or {}).get("holdings_scripts") or []
                        if isinstance(h, dict)
                    ],
                )
                extras = _council_extras(conn, plan)
        except Exception as e:  # noqa: BLE001 · 计划读不到 ⇒ 卡上如实印「缺」
            logger.warning(f"desk_face_cards · 庭结论卡读计划失败 · {type(e).__name__}: {e!s:.100}")
        return send_card_with_history(
            with_full_link(
                council_headline_payload(md, court_day, plan, names, panic_half, extras=extras),
                full_url,
            ),
            f"{COUNCIL_KEY}:{court_day}",
        )
    except Exception as e:  # noqa: BLE001
        logger.error(f"desk_face_cards · 庭结论卡推送失败 · {type(e).__name__}: {e!s:.150}")
        return f"failed:{type(e).__name__}"


# ════════════════════════════════════════════════════════════════
# 📕 收盘一页
# ════════════════════════════════════════════════════════════════


#: 卖出腿到价执行官没裁 ⇒ 机器照腿代卖的指令行 task_id(写方 `desk_fill.UNRULED_SELL_TASK_ID` 一处 · 2026-11-12用户拍板)
UNRULED_SELL_TASK = UNRULED_SELL_TASK_ID


#: 收盘一页的指令账读口(当天全部指令 · 按决策时刻排)
#: 🔴 2026-10-23:被 `supersedes` 取代的旧指令(决策已作废)不算一张 —— 视图是全量账、不带作废标,读方自己排除
#: 🔴 2026-11-12 D9(台账 #1174):只排除撤回与被改挂取代;成交冲正(0336 冲正也写作废时刻)照算发出、另列「成交冲正」
#:    —— 与作战台终稿网页数据层一个口径(`dash_cards.directive_counts`)
_SQL_CLOSE_DIRECTIVES = (
    "SELECT decision_id::text AS decision_id, task_id, code, action, playbook_ref, user_response, timing_only, "
    "first_fill_at, fill_status, fill_price, basis_kind, fill_detail->>'reason_cn' AS fill_why, "
    "basis_readings->>'user_words' AS user_words, basis_readings->>'desk_view' AS desk_view, "
    "price_trace->>'entry_class' AS entry_class "
    "FROM v_desk_directive_ledger v WHERE trade_date = %s AND NOT EXISTS ("
    "SELECT 1 FROM decisions x WHERE x.decision_id = v.decision_id AND x.voided_at IS NOT NULL "
    "AND v.fill_status IS DISTINCT FROM 'voided') "
    "ORDER BY decided_at"
)


def directive_tally(rows: list[dict[str, Any]]) -> dict[str, int]:
    """指令账计数(纯函数):发 / 照做 / 否 / 时点不对 / 未回 / 当日成交 · 机器代卖单列.

    🔴 2026-10-30:「认同方向不认同时点」(`timing_only` · DEC-287 D-8 不算否决)单列 —— 10-30 收盘卡把 11:27 四张时点分歧印成「你否 4」。
    🔴 2026-11-12:机器照腿代卖的指令(`task_id='desk_unruled_auto_sell'` · 执行官没裁的卖出腿)不是执行官发的 ⇒
    不进「发 / 成交 / 未成交」,只进 `auto_sell`(与 `dash_cards.directive_bucket` 同一分法)。"""
    t = {
        "n": 0,
        "followed": 0,
        "vetoed": 0,
        "timing": 0,
        "no_reply": 0,
        "filled": 0,
        # DEC-332 ⑤ 直接成交期四类(fill_status 有值的行 · 旧行不进这四格)
        "fs_filled": 0,
        "fs_unfilled": 0,
        "fs_insist": 0,
        "fs_rows": 0,
        "fs_voided": 0,
        "auto_sell": 0,
    }
    # 🔴 2026-11-12 主会话定口径:发 / 成交 / 未成交 / 坚持 / 机器代卖走 `dash_cards.directive_counts`
    #    (作战台网页数据层 / 手机卡同一个函数 · 机器代卖单列 · 不进成交也不进发)
    from src.feishu.dash_cards import directive_bucket, directive_counts

    n = directive_counts(rows)
    t["n"] = int(n["sent"])
    t["auto_sell"] = int(n["auto_sell"])
    t["fs_filled"] = int(n["filled"])
    t["fs_unfilled"] = int(n["unfilled"])
    t["fs_insist"] = int(n["user_insist"])
    t["fs_voided"] = int(n["voided"])
    for r in rows:
        if directive_bucket(r) != "sent":
            continue
        if r.get("fill_status"):
            t["fs_rows"] += 1
            if r.get("first_fill_at"):
                t["filled"] += 1
            continue
        resp = r.get("user_response")
        if resp == "vetoed" and r.get("timing_only"):
            t["timing"] += 1
        elif resp in ("followed", "vetoed", "no_reply"):
            t[str(resp)] += 1
        else:
            t["no_reply"] += 1
        if r.get("first_fill_at"):
            t["filled"] += 1
    return t


#: 当日成交事实:现金账本成交行(`decision_id` 非空 = 未冲正)⋈ 裁决行 · 价 / 股数先取 `record_execution` 最新未冲正条目,
#: 没有才取成交回报通道的 `source_chain` ·
#: 不分账户、不分来源 ——用户自己的成交(`user_dialogue` / `user_adhoc`)与指令后的成交都在这一本账里
_SQL_DAY_FILLS = """
SELECT c.ledger_id, c.code, c.delta, c.reason, c.created_at, c.decision_id::text AS decision_id,
       d.action_type::text AS action_type, d.source,
       d.source_chain->>'price' AS sc_price, d.source_chain->>'quantity_shares' AS sc_shares,
       ex.fill_price, ex.shares AS ex_shares
  FROM cash_ledger c
  LEFT JOIN decisions d ON d.decision_id = c.decision_id
  LEFT JOIN LATERAL (
       SELECT x.e->>'fill_price' AS fill_price, x.e->>'quantity_shares' AS shares
         FROM jsonb_array_elements(
                CASE WHEN jsonb_typeof(d.update_log) = 'array' THEN d.update_log
                     ELSE '[]'::jsonb END) WITH ORDINALITY AS x(e, i)
        WHERE x.e->>'audit' = 'dec128_execution' AND (x.e->>'voided_at') IS NULL
        ORDER BY x.i DESC LIMIT 1) ex ON TRUE
 WHERE c.decision_id IS NOT NULL AND c.created_at >= %s AND c.created_at < %s
 ORDER BY c.created_at, c.ledger_id
"""


def _fnum(v: Any) -> float | None:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if x == x else None


def day_fills(conn: Any, d: date) -> list[dict[str, Any]] | None:
    """北京日 `d` 的成交事实(现金账本 · 未冲正)· 读失败返 None(≠ 今天没成交 · 调用方如实印「读取失败」).

    🔴 2026-10-31 · 数据彻查 T8:收盘一页原来只数「指令账」里 `first_fill_at`(指令发出之后、同码的成交)—— 10-30 XXXXXX 清单项
    「今天已放弃」(上午 82102eae 10:08 撤回)而 14:57用户自己买了 700 股 @N(`user_dialogue`),卡面印
    「今天已放弃 · 当日有成交 0」,把他自己的成交一笔都没算进去。成交以现金账本为准,与指令是否存在无关。
    """
    lo = datetime.combine(d, time(0), tzinfo=_CN_TZ)
    try:
        from psycopg.rows import dict_row

        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(_SQL_DAY_FILLS, (lo, lo + timedelta(days=1)))
            rows = [dict(r) for r in cur.fetchall()]
    except Exception as e:  # noqa: BLE001 · 读不到 ⇒ None,收盘页如实标「成交读取失败」,不画成 0 笔
        logger.warning(f"desk_face_cards · 当日成交读取失败 · {type(e).__name__}: {e!s:.100}")
        return None
    out: list[dict[str, Any]] = []
    for r in rows:
        delta = _fnum(r.get("delta"))
        shares = _fnum(r.get("ex_shares")) or _fnum(r.get("sc_shares"))
        price = _fnum(r.get("fill_price")) or _fnum(r.get("sc_price"))
        ts = r.get("created_at")
        out.append(
            {
                "code": str(r.get("code") or ""),
                "side": "buy" if (delta is not None and delta < 0) else "sell",
                "shares": int(shares) if shares else None,
                "price": price,
                "amount": abs(delta) if delta is not None else None,
                "reason": r.get("reason"),
                "source": r.get("source"),
                "at": ts.astimezone(_CN_TZ).strftime("%H:%M") if isinstance(ts, datetime) else "",
                "decision_id": r.get("decision_id"),
            }
        )
    return out


def fill_body(f: dict[str, Any]) -> str:
    """一笔成交的数量部分 → 「N 股 @N 14:57」(纯函数 · 股数缺就印金额,金额也缺印「股数未记」,不编)."""
    if f.get("shares"):
        qty = f"{f['shares']:,} 股"
    elif f.get("amount"):
        qty = f"{f['amount']:,.0f} 元"
    else:
        qty = "股数未记"
    px = f" @{f['price']:g}" if f.get("price") else ""
    at = f" {f['at']}" if f.get("at") else ""
    return f"{qty}{px}{at}"


def fill_text(f: dict[str, Any]) -> str:
    """一笔成交 → 「买 N 股 @N 14:57」(纯函数)."""
    return f"{'买' if f.get('side') == 'buy' else '卖'} {fill_body(f)}"


def followed_vs_actual_lines(conn: Any, d: date) -> list[str]:
    """还没卖掉的卖出指令:按首条指令价照做 vs 现在 · 金额(设计稿 C1)· 只摆事实,不评价.

    只算手上还有的票;股数按首条指令(取不到按现持)· 同一只不重复算;从上一次这个方向成交之后算起。
    """
    rows = conn.execute(
        """
        SELECT h.code, h.quantity_shares AS held, h.current_price AS px,
               dd.decided_at, dd.quick_check
        FROM holdings h
        JOIN LATERAL (
            SELECT v.decided_at, v.quick_check FROM v_desk_directive_ledger v
            JOIN decisions dv ON dv.decision_id = v.decision_id AND dv.voided_at IS NULL
            WHERE v.code = h.code AND v.action IN ('sell', 'trim', 'clear')
              AND v.trade_date > %(lo)s AND v.trade_date <= %(d)s
              AND v.decided_at > COALESCE(
                (SELECT max(f.created_at) FROM decisions f
                 WHERE f.stock_code = h.code AND f.decision_class = 'execution'
                   AND f.actually_executed IS TRUE AND f.voided_at IS NULL
                   AND f.action_type::text = ANY(%(sell_side)s)),
                '-infinity'::timestamptz)
            ORDER BY v.decided_at LIMIT 1
        ) dd ON true
        WHERE h.closed_at IS NULL AND h.account_id = 'main'
        """,
        {"d": d, "lo": d - timedelta(days=30), "sell_side": list(SELL_SIDE_ACTIONS)},
    ).fetchall()
    out: list[str] = []
    total = 0.0
    for r in rows:
        facts = (r.get("quick_check") or {}).get("facts") or {}
        ref, px = facts.get("ref_price"), r.get("px")
        if not ref or not px:
            continue
        shares = min(int(facts.get("shares") or r["held"]), int(r["held"]))
        diff = shares * (float(ref) - float(px))
        total += diff
        out.append(
            f"{r['code']} 首条 {r['decided_at']:%m-%d %H:%M} 卖 {shares:,} 股 @{float(ref):g} → 现价 {float(px):g} · 差 ¥{diff:+,.0f}"
        )
    if not out:
        return []
    return [
        f"②c 卖出指令照做 vs 实际:{' ∣ '.join(out)} · 合计 ¥{total:+,.0f}(正数 = 照做多留下的钱)"
    ]


#: 暂不卖后再交的到价行(`arrival_router.rehand_held_protects` 落的新到价行带 `facts.rehand_of` = 原到价号)
_SQL_REHAND_N = (
    "SELECT count(*) AS n FROM desk_arrival_pending WHERE trade_date = %s AND facts ? 'rehand_of'"
)


def close_page_counts(conn: Any, d: date) -> dict[str, int | None]:
    """收盘一页计数行的卖出侧那一格(读):暂不卖再交 —— 读不到 ⇒ None(卡上印「—」不画成 0).

    🔴 W7b B4(DEC-338):原「本线确认门拒」「否决 / 未放行拒」两格随夜里买单退场(写口不再产这两种拒单键);
    机器代卖那一格从指令账行(`task_id`)数,不在这里。"""
    from src.fetch.evidence_pack_render import _savepoint

    out: dict[str, int | None] = {"rehand": None}
    try:
        from psycopg.rows import dict_row

        with _savepoint(conn), conn.cursor(row_factory=dict_row) as cur:
            cur.execute(_SQL_REHAND_N, (d,))
            row = cur.fetchone()
        n = (row or {}).get("n") if isinstance(row, dict) else (row[0] if row else None)
        out["rehand"] = int(n) if n is not None else None
    except Exception as e:  # noqa: BLE001 · 表未迁 / 读失败 ⇒ 那一格印「—」
        logger.warning(
            f"desk_face_cards · 收盘计数 rehand 读取失败 · {type(e).__name__}: {e!s:.100}"
        )
    return out


#: 当天到价代卖撤单后余量没有挂单的到价行(D11 · 台账 #1174 · 写方 `desk_fill` 落 `facts.auto_sell.withdrew_remainder`)
_SQL_WITHDREW_REMAINDER = (
    "SELECT arrival_id, code, facts->'auto_sell' AS auto_sell FROM desk_arrival_pending "
    "WHERE trade_date = %s AND jsonb_typeof(facts->'auto_sell') = 'object' "
    "AND (facts->'auto_sell') ? 'withdrew_remainder' ORDER BY arrival_id"
)


def withdrew_remainder_line(conn: Any, d: date) -> str | None:
    """② 机器代卖那一段的一行(D11):当天代卖先撤了到不了价的在途卖单、撤掉的比代卖的多 ⇒ 余量现在没有挂单 ——
    逐只印(哪只 · 余多少股 · 原限价)· 没有 ⇒ None(不印)· 读挂 ⇒ 一行读取失败(不画成没有)."""
    from psycopg.rows import dict_row

    from src.feishu.dash_cards import withdrew_remainder_of, withdrew_remainder_text
    from src.fetch.evidence_pack_render import _savepoint

    try:
        with _savepoint(conn), conn.cursor(row_factory=dict_row) as cur:
            cur.execute(_SQL_WITHDREW_REMAINDER, (d,))
            rows = [dict(r) for r in cur.fetchall()]
    except Exception as e:  # noqa: BLE001 · 只少这一行
        logger.warning(f"desk_face_cards · 代卖撤单余量读取失败 · {type(e).__name__}: {e!s:.100}")
        return f"②d 代卖撤单后的余量:读取失败({type(e).__name__})· 现查 desk_arrival_pending"
    found = [
        (str(r.get("code") or ""), rem)
        for r in rows
        if (rem := withdrew_remainder_of(r.get("auto_sell"))) is not None
    ]
    if not found:
        return None
    names = _names(conn, sorted({c for c, _ in found}))
    return (
        "②d 代卖撤单后余量没有挂单(机器不重挂 · 已叫醒执行官 · 重不重挂由执行官定):"
        + " ∣ ".join(
            f"{c} {names.get(c, '')} {withdrew_remainder_text(rem)}".replace("  ", " ")
            for c, rem in found
        )
    )


def era_counts_text(auto_sell: int, counts: dict[str, int | None]) -> str:
    """② 计数行尾巴(纯函数 · 直接成交期才有):机器代卖 N · 暂不卖再交 N · 读不到的格印「—」."""

    def v(x: int | None) -> str:
        return "—" if x is None else str(x)

    return f" · 机器代卖 {auto_sell} · 暂不卖再交 {v(counts.get('rehand'))}"


# ════════════════════════════════════════════════════════════════
# 📕 收盘一页第一屏 = 机会账(W7b B4 · W3 表 `opportunity_ledger_daily` / `opportunity_baseline_daily`)
# ════════════════════════════════════════════════════════════════

#: 执行官那一栏五选一(`opportunity_ledger.OUTCOMES` · 12-03 C-2 加无人值守)→ 中文
OPPORTUNITY_OUTCOME_ZH: dict[str, str] = {
    "bought": "买了",
    "passed": "放过",
    "blocked": "被拒",
    "unseen": "没看见",
    # 🔴 全盘复盘 12-03 C-2(M121):那一场执行官不在场 ⇒ 无人值守(不再印成「没看见」)
    "unattended": "无人值守",
}
#: 四条朴素基线(`opportunity_ledger.BASELINES`)→ 中文
OPPORTUNITY_BASELINE_ZH: dict[str, str] = {
    "tail_two": "尾盘等权买线内前两只",
    "tail_etf": "尾盘买线 ETF",
    "leader_reseal": "龙头首次回封买",
    "none": "不做",
}
#: 之后表现的四格(`opportunity_ledger.RET_COLS` 的值)→ 中文
OPPORTUNITY_RET_ZH: tuple[tuple[str, str], ...] = (
    ("ret_to_close", "到收盘"),
    ("ret_to_o1", "次日开"),
    ("ret_to_c1", "次日收"),
    ("ret_to_c3", "第 3 日收"),
)
#: 收盘一页 15:10 与机会账作业 `opportunity_ledger_close` 同一分钟触发 ⇒ 本卡作业等它这一轮落库(有上限 · 超时照推并写明)
#:   (接缝:`src/scheduler/job_dependencies.py` 该登一条 wait 依赖 · wait_fn = 本常量名 · 文件不在 W7b 文件集,回执交主会话登)
OPPORTUNITY_WAIT_S = 240
OPPORTUNITY_WAIT_STEP_S = 15


def opportunity_summary(conn: Any, d: date) -> dict[str, Any] | None:
    """当天机会账汇总 —— 🔴 DEC-341 派工单 E2 起名单七类 · 实现在 `close_page_ledger.ledger_summary`(收盘一页第一屏归记分侧)."""
    from src.fetch.close_page_ledger import ledger_summary

    return ledger_summary(conn, d)


def opportunity_lines(summary: dict[str, Any] | None, *, err: str | None = None) -> list[str]:
    """收盘一页第一屏(纯函数)—— 🔴 DEC-341 派工单 E2 起七类名单 · 「到收盘」15:10 印「待补」· 实现在 `close_page_ledger.ledger_lines`."""
    from src.fetch.close_page_ledger import ledger_lines

    return ledger_lines(summary, err=err)


def _wait_opportunity_ledger(d: date, *, max_s: int = OPPORTUNITY_WAIT_S) -> str | None:
    """等 `opportunity_ledger_close` 这一轮(北京今天)落回执 · 有上限 · 返 None = 等到了 / 一句超时说明."""
    import time as _time

    from src.db.job_receipts import latest_receipt
    from src.db.pool import db_session

    waited = 0
    while True:
        try:
            with db_session() as c:
                r = latest_receipt(c, "opportunity_ledger_close")
            st = (r or {}).get("started_at")
            if r is not None and isinstance(st, datetime) and st.astimezone(_CN_TZ).date() == d:
                return None
        except Exception as e:  # noqa: BLE001 · 回执读不到 ⇒ 不等 · 照推(卡上第一屏照实写)
            return f"机会账作业回执读不到({type(e).__name__})"
        if waited >= max_s:
            return f"等机会账作业 {max_s} 秒没等到这一轮的回执"
        _time.sleep(OPPORTUNITY_WAIT_STEP_S)
        waited += OPPORTUNITY_WAIT_STEP_S


def close_page_payload(conn: Any, d: date, *, now: datetime | None = None) -> Any:
    """📕 收盘一页(W7b B4):第一屏 = 机会账 · ② 指令账 · ②d 代卖撤单余量 · ②c 卖出照做 vs 实际 · 指令明细 · ②b 当日成交 · ③ 底线.

    🔴 原 ① 清单段(清单每只结果 · 状态 · 收盘涨跌)与按清单票数的涨跌幅口径行随清单退场(DEC-338);尾段两格删(DEC-338 · 本线确认门拒 ·
    否决 / 未放行拒);②b 成交不再按清单内 / 清单外打标(DEC-338)。卖出侧(机器代卖 · 暂不卖再交 · 照做 vs 实际 · 撤单余量)一字不动。
    """
    from psycopg.rows import dict_row

    from src.db.battle_plan import battle_plan_snapshot
    from src.feishu.cards import CardPayload
    from src.feishu.directive_view import entry_class_text

    _ = now
    snap = battle_plan_snapshot(conn, d)
    # 🔴 2026-10-31 · 当日成交以现金账本为准(含用户坚持 / 应急更正那几笔)—— 见 `day_fills`
    fills = day_fills(conn, d)
    names = _names(conn, sorted({str(fl["code"]) for fl in fills or []}))
    opp_err: str | None = None
    try:
        opp = opportunity_summary(conn, d)
    except Exception as e:  # noqa: BLE001 · 只少第一屏 · 不毁整卡(读挂 ≠ 还没出)
        logger.warning(f"desk_face_cards · 机会账读取失败 · {type(e).__name__}: {e!s:.100}")
        opp, opp_err = None, type(e).__name__
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            _SQL_CLOSE_DIRECTIVES,
            (d,),
        )
        drs = [dict(r) for r in cur.fetchall()]
    t = directive_tally(drs)
    wds = [x for x in snap.get("directives") or [] if x.get("withdrawn")]
    f = snap.get("floors") or {}
    g = snap.get("gear") or {}
    pos = position_readings(conn, g.get("cap_pct"))
    from src.core.exec_era import auto_fill_on

    # 🔴 2026-11-12:直接成交期按交易日认(原按「有没有带成交状态的指令行」认 ⇒ 当天一张指令都没有时印回旧口径)
    fill_era = bool(t["fs_rows"]) or auto_fill_on(d)
    lines = opportunity_lines(opp, err=opp_err)
    n_opp = len(lines)
    _opp_lines = list(lines)
    lines.append(
        f"② 指令账(直接成交期):发 {t['n']} · 成交 {t['fs_filled']} · 未成交 {t['fs_unfilled']}"
        + (f" · 成交冲正 {t['fs_voided']}" if t["fs_voided"] else "")
        + (f" ·用户坚持 {t['fs_insist']}" if t["fs_insist"] else "")
        + (f" · 执行官撤回 {len(wds)}" if wds else "")
        + (era_counts_text(t["auto_sell"], close_page_counts(conn, d)) if auto_fill_on(d) else "")
        if fill_era
        # 旧口径(直接成交期 2026-11-12 之前 · 那时由用户下单 · 卡上有照做 / 否决 / 未回三态)
        else f"② 指令账(旧口径 · 那时由用户下单):发 {t['n']} · 照做 {t['followed']} · 否决 {t['vetoed']}"
        + (f" · 时点不对 {t['timing']}" if t["timing"] else "")
        # 🔴 2026-10-31:「当日有成交」原指「指令发出之后同码的成交」,读起来像全天成交 ⇒ 改名「指令后有成交」,
        #    当天实际成交另列 ②b
        + f" · 未回 {t['no_reply']} · 指令后有成交 {t['filled']}"
        + (f" · 执行官撤回 {len(wds)}" if wds else "")
    )
    # D11:机器代卖那一段 —— 撤单后余量没有挂单的逐只印(紧跟 ② · 超长时必留)
    wr_line = withdrew_remainder_line(conn, d)
    if wr_line:
        lines.append(wr_line)
    try:
        lines.extend(followed_vs_actual_lines(conn, d))
    except Exception as e:  # noqa: BLE001 · 只印的读数
        lines.append(f"②c 照做 vs 实际:读取失败({type(e).__name__})")
    # 指令明细紧跟 ② (2026-10-30:原来排在 ③ 底线之后,读起来像底线的明细)
    for r in drs:
        auto = str(r.get("task_id") or "") == UNRULED_SELL_TASK
        ref = r.get("playbook_ref") or (
            f"入场 {entry_class_text(r.get('entry_class'))}" if r.get("entry_class") else "—"
        )
        if r.get("fill_status") or auto:
            fs = str(r.get("fill_status") or "")
            txt = (
                f"成交 @{float(r['fill_price']):g}"
                if fs == "filled" and r.get("fill_price") is not None
                else {
                    "filled": "成交",
                    "expired_unfilled": "当日未成交",
                    "resting": "挂着",
                    "voided": "成交冲正",
                    "withdrawn": "已撤回",
                }.get(fs, fs or "成交状态未记")
            )
            if fs in ("resting", "expired_unfilled") and r.get("fill_why"):
                txt += f"({r['fill_why']})"
            lines.append(
                f"　· {r['code']} {r['action']} · "
                + ("🤖 机器代卖(执行官没裁 · 照腿)" if auto else ref)
                + f" · {txt}"
                + (" ·用户坚持" if str(r.get("basis_kind") or "") == "user_insist" else "")
                + f" · 指令 {str(r['decision_id'])[:8]}"
            )
            if str(r.get("basis_kind") or "") == "user_insist":
                from src.db.desk_act import user_insist_line

                lines.append(
                    "　　"
                    + user_insist_line(r.get("user_words"), r.get("desk_view"), what="执行")
                )
            continue
        resp = r.get("user_response")
        resp_txt = (
            "时点不对(认同方向)"
            if resp == "vetoed" and r.get("timing_only")
            else {"followed": "照做", "vetoed": "否决", "no_reply": "未回"}.get(str(resp), "未回")
        )
        lines.append(
            f"　· {r['code']} {r['action']} · {ref} · 回应 {resp_txt}(旧口径)"
            + (" · 有成交" if r.get("first_fill_at") else "")
            + f" · 指令 {str(r['decision_id'])[:8]}"
        )
    for w in wds:
        note = str(w.get("response_note") or "")
        insisted = note.startswith("用户坚持撤回:")
        lines.append(
            f"　· ↩ {w.get('code')} {w.get('action')} · "
            + ("用户坚持撤回" if insisted else "执行官撤回")
            + f" {str(w.get('withdrawn_at') or '')[11:16] or '?'}"
            + ("" if insisted else f" · {str(w.get('withdraw_reason') or '')[:60]}")
            + f" · 指令 {str(w.get('decision_id') or '')[:8]}"
        )
        if insisted:
            from src.db.desk_act import user_insist_line

            lines.append(
                "　　"
                + user_insist_line(
                    note.removeprefix("用户坚持撤回:"), w.get("withdraw_reason"), what="撤回"
                )
            )
    # 必留:第一屏机会账头一行 · ② · ②b · ③ —— 明细多到超长时只挪逐条明细
    keep: set[int] = {0, n_opp, len(lines), -1}
    if wr_line:
        keep.add(n_opp + 1)  # ②d 代卖撤单余量(余量没有挂单 · 必留)
    if fills is None:
        lines.append("②b 当日成交:读取失败(现金账本没读到 · 不是 0 笔)")
    else:
        n_buy = sum(1 for fl in fills if fl["side"] == "buy")
        lines.append(
            f"②b 当日成交(现金账本 · 机器按指令记的与应急更正都在):买 {n_buy} 笔 · 卖 {len(fills) - n_buy} 笔"
            + ("" if fills else " · 今天没有成交")
        )
        for fl in fills:
            c = str(fl["code"])
            lines.append(
                f"　· {c} {names.get(c, '')} {fill_text(fl)}"
                + (f" · 来源 {fl['source']}" if fl.get("source") else "")
                + (f" · 指令 {str(fl['decision_id'])[:8]}" if fl.get("decision_id") else "")
            )
    lines.append(
        # DEC-332 §5.3:全部持仓都算(档位管全部实仓 · 与晨间卡 / 快核同一把尺)
        f"③ 底线:实仓 {_pct(pos.get('pos_pct'))} / 档位上限 {_pct(g.get('cap_pct'), 0)}"
        f"({g.get('effective_label') or '—'})"
        + f" · 当日 {_pct(f.get('day_pnl_pct'), 2)}(停手线 −5%)· 本周停手 {'⛔' if f.get('week_stop_active') else '未触发'}",
    )
    # 明细多到要截 ⇒ 挪中间的逐条明细,第一屏头 · ② · ②b · ③ 必须留(原来 `lines[:38] + lines[-2:]` 静默切)⇒ 原位置一行指针
    lines = fit_card_lines(
        lines,
        keep=keep,
        pointer="本地作战面板指令账 / 作战台下午场终稿(`query_battle_plan` 现查)· 机会账逐格在庭页复盘块",
        max_lines=CLOSE_MAX_LINES,
    )
    _cp_view = None
    try:
        _cp_view = _close_page_view(
            conn, d, f=f, pos=pos, g=g, drs=drs, opp_lines=_opp_lines, floor_line=lines[-1]
        )
    except Exception as e:  # noqa: BLE001 · 版面读挂 ⇒ 通用版面照推(原文行全在)
        logger.warning(
            f"desk_face_cards · 收盘一页版面失败(退通用版面)· {type(e).__name__}: {e!s:.120}"
        )
    return CardPayload(
        view=_cp_view,
        template="E",
        urgency="normal",
        title=f"📕 收盘一页 · {d}",
        info_lines=lines,
        guidance=[
            "第一屏机会账(当天盘面给过什么 · 执行官那一栏 · 四条朴素基线 · 未扣费是上界)· 指令账 · 底线;"
            "到价裁定逐条与当晚复盘在庭页"
        ],
        project_action_block="📕 收盘一页(DEC-287 L-5 · 0-LLM)· 现查 `query_battle_plan` · 机会账读 opportunity_ledger_daily",
    )


#: 收盘一页「放过的主线龙头前排之后怎样」最近几条(`desk_selfcheck.FWD5_RECENT_N` 同口径 · 只读)
_SQL_PASSED_AFTER = (
    "SELECT trade_date, code, line_key, role, fwd5_stock_pct, fwd5_basket_pct FROM opportunity_ledger_daily "
    "WHERE desk_outcome = 'passed' AND role = ANY(%s) AND fwd5 IS NOT NULL AND NOT (fwd5 ? 'skip') AND trade_date <= %s "
    "ORDER BY trade_date DESC, code LIMIT 6"
)
#: 线级放过(那一行没点任何票 · 按线计 · 路 C 续做二 · `opportunity_ledger_daily.line_pass_n`)
_SQL_LINE_PASS = (
    "SELECT count(DISTINCT line_key) AS n_lines, COALESCE(sum(DISTINCT line_pass_n), 0) AS n_rows "
    "FROM opportunity_ledger_daily WHERE trade_date = %s AND line_pass_n > 0"
)


def _close_page_view(
    conn: Any,
    d: date,
    *,
    f: Mapping[str, Any],
    pos: Mapping[str, Any],
    g: Mapping[str, Any],
    drs: list[dict[str, Any]],
    opp_lines: list[str],
    floor_line: str,
) -> dict[str, Any]:
    """收盘一页卡片 2.0 版面的读数(第一把尺 · 中证1000 · 只数上限 · 线级放过 · 放过的龙头前排之后)· 每段读挂只少那一格."""
    from psycopg.rows import dict_row

    from src.feishu import face_views as fv
    from src.feishu.final_pages_data import _ruler_closed_on
    from src.feishu.night_base_map import held_codes, holdings_cap

    def _safe(fn: Any, default: Any) -> Any:
        try:
            with conn.transaction():
                return fn()
        except Exception as e:  # noqa: BLE001
            logger.warning(
                f"desk_face_cards · 收盘一页版面一格读挂 · {type(e).__name__}: {e!s:.100}"
            )
            return default

    ruler = _safe(lambda: _ruler_closed_on(conn, d), [])

    def _bench() -> Any:
        from src.fetch.holding_basket import _bench_pct

        return _bench_pct(conn, d)

    held = _safe(lambda: held_codes(conn), None)
    cap = _safe(
        lambda: holdings_cap(conn, d, held or [], pos.get("equity"), g.get("cap_pct")), None
    )

    def _line_pass() -> tuple[int, int] | None:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(_SQL_LINE_PASS, (d,))
            r = cur.fetchone() or {}
        return int(r.get("n_lines") or 0), int(r.get("n_rows") or 0)

    def _after() -> list[str]:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(_SQL_PASSED_AFTER, (["leader", "front"], d))
            rows = [dict(r) for r in cur.fetchall()]
        nm = _names(conn, sorted({str(r["code"]) for r in rows}))
        return [
            f"· {r['trade_date']} {r['code']} {nm.get(str(r['code']), '')}({r['role']} · {r['line_key']}):"
            f"票 {'—' if r.get('fwd5_stock_pct') is None else f'{float(r["fwd5_stock_pct"]):+.2f}%'}"
            f" · 篮子 {'—' if r.get('fwd5_basket_pct') is None else f'{float(r["fwd5_basket_pct"]):+.2f}%'}(之后 5 日)"
            for r in rows
        ]

    codes = sorted({str(r.get("code")) for r in [*drs, *ruler] if r.get("code")})
    return fv.close_page_view(
        d=d,
        floors=f,
        equity=pos.get("equity"),
        bench_pct=_safe(_bench, None),
        held_n=len(held) if held is not None else None,
        cap_n=(cap or {}).get("n"),
        ruler=ruler,
        names=_safe(lambda: _names(conn, codes), {}),
        directives=drs,
        opp_lines=opp_lines,
        floor_line=floor_line,
        line_pass=_safe(_line_pass, None),
        passed_after=_safe(_after, []),
    )


def run_close_page(
    d: date | None = None, *, push: bool = True, wait: bool = False
) -> dict[str, Any]:
    from src.db.pool import db_session

    day = d or today_cn()
    out: dict[str, Any] = {"date": day.isoformat()}
    if wait:
        out["opportunity_wait"] = _wait_opportunity_ledger(day) or "ok"
    with db_session() as conn:
        payload = close_page_payload(conn, day)
    out["lines"] = len(payload.info_lines)
    if push:
        from src.feishu.alerts import send_card_with_history

        out["pushed"] = send_card_with_history(payload, f"{CLOSE_KEY}:{day.isoformat()}")
    return out


@scheduled_job(
    trigger="cron",
    operation="close_page",
    trading_day_only=True,
    hour=15,
    minute=10,
    day_of_week="mon-fri",
)
def job_close_page() -> dict[str, Any]:
    """每交易日 15:10 · 📕 收盘一页(DEC-287 L-5 · 第 ① 档进手机)· 先等同分钟的机会账作业这一轮落库(有上限)."""
    return run_close_page(wait=True)


#: 一张卡当天该不该有(键前缀 · 卡名):今日作战面带版本后缀(`:mech:v2` / `:sentinel:v2`)⇒ 按前缀认
#: 18:20 日报【作战面送达】的期望集合(W7b B7:跟 B2 / B3 改名 · 键沿用 · 三张都还在推)
_DELIVERY_CARDS: tuple[tuple[str, str], ...] = (
    ("mainline_headline:", "研判场线卡首屏"),
    ("battle_face:", "晨间底图卡"),
    ("close_page:", "收盘一页"),
)
_NO_HEADLINE_MARK = "终稿未写 `## 首屏`"


def delivery_problems(
    rows: list[dict[str, Any]],
    *,
    include_close: bool = True,
    task_stopped: dict[str, tuple[str, ...]] | None = None,
) -> list[str]:
    """三张作战面卡当天的问题(纯函数):缺卡 · 没送到 · 终稿没写首屏 · 无问题 ⇒ [].

    `rows` = 当天创建的卡(`alert_key` / `delivery_status` / `body`);同一张卡重推多次,有一次送到就算到。
    `task_stopped` = {卡前缀: 停用的任务}(`stopped_writers.task_stopped_products`)—— 产卡的任务停用那几天缺卡是停用的
    必然后果,不判(台账 M052 · 2026-12-03);那天真推了照常核送达。
    """
    from src.feishu.tiers import delivered_ok

    out: list[str] = []
    for prefix, name in _DELIVERY_CARDS:
        if prefix == "close_page:" and not include_close:
            continue
        mine = [r for r in rows if str(r.get("alert_key") or "").startswith(prefix)]
        if not mine and task_stopped and prefix in task_stopped:
            continue
        if not mine:
            out.append(f"{name} 没推")
            continue
        if not any(delivered_ok(r.get("delivery_status")) for r in mine):
            out.append(f"{name} 没送到({mine[-1].get('delivery_status')})")
        if any(_NO_HEADLINE_MARK in str(r.get("body") or "") for r in mine):
            out.append(f"{name} 的终稿没写首屏")
    return out


def render_delivery_digest(day: date) -> list[str]:
    """18:20 日报【作战面送达】(2026-11-01 由周会手工核对改机器每天核)· 非交易日不印."""
    from src.calendar import trade_calendar as tc
    from src.db.pool import db_session

    if not tc._CALENDAR_IN_MEMORY:
        tc.load_calendar_into_memory([day.year])
    if not tc.is_trading_day(day):
        return []
    with (
        db_session() as conn,
        conn.execute(
            "SELECT alert_key, delivery_status, body FROM alert_history "
            "WHERE (created_at AT TIME ZONE 'Asia/Shanghai')::date = %s "
            "AND (alert_key LIKE 'mainline_headline:%%' OR alert_key LIKE 'battle_face:%%' "
            "OR alert_key LIKE 'close_page:%%') ORDER BY created_at",
            (day,),
        ) as cur,
    ):
        rows = [dict(r) for r in cur.fetchall()]
    from src.fetch.stopped_writers import task_stopped_products

    stopped = {k: v for k, v in task_stopped_products().items() if k.endswith(":")}
    problems = delivery_problems(rows, task_stopped=stopped)
    idle = [
        f"{name} · 任务停用 · 不判({'/'.join(stopped[prefix])})"
        for prefix, name in _DELIVERY_CARDS
        if prefix in stopped
        and not any(str(r.get("alert_key") or "").startswith(prefix) for r in rows)
    ]
    idle_txt = ("(" + " · ".join(idle) + ")") if idle else ""
    if not problems:
        return [
            "",
            ("【作战面送达】其余卡都到了" if idle else "【作战面送达】三张卡都到了") + idle_txt,
        ]
    return ["", "【作战面送达】🔴 " + " · ".join(problems) + idle_txt]


__all__ = [
    "CLOSE_KEY",
    "FACE_KEY",
    "HEADLINE_KEY",
    "battle_face_payload",
    "battle_face_pushed_today",
    "close_page_counts",
    "opportunity_lines",
    "opportunity_summary",
    "close_page_payload",
    "decide_first_line",
    "delivery_problems",
    "directive_tally",
    "era_counts_text",
    "fit_card_lines",
    "holding_line",
    "job_close_page",
    "line_card_lines",
    "mainline_headline_payload",
    "plan_lines",
    "headline_line_card_lines",
    "position_readings",
    "push_battle_face",
    "push_mainline_headline",
    "render_delivery_digest",
    "read_final",
    "run_close_page",
]
