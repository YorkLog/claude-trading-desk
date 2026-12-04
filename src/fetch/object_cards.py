"""四张对象卡(重大修复 W3 第 2 · 3 组 · W0-SPEC §1.5 · §3 行为表二 · 表 `object_card_night` · 迁移 0341 · DEC-338).

## 它治什么

夜里加工最到位的东西(证据包)白天读不到 —— 没有任何读口,执行官只能自己手算。对象卡把夜里的加工摆成白天读得到的四张卡:
**账户卡 · 市场卡 · 线卡 · 票卡**,每一格都是读数格(`src/mcp_shared/cells.py` · 值 · 单位 · 数据日 · 截点 · 来源 · 缺失语义 · 陈旧),
格名 = 读数字典的键(`config/reading_dictionary.yaml`);一仓一行 / 一天一格的格名写 `<键>:<代码或日期>`(冒号前仍是字典键)。

- **夜版**(`build_night_cards(conn, service_date, as_of)`)落 `object_card_night`,由 0-LLM 作业在收盘后的机器链尾出
  (23:40 · 证据包 20:08 与夜链前重建 23:35 之后 · 硬事实 23:05 之后)、次晨 07:20 再出一次(把隔夜新落的硬事实与公告带进票卡)。
  **夜链跑不跑都出**:卡不读判断栏;判断栏(`card_judgement`)由读口在读的那一刻并上。
- **此刻版**(`build_now_card(...)` · 第 3 组)不落表,读口现拼。

## 每张卡盖什么 · 原料从哪来(复用现成函数,不另算一遍)

| 卡 | 盖谁 | 原料(现成函数 / 表) |
|---|---|---|
| 账户 | 一张 | `account_equity_daily`(收盘权益)· `desk_floors.equity_baselines` / `pnl_vs` / `week_stop_active`(停手线同一口径)·
  作战计划行(有效档 · 恐慌腿 · 持仓剧本)· 机器锚 `env_gear_daily`(计划行缺时兜档 · 行为表二)· `env_gear.gear_cap` · 持仓 · `holdings.sellable_shares_today` ·
  卖出腿(`trigger_ledger` · 跌破腿 = 生效止损 · 涨过腿 = 兑现复核位)· 论点 `holding_thesis` · 成员表收盘那一拍(所属线)· 线 × 时刻收盘那一拍(线状态)·
  每仓「我的篮子」(`holding_basket.basket_of_cycle` · `basket_daily_latest` · 此刻版另读 `basket_tick` · 接缝评审 M-1)· 第一把尺在持行(`trade_ruler.latest_rows`) |
| 市场 | 一张 | `env_gear_daily`(十一个收盘信号 · 机器锚)· `sentiment_phase_daily` · `market_state_daily`(研判场状态句)· S0 板块强度(`intraday_analysis` · `s0_readings_5min`)· 事件日历 |
| 线 | 主线页前十 ∪ 升温线(冒头候选页 `emergent_candidates_daily` 里不在前十的线 · W0-SPEC §6.1「冒头候选页留作线卡的一个来源」)∪ 这个服务日研判场写了线卡判断栏的线(工单 2026-11-24 第二轮 R11 · `night_line_set` 第三路 · 只多线卡、不扩票卡面)|
  线 × 时刻收盘那一拍(`line_tick_5min`)· 主线页近 10 个页日的归属涨停家数 · `line_burst.load_line_burst`(延续档 · 新爆线 · 前排)|
| 票 | 持仓 ∪ 各线前排(主线页 `line_burst.front_codes` ∪ 成员表里的龙头 / 前排 / 中军)∪ 有夜里论点的票 |
  成员表收盘那一拍(`line_member_tick`)· 硬事实(只经 `hard_facts.latest_facts`)· 未来 5 个交易日的事件 · 群体基率(只经 `form_base_rate` · 背景)·
  质押平仓线(库里没有 ⇒ 恒 `not_collected`)|

## 缺什么怎么写(缺 ≠ 0)

- 某个原料没有 ⇒ 只有那几格 `missing`(其余格照出);`inputs` 记每个上游作业截至 `as_of` 最近一条回执(没有 ⇒ `no_receipt`),
  那几格的 `note` 点名是哪个作业没跑 / 没覆盖到数据日。
- 夜版格的陈旧:数据日早于「服务日的上一交易日」⇒ `stale=true`(`cells.mark_stale` · 期望数据日 = 上一交易日);
  本来就不是当天的格(上周基准权益 · 近 10 日序列 · 剧本日期 · 硬事实列表)不判陈旧。
- 一格的值不合法(单位值域外 · 非有限数)⇒ 那一格写 `unknown` 并在 `note` 里写原因,不拖垮整张卡。

## 纯函数约束(W0-SPEC §0 第 2 条)

构建函数只读库里时间戳 ≤ `as_of` 的行(有时间戳列的表都按它过滤)· 不读墙钟 · 不调实时行情口 · 不自己取连接(作业层才取)。
局限如实写:`holdings` / `accounts` 是现状表(股数、现金没有历史行)· `account_equity_daily` 按数据日读、不看算出时刻。
"""

from __future__ import annotations

import json
import math
from collections.abc import Iterable, Mapping, Sequence
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Any, cast

from psycopg.rows import dict_row

from src.core.logging import get_logger
from src.core.time_utils import _CN_TZ  # noqa: PLC2701
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

KINDS: tuple[str, ...] = ("account", "market", "line", "stock")
#: 账户卡 · 市场卡的 object_key(迁移 0341 列注释)
SINGLE_KEY = "_"
ACCOUNT_ID = "main"
#: 线卡盖主线页前几名(W0-SPEC §1.5 线卡「夜版盖主线页前十与升温线」· 判据五件见种子 `object_cards.NIGHT_LINE_PAGE_ROWS`)
NIGHT_LINE_PAGE_ROWS = 10
#: 线卡近几个页日的封板家数序列(W0-SPEC §1.5「近 10 日封板家数序列」)
SEALED_SERIES_DAYS = 10
#: 票卡 · 市场卡的事件窗(服务日起几个交易日 · W0-SPEC §1.5「未来 5 个交易日的事件」)
EVENT_AHEAD_TD = 5
#: 持仓剧本往回找几个交易日(W0-SPEC §3 行为表二「缺持仓剧本 ⇒ 回退到最近一份带这只票剧本的计划行 · 至多 5 个交易日」)
SCRIPT_LOOKBACK_TD = 5
#: 线前排在成员表里认哪几种角色
FRONT_ROLES: tuple[str, ...] = ("leader", "front", "core")
#: 票卡来由(`stock.card_reason`)里「研判场线卡点了它的角色」那一种(N10 → #1291 · 补建作业 `object_cards_backfill` 补 /
#: 整份重建时收进名单 · 写口不当场建)
REASON_LINE_ROLE = "line_role"
#: 票卡来由里「有夜里论点(票卡判断栏)」那一种(整份建卡的名单与补建作业同一个词 · #1291)
REASON_THESIS = "thesis"
#: 板块强度榜每类取前几
BOARD_TOP_N = 5
#: 盘中读数作业(读数格 · 线 × 时刻 · 成员表都在它那一拍里建 · W0-SPEC §1.4)
JOB_LINE_TICKS = "intraday_readings_job"

#: 这几格不是「截至 as_of」的点时刻值(原料函数不收 as_of 或表是一天一行 / 一票一行的现值表 · 不归 W3 · 加不了界)⇒
#:   卡的 `inputs.not_point_in_time` 照这里点名(重大修复 W3 回修 4 · 回执「读时刻纯度」节)。线上夜卡 / 此刻卡的
#:   as_of 就是构建那一刻,读到的就是那一刻的值;只有回放到过去某一刻时这几格会混进 as_of 之后的数据。
NOT_POINT_IN_TIME: dict[str, dict[str, str]] = {
    "account": {
        "account.positions": "holdings 是现值表(一票一行原地改)· 回放到过去某一刻读到的是构建那一刻的持仓",
    },
    "line": {
        "line.streak_tier": "src.analytics.line_burst.load_line_burst 读前置页日不带写入时刻界(函数不收 as_of)",
        "line.is_new_burst": "src.analytics.line_burst.load_line_burst 读前置页日不带写入时刻界(函数不收 as_of)",
    },
    "stock": {
        "stock.form_base_rate": "src.db.form_base_rate.form_base_rate 不收 as_of · 群体基率用全样本(含 as_of 之后的交易日)",
    },
}

#: 各张卡依赖的上游作业(`inputs` 记它们截至 as_of 最近一条回执)
CARD_JOBS: dict[str, tuple[str, ...]] = {
    "account": ("account_equity_eod", "market_panorama", JOB_LINE_TICKS),
    "market": ("market_panorama", "market_state", "sentiment_phase_verify", JOB_LINE_TICKS),
    "line": ("market_mainline_daily_final", "emergent_candidates", JOB_LINE_TICKS),
    "stock": (JOB_LINE_TICKS, "hard_facts_nightly", "hard_facts_morning", "event_calendar_machine"),
}

#: `line_tick_5min` 收盘那一拍 ⇒ 线卡的格(列 = 字典键 `line.<列>`)
LINE_TICK_COLS: tuple[str, ...] = (
    "n_members",
    "n_members_ruled",
    "n_members_inferred",
    "n_sealed",
    "n_broken",
    "n_resealed",
    "n_new_sealed_15m",
    "n_limit_down",
    "member_pct_median",
    "member_up_share",
    "amount_ratio_same_time",
    "leader_code",
    "leader_state",
    "etf_code",
    "etf_rel_strength",
    "etf_amount_ratio_5m",
    "state_classes",
    "line_state",
    # 全盘复盘 12-03 第 1 层 A1 / B1(迁移 0355)· 收尾 A ②:线卡 / 簇卡 / 板块卡补宽度 · 5 / 20 日等权涨幅 · 榜名次(字典 `line.<列>`)
    "width",
    "n_active",
    "over_share",
    "eq5_pct",
    "eq20_pct",
    "amount_share",
    "front_streak",
    "board_rank",
)
#: 竞价那一拍的三个数
LINE_AUCTION_COLS: tuple[str, ...] = (
    "auction_n_limit_up",
    "auction_n_gap_ge5",
    "auction_median_gap_pct",
)
#: `line_member_tick` 收盘那一拍 ⇒ 票卡的格(列 = 字典键 `stock.<列>`)
MEMBER_COLS: tuple[str, ...] = (
    "line_key",
    "role",
    "home_basis",
    "pct_change",
    "dist_to_limit_pct",
    "rel_to_line_pct",
    "seal_rank",
    "dist_vwap_pct",
    "dist_prev_close_pct",
    "dist_ignition_pct",
    "buyability",
    "min_above_vwap",
    "drawdown_from_high_pct",
    "seg_vol_ratio",
    "cum_vol_ratio_same_time",
    "form_reseal",
    "form_absorb",
    "form_weak_to_strong",
    "form_breakout",
    "form_tail",
    "lot_amount",
    "size_cap_shares",
    "effective_stop",
    # 全盘复盘 12-03 第 1 层 C1 ~ C4(迁移 0355)· B-2(迁移 0356)· 收尾 A ②:操作卡「找票看三列」(此刻相对线强多少 ·
    # 离这一波起点多远 · 能不能买)与规格 A.2「成员表与票卡」点名的列(字典 `stock.<列>`)
    "rel_obj_now_pct",
    "rs5_obj",
    "rs20_obj",
    "rs5_bench",
    "rs20_bench",
    "new_high20",
    "new_high60",
    "above_rising_ma20",
    "dist_wave_start_pct",
    "wave_anchor_kind",
    "dist_ma20_pct",
    "pos20",
    "elastic_tags",
    "is_core",
    "lag_basket_ticks",
    "sealed_recent",
    "entry_fit",
)
#: 成员表里来自夜里全市场跨日读数(`stock_cross_day_daily` · `cross_day_readings.build_cross_day`)的列 ——
#: 夜版票卡改读数据日当晚那一版(成员表收盘拍里的是前一晚的 · 最多沿用 1 晚);此刻版没有成员行时退到最近一晚
CROSS_DAY_COLS: tuple[str, ...] = (
    "rs5_obj",
    "rs20_obj",
    "rs5_bench",
    "rs20_bench",
    "new_high20",
    "new_high60",
    "above_rising_ma20",
    "dist_wave_start_pct",
    "wave_anchor_kind",
    "dist_ma20_pct",
    "pos20",
    "elastic_tags",
)
#: 环境档读数键(`env_gear_daily.readings` 的中文键 · `src/analytics/env_gear.py`)⇒ 市场卡字典键
ENV_READING_KEYS: dict[str, str] = {
    "market.limit_up_n": "涨停家数",
    "market.limit_down_n": "跌停家数",
    "market.blowup_rate": "炸板率",
    "market.premium_pct": "昨停溢价",
    "market.up_ratio": "上涨占比",
    "market.high_loss": "高位亏钱",
    "market.high_ladder_n": "≥4板家数",
    "market.promote_rate": "1→2晋级率",
    "market.amount_ratio_20_60": "成交额20/60",
}


# ── 读数格的造法(一处)────────────────────────────────────────────────


def _base_key(name: str) -> str:
    return name.split(":", 1)[0]


def _jsonable(x: Any) -> Any:
    """容器里的值规范成能进 JSON 的(Decimal → float · 日期 → ISO · 非有限数 → None)."""
    if isinstance(x, Decimal):
        x = float(x)
    if isinstance(x, float):
        return x if math.isfinite(x) else None
    if isinstance(x, datetime | date):
        return x.isoformat()
    if isinstance(x, Mapping):
        return {str(k): _jsonable(v) for k, v in x.items()}
    if isinstance(x, list | tuple | set | frozenset):
        return [_jsonable(v) for v in x]
    return x


def _coerce(v: Any, unit: str) -> Any:
    if v is None:
        return None
    if isinstance(v, Decimal):
        v = float(v)
    if unit == "bool":
        if isinstance(v, str):
            low = v.strip().lower()
            if low in ("yes", "true", "t", "1"):
                return True
            if low in ("no", "false", "f", "0"):
                return False
            return None  # unknown / 判不出
        return bool(v)
    if unit in ("count", "shares", "days") and isinstance(v, float) and v.is_integer():
        return int(v)
    if unit == "n/a":
        return _jsonable(v)
    return v


class CardBuilder:
    """一张卡的格(按字典键造 · 不合法的值降成 unknown 并写原因 · 不抛)."""

    def __init__(self, *, now: datetime, expect_data_date: date | None) -> None:
        self.now = now
        self.expect = expect_data_date
        self.cells: dict[str, dict[str, Any]] = {}

    def put(
        self,
        name: str,
        v: Any,
        *,
        data_date: Any,
        source: str,
        missing: str | None = None,
        as_of: Any = None,
        basis: str | None = None,
        note: str | None = None,
        expect: bool | str = True,
        unit: str | None = None,
    ) -> dict[str, Any]:
        from src.core import reading_dictionary as rd
        from src.mcp_shared import cells as cl

        key = _base_key(name)
        u = unit or rd.unit_of(key) or "n/a"
        val = _coerce(v, u)
        miss = missing
        if val is None and miss is None:
            allowed = [m for m in rd.missing_values(key) if m in cl.CELL_MISSING]
            miss = allowed[0] if allowed else "not_collected"
        if val is not None:
            miss = None
        try:
            c = cl.cell(
                val,
                u,
                data_date,
                as_of,
                source,
                miss,
                basis=basis,
                note=note,
                now=self.now,
            )
        except cl.CellError as e:
            c = cl.cell(
                None,
                u,
                data_date,
                as_of,
                source,
                "unknown",
                basis=basis,
                note=f"值不合法 ⇒ 判不出({e!s:.120})" + (f" · {note}" if note else ""),
                now=self.now,
            )
        if expect == "force" and c["missing"] is None:
            c = {**c, "stale": True}  # 原料自己标了超龄(例:户数快照 > 120 天)
        elif expect is True and self.expect is not None and c["missing"] is None:
            c = cl.mark_stale(c, self.now, expect_data_date=self.expect)
        self.cells[name] = cl.assert_cell(c)
        return c


# ── 通用读库 ──────────────────────────────────────────────────────────


def _one(cur: Any, sql: str, params: Any) -> dict[str, Any] | None:
    cur.execute(sql, params)
    r = cur.fetchone()
    return dict(r) if r else None


def _all(cur: Any, sql: str, params: Any) -> list[dict[str, Any]]:
    cur.execute(sql, params)
    return [dict(r) for r in cur.fetchall()]


def _safe(conn: Any, name: str, fn: Any, notes: list[str], default: Any = None) -> Any:
    """一段原料读失败只少那几格(savepoint · 不毒化外层事务)."""
    try:
        with conn.transaction():
            return fn()
    except Exception as e:  # noqa: BLE001 · 一段失败不拖垮整张卡(那几格写缺失 · notes 记原因)
        notes.append(f"{name} 读失败({type(e).__name__}: {e!s:.100})")
        logger.warning(f"object_cards · {name} 读失败 · {type(e).__name__}: {e!s:.160}")
        return default


def prev_trading_day_db(cur: Any, d: date) -> date | None:
    """d 之前最近一个交易日(`trade_calendar` 表 · 与前向收益同一份日历 · 取不到 ⇒ None 不猜)."""
    r = _one(
        cur,
        "SELECT max(trade_date) AS d FROM trade_calendar WHERE trade_date < %s AND is_trading_day",
        (d,),
    )
    return (r or {}).get("d")


def prev_trading_days_db(cur: Any, d: date, n: int) -> list[date]:
    """d 及以前(含 d 若是交易日)最近 n 个交易日 · 新到旧."""
    rows = _all(
        cur,
        "SELECT trade_date FROM trade_calendar WHERE trade_date <= %s AND is_trading_day "
        "ORDER BY trade_date DESC LIMIT %s",
        (d, n),
    )
    return [r["trade_date"] for r in rows]


def next_trading_days_db(cur: Any, d: date, n: int, *, include: bool = True) -> list[date]:
    """从 d 起(含 d 若 include 且 d 是交易日)往后 n 个交易日."""
    op = ">=" if include else ">"
    rows = _all(
        cur,
        f"SELECT trade_date FROM trade_calendar WHERE trade_date {op} %s AND is_trading_day "
        "ORDER BY trade_date LIMIT %s",
        (d, n),
    )
    return [r["trade_date"] for r in rows]


def _receipt(conn: Any, job_id: str, as_of: datetime) -> dict[str, Any]:
    from src.db.job_receipts import latest_receipt

    r = latest_receipt(conn, job_id, as_of=as_of)
    if r is None:
        return {"status": "no_receipt"}
    return {
        "receipt_id": r.get("id"),
        "status": r.get("status"),
        "covers_date": r["covers_date"].isoformat() if r.get("covers_date") else None,
        "ended_at": r["ended_at"].isoformat() if r.get("ended_at") else None,
        "degraded": r.get("degraded"),
    }


def job_note(inputs: Mapping[str, Any], job_id: str, data_date: date | None) -> str | None:
    """这个上游作业有没有覆盖到数据日 —— 没覆盖 ⇒ 一句说明(读方据此分清「没跑」与「跑了没东西」)."""
    r = (inputs.get("jobs") or {}).get(job_id) or {}
    st = r.get("status")
    if st == "no_receipt":
        return f"作业 {job_id} 截至此刻没有回执(没跑过 / 回执表上线前)"
    if st in ("fail", "skipped"):
        return f"作业 {job_id} 最近一次 {st}"
    cov = r.get("covers_date")
    if data_date is not None and cov is not None and cov < data_date.isoformat():
        return f"作业 {job_id} 最近覆盖到 {cov}(早于数据日 {data_date})"
    return None


#: 上游作业 ⇒ 它写的表(格的 `source` 以这些表名开头 ⇒ 这一格的数来自它)· 作业没覆盖到数据日时这些格**值在也挂那一句**
#: (W3 回修 9 ②:原写法只在值缺位时挂 —— 值是上一次跑留下的旧行时读方分不清)· 硬事实两班互为补位(卡里另判)不在这里
JOB_TABLES: dict[str, tuple[str, ...]] = {
    "account_equity_eod": ("account_equity_daily",),
    "market_panorama": ("env_gear_daily",),
    "market_state": ("market_state_daily",),
    "sentiment_phase_verify": ("sentiment_phase_daily",),
    JOB_LINE_TICKS: ("line_tick_5min", "line_member_tick"),
    "market_mainline_daily_final": ("market_mainline_daily",),
    "emergent_candidates": ("emergent_candidates_daily",),
}


def attach_job_notes(
    cells: dict[str, Any], inputs: Mapping[str, Any], data_date: date | None
) -> dict[str, Any]:
    """每一格的数来自哪个上游作业(按 `source` 的表名)· 那个作业没覆盖到数据日 ⇒ 这一格的 note 带上那一句(值在也带 · 已带的不重复)·
    就地改 `cells` 并返回它(每格重过 `assert_cell`)."""
    from src.mcp_shared import cells as cl

    jobs = [j for j in (inputs.get("jobs") or {}) if j in JOB_TABLES]
    if not jobs:
        return cells
    for name, c in list(cells.items()):
        src = str(c.get("source") or "")
        j = next((j for j in jobs if any(src.startswith(t) for t in JOB_TABLES[j])), None)
        if j is None:
            continue
        dd = (
            _iso_day(c.get("data_date")) or data_date
        )  # 按这一格自己的数据日判(此刻卡里夜里带过来的格数据日更早)
        n = job_note(inputs, j, dd)
        old = str(c.get("note") or "")
        if n and n not in old:
            cells[name] = cl.assert_cell({**c, "note": f"{old} · {n}" if old else n})
    return cells


def _inputs(
    conn: Any, kind: str, as_of: datetime, extra: Mapping[str, Any] | None = None
) -> dict[str, Any]:
    jobs = {j: _receipt(conn, j, as_of) for j in CARD_JOBS[kind]}
    out: dict[str, Any] = {"jobs": jobs}
    if NOT_POINT_IN_TIME.get(kind):
        out["not_point_in_time"] = dict(NOT_POINT_IN_TIME[kind])
    if extra:
        out.update(extra)
    return out


def intraday_state_at(
    cur: Any, d: date | None, as_of: datetime
) -> tuple[dict[str, Any] | None, str | None]:
    """`env_intraday_state` 数据日 d 那一行 · 截至 as_of(重大修复 W3 回修 4).

    这张表一天一行原地改(盘中锁存 · 放行 · 锁卡记号都改 `updated_at`)⇒ 改于 as_of 之后 = 读不出 as_of 那一刻的值 ⇒
    返 (None, 原因);没有当日行 ⇒ (None, None)。线上此刻卡 as_of = 读那一刻,不会触发。
    """
    if d is None:
        return None, None
    st = _one(cur, "SELECT * FROM env_intraday_state WHERE trade_date = %s", (d,))
    if st is None:
        return None, None
    stamp = _cn_ts(st.get("updated_at")) or _cn_ts(st.get("last_at"))
    if stamp is not None and stamp > as_of:
        return None, (
            f"盘中状态那一行改于 {stamp:%Y-%m-%d %H:%M} · 晚于 as_of(一天一行原地改 · 读不出那一刻的值)"
        )
    return st, None


def _cn_ts(x: Any) -> datetime | None:
    if x is None:
        return None
    if isinstance(x, datetime):
        return x.replace(tzinfo=_CN_TZ) if x.tzinfo is None else x.astimezone(_CN_TZ)
    return None


def _close_of(d: date) -> datetime:
    return datetime.combine(d, time(15, 0), tzinfo=_CN_TZ)


# ── 盘中两张表的「收盘那一拍」──────────────────────────────────────────


def line_ticks_close(
    cur: Any, d: date, as_of: datetime, keys: Iterable[str] | None = None
) -> dict[str, dict[str, Any]]:
    """数据日 d 每条线收盘那一拍(常规拍里 tick_ts ≤ min(as_of, 15:00) 的最新一拍)· {line_key: 行}."""
    lim = min(as_of, _close_of(d) + timedelta(minutes=5))
    sql = (
        "SELECT DISTINCT ON (line_key) * FROM line_tick_5min WHERE trade_date = %s AND tick_kind = 'regular' "
        "AND tick_ts <= %s"
    )
    params: list[Any] = [d, lim]
    if keys is not None:
        sql += " AND line_key = ANY(%s)"
        params.append(list(keys))
    return {
        str(r["line_key"]): r for r in _all(cur, sql + " ORDER BY line_key, tick_ts DESC", params)
    }


def line_ticks_auction(
    cur: Any, d: date, as_of: datetime, keys: Iterable[str]
) -> dict[str, dict[str, Any]]:
    rows = _all(
        cur,
        "SELECT DISTINCT ON (line_key) * FROM line_tick_5min WHERE trade_date = %s AND tick_kind = 'auction' "
        "AND tick_ts <= %s AND line_key = ANY(%s) ORDER BY line_key, tick_ts DESC",
        (d, as_of, list(keys)),
    )
    return {str(r["line_key"]): r for r in rows}


def member_ticks_close(
    cur: Any, d: date, as_of: datetime, codes: Iterable[str] | None = None
) -> dict[str, dict[str, Any]]:
    """数据日 d 每只票收盘那一拍的成员行 · {code: 行}."""
    lim = min(as_of, _close_of(d) + timedelta(minutes=5))
    sql = (
        "SELECT DISTINCT ON (code) * FROM line_member_tick WHERE trade_date = %s AND tick_ts <= %s"
    )
    params: list[Any] = [d, lim]
    if codes is not None:
        sql += " AND code = ANY(%s)"
        params.append(list(codes))
    return {str(r["code"]): r for r in _all(cur, sql + " ORDER BY code, tick_ts DESC", params)}


def put_tick_cells(
    b: CardBuilder,
    prefix: str,
    cols: Iterable[str],
    row: Mapping[str, Any] | None,
    *,
    data_date: date | None,
    table: str,
    missing_note: str | None,
    suffix: str = "",
) -> None:
    """一拍的行 ⇒ 一组格(行缺 ⇒ 每格 not_collected;列空 ⇒ 用行里 cell_missing 记的缺失语义)."""
    from src.mcp_shared.cells import CELL_MISSING

    cm = (row or {}).get("cell_missing") if row else None
    cm = cm if isinstance(cm, Mapping) else {}
    ts = _cn_ts((row or {}).get("tick_ts")) if row else None
    src = str((row or {}).get("source") or table) if row else table
    emerg = _emergency_note(src if row else None)
    for col in cols:
        name = f"{prefix}.{col}{suffix}"
        if row is None:
            b.put(
                name,
                None,
                data_date=data_date,
                source=table,
                missing="not_collected",
                note=missing_note or f"{table} 这一天没有这条的行",
            )
            continue
        v = row.get(col)
        if isinstance(v, list | dict) and col in ("state_classes",):
            v = list(v) if isinstance(v, list) else v
        miss = None
        if v is None:
            m = cm.get(col)
            miss = m if m in CELL_MISSING else None
        basis: str | None = None
        if col == "amount_ratio_same_time" and row.get("amount_ratio_basis"):
            basis = str(row.get("amount_ratio_basis"))
        elif col == "board_rank" and row.get("rank_board"):
            basis = (
                "强度榜名次("
                + ("板块那一张" if row.get("rank_board") == "board" else "线 / 簇那一张")
                + " · 容量榜名次不落表 · 两张榜见 `line_facts.strength_board` / `capacity_board`)"
            )
        b.put(
            name,
            v,
            data_date=data_date,
            as_of=ts,
            source=f"{table}({src})" if src != table else table,
            missing=miss,
            basis=basis,
            note=emerg,
        )


def cross_day_rows(
    cur: Any, codes: Sequence[str], d: date, as_of: datetime, *, exact: bool
) -> dict[str, dict[str, Any]]:
    """全市场跨日读数 `stock_cross_day_daily`(只追加 · 截至 as_of 最新 computed_at)· `exact` ⇒ 只取 d 那一晚;否则 ≤ d 最近一晚 ·
    {code: 行}(收尾 A ②)."""
    if not codes:
        return {}
    op = "=" if exact else "<="
    rows = _all(
        cur,
        f"SELECT DISTINCT ON (code) * FROM stock_cross_day_daily WHERE trade_date {op} %s AND computed_at <= %s "
        "AND code = ANY(%s) ORDER BY code, trade_date DESC, computed_at DESC, id DESC",
        (d, as_of, list(codes)),
    )
    return {str(r["code"]): r for r in rows}


def put_cross_day_cells(b: CardBuilder, row: Mapping[str, Any] | None, *, why: str) -> None:
    """票卡跨日那几格(`CROSS_DAY_COLS`)改用 `stock_cross_day_daily` 的一行(收尾 A ②)· 行缺 ⇒ 不动(成员表那一拍的值留着)."""
    from src.mcp_shared.cells import CELL_MISSING

    if row is None:
        return
    cm = row.get("cell_missing")
    cm = cm if isinstance(cm, Mapping) else {}
    obj = row.get("obj_key")
    for col in CROSS_DAY_COLS:
        v = row.get(col)
        m = cm.get(col) if v is None else None
        b.put(
            f"stock.{col}",
            list(v) if isinstance(v, list) else v,
            data_date=row.get("trade_date"),
            source=f"stock_cross_day_daily({why})",
            missing=m if m in CELL_MISSING else None,
            basis=f"相对对象 {obj}" if obj and col in ("rs5_obj", "rs20_obj") else None,
            expect=False,
        )


def _emergency_note(source: str | None) -> str | None:
    """这一拍的行情来源是应急口 ⇒ 读数格上印的一句(收尾 A ⑬ · M038 后半:应急口那一拍每拍少约一成票 · 读数格本身要标出来)."""
    from src.db.market_snapshot import is_emergency_source

    if not is_emergency_source(source):
        return None
    from src.fetch.quote_emergency import CALIBER_NOTE

    return f"⚠️ 这一拍行情走应急口({source})· {CALIBER_NOTE} · 全 A 快照可能缺票,家数 / 占比类偏少"


def quote_emergency_mark(
    b: CardBuilder, readings: Mapping[str, Any] | None, *, prefix: str
) -> None:
    """市场卡此刻版:盘中读数那一拍(`env_intraday_state.last_readings`)走了应急口 ⇒ 出自它的每一格 source 带上应急口来源名、
    note 加一句(收尾 A ⑬ · M038 后半)· 不是应急口 / 没记来源 ⇒ 不动."""
    from src.db.env_gear_store import READ_QUOTE_SOURCE
    from src.mcp_shared import cells as cl

    qs = (readings or {}).get(READ_QUOTE_SOURCE) if isinstance(readings, Mapping) else None
    note = _emergency_note(str(qs) if qs else None)
    if note is None:
        return
    for name, c in list(b.cells.items()):
        if not name.startswith(prefix) or not str(c.get("source") or "").startswith(
            "env_intraday_state"
        ):
            continue
        old = str(c.get("note") or "")
        b.cells[name] = cl.assert_cell(
            {
                **c,
                "source": f"{c['source']} · 应急口 {qs}",
                "note": f"{old} · {note}" if old else note,
            }
        )


# ── 账户卡(夜版)──────────────────────────────────────────────────────


def _plan_row(cur: Any, plan_date: date, as_of: datetime) -> dict[str, Any] | None:
    return _one(
        cur,
        "SELECT plan_date, env_as_of, gear_effective, gear, holdings_scripts, panic_legs, created_at "
        "FROM battle_plan_daily WHERE plan_date = %s AND created_at <= %s",
        (plan_date, as_of),
    )


def _machine_anchor(cur: Any, service_date: date, as_of: datetime) -> dict[str, Any] | None:
    return _one(
        cur,
        "SELECT * FROM env_gear_daily WHERE for_trade_date = %s AND computed_at <= %s "
        "ORDER BY as_of_date DESC LIMIT 1",
        (service_date, as_of),
    )


# rule:night.missing_forms
def gear_cells(
    b: CardBuilder, cur: Any, service_date: date, as_of: datetime, d: date | None
) -> dict[str, Any]:
    """有效档 + 来源(庭定 / 机器锚 · 行为表二)+ 总仓上限 + 开盘锁 · 返 {plan, anchor}."""
    from src.analytics.env_gear import gear_cap

    plan = _plan_row(cur, service_date, as_of)
    anchor = _machine_anchor(cur, service_date, as_of)
    from src.db.desk_floors import effective_gear_of

    # 有效档与来历只有一个取法(快核上下文 `desk_floors.load_context` 同一个函数 · W4d / W3 评审 G 节)
    gear, basis = effective_gear_of(plan, anchor)
    note, src = None, "battle_plan_daily"
    dd = (plan or {}).get("env_as_of") or d
    if basis == "machine_anchor":
        src = "env_gear_daily.machine_gear"
        dd = (anchor or {}).get("as_of_date") or d
        note = "环境档取机器锚(当日作战计划行没有 / 没定档 · 行为表二)"
    b.put(
        "account.gear_effective",
        gear,
        data_date=dd,
        source=src,
        basis=basis,
        note=note if gear else "庭没定档、机器锚也缺 ⇒ 档位读不到(买入侧未知态)",
    )
    cap = gear_cap(gear) if gear else None
    b.put(
        "account.gear_cap_pct",
        cap,
        data_date=dd,
        source="fn:src.analytics.env_gear.gear_cap",
        basis=basis,
    )
    b.put(
        "account.loss_gate_open_lock",
        None if anchor is None else bool(anchor.get("quick_gate_close")),
        data_date=(anchor or {}).get("as_of_date") or d,
        source="env_gear_daily.quick_gate_close",
        note="服务日开盘锁(收盘信号算出 · 开盘后按修复读数放 · env.loss_gate)" if anchor else None,
    )
    return {"plan": plan, "anchor": anchor}


def _open_holdings(cur: Any, as_of: datetime) -> list[dict[str, Any]]:
    return _all(
        cur,
        "SELECT code, name, quantity_shares, cost_price, cost_basis_history, first_added_at, closed_at, cycle_seq FROM holdings "
        "WHERE account_id = %s AND COALESCE(direction, 'long') = 'long' AND first_added_at <= %s "
        "AND (closed_at IS NULL OR closed_at > %s) ORDER BY code",
        (ACCOUNT_ID, as_of, as_of),
    )


# rule:t1.share_based
def pos_sellable(conn: Any, code: str, day: date) -> float | None:
    """某天可卖股数(T+1 份额口径 · 判据只经原语 `holdings.sellable_shares_today` · 卡上只印读数,不替快核拦)·
    持仓行读不到 ⇒ None(不是 0)."""
    from src.db.holdings import sellable_shares_today

    return sellable_shares_today(conn, code=code, account_id=ACCOUNT_ID, today=day).get("sellable")


#: 结构止损认这两个腿名(执行官写的 / 庭写的 · `holding_stops.STRUCTURE_LEG_NAMES` 同一组)· 灾难止损腿名 `disaster_stop`
_STRUCTURE_LEGS = ("conditional_exit", "intraday_stop")
_DISASTER_LEG = "disaster_stop"


# rule:holding.realize_checkpoint
def _sell_legs(cur: Any, codes: list[str], as_of: datetime) -> dict[str, dict[str, Any]]:
    """每仓截至 as_of 活着的卖出腿(纯读):
    - `stop` 生效止损 = 跌破腿里最紧的(最高价 · 腿自己的线 `COALESCE(stop_price, value)`);
    - `realize` 兑现复核位 = 涨过腿里最近的(最低价)· 🔴 台账 #1336:读复核点本身(`exit_structure.realize_target` ·
      没有 ⇒ 腿的**触发价** `value`)—— 成交钩子挂的复核点腿 `stop_price` 是残仓保护位(= 成本价),原来
      `COALESCE(stop_price, value)` 把这一格印成了成本价;
    - `structure` 结构止损(`conditional_exit` / `intraday_stop` 最紧那条 · 价 · 口径 · 生效日)·
      `disaster` 灾难止损(`disaster_stop` · 价 · 生效日)(派工单 C 组 C3.4)。
    """
    if not codes:
        return {}
    rows = _all(
        cur,
        "SELECT code, trigger_type, leg, value, COALESCE(stop_price, value) AS px, armed_at, effective_from, "
        "mechanical_checks->>'stop_basis' AS stop_basis, "
        "mechanical_checks->'exit_structure'->>'realize_target' AS realize_target FROM trigger_ledger "
        "WHERE code = ANY(%s) AND arm_side = 'sell' AND armed_at <= %s AND trigger_type IN ('below', 'above') "
        "AND (status = 'armed' OR COALESCE(disposed_at, fired_at) > %s)",
        (codes, as_of, as_of),
    )
    out: dict[str, dict[str, Any]] = {}
    for r in rows:
        o = out.setdefault(str(r["code"]), {})
        if r["trigger_type"] == "below":
            if r.get("px") is None:
                continue
            px = float(r["px"])
            o["stop"] = max(px, o.get("stop", px))
            leg = str(r.get("leg") or "")
            v = float(r["value"]) if r.get("value") is not None else px
            if leg in _STRUCTURE_LEGS and v >= float((o.get("structure") or {}).get("px", -1.0)):
                o["structure"] = {
                    "px": v,
                    "basis": r.get("stop_basis"),
                    "effective_from": r.get("effective_from"),
                }
            elif leg == _DISASTER_LEG and v >= float((o.get("disaster") or {}).get("px", -1.0)):
                o["disaster"] = {"px": v, "effective_from": r.get("effective_from")}
        else:
            if r.get("value") is None:
                continue
            # 复核位 = 执行官写的复核点(成交钩子挂的腿在 `exit_structure.realize_target` 记着原数 · 触发价是它回让 ε 之后的价)·
            #   没记原数的上穿腿(庭写的 / 历史腿)⇒ 腿的触发价;任何情况下都不读 `stop_price`(那是残仓保护位 = 成本价)
            try:
                v = float(r["realize_target"]) if r.get("realize_target") else float(r["value"])
            except (TypeError, ValueError):
                v = float(r["value"])
            o["realize"] = min(v, o.get("realize", v))
    return out


#: 结构止损口径的人话(卡面 · `trigger_ledger.STOP_BASIS_TO_LEG` 的反向)
_BASIS_CN = {"hold_15m": "跌破后 15 分钟没收回", "close": "收盘在其下", "intraday": "盘中一碰"}


def _eff_note(eff: Any, service_date: date) -> str:
    if eff is None:
        return "已生效"
    s = eff.isoformat() if isinstance(eff, date) else str(eff)[:10]
    return f"生效日 {s}" + ("(还没生效 · 当天买入的仓)" if s > service_date.isoformat() else "")


def stop_cells(
    b: CardBuilder,
    c: str,
    lg: Mapping[str, Any],
    *,
    service_date: date,
    data_date: date | None,
    as_of: datetime | None = None,
) -> None:
    """账户卡每仓一行的两条止损(派工单 C 组 C3.4 · 规则 `stop.two_kinds`):结构止损(价 · 口径 · 生效日)· 灾难止损(价 · 生效日)."""
    st = lg.get("structure") or {}
    b.put(
        f"account.pos_structure_stop:{c}",
        st.get("px"),
        data_date=data_date,
        as_of=as_of,
        source="trigger_ledger(leg ∈ conditional_exit / intraday_stop · below)",
        unit="price_yuan",
        basis=(
            f"口径 {_BASIS_CN.get(str(st.get('basis') or ''), st.get('basis') or '未声明 ⇒ 盘中一碰')} · "
            f"{_eff_note(st.get('effective_from'), service_date)}"
        )
        if st
        else None,
        note=None if st else "没有活着的结构止损腿",
        expect=False,
    )
    b.put(
        f"account.pos_structure_basis:{c}",
        st.get("basis"),
        data_date=data_date,
        as_of=as_of,
        source="trigger_ledger.mechanical_checks.stop_basis",
        unit="n/a",
        note=None if st else "没有活着的结构止损腿",
        expect=False,
    )
    ds = lg.get("disaster") or {}
    b.put(
        f"account.pos_disaster_stop:{c}",
        ds.get("px"),
        data_date=data_date,
        as_of=as_of,
        source="trigger_ledger(leg = disaster_stop · below)",
        unit="price_yuan",
        basis=f"盘中一碰 · {_eff_note(ds.get('effective_from'), service_date)}" if ds else None,
        note=None if ds else "没有活着的灾难止损腿(次一交易日 08:50 按剧本 / 指令补挂)",
        expect=False,
    )
    effs = [
        (
            x["effective_from"].isoformat()
            if isinstance(x["effective_from"], date)
            else str(x["effective_from"])[:10]
        )
        for x in (st, ds)
        if x and x.get("effective_from") is not None
    ]
    eff: str | None = max(effs) if effs else None
    b.put(
        f"account.pos_stops_effective_from:{c}",
        eff,
        data_date=data_date,
        as_of=as_of,
        source="trigger_ledger.effective_from",
        unit="n/a",
        note=None if eff is not None else "两条止损都已生效(生效日空 = 武装即生效)",
        expect=False,
    )


# rule:etf.beta_rebound
def panic_half_cell(
    b: CardBuilder, conn: Any, service_day: date, *, data_date: date | None, as_of: datetime | None
) -> None:
    """账户卡「恐慌半仓」一格(DEC-341 · 顶替已退役的夜里恐慌腿那一格):此刻还持有的、按恐慌格买的宽基仓.

    每行 `{code, name, shares, bought_on, bought_price, review_on, td_held, topup_due}`:`topup_due` = 买入日是 `service_day`
    的上一交易日(09:25:40 `WAKE panic_topup` 叫醒答补不补另一半)· `review_on` = 买入后第 3 个交易日(那天 14:30 是复核点 ·
    先交执行官裁 · 没裁机器兜底卖三分之一 · 全盘复盘 12-03 B-9 · 旧键 `exit_by` 收尾 A ⑥ 删)· `td_held` = 已过几个交易日。与两条叫醒读的是同一个函数
    (`desk_jobs.panic_positions_open`)—— 卡上印的复核日就是机器叫醒的那一天。规格里执行官与庭读的就是这一格
    (作战台 A.3b · 庭段 A)。空列表 = 没有恐慌仓(不是缺);读失败 ⇒ unknown 并写明。
    """
    src = "desk_jobs.panic_positions_open(按恐慌格买的宽基 · 此刻还持有 · 带复核日)"
    try:
        from src.fetch.desk_jobs import panic_positions_open

        with conn.transaction():
            rows = panic_positions_open(conn, service_day)
    except Exception as e:  # noqa: BLE001 · 读不到 ⇒ 这一格 unknown(如实写 · 不当成没有)
        b.put(
            "account.panic_half",
            None,
            data_date=data_date,
            as_of=as_of,
            source=src,
            missing="unknown",
            note=f"恐慌半仓读不到({type(e).__name__}: {e!s:.60})",
            expect=False,
        )
        return
    b.put(
        "account.panic_half",
        [
            {
                "code": r.get("code"),
                "name": r.get("name"),
                "shares": r.get("shares"),
                "bought_on": r.get("bought_on"),
                "bought_price": r.get("bought_price"),
                "review_on": r.get("review_on"),
                "td_held": r.get("td_held"),
                "topup_due": r.get("topup_due"),
            }
            for r in rows
        ],
        data_date=data_date,
        as_of=as_of,
        source=src,
        note=None if rows else "没有恐慌仓",
        expect=False,
    )


# rule:sizing.portfolio_heat
def portfolio_heat(
    rows: Sequence[Mapping[str, Any]], equity: float | None
) -> tuple[float | None, str]:
    """组合热度(纯函数 · 规则 `sizing.portfolio_heat` · 只印不拦)= Σ(股数 × max(0, 现价 − 灾难止损))÷ 权益 → (比值 0~1, 依据一句).

    `rows` 每项 `{code, shares, price, disaster}`;某仓灾难止损缺 ⇒ 不进合计、依据里点名(不拿别的止损冒充);
    权益缺 / ≤0 ⇒ (None, 原因)。全部持仓都缺灾难止损 ⇒ (None, 原因)。
    """
    if not rows:
        return 0.0, "没有持仓 ⇒ 热度 0"
    if not equity or equity <= 0:
        return None, "权益读不到"
    total, used, miss = 0.0, 0, []
    for r in rows:
        sh, px, ds = r.get("shares"), r.get("price"), r.get("disaster")
        if ds is None or px is None or not sh:
            miss.append(str(r.get("code")))
            continue
        total += float(sh) * max(0.0, float(px) - float(ds))
        used += 1
    if used == 0:
        return None, (f"没有一只持仓有灾难止损与价({'、'.join(miss)})" if miss else "没有持仓")
    why = f"{used} 只持仓打到灾难止损合计亏 {total:,.0f} 元 ÷ 权益 {equity:,.0f}"
    if miss:
        why += f" · 缺灾难止损或价没算进去:{'、'.join(miss)}"
    return round(total / float(equity), 6), why


#: 兑现单键(DEC-213 §1.2):与 `kill_materialize._REALIZE_KEY_SQL` 同取法(最新一条数字形态的键)· 加 as_of 截点
_SQL_REALIZE_KEYS = (
    "SELECT DISTINCT ON (d.stock_code) d.stock_code AS code, d.decision_id::text AS decision_id, "
    "d.decision_date, (d.target_prices->>'realize_target')::numeric AS tgt FROM decisions d "
    "WHERE d.stock_code = ANY(%s) AND d.domain = 'stocks' AND d.voided_at IS NULL "
    "AND d.target_prices ? 'realize_target' AND (d.target_prices->>'realize_target') ~ '^[0-9.]+$' "
    "AND d.created_at <= %s ORDER BY d.stock_code, d.decision_date DESC, d.created_at DESC"
)


def _realize_keys(cur: Any, codes: list[str], as_of: datetime) -> dict[str, dict[str, Any]]:
    """每仓截至 as_of 的兑现单键(决策 `target_prices.realize_target` · 兑现复核价没有卖出 above 腿时的回退)."""
    if not codes:
        return {}
    return {str(r["code"]): r for r in _all(cur, _SQL_REALIZE_KEYS, (codes, as_of))}


# rule:holding.realize_checkpoint
def realize_review_cell(
    b: CardBuilder,
    name: str,
    leg_px: Any,
    key: Mapping[str, Any] | None,
    *,
    data_date: date | None,
    as_of: datetime | None = None,
) -> None:
    """兑现复核价一格(W3 回修 9):先取这仓挂着的卖出 above 腿(最近的 = 最低价);没有 ⇒ 退到兑现单键
    `decisions.target_prices->realize_target`;`basis` 写明取的哪个;两样都没有 ⇒ not_applicable."""
    if leg_px is not None:
        b.put(
            name,
            leg_px,
            data_date=data_date,
            as_of=as_of,
            source="trigger_ledger(arm_side=sell · above)",
            basis="复核点(挂着的卖出 above 腿 · 取最近的 · 成交钩子挂的腿读它记着的复核点原数 · 不读残仓保护位)",
            expect=False,
        )
        return
    tgt = (key or {}).get("tgt")
    if tgt is not None:
        b.put(
            name,
            tgt,
            data_date=data_date,
            as_of=as_of,
            source="decisions.target_prices->realize_target",
            basis=f"兑现单键(没有挂着的卖出 above 腿 ⇒ 退到决策 {str(key.get('decision_id') or '')[:8]} "
            f"{key.get('decision_date')} 的 realize_target)"
            if key
            else None,
            expect=False,
        )
        return
    b.put(
        name,
        None,
        data_date=data_date,
        as_of=as_of,
        source="trigger_ledger(arm_side=sell · above) ∪ decisions.target_prices->realize_target",
        missing="not_applicable",
        note="没有挂着的卖出 above 腿,决策里也没有兑现单键",
        expect=False,
    )


# ── 每仓「我的篮子」与「这一笔 vs 篮子 vs 中证1000」(全盘复盘 12-03 · 接缝评审 M-1)─────────────────────────────
# 作战台规格开场第 4 步与 A.2 · 庭规格 S7 · 说明书「篮子」段叫执行官 / 庭在账户卡每仓一行读这几格。数只从路 A / 路 C 的
# 现成读口取、不另算:篮子 = `holding_basket.basket_of_cycle`(持仓行自带周期号)· 篮子日读数 = `holding_basket.basket_daily_latest` ·
# 盘中那一拍 = `holding_basket.basket_tick`(与 `holding_readings_tick.basket_readings` 同一个函数)· 这一笔 = 第一把尺在持那一行
# `trade_ruler.latest_rows`。读不到的格写「读不到 · 记缺(原因)」,不印 0。只出读数,不进闸。

#: 读不到的那几格说明都以这句开头
BASKET_GAP = "读不到 · 记缺"
#: 每仓「我的篮子」日读数四格:(读数键, `holding_basket_daily` 列)
BASKET_DAILY_CELLS: tuple[tuple[str, str], ...] = (
    ("stock.basket_state", "state"),
    ("stock.basket_eq_pct", "eq_pct"),
    ("stock.stock_minus_basket", "stock_minus_eq"),
    ("stock.weak_vs_basket_days", "weak_vs_basket_days"),
)
#: 此刻版每仓「篮子此刻」两格:(读数键, `basket_tick` 返回键)
BASKET_TICK_CELLS: tuple[tuple[str, str], ...] = (
    ("stock.basket_eq_pct_now", "eq_pct"),
    ("stock.basket_minus_median_pct", "stock_minus_median"),
)
#: 「这一笔 vs 篮子 vs 中证1000」三格:(读数键, `trade_ruler_daily` 列)
RULER_OPEN_CELLS: tuple[tuple[str, str], ...] = (
    ("stock.ruler_ret_pct", "ret_pct"),
    ("stock.ruler_basket_ret_pct", "basket_ret_pct"),
    ("stock.ruler_bench_ret_pct", "bench_ret_pct"),
)
#: 第一把尺还没有这一仓的在持行时的原因
RULER_OPEN_GAP = (
    "第一把尺还没有这一仓的在持行(第一把尺每晚 18:05 写一行 · 当天买入的仓当晚才有第一行)"
)
#: 读失败的哨兵(`_safe` 的缺省值 · 与「读到了但没有行」分开)
_READ_FAIL: Any = object()


def pos_baskets(conn: Any, hold: Sequence[Mapping[str, Any]], notes: list[str]) -> dict[str, Any]:
    """每仓这一持仓周期买入那一拍冻结的篮子行(持仓行自带周期号 ⇒ `basket_of_cycle`;没带 ⇒ `latest_basket`)⇒
    {代码: 篮子行 | None(没冻过) | `_READ_FAIL`(读失败 · notes 记一行)}."""
    from src.fetch import holding_basket as hb

    out: dict[str, Any] = {}
    for h in hold:
        c, cs = str(h["code"]), h.get("cycle_seq")
        out[c] = _safe(
            conn,
            f"{c} 篮子",
            lambda c=c, cs=cs: (
                hb.basket_of_cycle(conn, c, int(cs), account_id=ACCOUNT_ID)
                if cs is not None
                else hb.latest_basket(conn, c, account_id=ACCOUNT_ID)
            ),
            notes,
            default=_READ_FAIL,
        )
    return out


def basket_gap(bk: Any) -> str | None:
    """篮子行本身读不到的原因(读到了 ⇒ None)."""
    if bk is _READ_FAIL:
        return "篮子读失败(原因见 inputs.notes)"
    if bk is None:
        return "这一持仓周期没有冻结篮子(补建之前的旧仓 / 成交那一拍冻结失败)"
    return None


def _jsonish(x: Any) -> dict[str, Any]:
    if isinstance(x, Mapping):
        return dict(x)
    if isinstance(x, str):
        try:
            got = json.loads(x)
        except ValueError:
            return {}
        return got if isinstance(got, dict) else {}
    return {}


def basket_desc(bk: Mapping[str, Any]) -> str:
    """篮子是哪一组票(依据句):对象 · 成员数 · 成员来源 · 冻结时刻."""
    fa = _cn_ts(bk.get("frozen_at"))
    who = bk.get("object_key") or "宽基(只并排中证1000)"
    return (
        f"篮子 = {who} · {len(bk.get('members') or [])} 只成员 · 成员来自 {bk.get('member_source') or '—'}"
        + (f" · 买入那一拍冻结于 {fa:%Y-%m-%d %H:%M}" if fa is not None else "")
    )


def basket_daily_cells(
    b: CardBuilder,
    c: str,
    bk: Any,
    daily: Mapping[str, Any] | None,
    *,
    data_date: date | None,
    gap: str | None,
) -> None:
    """账户卡每仓「我的篮子」四格(篮子日读数 `holding_basket_daily` 一行 · 收盘口径):状态 · 篮子等权涨幅 · 票对篮子差 · 连续弱于篮子天数.

    `daily` 为空 ⇒ 四格都写「读不到 · 记缺(`gap`)」;状态 `unknown`(有效成员不足 / 宽基篮子不出状态)⇒ 判不出并写原因,不当成一个状态。"""
    dd = (daily or {}).get("trade_date") or data_date
    why = str(_jsonish((daily or {}).get("state_basis")).get("why") or "")
    cm = _jsonish((daily or {}).get("cell_missing"))
    no_mem = isinstance(bk, Mapping) and not (bk.get("members") or [])
    eq_cause = (
        "宽基篮子没有成员(只并排中证1000)"
        if no_mem
        else f"篮子有效成员 {(daily or {}).get('n_valid')} 只 · 等权涨幅算不出"
    )
    stock_cause = "票这一天涨幅读不到(停牌或日线缺)" if "stock_pct" in cm else eq_cause
    causes = {
        "state": why or "篮子日读数没写原因",
        "eq_pct": eq_cause,
        "stock_minus_eq": stock_cause,
        "weak_vs_basket_days": stock_cause,
    }
    for key, col in BASKET_DAILY_CELLS:
        v = None if daily is None else daily.get(col)
        miss: str | None = None
        note: str | None = None
        if daily is None:
            note = f"{BASKET_GAP}({gap or '篮子日读数没有行'})"
        elif col == "state" and v == "unknown":
            v, miss, note = None, "unknown", f"判不出({causes['state']})"
        elif v is None:
            note = f"{BASKET_GAP}({causes[col]})"
        b.put(
            f"{key}:{c}",
            v,
            data_date=dd,
            source=f"holding_basket_daily.{col}",
            missing=miss,
            basis=basket_desc(bk) if col == "state" and isinstance(bk, Mapping) else None,
            note=note,
        )


def basket_tick_cells(
    b: CardBuilder,
    c: str,
    tick: Mapping[str, Any] | None,
    *,
    data_date: date | None,
    as_of: datetime,
    gap: str | None,
) -> None:
    """此刻版每仓「篮子此刻」两格:篮子此刻等权涨幅 · 票对篮子成员中位差(`holding_basket.basket_tick` · 5 分钟快照截至 as_of)·
    有效成员 < `BASKET_MIN_VALID` ⇒ 判不出(读数字典:不足 3 只 ⇒ 空)· 按字典保鲜分钟数标陈旧."""
    from src.fetch.holding_basket import BASKET_MIN_VALID

    t = dict(tick or {})
    n_valid = int(t.get("n_valid") or 0)
    enough = tick is not None and n_valid >= BASKET_MIN_VALID
    for key, col in BASKET_TICK_CELLS:
        v = t.get(col) if enough else None
        if tick is None:
            note: str | None = f"{BASKET_GAP}({gap or '这一拍篮子读数读不到'})"
        elif not enough:
            note = (
                f"{BASKET_GAP}({t.get('why') or f'篮子有效成员 {n_valid} 只 < {BASKET_MIN_VALID}'})"
            )
        elif v is None:
            note = f"{BASKET_GAP}({t.get('why') or '这一拍票或篮子的涨幅读不到'})"
        else:
            note = None
        name = f"{key}:{c}"
        b.put(
            name,
            v,
            data_date=data_date,
            as_of=_cn_ts(t.get("tick_ts")) if v is not None else None,
            source=f"fn:src.fetch.holding_basket.basket_tick({col})",
            missing=None if v is not None else "unknown",
            note=note,
        )
        _fresh_mark(b, name, as_of)


def ruler_open_rows(
    conn: Any, d: date, as_of: datetime, notes: list[str]
) -> dict[str, dict[str, Any]] | None:
    """第一把尺截至 `d`(只认 `as_of` 之前算出来的版本)每个**在持**周期最新一行 ⇒ {周期键: 行} · 读失败 ⇒ None."""
    from src.fetch.trade_ruler import latest_rows

    rows = _safe(
        conn, "第一把尺", lambda: latest_rows(conn, as_of=d, as_of_ts=as_of), notes, default=None
    )
    if rows is None:
        return None
    return {str(r["cycle_key"]): dict(r) for r in rows if r.get("row_kind") == "open"}


def ruler_row_for(rows: Mapping[str, Mapping[str, Any]], h: Mapping[str, Any]) -> Any:
    """这一仓这一持仓周期的第一把尺在持行(周期键 = 账户:代码:周期号 · 持仓行没带周期号 ⇒ 这只票开得最晚的那个在持周期)."""
    c, cs = str(h["code"]), h.get("cycle_seq")
    if cs is not None:
        return rows.get(f"{ACCOUNT_ID}:{c}:{int(cs)}")
    cand = [r for r in rows.values() if str(r.get("code")) == c]
    return max(cand, key=lambda r: str(r.get("opened_at") or "")) if cand else None


def ruler_open_cells(
    b: CardBuilder,
    c: str,
    row: Mapping[str, Any] | None,
    *,
    data_date: date | None,
    gap: str | None,
) -> None:
    """账户卡每仓「这一笔 vs 篮子 vs 中证1000」三格(第一把尺在持那一行 · 截至最近一晚收盘 · 按实际成交价 · 未扣费).

    这一笔账不全(`status ≠ ok`)⇒ 这一笔那格写缺并带原因,篮子与中证1000 照印。"""
    dd = (row or {}).get("as_of_date") or data_date
    basis = f"第一把尺在持那一行 · 截至 {dd} 收盘 · 按实际成交价 · 未扣费(是上界)" if row else None
    for key, col in RULER_OPEN_CELLS:
        v = None if row is None else row.get(col)
        note: str | None = None
        if row is None:
            note = f"{BASKET_GAP}({gap or RULER_OPEN_GAP})"
        elif col == "ret_pct" and row.get("status") != "ok":
            v = None
            note = f"{BASKET_GAP}(这一笔账不全:{row.get('incomplete_reason') or '—'})"
        elif v is None:
            note = (
                f"{BASKET_GAP}("
                + (
                    str(row.get("basket_missing") or "篮子同期涨幅缺")
                    if col == "basket_ret_pct"
                    else ("中证1000 同期涨幅缺" if col == "bench_ret_pct" else "这一笔收益缺")
                )
                + ")"
            )
        b.put(
            f"{key}:{c}",
            v,
            data_date=dd,
            source=f"trade_ruler_daily.{col}",
            basis=basis,
            note=note,
        )


def _ruler_gap(rrows: Any) -> str | None:
    return "第一把尺读失败(原因见 inputs.notes)" if rrows is None else None


def _night_basket_cells(
    b: CardBuilder,
    conn: Any,
    c: str,
    h: Mapping[str, Any],
    bk: Any,
    rrows: Mapping[str, Mapping[str, Any]] | None,
    d: date | None,
    as_of: datetime,
    notes: list[str],
) -> None:
    """夜版每仓:数据日 `d` 那一晚的篮子日读数四格 + 第一把尺在持那一行三格(截至 `d` · 只认 as_of 之前算出来的)."""
    from src.fetch import holding_basket as hb

    gap = basket_gap(bk)
    daily: Any = None
    if gap is None and d is None:
        gap = "数据日读不到(account_equity_daily 没有收盘行)"
    elif gap is None:
        bid = int(bk["basket_id"])
        daily = _safe(
            conn,
            f"{c} 篮子日读数",
            lambda: hb.basket_daily_latest(conn, bid, d, as_of=as_of),
            notes,
            default=_READ_FAIL,
        )
        if daily is _READ_FAIL:
            daily, gap = None, "篮子日读数读失败(原因见 inputs.notes)"
        elif daily is None:
            gap = f"数据日 {d} 这只篮子没有日读数行(20:20 篮子日读数作业没跑 / 这只算失败)"
    basket_daily_cells(b, c, bk, daily, data_date=d, gap=gap)
    ruler_open_cells(
        b,
        c,
        ruler_row_for(rrows, h) if rrows is not None else None,
        data_date=d,
        gap=_ruler_gap(rrows),
    )


# rule:holding.basket
def _now_basket_cells(
    b: CardBuilder,
    conn: Any,
    c: str,
    h: Mapping[str, Any],
    bk: Any,
    rrows: Mapping[str, Mapping[str, Any]] | None,
    d: date,
    as_of: datetime,
    notes: list[str],
) -> None:
    """此刻版每仓:截至今天的最近一晚篮子日读数四格 + 此刻那一拍两格 + 第一把尺在持那一行三格(截至昨晚)."""
    from src.fetch import holding_basket as hb

    gap = basket_gap(bk)
    daily: Any = None
    tick: Any = None
    tick_gap = gap
    if gap is None:
        bid = int(bk["basket_id"])
        daily = _safe(
            conn,
            f"{c} 篮子日读数",
            lambda: hb.basket_daily_latest(conn, bid, upto=d, as_of=as_of),
            notes,
            default=_READ_FAIL,
        )
        if daily is _READ_FAIL:
            daily, gap = None, "篮子日读数读失败(原因见 inputs.notes)"
        elif daily is None:
            gap = f"截至 {d} 这只篮子还没有日读数行(冻结那天收盘后 20:20 才有第一行)"
        tick = _safe(
            conn,
            f"{c} 篮子此刻",
            lambda: hb.basket_tick(conn, bid, as_of),
            notes,
            default=_READ_FAIL,
        )
        if tick is _READ_FAIL:
            tick, tick_gap = None, "篮子此刻读数读失败(原因见 inputs.notes)"
    basket_daily_cells(b, c, bk, daily, data_date=d, gap=gap)
    basket_tick_cells(b, c, tick, data_date=d, as_of=as_of, gap=tick_gap)
    ruler_open_cells(
        b,
        c,
        ruler_row_for(rrows, h) if rrows is not None else None,
        data_date=d,
        gap=_ruler_gap(rrows),
    )


def _script_dates(
    cur: Any, service_date: date, codes: list[str], as_of: datetime
) -> dict[str, date]:
    """每仓「持仓剧本是哪一天写的」:服务日起往回至多 SCRIPT_LOOKBACK_TD 个**交易日**里最近一份带这只票的计划行(行为表二).

    🔴 W3 回修 10:回退窗按交易日数,不按行数(原写法 LIMIT 行 ⇒ 中间缺几天计划行时窗口被拉长到更早的日子)。
    """
    days = prev_trading_days_db(cur, service_date, SCRIPT_LOOKBACK_TD + 1)
    if not days:
        return {}
    rows = _all(
        cur,
        "SELECT plan_date, holdings_scripts FROM battle_plan_daily WHERE plan_date = ANY(%s) AND created_at <= %s "
        "ORDER BY plan_date DESC",
        (days, as_of),
    )
    out: dict[str, date] = {}
    for r in rows:
        hs = r.get("holdings_scripts") or []
        if isinstance(hs, str):
            hs = json.loads(hs)
        for s in hs:
            c = str((s or {}).get("code") or "") if isinstance(s, Mapping) else ""
            if c in codes and c not in out:
                out[c] = r["plan_date"]
    return out


def _inflight_buys(cur: Any, service_date: date, as_of: datetime) -> int:
    """服务日截至 as_of 已发出、未成交、未被否决、未作废的买入指令条数(与 `desk_floors._pending_buys` 同口径 + created_at ≤ as_of)."""
    r = _one(
        cur,
        "SELECT count(*) AS n FROM desk_directives dd JOIN decisions dv ON dv.decision_id = dd.decision_id "
        "AND dv.voided_at IS NULL WHERE dd.trade_date = %s AND dd.created_at <= %s "
        "AND COALESCE(dd.user_response, '') <> 'vetoed' "
        "AND dd.action IN ('buy','add','add_50','add_100','conditional_buy') AND dv.actually_executed IS NOT TRUE "
        "AND (dd.fill_status IS NULL OR dd.fill_status = 'resting')",
        (service_date, as_of),
    )
    return int((r or {}).get("n") or 0)


# rule:sizing.portfolio_heat
def account_night(
    conn: Any, service_date: date, as_of: datetime, d: date | None
) -> tuple[dict[str, Any], dict[str, Any]]:
    from src.db.desk_floors import equity_baselines, pnl_vs, week_stop_active

    b = CardBuilder(now=as_of, expect_data_date=d)
    notes: list[str] = []
    inputs = _inputs(conn, "account", as_of)
    heat_rows: list[dict[str, Any]] = []  # 派工单 C 组 C6.5 · 组合热度的每仓一行
    eq_note = job_note(inputs, "account_equity_eod", d)
    with conn.cursor(row_factory=dict_row) as cur:
        eqr = _safe(
            conn,
            "收盘权益",
            lambda: _one(
                cur,
                "SELECT trade_date, cash, market_value, equity FROM account_equity_daily WHERE account_id = %s "
                "AND trade_date <= %s ORDER BY trade_date DESC LIMIT 1",
                (ACCOUNT_ID, d or service_date - timedelta(days=1)),
            ),
            notes,
        )
        e_dd = (eqr or {}).get("trade_date")
        equity = float(eqr["equity"]) if eqr and eqr.get("equity") is not None else None
        for name, v in (
            ("account.equity", equity),
            ("account.cash", (eqr or {}).get("cash")),
            ("account.prev_close_equity", equity),
        ):
            b.put(
                name,
                v,
                data_date=e_dd or d,
                source="account_equity_daily",
                note=None if v is not None else eq_note,
            )
        mv = (eqr or {}).get("market_value")
        b.put(
            "account.exposure_pct",
            (float(mv) / equity) if mv is not None and equity else None,
            data_date=e_dd or d,
            source="account_equity_daily(market_value ÷ equity)",
            note=None if equity else eq_note,
        )
        # 数据日当天盈亏(停手线同一口径)· 服务日的周停手(锁存到周末)
        base_d = (
            _safe(
                conn,
                "数据日盈亏基准",
                lambda: equity_baselines(conn, ACCOUNT_ID, e_dd or service_date),
                notes,
            )
            or {}
        )
        day_pnl = (
            pnl_vs(base_d.get("prev_equity"), equity, base_d.get("flow_today") or 0.0)
            if e_dd
            else None
        )
        b.put(
            "account.day_pnl_pct",
            day_pnl,
            data_date=e_dd or d,
            source="fn:src.db.desk_floors.pnl_vs",
        )
        base_s = (
            _safe(
                conn,
                "服务日周基准",
                lambda: equity_baselines(conn, ACCOUNT_ID, service_date),
                notes,
            )
            or {}
        )
        b.put(
            "account.week_base_equity",
            base_s.get("week_base_equity"),
            data_date=base_s.get("week_base_date") or d,
            source="account_equity_daily",
            expect=False,
        )
        b.put(
            "account.week_stop_active",
            week_stop_active(base_s, equity) if base_s and equity is not None else None,
            data_date=e_dd or d,
            source="fn:src.db.desk_floors.week_stop_active",
        )
        _safe(conn, "环境档", lambda: gear_cells(b, cur, service_date, as_of, d), notes)
        if "account.gear_effective" not in b.cells:
            for k in (
                "account.gear_effective",
                "account.gear_cap_pct",
                "account.loss_gate_open_lock",
            ):
                b.put(k, None, data_date=d, source="battle_plan_daily", missing="not_collected")
        st, st_why = _safe(
            conn,
            "盘中锁",
            lambda: intraday_state_at(cur, d, as_of),
            notes,
            default=(None, None),
        ) or (None, None)
        b.put(
            "account.loss_gate_intraday_lock",
            None if st is None else bool(st.get("quick_gate_hit")),
            data_date=d,
            source="env_intraday_state.quick_gate_hit",
            missing="not_collected" if st is None and st_why else None,
            note="数据日收盘时的盘中锁(不延续到服务日 · 服务日开盘看 loss_gate_open_lock)"
            if st
            else st_why,
        )
        panic_half_cell(b, conn, service_date, data_date=d, as_of=None)
        b.put(
            "account.inflight_buy_n",
            _safe(conn, "在途指令", lambda: _inflight_buys(cur, service_date, as_of), notes),
            data_date=d,
            source="desk_directives",
            expect=False,
        )
        hold = _safe(conn, "持仓", lambda: _open_holdings(cur, as_of), notes, default=None)
        positions: list[str] = []
        if hold is None:
            b.put(
                "account.positions", None, data_date=d, source="holdings", missing="not_collected"
            )
        else:
            codes = [str(h["code"]) for h in hold]
            positions = codes
            b.put("account.positions", codes, data_date=d, source="holdings", expect=False)
            legs = (
                _safe(conn, "卖出腿", lambda: _sell_legs(cur, codes, as_of), notes, default={})
                or {}
            )
            rkeys = (
                _safe(conn, "兑现单键", lambda: _realize_keys(cur, codes, as_of), notes, default={})
                or {}
            )
            sdates = (
                _safe(
                    conn,
                    "持仓剧本",
                    lambda: _script_dates(cur, service_date, codes, as_of),
                    notes,
                    default={},
                )
                or {}
            )
            closes = {
                str(r["code"]): r["close"]
                for r in (
                    _safe(
                        conn,
                        "收盘价",
                        lambda: _all(
                            cur,
                            "SELECT code, close FROM daily_quotes WHERE trade_date = %s AND code = ANY(%s)",
                            (d, codes),
                        ),
                        notes,
                        default=[],
                    )
                    or []
                )
            }
            theses = {
                str(r["code"]): r
                for r in (
                    _safe(
                        conn,
                        "论点",
                        lambda: _all(
                            cur,
                            "SELECT code, status, updated_at FROM holding_thesis WHERE account_id = %s AND code = ANY(%s) "
                            "AND created_at <= %s",
                            (ACCOUNT_ID, codes, as_of),
                        ),
                        notes,
                        default=[],
                    )
                    or []
                )
            }
            members = (
                _safe(
                    conn,
                    "成员表收盘拍",
                    lambda: member_ticks_close(cur, d, as_of, codes),
                    notes,
                    default={},
                )
                if d
                else {}
            ) or {}
            lkeys = sorted({str(m["line_key"]) for m in members.values() if m.get("line_key")})
            lticks = (
                _safe(
                    conn,
                    "线收盘拍",
                    lambda: line_ticks_close(cur, d, as_of, lkeys),
                    notes,
                    default={},
                )
                if d and lkeys
                else {}
            ) or {}
            lt_note = job_note(inputs, JOB_LINE_TICKS, d)
            # 接缝评审 M-1:每仓「我的篮子」(数据日那一晚的篮子日读数)+「这一笔 vs 篮子 vs 中证1000」(第一把尺在持那一行)
            baskets = pos_baskets(conn, hold, notes)
            rrows = ruler_open_rows(conn, d, as_of, notes) if d else None
            for h in hold:
                c = str(h["code"])
                b.put(
                    f"account.pos_shares:{c}",
                    h.get("quantity_shares"),
                    data_date=d,
                    source="holdings.quantity_shares",
                    expect=False,
                )
                b.put(
                    f"account.pos_sellable_shares:{c}",
                    _safe(
                        conn, f"{c} 可卖", lambda c=c: pos_sellable(conn, c, service_date), notes
                    ),
                    data_date=d,
                    source="fn:src.db.holdings.sellable_shares_today",
                    basis=f"{service_date} 可卖 = 持有 − 当天买入锁定(T+1 份额口径)",
                    expect=False,
                )
                cost = h.get("cost_price")
                b.put(
                    f"account.pos_cost:{c}",
                    cost,
                    data_date=d,
                    source="holdings.cost_price",
                    expect=False,
                )
                cl = closes.get(c)
                b.put(
                    f"account.pos_pnl_pct:{c}",
                    (float(cl) / float(cost) - 1.0) if cl is not None and cost else None,
                    data_date=d,
                    source="daily_quotes.close ÷ holdings.cost_price",
                    note=None if cl is not None else "数据日收盘价缺",
                )
                lg = legs.get(c) or {}
                b.put(
                    f"account.pos_effective_stop:{c}",
                    lg.get("stop"),
                    data_date=d,
                    source="trigger_ledger(arm_side=sell · below)",
                    note=None if lg.get("stop") is not None else "没有活着的跌破卖出腿",
                    expect=False,
                )
                stop_cells(b, c, lg, service_date=service_date, data_date=d)
                heat_rows.append(
                    {
                        "code": c,
                        "shares": h.get("quantity_shares"),
                        "price": cl,
                        "disaster": (lg.get("disaster") or {}).get("px"),
                    }
                )
                realize_review_cell(
                    b,
                    f"account.pos_realize_review_px:{c}",
                    lg.get("realize"),
                    rkeys.get(c),
                    data_date=d,
                )
                th = theses.get(c)
                b.put(
                    f"account.pos_thesis_alive:{c}",
                    (th or {}).get("status"),
                    data_date=d,
                    source="holding_thesis.status",
                    note=None if th else "这只持仓没有论点行",
                    expect=False,
                )
                sd = sdates.get(c)
                b.put(
                    f"account.pos_script_date:{c}",
                    sd.isoformat() if sd else None,
                    data_date=d,
                    source="battle_plan_daily.holdings_scripts",
                    note=(
                        None
                        if sd == service_date
                        else (
                            f"持仓剧本是 {sd} 的(服务日没有这只票的剧本)"
                            if sd
                            else f"近 {SCRIPT_LOOKBACK_TD} 个计划行里没有这只票的剧本"
                        )
                    ),
                    expect=False,
                )
                m = members.get(c)
                lk = (m or {}).get("line_key")
                b.put(
                    f"account.pos_line_key:{c}",
                    lk,
                    data_date=d,
                    as_of=_cn_ts((m or {}).get("tick_ts")),
                    source="line_member_tick.line_key",
                    missing=None if lk else "unknown",
                    note=None if m else lt_note,
                )
                lt = lticks.get(str(lk)) if lk else None
                b.put(
                    f"account.pos_line_state:{c}",
                    (lt or {}).get("line_state") if lt else None,
                    data_date=d,
                    as_of=_cn_ts((lt or {}).get("tick_ts")),
                    source="line_tick_5min.line_state",
                    missing=None if lt else "unknown",
                    note=None if lt else (lt_note or "所属线收盘那一拍没有行"),
                )
                _night_basket_cells(b, conn, c, h, baskets.get(c), rrows, d, as_of, notes)
    heat, heat_why = portfolio_heat(heat_rows, equity)
    b.put(
        "account.portfolio_heat",
        heat,
        data_date=d,
        source="Σ 股数 × (收盘价 − 灾难止损) ÷ 收盘权益",
        basis=heat_why,
        note=None if heat is not None else heat_why,
        expect=False,
        unit="pct_0_1",
    )
    if notes:
        inputs["notes"] = notes
    inputs["positions"] = positions
    return b.cells, inputs


# ── 市场卡(夜版)──────────────────────────────────────────────────────


def board_strength_cell(
    b: CardBuilder, cur: Any, d: date | None, as_of: datetime, *, source_note: str | None
) -> None:
    """S0 板块强度榜前列(`board:<板块名>` · 不是线键 · W0-SPEC §1.2)· 数据日 d 截至 as_of 最近一拍."""
    row = (
        _one(
            cur,
            "SELECT created_at, data_layer->>'ts' AS ts, analysis_layer->'sectors' AS sectors FROM intraday_analysis "
            "WHERE task_id = 's0_readings_5min' AND date = %s AND created_at <= %s ORDER BY created_at DESC, id DESC LIMIT 1",
            (d, as_of),
        )
        if d
        else None
    )
    sec = (row or {}).get("sectors") if row else None
    out: list[dict[str, Any]] = []
    if isinstance(sec, Mapping):
        for kind, key in (("concept", "concept_top"), ("industry", "industry_top")):
            for c in (sec.get(key) or [])[:BOARD_TOP_N]:
                if isinstance(c, list) and len(c) > 3 and c[1]:
                    out.append(
                        {
                            "board": f"board:{c[1]}",
                            "kind": kind,
                            "med_pct": _jsonable(c[3]),
                            "limit_up": _jsonable(c[5]) if len(c) > 5 else None,
                        }
                    )
    b.put(
        "market.board_strength_top",
        out if out else None,
        data_date=d,
        as_of=_cn_ts((row or {}).get("created_at")),
        source="intraday_analysis(s0_readings_5min).analysis_layer->sectors",
        note=None if out else (source_note or "S0 那一拍没有板块强度"),
    )


def env_signal_cells(
    b: CardBuilder, envd: Mapping[str, Any] | None, d: date | None, *, note: str | None
) -> None:
    """环境档十一个收盘信号 + 机器锚(`env_gear_daily` · 服务日那一行)."""
    rd = (envd or {}).get("readings") if envd else None
    rd = rd if isinstance(rd, Mapping) else {}
    dd = (envd or {}).get("as_of_date") or d
    src = "env_gear_daily"
    for k, ck in ENV_READING_KEYS.items():
        b.put(
            k,
            rd.get(ck) if envd else None,
            data_date=dd,
            source=f"{src}.readings->{ck}",
            note=None if envd else note,
        )
    for k, col in (
        ("market.gear_machine", "machine_gear"),
        ("market.loss_n", "loss_n"),
        ("market.win_n", "win_n"),
        ("market.loss5", "loss5"),
        ("market.win5", "win5"),
        ("market.quick_gate_close", "quick_gate_close"),
        ("market.loss_hits", "loss_hits"),
        ("market.win_hits", "win_hits"),
    ):
        b.put(
            k,
            (envd or {}).get(col) if envd else None,
            data_date=dd,
            source=f"{src}.{col}",
            note=None if envd else note,
        )


def market_events_cell(
    b: CardBuilder, cur: Any, service_date: date, as_of: datetime, d: date | None
) -> None:
    from src.db.event_calendar import read_events

    days = next_trading_days_db(cur, service_date, EVENT_AHEAD_TD)
    if not days:
        b.put(
            "market.events_5td",
            None,
            data_date=d,
            source="event_calendar",
            missing="not_collected",
            note="交易日历取不到",
        )
        return
    evs = [
        {
            "event_date": e["event_date"],
            "kind": e["kind"],
            "title": e["title"],
            "strength": e.get("strength"),
            "recorded_by": e.get("recorded_by"),
        }
        for e in read_events(cur, start=days[0], end=days[-1])
        if (ca := _cn_ts(e.get("created_at"))) is None or ca <= as_of
    ]
    b.put(
        "market.events_5td",
        evs,
        data_date=d,
        source="event_calendar",
        basis=f"{days[0]} ~ {days[-1]}",
        note=None if evs else "窗口里一条都没有(没有 ≠ 没事:研判场写的日程与机器固定日程都没落)",
        expect=False,
    )


# ── 市场卡三行(全盘复盘 12-03 · 收尾 A ①)────────────────────────────────
#
# 作战台规格 A.2 第 4 步与研判场全景席 ① 点名要读的「市场卡三行」:① 主线度 ② 赚亏效应(五亏六赚 · 两种计数 · 亏钱闸)
# ③ 多周市道 —— 读口复用 `mainline_degree.degree_view` / `multiweek` · `env_gear.two_counts` · `env_gear_store.loss_gate_text`
# (与面板 `desk_panel.lines.load_market3` · 写口 `cited_readings.extra_truth` 同一组函数 · 不另算一遍);
# 读不到 ⇒ 缺失语义 + 「读不到 · 记缺」(不写 0)。三行都是读数,不是开关(主线度三档不当打法表行轴 · `market.mainline_degree`)。

#: 读不到的格印这一句(与账户卡篮子格 `BASKET_GAP` 同一句)
MARKET3_GAP = "读不到 · 记缺"
#: 第三行(多周市道)的键 = `mainline_degree.multiweek` 的 readings 键(读数字典同键 · 出处 `market_multiweek.<键>`)
MULTIWEEK_KEYS: tuple[str, ...] = (
    "market.zz1000_20d_pct",
    "market.zz1000_60d_pct",
    "market.ew_all_20d_pct",
    "market.ew_all_60d_pct",
    "market.hs300_20d_pct",
    "market.hs300_vs_ma60_pct",
    "market.above_ma20_share",
    "market.new_high60_share_5d",
)
#: 第一行(主线度)的键(读数字典同键 · 出处 `market_mainline_degree.<路径>`)
MAINLINE_KEYS: tuple[str, ...] = (
    "market.mainline_tier",
    "market.widest_line_width",
    "market.widest_share",
    "market.widest_top3_streak",
    "market.top3_retention",
    "market.board_trend_list",
)


def degree_close_row(cur: Any, d: date, as_of: datetime) -> dict[str, Any] | None:
    """数据日 d 收盘那一版主线度(截至 as_of · 收盘行取最新 computed_at;没有收盘行 ⇒ 那天截至 as_of 最后一拍并在 `basis` 写明)
    ⇒ `mainline_degree.degree_view` 外形 + `basis`;都没有 ⇒ None."""
    from src.analytics.mainline_degree import degree_view

    row = _one(
        cur,
        "SELECT * FROM market_mainline_degree WHERE trade_date = %s AND kind = 'close' AND computed_at <= %s "
        "ORDER BY computed_at DESC, id DESC LIMIT 1",
        (d, as_of),
    )
    basis = "收盘行"
    if row is None:
        row = _one(
            cur,
            "SELECT * FROM market_mainline_degree WHERE trade_date = %s AND kind = 'tick' AND tick_ts <= %s "
            "AND computed_at <= %s ORDER BY tick_ts DESC, id DESC LIMIT 1",
            (d, as_of, as_of),
        )
        basis = "收盘行没有 · 用那天最后一拍"
    if row is None:
        return None
    return {**degree_view(row), "basis": basis}


def mainline_cells(
    b: CardBuilder, deg: Mapping[str, Any] | None, *, data_date: date | None, gap_note: str
) -> None:
    """市场卡第一行 · 主线度六格(`deg` = `degree_view` 外形 · 没有行 ⇒ 六格都缺 + 「读不到 · 记缺」)."""
    src = "market_mainline_degree"
    has = bool(deg) and (deg or {}).get("kind") is not None
    dg: Mapping[str, Any] = deg or {}
    ts = _cn_ts(dg.get("as_of")) if has else None
    dd = ts.date() if ts is not None else data_date
    w = dg.get("widest") or {}
    miss_note = f"{MARKET3_GAP}({gap_note})"
    pre = " · ".join(x for x in (str(dg.get("as_of_note") or ""), str(dg.get("basis") or "")) if x)
    thr = dg.get("thresholds_used") or {}
    thr_txt = (
        f"门槛 宽 {thr.get('width_wide')} / 轮动 {thr.get('width_rotating')}({thr.get('basis')})"
        if thr
        else ""
    )
    tier = dg.get("tier") if has else None
    b.put(
        "market.mainline_tier",
        tier if tier not in (None, "unknown") else None,
        data_date=dd,
        as_of=ts,
        source=f"{src}.tier",
        missing=None if tier not in (None, "unknown") else ("unknown" if has else "not_collected"),
        basis=" · ".join(x for x in (str(dg.get("tier_reason") or ""), thr_txt, pre) if x) or None,
        note="读数不是开关(不改闸 · 不改上限 · 不当打法表行轴)"
        if tier not in (None, "unknown")
        else (f"{MARKET3_GAP}({dg.get('tier_reason')})" if has else miss_note),
    )
    who = (
        f"最宽 {w.get('name') or w.get('key')}({w.get('key')})· 涨停 {w.get('n_up')} 家"
        if has and w.get("key")
        else None
    )
    for key, v, extra in (
        ("market.widest_line_width", w.get("width"), who),
        ("market.widest_share", w.get("share"), who),
        ("market.widest_top3_streak", w.get("streak_top3"), who),
        ("market.top3_retention", dg.get("retention"), None),
    ):
        b.put(
            key,
            v if has else None,
            data_date=dd,
            as_of=ts,
            source=f"{src}.{key.split('.', 1)[1]}",
            basis=" · ".join(x for x in (extra or "", pre) if x) or None,
            note=None if (has and v is not None) else miss_note,
        )
    bt = dg.get("board_trend") if has else None
    b.put(
        "market.board_trend_list",
        [
            {
                "board_key": x.get("board_key"),
                "name": x.get("name"),
                "rs5": _jsonable(x.get("rs5")),
                "rs20": _jsonable(x.get("rs20")),
                "over_share": _jsonable(x.get("over_share_now", x.get("over_share"))),
            }
            for x in bt
            if isinstance(x, Mapping)
        ]
        if isinstance(bt, list)
        else None,
        data_date=dd,
        as_of=ts,
        source=f"{src}.board_trend",
        basis=pre or None,
        note=None if isinstance(bt, list) else miss_note,
    )


def multiweek_cells(
    b: CardBuilder, mw: Mapping[str, Any] | None, *, day: date | None, gap_note: str
) -> None:
    """市场卡第三行 · 多周市道(`mainline_degree.multiweek(conn, day)` · 滞后 · 只作背景 · 不当开关)."""
    from src.analytics.mainline_degree import MULTIWEEK_NOTE

    rd = (mw or {}).get("readings") or {}
    dims_day = (mw or {}).get("data_date")
    for k in MULTIWEEK_KEYS:
        v = rd.get(k)
        dim_key = k.split(".", 1)[1] in (
            "hs300_20d_pct",
            "hs300_vs_ma60_pct",
            "above_ma20_share",
            "new_high60_share_5d",
        )
        b.put(
            k,
            v,
            data_date=(dims_day if dim_key and dims_day else day),
            source=f"market_multiweek.{k.split('.', 1)[1]}(mainline_degree.multiweek)",
            basis=MULTIWEEK_NOTE,
            note=None
            if v is not None
            else f"{MARKET3_GAP}({gap_note if mw is None else '那一版没有这个数'})",
            expect=False,
        )


def loss_effect_cells(
    b: CardBuilder,
    *,
    readings: Mapping[str, Any] | None,
    rolling_hits: Mapping[str, Any] | None,
    gate_text: str | None,
    data_date: date | None,
    as_of: datetime | None,
    source: str,
    gap_note: str,
    gate_basis: str | None = None,
) -> None:
    """市场卡第二行的两格:两种计数(起步值下亮几个 · 滚动值下亮几个 · `env_gear.two_counts`)· 亏钱闸状态一句(`loss_gate_text`)."""
    from src.analytics import env_gear as eg

    rd = readings if isinstance(readings, Mapping) and readings else None
    b.put(
        "market.loss_two_counts",
        eg.two_counts(rd, rolling_hits=rolling_hits) if rd else None,
        data_date=data_date,
        as_of=as_of,
        source=f"{source}(env_gear.two_counts)",
        note=None if rd else f"{MARKET3_GAP}({gap_note})",
    )
    b.put(
        "market.loss_gate_text",
        gate_text,
        data_date=data_date,
        as_of=as_of,
        source="env_gear_store.loss_gate_text",
        basis=gate_basis if gate_text else None,
        note=None if gate_text else f"{MARKET3_GAP}({gap_note})",
    )


def _rolled_hits(envd: Mapping[str, Any] | None) -> Mapping[str, Any] | None:
    """机器锚那一行的亏钱命中是不是按滚动门槛判的(`readings` 里记了这一天用的门槛且不是写死值)⇒ 是 ⇒ 那一行的 `loss_hits`;否 ⇒ None."""
    from src.db.env_gear_store import READ_LOSS_THRESHOLDS

    rd = (envd or {}).get("readings")
    th = rd.get(READ_LOSS_THRESHOLDS) if isinstance(rd, Mapping) else None
    if not isinstance(th, Mapping) or "写死值" in str(th.get("source") or "写死值"):
        return None
    h = (envd or {}).get("loss_hits")
    return h if isinstance(h, Mapping) else None


# rule:env.loss_gate · 只印两种计数与亏钱闸一句(不替快核拦 · 收尾 A ①)
def market_night(
    conn: Any, service_date: date, as_of: datetime, d: date | None
) -> tuple[dict[str, Any], dict[str, Any]]:
    b = CardBuilder(now=as_of, expect_data_date=d)
    notes: list[str] = []
    inputs = _inputs(conn, "market", as_of)
    with conn.cursor(row_factory=dict_row) as cur:
        envd = _safe(conn, "机器锚", lambda: _machine_anchor(cur, service_date, as_of), notes)
        env_signal_cells(
            b, envd, d, note=job_note(inputs, "market_panorama", d) or "服务日的机器锚行缺"
        )
        # 市场卡三行(收尾 A ①)· 夜版取收盘那一版:主线度 = 数据日收盘行 · 多周市道 = 数据日那一版 · 两种计数 = 服务日机器锚
        from src.db.env_gear_store import loss_gate_text

        deg = (
            _safe(conn, "主线度", lambda: degree_close_row(cur, d, as_of), notes)
            if d is not None
            else None
        )
        mainline_cells(
            b,
            deg,
            data_date=d,
            gap_note="数据日没有主线度收盘行(19:50 `mainline_close` 没跑 / 盘中逐拍没落)"
            if d is not None
            else "数据日缺",
        )
        from src.analytics.mainline_degree import multiweek

        mw = _safe(conn, "多周市道", lambda: multiweek(conn, d), notes) if d is not None else None
        multiweek_cells(b, mw, day=d, gap_note="多周市道读失败" if d is not None else "数据日缺")
        loss_effect_cells(
            b,
            readings=(envd or {}).get("readings"),
            rolling_hits=_rolled_hits(envd),
            gate_text=loss_gate_text(None, open_lock_close=bool(envd.get("quick_gate_close")))
            if envd is not None and envd.get("quick_gate_close") is not None
            else None,
            data_date=(envd or {}).get("as_of_date") or d,
            as_of=None,
            source="env_gear_daily.readings",
            gap_note="服务日的机器锚行缺",
            gate_basis=f"服务日 {service_date} 开盘那一刻(盘中拍还没有 · 盘中以此刻卡为准)",
        )
        sp = _safe(
            conn,
            "情绪标签",
            lambda: _one(
                cur,
                "SELECT date, phase FROM sentiment_phase_daily WHERE date <= %s AND phase IS NOT NULL AND computed_at <= %s "
                "ORDER BY date DESC, computed_at DESC LIMIT 1",
                (d or service_date, as_of),
            ),
            notes,
        )
        b.put(
            "market.sentiment_phase",
            (sp or {}).get("phase"),
            data_date=(sp or {}).get("date") or d,
            source="sentiment_phase_daily.phase",
        )
        ms = _safe(
            conn,
            "市场状态",
            lambda: _one(
                cur,
                "SELECT trade_date, machine_label, smoothed_label, days_in_label, ruling, short_layer FROM market_state_daily "
                "WHERE trade_date <= %s AND created_at <= %s ORDER BY trade_date DESC LIMIT 1",
                (d or service_date, as_of),
            ),
            notes,
        )
        md = (ms or {}).get("trade_date") or d
        ms_note = None if ms else (job_note(inputs, "market_state", d) or "市场状态表没有行")
        b.put(
            "market.state_machine_label",
            (ms or {}).get("machine_label"),
            data_date=md,
            source="market_state_daily.machine_label",
            note=ms_note,
        )
        b.put(
            "market.state_smoothed_label",
            (ms or {}).get("smoothed_label"),
            data_date=md,
            source="market_state_daily.smoothed_label",
            note=ms_note,
        )
        b.put(
            "market.state_days_in_label",
            (ms or {}).get("days_in_label"),
            data_date=md,
            source="market_state_daily.days_in_label",
            note=ms_note,
        )
        ruling = (ms or {}).get("ruling")
        b.put(
            "market.state_ruling",
            ruling if isinstance(ruling, Mapping) else None,
            data_date=md,
            source="market_state_daily.ruling",
            missing=None if isinstance(ruling, Mapping) else "not_collected",
            note=None if isinstance(ruling, Mapping) else "研判场没写市场状态句(夜链没跑 / 没裁)",
        )
        sl = (ms or {}).get("short_layer")
        b.put(
            "market.size_spread_20d",
            (sl or {}).get("zz2000_minus_hs300_20d") if isinstance(sl, Mapping) else None,
            data_date=md,
            source="market_state_daily.short_layer->zz2000_minus_hs300_20d(= market_panorama 中证2000−沪深300_20日)",
            note=ms_note,
        )
        _safe(
            conn,
            "板块强度",
            lambda: board_strength_cell(
                b, cur, d, as_of, source_note=job_note(inputs, JOB_LINE_TICKS, d)
            ),
            notes,
        )
        _safe(conn, "事件", lambda: market_events_cell(b, cur, service_date, as_of, d), notes)
        if d is not None:
            from src.fetch.night_settlement import put_market_readings

            # 夜里结算的三个读数(延续 · 底图覆盖 · 角色认对 · 归属一致)进次日市场卡(第 5 组)
            _safe(conn, "夜里结算读数", lambda: put_market_readings(b, conn, d, as_of), notes)
    if notes:
        inputs["notes"] = notes
    return b.cells, inputs


# ── 线卡(夜版)──────────────────────────────────────────────────────


#: 线卡来由(`inputs.source`)里「研判场写了这条线的判断栏」那一种(不在主线页前十 · 不在升温线 · 工单 2026-11-24 第二轮 R11)
LINE_SOURCE_JUDGEMENT = "judgement"


def night_line_set(
    cur: Any, service_date: date, d: date | None, as_of: datetime
) -> tuple[list[dict[str, Any]], date | None]:
    """主线页前十 ∪ 升温线(冒头候选页里不在前十的线)∪ 这个服务日有线卡判断栏的线 ·
    返 ([{line_key, line_name, page_row?, heating?, via}], 页日)。

    第三路(工单 2026-11-24 第二轮 R11):研判场写了判断栏(`card_judgement.kind='line'` · `written_at <= as_of`)的线,
    不在前十 / 升温线里也收进来 —— 庭日 11-23 `reason:光模块` 是主攻线、主线页第 16 名、不在升温线 ⇒ 原先整份名单不收它,
    夜版线卡 `cells={}` 只剩判断栏(票那一侧 `night_stock_set` 末两路早就收判断栏点到的票,线这一侧缺对应的一路)。
    `page_row` 取主线页同键那一行(页上没有 ⇒ None · 机器格按缺失语义印)· `via` = page_top / heating / judgement。
    """
    page_day: date | None = None
    rows: list[dict[str, Any]] = []
    if d is not None:
        pd_row = _one(
            cur,
            "SELECT max(trade_date) AS d FROM market_mainline_daily WHERE trade_date <= %s AND created_at <= %s",
            (d, as_of),
        )
        page_day = (pd_row or {}).get("d")
    if page_day is not None:
        rows = _all(
            cur,
            "SELECT * FROM market_mainline_daily WHERE trade_date = %s AND created_at <= %s ORDER BY rank",
            (page_day, as_of),
        )
    top = [
        r
        for r in rows
        if r.get("cluster_key") and int(r.get("rank") or 10**6) <= NIGHT_LINE_PAGE_ROWS
    ]
    out: list[dict[str, Any]] = [
        {
            "line_key": str(r["cluster_key"]),
            "line_name": r.get("cluster_name"),
            "page_row": r,
            "heating": None,
            "via": "page_top",
        }
        for r in top
    ]
    seen = {x["line_key"] for x in out}
    by_key = {str(r.get("cluster_key")): r for r in rows if r.get("cluster_key")}
    heat = (
        _all(
            cur,
            "SELECT line_key, line_name, sources, readings FROM emergent_candidates_daily WHERE trade_date = %s "
            "AND created_at <= %s ORDER BY line_key",
            (d, as_of),
        )
        if d is not None
        else []
    )
    for h in heat:
        k = str(h["line_key"])
        if k in seen:
            continue
        seen.add(k)
        out.append(
            {
                "line_key": k,
                "line_name": h.get("line_name"),
                "page_row": by_key.get(k),
                "heating": h,
                "via": "heating",
            }
        )
    # R11 · 第三路:这个服务日有线卡判断栏的线(写入时刻 ≤ as_of)
    for r in _all(
        cur,
        "SELECT object_key FROM card_judgement WHERE service_date = %s AND kind = 'line' AND written_at <= %s "
        "ORDER BY object_key",
        (service_date, as_of),
    ):
        k = str(r["object_key"])
        if k in seen:
            continue
        seen.add(k)
        pr = by_key.get(k)
        out.append(
            {
                "line_key": k,
                "line_name": (pr or {}).get("cluster_name"),
                "page_row": pr,
                "heating": None,
                "via": LINE_SOURCE_JUDGEMENT,
            }
        )
    return out, page_day


def _sealed_series(
    cur: Any, keys: list[str], page_day: date, as_of: datetime
) -> tuple[list[date], dict[tuple[str, date], int]]:
    days = [
        r["trade_date"]
        for r in _all(
            cur,
            "SELECT DISTINCT trade_date FROM market_mainline_daily WHERE trade_date <= %s AND created_at <= %s "
            "ORDER BY trade_date DESC LIMIT %s",
            (page_day, as_of, SEALED_SERIES_DAYS),
        )
    ]
    vals: dict[tuple[str, date], int] = {}
    if days and keys:
        for r in _all(
            cur,
            "SELECT trade_date, cluster_key, n_up FROM market_mainline_daily WHERE trade_date = ANY(%s) "
            "AND cluster_key = ANY(%s) AND created_at <= %s",
            (days, keys, as_of),
        ):
            vals[(str(r["cluster_key"]), r["trade_date"])] = int(r.get("n_up") or 0)
    return days, vals


def lines_night(
    conn: Any,
    service_date: date,
    as_of: datetime,
    d: date | None,
    *,
    only: Iterable[str] | None = None,
) -> tuple[dict[str, tuple[dict[str, Any], dict[str, Any]]], list[dict[str, Any]]]:
    """全部线卡 · {line_key: (cells, inputs)} + 线清单(给票卡认前排).

    `only` 给了 ⇒ 只建名单里的这几条(补建作业 `append_night_line_cards` 用 · 每条线的格只读它自己的行,与整份建卡同一套取法、同值)。
    """
    from src.analytics.line_burst import load_line_burst

    out: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {}
    notes: list[str] = []
    base_inputs = _inputs(conn, "line", as_of)
    with conn.cursor(row_factory=dict_row) as cur:
        lines, page_day = _safe(
            conn,
            "线清单",
            lambda: night_line_set(cur, service_date, d, as_of),
            notes,
            default=([], None),
        ) or ([], None)
        if only is not None:
            want = {str(k) for k in only}
            lines = [x for x in lines if x["line_key"] in want]
        keys = [x["line_key"] for x in lines]
        ticks = (
            _safe(
                conn, "线收盘拍", lambda: line_ticks_close(cur, d, as_of, keys), notes, default={}
            )
            if d and keys
            else {}
        ) or {}
        auct = (
            _safe(
                conn, "线竞价拍", lambda: line_ticks_auction(cur, d, as_of, keys), notes, default={}
            )
            if d and keys
            else {}
        ) or {}
        page_rows = [x["page_row"] for x in lines if x.get("page_row")]
        burst = (
            _safe(
                conn,
                "延续档与新爆线",
                lambda: load_line_burst(cur, page_day, keys, rows=[dict(r) for r in page_rows]),
                notes,
                default={},
            )
            if page_day and page_rows
            else {}
        ) or {}
        days, series = (
            _safe(
                conn,
                "近 10 日封板",
                lambda: _sealed_series(cur, keys, page_day, as_of),
                notes,
                default=([], {}),
            )
            if page_day
            else ([], {})
        ) or ([], {})
    lt_note = job_note(base_inputs, JOB_LINE_TICKS, d)
    page_note = job_note(base_inputs, "market_mainline_daily_final", d)
    for x in lines:
        k = x["line_key"]
        b = CardBuilder(now=as_of, expect_data_date=d)
        put_tick_cells(
            b,
            "line",
            LINE_TICK_COLS,
            ticks.get(k),
            data_date=d,
            table="line_tick_5min",
            missing_note=lt_note,
        )
        put_tick_cells(
            b,
            "line",
            LINE_AUCTION_COLS,
            auct.get(k),
            data_date=d,
            table="line_tick_5min(auction)",
            missing_note=lt_note,
        )
        pr = x.get("page_row")
        judged = (
            x.get("via") == LINE_SOURCE_JUDGEMENT
        )  # R11 · 研判场判断栏点到的线(不在前十 · 不在升温线)
        b.put(
            "line.page_rank",
            (pr or {}).get("rank") if pr else None,
            data_date=page_day or d,
            source="market_mainline_daily.rank",
            missing=None if pr else "not_applicable",
            note=None
            if pr
            else (
                "主线页上没有这条线(研判场判断栏点到的线)"
                if judged
                else "主线页上没有这条线(升温线)"
            ),
        )
        h = x.get("heating")
        b.put(
            "line.heating_sources",
            list(h.get("sources") or []) if h else None,
            data_date=d,
            source="emergent_candidates_daily.sources",
            missing=None if h else "not_applicable",
            note=None
            if h
            else ("不是升温线(研判场判断栏点到的线)" if judged else "不是升温线(在主线页前十)"),
        )
        bi = burst.get(k)
        b.put(
            "line.streak_tier",
            (bi or {}).get("streak_tier") if bi else None,
            data_date=page_day or d,
            source="fn:src.analytics.line_burst.streak_tier",
            missing=None
            if bi and bi.get("streak_tier")
            else ("not_applicable" if bi else "not_collected"),
            note=(
                "今天不在前五"
                if bi and not bi.get("streak_tier")
                else (None if bi else page_note or "主线页上没有这条线")
            ),
        )
        b.put(
            "line.is_new_burst",
            (bi or {}).get("new_burst") if bi else None,
            data_date=page_day or d,
            source="fn:src.analytics.line_burst.is_new_burst",
            missing=None if bi and bi.get("new_burst") is not None else "unknown",
            note=None
            if bi and bi.get("new_burst") is not None
            else "前置页日不足或不在页上(判不出 · 不当新爆线)",
        )
        b.put(
            "line.front_codes",
            list((bi or {}).get("fronts") or []) if bi else None,
            data_date=page_day or d,
            source="fn:src.analytics.line_burst.front_codes",
            missing=None if bi else "not_collected",
        )
        for dd in days:
            v = cast("dict[tuple[str, date], int]", series).get((k, dd))
            b.put(
                f"line.n_sealed_10d:{dd.isoformat()}",
                v,
                data_date=dd,
                source="market_mainline_daily.n_up",
                missing=None if v is not None else "not_collected",
                note=None
                if v is not None
                else "那天主线页上没有这条线(页只收归属涨停 ≥2 家的线 · 不一定是 0 家)",
                expect=False,
            )
        inp = {
            **base_inputs,
            "page_day": page_day.isoformat() if page_day else None,
            "source": LINE_SOURCE_JUDGEMENT
            if judged
            else ("heating" if x.get("heating") and not pr else "page_top"),
        }
        if notes:
            inp["notes"] = notes
        out[k] = (b.cells, inp)
    return out, lines


# ── 票卡(夜版)──────────────────────────────────────────────────────


def _board_of(code: str) -> str | None:
    if code.startswith(("30", "68")):
        return "20cm"
    if code.startswith(("60", "00")):
        return "10cm"
    return None


def base_rate_for(
    conn: Any, codes: list[str], d: date | None, *, cache: dict[Any, Any]
) -> dict[str, tuple[Any, str | None, str]]:
    """群体基率(背景 · 只经 `form_base_rate` · DEC-316):条件 = 板幅 · 数据日封没封板 · 前一日连板数(同条件去重只查一次).

    返 {code: (结果摘要 | None, 缺失语义 | None, 条件标签)}。
    """
    from src.db.form_base_rate import FormCond, compact_line, form_base_rate

    if d is None or not codes:
        return {}
    with conn.cursor(row_factory=dict_row) as cur:
        prev = prev_trading_day_db(cur, d)
        lim = {
            (str(r["code"]), r["trade_date"]): r
            for r in _all(
                cur,
                "SELECT code, trade_date, limit_status, limit_times FROM limit_list_daily WHERE trade_date = ANY(%s) AND code = ANY(%s)",
                ([x for x in (d, prev) if x is not None], codes),
            )
        }
    out: dict[str, tuple[Any, str | None, str]] = {}
    for c in codes:
        board = _board_of(c)
        if board is None:
            out[c] = (None, "not_applicable", "板幅不在基率工具里(北交所 / 其它)")
            continue
        r0 = lim.get((c, d)) or {}
        r1 = lim.get((c, prev)) if prev else None
        sealed = str(r0.get("limit_status") or "") == "U"
        pb = (
            int((r1 or {}).get("limit_times") or 0)
            if r1 and str(r1.get("limit_status") or "") == "U"
            else 0
        )
        cond = FormCond(board=board, sealed=sealed, prev_boards=pb)
        ck = (board, sealed, pb)
        if ck not in cache:
            try:
                with conn.transaction():
                    res = form_base_rate(conn, cond)
                cache[ck] = (
                    {
                        "label": res.get("label"),
                        "cond": _jsonable(res.get("cond")),
                        "next_open": _jsonable(res.get("next_open")),
                        "next_close": _jsonable(res.get("next_close")),
                        "t5": _jsonable(res.get("t5")),
                        "line": compact_line(res),
                    },
                    None,
                )
            except Exception as e:  # noqa: BLE001 · 基率读不出只少这一格
                cache[ck] = (None, f"not_collected · {type(e).__name__}")
        res_v, err = cache[ck]
        out[c] = (
            res_v,
            None if res_v else "not_collected",
            cond.label() if err is None else str(err),
        )
    return out


def stock_events(
    cur: Any, conn: Any, code: str, days: list[date], as_of: datetime
) -> list[dict[str, Any]]:
    """这只票服务日起 5 个交易日的已知事件:事件日历里点名它的行 ∪ 硬事实表的解禁 / 财报披露日(只经 latest_facts)."""
    from src.db.event_calendar import read_events
    from src.db.hard_facts import latest_facts

    out: list[dict[str, Any]] = []
    if not days:
        return out
    for e in read_events(cur, start=days[0], end=days[-1]):
        ca = _cn_ts(e.get("created_at"))
        if ca is not None and ca > as_of:
            continue
        raw_sc = e.get("scope")
        sc: Mapping[str, Any] = raw_sc if isinstance(raw_sc, Mapping) else {}
        hit = any(isinstance(v, list) and code in [str(x) for x in v] for v in sc.values())
        if hit:
            out.append(
                {
                    "event_date": e["event_date"],
                    "kind": e["kind"],
                    "title": e["title"],
                    "source": "event_calendar",
                }
            )
    for f in latest_facts(conn, code, as_of, kinds=("unlock", "earnings_date")):
        vu = f.get("valid_until")
        if vu is not None and days[0] <= vu <= days[-1]:
            out.append(
                {
                    "event_date": vu,
                    "kind": f.get("fact_kind"),
                    "title": f.get("title"),
                    "source": "hard_facts",
                    "hard_fact_id": f.get("id"),
                }
            )
    return sorted(out, key=lambda x: str(x.get("event_date")))


def night_stock_set(
    cur: Any,
    service_date: date,
    as_of: datetime,
    d: date | None,
    lines: list[dict[str, Any]],
    positions: list[str],
    burst_fronts: Mapping[str, list[str]],
) -> dict[str, list[str]]:
    """票卡盖谁:持仓 ∪ 各线前排(主线页前排 ∪ 成员表龙头 / 前排 / 中军)∪ 有夜里论点的票 ∪ 研判场线卡点了角色的票 · {code: [为什么在]}.

    最后一路(集成评审 N10):研判场在线卡 `roles` 里点的票(龙头 / 前排 / 中军 / 跟风)可能不在页上前排 —— 庭按线卡的龙头写票卡、
    要读这只票的硬事实格;线卡 / 票卡写入之后由补建作业 `object_cards_backfill`(每 2 分钟一拍 · #1291)调 `append_night_stock_cards`
    补缺的那几张,这里把同一批票收进名单,整份重建(次晨 07:20)不丢。
    """
    why: dict[str, list[str]] = {}

    def _add(c: str, reason: str) -> None:
        if c and len(c) == 6 and c.isdigit():
            lst = why.setdefault(c, [])
            if reason not in lst:
                lst.append(reason)

    for c in positions:
        _add(c, "holding")
    keys = [x["line_key"] for x in lines]
    for k in keys:
        for c in burst_fronts.get(k) or []:
            _add(str(c), "line_front")
    if d is not None and keys:
        lim = min(as_of, _close_of(d) + timedelta(minutes=5))
        for r in _all(
            cur,
            "SELECT DISTINCT ON (code) code, role, line_key FROM line_member_tick WHERE trade_date = %s AND tick_ts <= %s "
            "AND line_key = ANY(%s) ORDER BY code, tick_ts DESC",
            (d, lim, keys),
        ):
            if r.get("role") in FRONT_ROLES:
                _add(str(r["code"]), "line_front")
    for r in _all(
        cur,
        "SELECT object_key FROM card_judgement WHERE service_date = %s AND kind = 'stock' AND written_at <= %s",
        (service_date, as_of),
    ):
        _add(str(r["object_key"]), REASON_THESIS)
    for r in _all(
        cur,
        "SELECT fields FROM card_judgement WHERE service_date = %s AND kind = 'line' AND written_at <= %s",
        (service_date, as_of),
    ):
        raw = r.get("fields")
        roles = raw.get("roles") if isinstance(raw, Mapping) else None
        for x in roles or []:
            if isinstance(x, Mapping):
                _add(str(x.get("code") or ""), REASON_LINE_ROLE)
    return why


def stocks_night(
    conn: Any,
    service_date: date,
    as_of: datetime,
    d: date | None,
    why: Mapping[str, list[str]],
) -> dict[str, tuple[dict[str, Any], dict[str, Any]]]:
    from src.db.hard_facts import latest_facts

    out: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {}
    codes = sorted(why)
    notes: list[str] = []
    base_inputs = _inputs(conn, "stock", as_of)
    hf_jobs = [
        base_inputs["jobs"].get(j) or {} for j in ("hard_facts_nightly", "hard_facts_morning")
    ]
    hf_ran = any(r.get("status") in ("ok", "soft_fail") for r in hf_jobs)
    with conn.cursor(row_factory=dict_row) as cur:
        members = (
            _safe(
                conn,
                "成员表收盘拍",
                lambda: member_ticks_close(cur, d, as_of, codes),
                notes,
                default={},
            )
            if d and codes
            else {}
        ) or {}
        # 收尾 A ②:跨日那几格夜版读数据日当晚那一版(成员表收盘拍里的是前一晚的)
        xday = (
            _safe(
                conn,
                "跨日读数",
                lambda: cross_day_rows(cur, codes, d, as_of, exact=True),
                notes,
                default={},
            )
            if d and codes
            else {}
        ) or {}
        days = (
            _safe(
                conn,
                "事件窗",
                lambda: next_trading_days_db(cur, service_date, EVENT_AHEAD_TD),
                notes,
                default=[],
            )
            or []
        )
    base = (
        _safe(conn, "群体基率", lambda: base_rate_for(conn, codes, d, cache={}), notes, default={})
        or {}
    )
    extra = (
        _safe(
            conn, "票卡三栏", lambda: stock_extra_readings(conn, codes, d, as_of), notes, default={}
        )
        or {}
    )
    # DEC-341 派工单 E1 · 票卡补四格(龙虎榜 · 监管距离 · 股性 · 封单与开板次数)+ 控线证据(有证据单的票才有)
    from src.fetch.stock_card_cells import mark_profile_basis as e1_mark_profile
    from src.fetch.stock_card_cells import night_cells as e1_night_cells

    e1_cells = (
        _safe(conn, "票卡四格", lambda: e1_night_cells(conn, codes, d, as_of), notes, default={})
        or {}
    )
    lt_note = job_note(base_inputs, JOB_LINE_TICKS, d)
    for c in codes:
        b = CardBuilder(now=as_of, expect_data_date=d)
        put_tick_cells(
            b,
            "stock",
            MEMBER_COLS,
            members.get(c),
            data_date=d,
            table="line_member_tick",
            missing_note=lt_note,
        )
        put_cross_day_cells(b, xday.get(c), why=f"数据日 {d} 当晚那一版")
        b.put(
            "stock.card_reason",
            list(why[c]),
            data_date=d,
            source="object_cards.night_stock_set",
            expect=False,
        )
        facts = _safe(
            conn, f"{c} 硬事实", lambda c=c: latest_facts(conn, c, as_of), notes, default=None
        )
        if facts is None or not hf_ran:
            b.put(
                "stock.hard_facts",
                None,
                data_date=d,
                source="hard_facts(latest_facts)",
                missing="not_collected",
                note="硬事实作业截至此刻没有成功回执(表那天没建)" if not hf_ran else "读失败",
            )
        else:
            b.put(
                "stock.hard_facts",
                [
                    {
                        "id": f.get("id"),
                        "fact_kind": f.get("fact_kind"),
                        "polarity": f.get("polarity"),
                        "event_date": f.get("event_date"),
                        "title": f.get("title"),
                        "valid_until": f.get("valid_until"),
                        "merged_n": f.get("merged_n"),
                    }
                    for f in facts
                ],
                data_date=d,
                source="hard_facts(latest_facts)",
                note=None
                if facts
                else "表里没有这只票未过期的行(没有行 ≠ 没有风险 · 只收能识别的 17 类)",
                expect=False,
            )
        b.put(
            "stock.pledge_close_line",
            None,
            data_date=d,
            source="pledge_stat_weekly / pledge_holder_latest / share_pledge_history",
            missing="not_collected",
            note="质押平仓线库里没有(三张质押表都没有这一列 · 不编)",
        )
        with conn.cursor(row_factory=dict_row) as cur:
            evs = _safe(
                conn,
                f"{c} 事件",
                lambda c=c: stock_events(cur, conn, c, days, as_of),
                notes,
                default=None,
            )
        b.put(
            "stock.events_5td",
            evs,
            data_date=d,
            source="event_calendar ∪ hard_facts(unlock / earnings_date)",
            missing=None if evs is not None else "not_collected",
            basis=f"{days[0]} ~ {days[-1]}" if days else None,
            note=None
            if evs
            else ("窗口里没有点名这只票的事件(没有 ≠ 没事)" if evs is not None else "读失败"),
            expect=False,
        )
        br = base.get(c)
        b.put(
            "stock.form_base_rate",
            br[0] if br else None,
            data_date=d,
            source="fn:src.db.form_base_rate.form_base_rate",
            missing=None
            if br and br[0]
            else (br[1] if br and br[1] in ("not_applicable",) else "not_collected"),
            basis="背景 · 群体基率只作背景(DEC-316)",
            note=br[2] if br else "数据日缺",
            expect=False,
        )
        for name, (v, src, miss, note, dd, exp) in (extra.get(c) or {}).items():
            b.put(name, v, data_date=dd, source=src, missing=miss, note=note, expect=exp)
        for name, cl in (e1_cells.get(c) or {}).items():
            b.put(
                name,
                cl["v"],
                data_date=cl["data_date"],
                source=cl["source"],
                missing=cl["missing"],
                note=cl["note"],
                basis=cl.get("basis"),
                unit=cl["unit"],
                expect=False,
            )
        e1_mark_profile(b.cells, now=False)  # 画像类格标口径(收盘后口径 · 次日盘中读 = 昨收口径)
        out[c] = (
            b.cells,
            {**base_inputs, "reasons": list(why[c]), **({"notes": notes} if notes else {})},
        )
    return out


#: 票卡「迁进来的几栏」一格 = (值, 来源, 缺失语义, 说明, 数据日, 是否按「上一交易日」判陈旧)
ExtraCell = tuple[Any, str, str | None, str | None, Any, bool | str]


def _iso_day(x: Any) -> date | None:
    if isinstance(x, datetime):
        return x.date()
    if isinstance(x, date):
        return x
    if isinstance(x, str) and len(x) >= 10:
        try:
            return date.fromisoformat(x[:10])
        except ValueError:
            return None
    return None


def fund_z_floor(conn: Any, d: date) -> date | None:
    """资金 z 的数据龄下限:与证据包同一条闸(`evidence_pack_render._FUND_Z_MAX_AGE_TD` · 同一个常量、同一句 SQL · 不另起)."""
    from src.fetch.evidence_pack_render import _SQL_FUND_Z_FLOOR

    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(_SQL_FUND_Z_FLOOR, {"d": d})
        got = cur.fetchone()
    return (got or {}).get("min_d")


def stock_extra_readings(
    conn: Any, codes: list[str], d: date | None, as_of: datetime
) -> dict[str, dict[str, ExtraCell]]:
    """旗表里寄存的三栏 + 资金 z 迁进票卡(第 8 组 · W0-SPEC §1.5 末条 · 同一组计算函数 · 换落点)· 返 {code: {格名: ExtraCell}}.

    计算函数原样调 `redflag_daily` 里那四个(`_flag_chips` 筹码 / 户数 / 融资 · `_flag_direction_context` 方向资格 + 情绪相位 ·
    `_flag_rr_geometry` 交易几何 · `_flag_swing_fund_leg_mkt` 资金 z)—— 它们按 dict_row 读库 ⇒ 这里临时把连接的行工厂换成 dict_row、读完还原。

    🔴 W3 回修 1:**每一格的数据日 = 它那份原料自己的数据日**(不盖服务日的上一天):筹码 = 筹码那一行 · 户数 = 户数快照 · 融资 = 融资那一行 ·
    资金 z = 资金流末行 · 交易几何 = 名单日 · 方向背景 = 情绪相位那一行;资金 z 超龄照证据包同一条闸(`fund_z_floor`)⇒ 缺位;
    其余按「上一交易日」判陈旧(户数是低频快照,只在原料自己标了超龄时标陈旧)。
    """
    from src.fetch import redflag_daily as rf

    if not codes or d is None:
        return {}
    uni: dict[str, dict[str, Any]] = {c: {} for c in codes}
    out: dict[str, dict[str, ExtraCell]] = {c: {} for c in codes}
    src_chips = "fn:src.fetch.redflag_daily._flag_chips"
    specs: tuple[tuple[str, Any, str], ...] = (
        ("chips", rf._flag_chips, src_chips),
        (
            "stock.direction_context",
            rf._flag_direction_context,
            "fn:src.fetch.redflag_daily._flag_direction_context(研究面现值 · 情绪相位)",
        ),
        (
            "stock.rr_geometry",
            rf._flag_rr_geometry,
            "fn:src.fetch.redflag_daily._flag_rr_geometry(shortlist_daily 三价)",
        ),
        (
            "stock.fund_z",
            rf._flag_swing_fund_leg_mkt,
            "fn:src.fetch.redflag_daily._flag_swing_fund_leg_mkt(ifind 个股资金流 · 20 行窗对自身全历史)",
        ),
    )
    chip_names = ("stock.chips", "stock.holder_num", "stock.margin_balance")
    floor = fund_z_floor(conn, d)
    prev_rf = conn.row_factory
    conn.row_factory = dict_row
    try:
        for name, fn, src in specs:
            try:
                with conn.transaction():
                    rows = fn(d, uni, conn=conn)
            except Exception as e:  # noqa: BLE001 · 一栏读失败只少这一格
                why = f"读失败 {type(e).__name__}: {e!s:.80}"
                for c in codes:
                    for nm in chip_names if name == "chips" else (name,):
                        out[c][nm] = (None, src, "not_collected", why, d, False)
                continue
            for c in codes:
                r = rows.get(c) or {}
                raw_det = r.get("detail")
                det: Mapping[str, Any] = raw_det if isinstance(raw_det, Mapping) else {}
                st = r.get("state")
                if name == "chips":
                    ch = det.get("chip") if isinstance(det.get("chip"), Mapping) else None
                    hn = (
                        det.get("holder_num")
                        if isinstance(det.get("holder_num"), Mapping)
                        else None
                    )
                    mb = det.get("margin_balance_yuan")
                    out[c]["stock.chips"] = (
                        (
                            dict(ch),
                            f"{src_chips}(chip_cost_tushare_daily)",
                            None,
                            None,
                            _iso_day(ch.get("as_of")) or d,
                            True,
                        )
                        if ch
                        else (
                            None,
                            f"{src_chips}(chip_cost_tushare_daily)",
                            "not_collected",
                            "回看窗里没有筹码行",
                            d,
                            False,
                        )
                    )
                    out[c]["stock.holder_num"] = (
                        (
                            dict(hn),
                            f"{src_chips}(股东户数快照)",
                            None,
                            "户数快照超龄(原料自己标的 stale)" if hn.get("stale") else None,
                            _iso_day(hn.get("as_of")) or d,
                            "force" if hn.get("stale") else False,
                        )
                        if hn
                        else (
                            None,
                            f"{src_chips}(股东户数快照)",
                            "not_collected",
                            "没有户数快照",
                            d,
                            False,
                        )
                    )
                    out[c]["stock.margin_balance"] = (
                        (
                            mb,
                            f"{src_chips}(margin_detail_daily)",
                            None,
                            None,
                            _iso_day(det.get("margin_as_of")) or d,
                            True,
                        )
                        if mb is not None
                        else (
                            None,
                            f"{src_chips}(margin_detail_daily)",
                            "not_collected",
                            "回看窗里没有融资行(非两融标的或停牌)",
                            d,
                            False,
                        )
                    )
                elif name == "stock.fund_z":
                    z = det.get("z_vs_self_baseline")
                    dd = _iso_day(r.get("data_as_of"))
                    if st != "pass" or z is None:
                        out[c][name] = (
                            None,
                            src,
                            "not_collected",
                            str(det.get("basis") or "资金流历史不足 20 行"),
                            d,
                            False,
                        )
                    elif floor is not None and dd is not None and dd < floor:
                        out[c][name] = (
                            None,
                            src,
                            "not_collected",
                            f"资金流末行 {dd} 早于数据龄下限 {floor}(证据包同一条龄闸 · 超龄不印)",
                            d,
                            False,
                        )
                    else:
                        out[c][name] = (
                            z,
                            src,
                            None,
                            f"20 行主力净额 {det.get('main_net_20d_yuan')} 元 · 基线 {det.get('baseline_n')} 行 · 事实不是入围券",
                            dd or d,
                            True,
                        )
                elif name == "stock.rr_geometry":
                    out[c][name] = (
                        {"state": st, **det},
                        src,
                        None,
                        "只印不闸(DEC-218 D7)",
                        _iso_day(det.get("f0_trade_date")) or d,
                        True,
                    )
                elif st == "no_data" or not r:
                    out[c][name] = (
                        None,
                        src,
                        "not_collected",
                        str(det.get("basis") or "这只票没有行"),
                        d,
                        False,
                    )
                else:
                    raw_ph = det.get("sentiment")
                    ph: Mapping[str, Any] = raw_ph if isinstance(raw_ph, Mapping) else {}
                    out[c][name] = (
                        dict(det),
                        src,
                        None,
                        "研究面是构建时刻的现值(不是点时刻值)",
                        _iso_day(ph.get("phase_as_of")) or d,
                        False,
                    )
    finally:
        conn.row_factory = prev_rf
    return out


# ── 落表与总入口 ──────────────────────────────────────────────────────


_SQL_INSERT_CARD = (
    "INSERT INTO object_card_night (service_date, kind, object_key, cells, inputs) "
    "VALUES (%s, %s, %s, %s::jsonb, %s::jsonb)"
)


def _card_params(
    service_date: date, kind: str, key: str, cells: dict[str, Any], inputs: dict[str, Any]
) -> tuple[Any, ...]:
    return (
        service_date,
        kind,
        key,
        json.dumps(cells, ensure_ascii=False, default=str),
        json.dumps(_jsonable(inputs), ensure_ascii=False, default=str),
    )


#: 夜版卡一个服务日一把事务级咨询锁的键前缀(键 = hashtext(前缀 || 服务日) · 整份建卡与补建共用 · 工单 2026-11-24 第二轮 R3)
NIGHT_LOCK_PREFIX = "object_card_night:"


def lock_night_service_date(cur: Any, service_date: date) -> None:
    """取这个服务日夜版卡的事务级咨询锁(提交 / 回滚时自动放 · 两处共用:`_upsert` 在 DELETE 之前 · `append_night_stock_cards` 在 INSERT 之前).

    🔴 正确性靠这把锁,不靠时序:整份建卡先删整天再逐张插(无 ON CONFLICT),补建若在它删完、插回之间提交同一只票,它那一笔插入
    撞主键、整份回滚。两边对同一服务日串行之后任何次序都不撞:补建先拿锁 ⇒ 整份建卡等它提交后再删再插;整份建卡先拿锁 ⇒
    补建等它提交后 `ON CONFLICT DO NOTHING`(记进 already)。补建只在算完卡之后才取(别在算那 25 秒时占着锁)。
    """
    cur.execute(
        "SELECT pg_advisory_xact_lock(hashtext(%s || %s::date::text))",
        (NIGHT_LOCK_PREFIX, service_date),
    )


def _upsert(
    conn: Any,
    service_date: date,
    cards: Mapping[tuple[str, str], tuple[dict[str, Any], dict[str, Any]]],
) -> int:
    with conn.cursor() as cur:
        lock_night_service_date(cur, service_date)  # R3 · 删之前取锁(与补建同一把)
        cur.execute("DELETE FROM object_card_night WHERE service_date = %s", (service_date,))
        for (kind, key), (cells, inputs) in cards.items():
            cur.execute(_SQL_INSERT_CARD, _card_params(service_date, kind, key, cells, inputs))
    return len(cards)


def append_night_stock_cards(
    conn: Any,
    service_date: date,
    codes: Iterable[str],
    as_of: datetime,
    *,
    reason: str | Sequence[str] = REASON_LINE_ROLE,
) -> dict[str, Any]:
    """给这几只票补建夜版票卡(集成评审 N10 · 只补这个服务日还没有卡的 · 已有的卡一格不动 · 不提交).

    夜版卡 23:40 建、票的名单那时只有 持仓 ∪ 线前排 ∪ 已有论点的票;研判场 00:10 之后才在线卡里点角色(庭也会写页外的票卡),
    点到的票没有卡时庭读 `query_object_card(kind='stock')` 得「无这张卡」。这里按夜版同一套取法(`stocks_night`:成员表收盘拍 ·
    硬事实 · 事件 · 群体基率 · 迁进来的几栏)只建缺的那几张,`stock.card_reason` 写 `reason`(一个词或一组词:庭写了论点的票是 `thesis`、
    线卡点了角色的是 `line_role`、两样都有就两个都写 —— 与整份建卡的名单同一套词)。返 {service_date, data_date, built, already}
    (`built` 只记真插进去的;建的途中别人先插了同一只 ⇒ 记进 `already`)。插之前取这个服务日的事务级咨询锁
    (`lock_night_service_date` · 与整份建卡 `_upsert` 同一把 · 工单第二轮 R3)⇒ 与整份建卡的先删后插串行,任何次序都不撞主键。
    🔴 一只约 25 秒(群体基率格占约 20 秒 · 台账 #1291)⇒ **不在 MCP 写口里同步调**:调用方是补建作业
    `src/fetch/object_cards_backfill.py`(每 2 分钟一拍 · 逐只提交);判断栏写口只登「排队」。
    连接的行工厂在函数内临时换成 dict_row(与作业路径 `db_session` 同一种 · 写口传进来的可能是元组行),出函数还原。
    """
    want: list[str] = []
    for c in codes:
        k = str(c or "")
        if len(k) == 6 and k.isdigit() and k not in want:
            want.append(k)
    old_factory = conn.row_factory
    conn.row_factory = dict_row
    try:
        with conn.cursor(row_factory=dict_row) as cur:
            d = prev_trading_day_db(cur, service_date)
            have = {
                str(r["object_key"])
                for r in _all(
                    cur,
                    "SELECT object_key FROM object_card_night WHERE service_date = %s AND kind = 'stock' "
                    "AND object_key = ANY(%s)",
                    (service_date, want),
                )
            }
        todo = [c for c in want if c not in have]
        built: list[str] = []
        if todo:
            reasons = [reason] if isinstance(reason, str) else [str(x) for x in reason]
            cards = stocks_night(
                conn, service_date, as_of, d, {c: list(reasons or [REASON_LINE_ROLE]) for c in todo}
            )
            with conn.cursor() as cur:
                # R3 · 算完卡之后、插之前取锁(与整份建卡 `_upsert` 同一把)· 整份建卡在删插中 ⇒ 等它提交后 DO NOTHING
                lock_night_service_date(cur, service_date)
                for c, (cells, inputs) in cards.items():
                    attach_job_notes(cells, inputs, d)
                    cur.execute(
                        _SQL_INSERT_CARD
                        + " ON CONFLICT (service_date, kind, object_key) DO NOTHING RETURNING object_key",
                        _card_params(service_date, "stock", c, cells, inputs),
                    )
                    # 别人(整份建卡 · 另一拍补建)先插了同一只 ⇒ DO NOTHING 不返行 ⇒ 不算本次建的(#1291 · 回执 built 只记真插进去的)
                    if cur.fetchone() is not None:
                        built.append(c)
                    else:
                        have.add(c)
    finally:
        conn.row_factory = old_factory
    return {
        "service_date": service_date.isoformat(),
        "data_date": d.isoformat() if d else None,
        "built": sorted(built),
        "already": sorted(have),
    }


def append_night_line_cards(
    conn: Any,
    service_date: date,
    keys: Iterable[str],
    as_of: datetime,
) -> dict[str, Any]:
    """给这几条线补建夜版线卡(工单 2026-11-24 第二轮 R11 · 照 `append_night_stock_cards`:只补这个服务日还没有卡的 ·
    已有的卡一格不动 · 不提交).

    研判场写了判断栏而不在主线页前十 / 升温线的线(庭日 11-23 `reason:光模块`),23:40 那一版名单里没有它 ⇒ 线卡 `cells={}`;
    整份建卡的名单已加第三路(`night_line_set`),这里给建卡之后才写判断栏的那几条补。取法与整份建卡同一套(`lines_night(only=…)` ·
    每条线的格只读它自己的行)。插之前取这个服务日的事务级咨询锁(`lock_night_service_date` · 与整份建卡 / 票卡补建同一把)·
    `ON CONFLICT DO NOTHING RETURNING` ⇒ `built` 只记真插进去的,别人先插了记进 `already`;名单里出不了卡的(判断栏不在
    `written_at <= as_of` 之内 · 键不是规范线键)记进 `not_built`。一张约 1 秒(2026-11-24 生产只读试算 1.2 秒 · 36 格)。
    返 {service_date, data_date, built, already, not_built}。连接的行工厂在函数内临时换成 dict_row,出函数还原。
    """
    want: list[str] = []
    for k in keys:
        s = str(k or "").strip()
        if s.startswith("reason:") and s not in want:
            want.append(s)
    old_factory = conn.row_factory
    conn.row_factory = dict_row
    built: list[str] = []
    not_built: list[str] = []
    try:
        with conn.cursor(row_factory=dict_row) as cur:
            d = prev_trading_day_db(cur, service_date)
            have = {
                str(r["object_key"])
                for r in _all(
                    cur,
                    "SELECT object_key FROM object_card_night WHERE service_date = %s AND kind = 'line' "
                    "AND object_key = ANY(%s)",
                    (service_date, want),
                )
            }
        todo = [k for k in want if k not in have]
        if todo:
            cards, _lines = lines_night(conn, service_date, as_of, d, only=todo)
            not_built = [k for k in todo if k not in cards]
            with conn.cursor() as cur:
                # 算完卡之后、插之前取锁(与整份建卡 `_upsert` · 票卡补建同一把)
                lock_night_service_date(cur, service_date)
                for k, (cells, inputs) in cards.items():
                    attach_job_notes(cells, inputs, d)
                    cur.execute(
                        _SQL_INSERT_CARD
                        + " ON CONFLICT (service_date, kind, object_key) DO NOTHING RETURNING object_key",
                        _card_params(service_date, "line", k, cells, inputs),
                    )
                    if cur.fetchone() is not None:
                        built.append(k)
                    else:
                        have.add(k)
    finally:
        conn.row_factory = old_factory
    return {
        "service_date": service_date.isoformat(),
        "data_date": d.isoformat() if d else None,
        "built": sorted(built),
        "already": sorted(have),
        "not_built": sorted(not_built),
    }


# rule:plan.base_map
def build_night_cards(conn: Any, service_date: date, as_of: datetime) -> dict[str, Any]:
    """四张卡的夜版(截至 as_of 的纯函数 · 写 `object_card_night` · 不提交)· 返 {service_date, data_date, written, n, line_keys, stock_codes}."""
    with conn.cursor(row_factory=dict_row) as cur:
        d = prev_trading_day_db(cur, service_date)
    cards: dict[tuple[str, str], tuple[dict[str, Any], dict[str, Any]]] = {}
    cards[("account", SINGLE_KEY)] = account_night(conn, service_date, as_of, d)
    cards[("market", SINGLE_KEY)] = market_night(conn, service_date, as_of, d)
    lines_out, lines = lines_night(conn, service_date, as_of, d)
    for k, v in lines_out.items():
        cards[("line", k)] = v
    fronts = {
        k: list((c.get("line.front_codes") or {}).get("v") or [])
        for k, (c, _i) in lines_out.items()
    }
    positions = list(cards[("account", SINGLE_KEY)][1].get("positions") or [])
    # R11:判断栏点到的线只多出线卡,票卡名单照旧(前排只认前十 ∪ 升温线 · 判断栏点到的票另有末两路)——
    #   不让第三路悄悄扩大票卡面(整份建卡变慢 · 补建作业补线卡时也不会跟着补它的前排,两条路口径一致)
    stock_lines = [x for x in lines if x.get("via") != LINE_SOURCE_JUDGEMENT]
    with conn.cursor(row_factory=dict_row) as cur:
        why = night_stock_set(cur, service_date, as_of, d, stock_lines, positions, fronts)
    for c, v in stocks_night(conn, service_date, as_of, d, why).items():
        cards[("stock", c)] = v
    for cells, inputs in cards.values():
        attach_job_notes(cells, inputs, d)
    n = _upsert(conn, service_date, cards)
    counts: dict[str, int] = {}
    for kind, _k in cards:
        counts[kind] = counts.get(kind, 0) + 1
    return {
        "service_date": service_date.isoformat(),
        "data_date": d.isoformat() if d else None,
        "written": n,
        "n": counts,
        "line_keys": sorted(lines_out),
        "stock_codes": sorted(why),
    }


# ── 此刻版(第 3 组 · 不落表 · 读口现拼 · 同样是截至 as_of 的纯函数)──────────────


#: 夜里就定了、白天不变的格:此刻版从夜版卡里原样带过来(带它自己的数据日)
NIGHT_CARRY_PREFIXES: dict[str, tuple[str, ...]] = {
    "line": (
        "line.page_rank",
        "line.heating_sources",
        "line.streak_tier",
        "line.is_new_burst",
        "line.front_codes",
        "line.n_sealed_10d",
        "line.auction_",
    ),
    "stock": (
        "stock.card_reason",
        "stock.form_base_rate",
        "stock.pledge_close_line",
        "stock.chips",
        "stock.holder_num",
        "stock.margin_balance",
        "stock.direction_context",
        "stock.rr_geometry",
        "stock.fund_z",
    ),
}


#: 逐票快照那一路的保鲜(此刻卡里按快照价现算的格 · 与 `account.pos_pnl_pct` 同一个数 · 字典里只写一处)
SNAPSHOT_FRESH_KEY = "account.pos_pnl_pct"


def rd_fresh_minutes(key: str) -> int | float | None:
    from src.core import reading_dictionary as rd

    return rd.fresh_minutes(key)


def _fresh_mark(b: CardBuilder, name: str, as_of: datetime) -> None:
    """盘中格按字典保鲜分钟数判陈旧(只数连续竞价时段 · `cells.is_stale`)."""
    from src.core import reading_dictionary as rd
    from src.mcp_shared import cells as cl

    c = b.cells.get(name)
    fm = rd.fresh_minutes(_base_key(name))
    if c is None or fm is None or c.get("missing") is not None or not c.get("as_of"):
        return
    b.cells[name] = cl.mark_stale(c, as_of, fresh_minutes=fm)


def _latest_prices(
    cur: Any, d: date, as_of: datetime, codes: list[str]
) -> dict[str, dict[str, Any]]:
    """逐票快照截至 as_of 最近一拍的价(`market_snapshot_5min` · W2 落库)."""
    if not codes:
        return {}
    return {
        str(r["code"]): r
        for r in _all(
            cur,
            "SELECT DISTINCT ON (code) code, price, tick_ts, source FROM market_snapshot_5min "
            "WHERE trade_date = %s AND tick_ts <= %s AND code = ANY(%s) AND price IS NOT NULL "
            "ORDER BY code, tick_ts DESC",
            (d, as_of, codes),
        )
    }


# rule:env.loss_gate
# rule:sizing.portfolio_heat
def account_now(conn: Any, d: date, as_of: datetime) -> tuple[dict[str, Any], dict[str, Any]]:
    """账户卡此刻版:持仓 · 现金 · 指令账 · 快核上下文里的档位与两把锁(权益按逐票快照最近一拍算 · 缺 ⇒ 退持仓表现价并写口径)."""
    from src.db.desk_floors import equity_baselines, pnl_vs, week_stop_active
    from src.db.env_gear_store import open_lock_released

    b = CardBuilder(now=as_of, expect_data_date=None)
    notes: list[str] = []
    inputs = _inputs(conn, "account", as_of)
    heat_rows: list[dict[str, Any]] = []  # 派工单 C 组 C6.5 · 组合热度的每仓一行
    with conn.cursor(row_factory=dict_row) as cur:
        acct = _safe(
            conn,
            "现金",
            lambda: _one(cur, "SELECT cash FROM accounts WHERE account_id = %s", (ACCOUNT_ID,)),
            notes,
        )
        cash = float(acct["cash"]) if acct and acct.get("cash") is not None else None
        b.put(
            "account.cash",
            cash,
            data_date=d,
            as_of=as_of,
            source="accounts.cash",
            note="现状表(没有历史行)",
        )
        hold = _safe(conn, "持仓", lambda: _open_holdings(cur, as_of), notes, default=None)
        codes = [str(h["code"]) for h in (hold or [])]
        px = (
            _safe(conn, "逐票快照", lambda: _latest_prices(cur, d, as_of, codes), notes, default={})
            or {}
        )
        mv, basis_bits, oldest = 0.0, set(), None
        for h in hold or []:
            c = str(h["code"])
            q = px.get(c)
            p = float(q["price"]) if q else None
            if p is None:
                cp = (
                    _safe(
                        conn,
                        f"{c} 持仓表现价",
                        lambda c=c: _one(
                            cur,
                            "SELECT current_price FROM holdings WHERE account_id = %s AND code = %s",
                            (ACCOUNT_ID, c),
                        ),
                        notes,
                    )
                    or {}
                ).get("current_price")
                p = (
                    float(cp)
                    if cp is not None
                    else (float(h["cost_price"]) if h.get("cost_price") is not None else None)
                )
                basis_bits.add("持仓表现价")
            else:
                basis_bits.add("逐票快照")
                ts = _cn_ts((q or {}).get("tick_ts"))
                oldest = ts if oldest is None or (ts is not None and ts < oldest) else oldest
            mv += float(h.get("quantity_shares") or 0) * (p or 0.0)
        equity = None if cash is None else cash + mv
        basis = " + ".join(sorted(basis_bits)) or "无持仓"
        # 🔴 W3 回修 10:这一格是读那一刻现算的(as_of = 读那一刻)· 字典保鲜 1 分钟说的是 query_battle_plan 那个出口
        #   (实时价 · 缓存 30 秒);卡上的价取逐票快照(5 分钟一拍)⇒ 按快照那一路的保鲜(同 pos_pnl_pct)判价旧不旧
        #   —— 原写法把最老一拍当 as_of 又按 1 分钟判,几乎恒陈旧
        c_eq = b.put(
            "account.equity",
            equity,
            data_date=d,
            as_of=as_of,
            source="accounts.cash + Σ 股数 × 价",
            basis=basis + (f"(最老一拍 {oldest:%H:%M})" if oldest is not None else ""),
            note=None
            if "持仓表现价" not in basis_bits
            else "部分持仓没有快照价 ⇒ 退持仓表现价(15 分钟一刷)",
        )
        fm_snap = rd_fresh_minutes(SNAPSHOT_FRESH_KEY)
        if c_eq.get("missing") is None and oldest is not None and fm_snap is not None:
            from src.mcp_shared import cells as cl

            stale = cl.is_stale({**c_eq, "as_of": oldest.isoformat()}, as_of, fresh_minutes=fm_snap)
            b.cells["account.equity"] = cl.assert_cell({**c_eq, "stale": stale})
        b.put(
            "account.exposure_pct",
            (mv / equity) if equity else None,
            data_date=d,
            as_of=oldest or as_of,
            source="Σ 股数 × 价 ÷ 权益",
            basis=basis,
        )
        base = _safe(conn, "停手线基准", lambda: equity_baselines(conn, ACCOUNT_ID, d), notes) or {}
        b.put(
            "account.prev_close_equity",
            base.get("prev_equity"),
            data_date=base.get("prev_date") or d,
            source="account_equity_daily",
        )
        b.put(
            "account.day_pnl_pct",
            pnl_vs(base.get("prev_equity"), equity, base.get("flow_today") or 0.0),
            data_date=d,
            as_of=oldest or as_of,
            source="fn:src.db.desk_floors.pnl_vs",
        )
        b.put(
            "account.week_base_equity",
            base.get("week_base_equity"),
            data_date=base.get("week_base_date") or d,
            source="account_equity_daily",
        )
        b.put(
            "account.week_stop_active",
            week_stop_active(base, equity) if base and equity is not None else None,
            data_date=d,
            as_of=oldest or as_of,
            source="fn:src.db.desk_floors.week_stop_active",
        )
        g = _safe(conn, "环境档", lambda: gear_cells(b, cur, d, as_of, d), notes) or {}
        plan, anchor = g.get("plan"), g.get("anchor")
        st, st_why = _safe(
            conn,
            "盘中状态",
            lambda: intraday_state_at(cur, d, as_of),
            notes,
            default=(None, None),
        ) or (None, None)
        if st_why:
            notes.append(st_why)
        if anchor is not None and "account.loss_gate_open_lock" in b.cells:
            released = open_lock_released((plan or {}).get("ice_lock"), st)
            b.put(
                "account.loss_gate_open_lock",
                bool(anchor.get("quick_gate_close")) and not released,
                data_date=d,
                as_of=_cn_ts((st or {}).get("updated_at")) or as_of,
                source="env_gear_daily.quick_gate_close · 放行记录(计划行 ice_lock / env_intraday_state)",
            )
        last_at = _cn_ts((st or {}).get("last_at"))
        b.put(
            "account.loss_gate_intraday_lock",
            None if st is None else bool(st.get("quick_gate_hit")),
            data_date=d,
            as_of=last_at,
            source="env_intraday_state.quick_gate_hit",
            missing="not_collected" if st is None else None,
            note=None if st else (st_why or "盘中状态没有当日行(读数作业没跑到)"),
        )
        _fresh_mark(b, "account.loss_gate_intraday_lock", as_of)
        qa = _cn_ts((st or {}).get("quick_gate_at"))
        b.put(
            "account.loss_gate_intraday_lock_at",
            qa.strftime("%H:%M") if qa is not None else None,
            data_date=d,
            as_of=last_at,
            source="env_intraday_state.quick_gate_at",
            missing=None if qa else "no_event",
        )
        panic_half_cell(b, conn, d, data_date=d, as_of=as_of)
        b.put(
            "account.inflight_buy_n",
            _safe(conn, "在途指令", lambda: _inflight_buys(cur, d, as_of), notes),
            data_date=d,
            as_of=as_of,
            source="desk_directives",
        )
        if hold is None:
            b.put(
                "account.positions", None, data_date=d, source="holdings", missing="not_collected"
            )
        else:
            b.put("account.positions", codes, data_date=d, as_of=as_of, source="holdings")
            legs = (
                _safe(conn, "卖出腿", lambda: _sell_legs(cur, codes, as_of), notes, default={})
                or {}
            )
            rkeys = (
                _safe(conn, "兑现单键", lambda: _realize_keys(cur, codes, as_of), notes, default={})
                or {}
            )
            sdates = (
                _safe(
                    conn, "持仓剧本", lambda: _script_dates(cur, d, codes, as_of), notes, default={}
                )
                or {}
            )
            members = (
                _safe(
                    conn, "成员表", lambda: _member_latest(cur, d, as_of, codes), notes, default={}
                )
                or {}
            )
            lkeys = sorted({str(m["line_key"]) for m in members.values() if m.get("line_key")})
            lticks = (
                _safe(
                    conn,
                    "线最新一拍",
                    lambda: _line_latest(cur, d, as_of, lkeys),
                    notes,
                    default={},
                )
                if lkeys
                else {}
            )
            theses = {
                str(r["code"]): r
                for r in (
                    _safe(
                        conn,
                        "论点",
                        lambda: _all(
                            cur,
                            "SELECT code, status FROM holding_thesis WHERE account_id = %s AND code = ANY(%s) AND created_at <= %s",
                            (ACCOUNT_ID, codes, as_of),
                        ),
                        notes,
                        default=[],
                    )
                    or []
                )
            }
            # 接缝评审 M-1:每仓「我的篮子」(最近一晚的篮子日读数 + 此刻那一拍)+「这一笔 vs 篮子 vs 中证1000」(第一把尺在持行 · 截至昨晚)
            baskets = pos_baskets(conn, hold, notes)
            rrows = ruler_open_rows(conn, d, as_of, notes)
            for h in hold:
                c = str(h["code"])
                q = px.get(c)
                b.put(
                    f"account.pos_shares:{c}",
                    h.get("quantity_shares"),
                    data_date=d,
                    as_of=as_of,
                    source="holdings.quantity_shares",
                )
                b.put(
                    f"account.pos_sellable_shares:{c}",
                    _safe(conn, f"{c} 可卖", lambda c=c: pos_sellable(conn, c, d), notes),
                    data_date=d,
                    as_of=as_of,
                    source="fn:src.db.holdings.sellable_shares_today",
                )
                b.put(
                    f"account.pos_cost:{c}",
                    h.get("cost_price"),
                    data_date=d,
                    source="holdings.cost_price",
                )
                cost = h.get("cost_price")
                b.put(
                    f"account.pos_pnl_pct:{c}",
                    (float(q["price"]) / float(cost) - 1.0) if q and cost else None,
                    data_date=d,
                    as_of=_cn_ts((q or {}).get("tick_ts")),
                    source="market_snapshot_5min.price ÷ holdings.cost_price",
                    note=None if q else "逐票快照没有这只票",
                )
                _fresh_mark(b, f"account.pos_pnl_pct:{c}", as_of)
                lg = legs.get(c) or {}
                stop_cells(b, c, lg, service_date=d, data_date=d, as_of=as_of)
                heat_rows.append(
                    {
                        "code": c,
                        "shares": h.get("quantity_shares"),
                        "price": float(q["price"]) if q and q.get("price") is not None else None,
                        "disaster": (lg.get("disaster") or {}).get("px"),
                    }
                )
                b.put(
                    f"account.pos_effective_stop:{c}",
                    lg.get("stop"),
                    data_date=d,
                    as_of=as_of,
                    source="trigger_ledger(arm_side=sell · below)",
                )
                realize_review_cell(
                    b,
                    f"account.pos_realize_review_px:{c}",
                    lg.get("realize"),
                    rkeys.get(c),
                    data_date=d,
                    as_of=as_of,
                )
                b.put(
                    f"account.pos_thesis_alive:{c}",
                    (theses.get(c) or {}).get("status"),
                    data_date=d,
                    source="holding_thesis.status",
                )
                sd = sdates.get(c)
                b.put(
                    f"account.pos_script_date:{c}",
                    sd.isoformat() if sd else None,
                    data_date=d,
                    source="battle_plan_daily.holdings_scripts",
                    note=None
                    if sd == d
                    else (
                        f"持仓剧本是 {sd} 的"
                        if sd
                        else f"近 {SCRIPT_LOOKBACK_TD} 个计划行里没有这只票的剧本"
                    ),
                )
                m = members.get(c)
                lk = (m or {}).get("line_key")
                b.put(
                    f"account.pos_line_key:{c}",
                    lk,
                    data_date=d,
                    as_of=_cn_ts((m or {}).get("tick_ts")),
                    source="line_member_tick.line_key",
                    missing=None if lk else "unknown",
                )
                lt = (lticks or {}).get(str(lk)) if lk else None
                b.put(
                    f"account.pos_line_state:{c}",
                    (lt or {}).get("line_state"),
                    data_date=d,
                    as_of=_cn_ts((lt or {}).get("tick_ts")),
                    source="line_tick_5min.line_state",
                    missing=None if lt else "unknown",
                )
                _fresh_mark(b, f"account.pos_line_state:{c}", as_of)
                _now_basket_cells(b, conn, c, h, baskets.get(c), rrows, d, as_of, notes)
    heat, heat_why = portfolio_heat(heat_rows, equity)
    b.put(
        "account.portfolio_heat",
        heat,
        data_date=d,
        as_of=as_of,
        source="Σ 股数 × (现价 − 灾难止损) ÷ 权益(此刻)",
        basis=heat_why,
        note=None if heat is not None else heat_why,
        expect=False,
        unit="pct_0_1",
    )
    if notes:
        inputs["notes"] = notes
    return b.cells, inputs


def _member_latest(
    cur: Any, d: date, as_of: datetime, codes: list[str]
) -> dict[str, dict[str, Any]]:
    if not codes:
        return {}
    return {
        str(r["code"]): r
        for r in _all(
            cur,
            "SELECT DISTINCT ON (code) * FROM line_member_tick WHERE trade_date = %s AND tick_ts <= %s AND code = ANY(%s) "
            "ORDER BY code, tick_ts DESC",
            (d, as_of, codes),
        )
    }


def _line_latest(cur: Any, d: date, as_of: datetime, keys: list[str]) -> dict[str, dict[str, Any]]:
    if not keys:
        return {}
    return {
        str(r["line_key"]): r
        for r in _all(
            cur,
            "SELECT DISTINCT ON (line_key) * FROM line_tick_5min WHERE trade_date = %s AND tick_ts <= %s AND line_key = ANY(%s) "
            "ORDER BY line_key, tick_ts DESC",
            (d, as_of, keys),
        )
    }


# rule:env.loss_gate · 只印两种计数与亏钱闸一句(不替快核拦 · 收尾 A ①)
def market_now(conn: Any, d: date, as_of: datetime) -> tuple[dict[str, Any], dict[str, Any]]:
    """市场卡此刻版:`env_intraday_state` 盘中那一份(全 A 快照按收盘信号同一定义现算)· 机器锚 · 情绪 · 状态句 · S0 板块强度 · 事件."""
    b = CardBuilder(now=as_of, expect_data_date=None)
    notes: list[str] = []
    inputs = _inputs(conn, "market", as_of)
    with conn.cursor(row_factory=dict_row) as cur:
        st = _safe(
            conn,
            "盘中状态",
            lambda: _one(cur, "SELECT * FROM env_intraday_state WHERE trade_date = %s", (d,)),
            notes,
        )
        last_at = _cn_ts((st or {}).get("last_at"))
        if st is not None and last_at is not None and last_at > as_of:
            st, last_at = None, None  # 那一拍在 as_of 之后 ⇒ 当没有(回放 · 截至某一刻)
        rd_ = (st or {}).get("last_readings")
        rd_ = rd_ if isinstance(rd_, Mapping) else {}
        for k, ck in ENV_READING_KEYS.items():
            b.put(
                k,
                rd_.get(ck) if st else None,
                data_date=d,
                as_of=last_at,
                source=f"env_intraday_state.last_readings->{ck}",
                note=None if st else "盘中读数没有当日行",
            )
            _fresh_mark(b, k, as_of)
        b.put(
            "market.loss_n",
            (st or {}).get("last_loss_n") if st else None,
            data_date=d,
            as_of=last_at,
            source="env_intraday_state.last_loss_n",
        )
        b.put(
            "market.loss_hits",
            (st or {}).get("last_loss_hits") if st else None,
            data_date=d,
            as_of=last_at,
            source="env_intraday_state.last_loss_hits",
        )
        _fresh_mark(b, "market.loss_n", as_of)
        anchor = _safe(conn, "机器锚", lambda: _machine_anchor(cur, d, as_of), notes)
        b.put(
            "market.gear_machine",
            (anchor or {}).get("machine_gear") if anchor else None,
            data_date=(anchor or {}).get("as_of_date") or d,
            source="env_gear_daily.machine_gear",
        )
        b.put(
            "market.quick_gate_close",
            (anchor or {}).get("quick_gate_close") if anchor else None,
            data_date=(anchor or {}).get("as_of_date") or d,
            source="env_gear_daily.quick_gate_close",
        )
        sp = _safe(
            conn,
            "情绪",
            lambda: _one(
                cur,
                "SELECT date, phase, computed_at FROM sentiment_phase_daily WHERE date <= %s AND phase IS NOT NULL AND computed_at <= %s ORDER BY date DESC, computed_at DESC LIMIT 1",
                (d, as_of),
            ),
            notes,
        )
        b.put(
            "market.sentiment_phase",
            (sp or {}).get("phase"),
            data_date=(sp or {}).get("date") or d,
            source="sentiment_phase_daily.phase",
        )
        ms = _safe(
            conn,
            "市场状态",
            lambda: _one(
                cur,
                "SELECT trade_date, machine_label, smoothed_label, days_in_label, ruling FROM market_state_daily WHERE trade_date < %s AND created_at <= %s ORDER BY trade_date DESC LIMIT 1",
                (d, as_of),
            ),
            notes,
        )
        md = (ms or {}).get("trade_date") or d
        b.put(
            "market.state_machine_label",
            (ms or {}).get("machine_label"),
            data_date=md,
            source="market_state_daily.machine_label",
        )
        b.put(
            "market.state_smoothed_label",
            (ms or {}).get("smoothed_label"),
            data_date=md,
            source="market_state_daily.smoothed_label",
        )
        ru = (ms or {}).get("ruling")
        b.put(
            "market.state_ruling",
            ru if isinstance(ru, Mapping) else None,
            data_date=md,
            source="market_state_daily.ruling",
            missing=None if isinstance(ru, Mapping) else "not_collected",
        )
        _safe(
            conn, "板块强度", lambda: board_strength_cell(b, cur, d, as_of, source_note=None), notes
        )
        _fresh_mark(b, "market.board_strength_top", as_of)
        _safe(conn, "事件", lambda: market_events_cell(b, cur, d, as_of, d), notes)
        # 市场卡三行(收尾 A ①)· 此刻版:主线度 = 截至此刻最后一拍(14:57 后收盘行 · 竞价拍 = 昨收)· 多周市道 = 上一交易日那一版 ·
        #   两种计数 = 盘中最近一拍 · 亏钱闸一句 = `query_battle_plan().floors.loss_gate_text` 同一函数
        from src.analytics.mainline_degree import market_mainline_degree, multiweek
        from src.db.env_gear_store import loss_gate_text

        deg = _safe(conn, "主线度", lambda: market_mainline_degree(conn, as_of), notes)
        mainline_cells(
            b,
            deg,
            data_date=d,
            gap_note="截至此刻没有主线度读数(线表那一拍没算 / 盘中逐拍没落)",
        )
        for k in MAINLINE_KEYS:
            _fresh_mark(b, k, as_of)
        prev = _safe(conn, "上一交易日", lambda: prev_trading_day_db(cur, d), notes)
        mw = (
            _safe(conn, "多周市道", lambda: multiweek(conn, prev), notes)
            if prev is not None
            else None
        )
        multiweek_cells(
            b, mw, day=prev, gap_note="上一交易日取不到" if prev is None else "多周市道读失败"
        )
        plan_ice = _safe(
            conn,
            "开盘锁放行记录",
            lambda: (
                _one(
                    cur,
                    "SELECT ice_lock FROM battle_plan_daily WHERE plan_date = %s AND created_at <= %s",
                    (d, as_of),
                )
                or {}
            ).get("ice_lock"),
            notes,
        )
        q_close = (anchor or {}).get("quick_gate_close") if anchor else None
        loss_effect_cells(
            b,
            readings=rd_ if st else None,
            rolling_hits=(st or {}).get("last_loss_hits") if st else None,
            gate_text=loss_gate_text(
                st,
                open_lock_close=None if q_close is None else bool(q_close),
                plan_ice_lock=plan_ice,
            ),
            data_date=d,
            as_of=last_at if st else as_of,
            source="env_intraday_state.last_readings",
            gap_note="盘中读数没有当日行",
        )
        _fresh_mark(b, "market.loss_two_counts", as_of)
        quote_emergency_mark(b, rd_ if st else None, prefix="market.")
    if notes:
        inputs["notes"] = notes
    return b.cells, inputs


def _carry_night(b: CardBuilder, night: Mapping[str, Any] | None, kind: str) -> None:
    pre = NIGHT_CARRY_PREFIXES.get(kind, ())
    for name, c in ((night or {}).get("cells") or {}).items():
        if any(name.startswith(p) for p in pre):
            b.cells[name] = dict(c)


def line_now(
    conn: Any, d: date, as_of: datetime, key: str, night: Mapping[str, Any] | None
) -> tuple[dict[str, Any], dict[str, Any]]:
    """线卡此刻版:`line_tick_5min` 截至 as_of 最新一拍(常规拍)+ 夜里定的那几格原样带过来."""
    b = CardBuilder(now=as_of, expect_data_date=None)
    notes: list[str] = []
    inputs = _inputs(conn, "line", as_of)
    with conn.cursor(row_factory=dict_row) as cur:
        row = _safe(
            conn,
            "线最新一拍",
            lambda: _one(
                cur,
                "SELECT * FROM line_tick_5min WHERE trade_date = %s AND line_key = %s AND tick_ts <= %s AND tick_kind = 'regular' ORDER BY tick_ts DESC LIMIT 1",
                (d, key, as_of),
            ),
            notes,
        )
    put_tick_cells(
        b,
        "line",
        LINE_TICK_COLS,
        row,
        data_date=d,
        table="line_tick_5min",
        missing_note=job_note(inputs, JOB_LINE_TICKS, d),
    )
    for col in LINE_TICK_COLS:
        _fresh_mark(b, f"line.{col}", as_of)
    _carry_night(b, night, "line")
    if notes:
        inputs["notes"] = notes
    return b.cells, inputs


def stock_now(
    conn: Any, d: date, as_of: datetime, code: str, night: Mapping[str, Any] | None
) -> tuple[dict[str, Any], dict[str, Any]]:
    """票卡此刻版:`line_member_tick` 截至 as_of 最新一拍 + 硬事实(只经 latest_facts)+ 未来 5 个交易日的事件 + 夜里定的那几格."""
    from src.db.hard_facts import latest_facts

    b = CardBuilder(now=as_of, expect_data_date=None)
    notes: list[str] = []
    inputs = _inputs(conn, "stock", as_of)
    with conn.cursor(row_factory=dict_row) as cur:
        row = _safe(
            conn,
            "成员最新一拍",
            lambda: (_member_latest(cur, d, as_of, [code]) or {}).get(code),
            notes,
        )
        days = (
            _safe(
                conn,
                "事件窗",
                lambda: next_trading_days_db(cur, d, EVENT_AHEAD_TD),
                notes,
                default=[],
            )
            or []
        )
        evs = _safe(
            conn, "事件", lambda: stock_events(cur, conn, code, days, as_of), notes, default=None
        )
        # 收尾 A ②:不在盯盘面的票(没有成员行)跨日那几格退到最近一晚的全市场跨日读数
        xrow = (
            _safe(
                conn,
                "跨日读数",
                lambda: cross_day_rows(cur, [code], d, as_of, exact=False).get(code),
                notes,
            )
            if row is None
            else None
        )
    put_tick_cells(
        b,
        "stock",
        MEMBER_COLS,
        row,
        data_date=d,
        table="line_member_tick",
        missing_note=job_note(inputs, JOB_LINE_TICKS, d),
    )
    for col in MEMBER_COLS:
        _fresh_mark(b, f"stock.{col}", as_of)
    put_cross_day_cells(b, xrow, why="不在盯盘面 · 最近一晚那一版")
    facts = _safe(conn, "硬事实", lambda: latest_facts(conn, code, as_of), notes, default=None)
    b.put(
        "stock.hard_facts",
        None
        if facts is None
        else [
            {
                "id": f.get("id"),
                "fact_kind": f.get("fact_kind"),
                "polarity": f.get("polarity"),
                "event_date": f.get("event_date"),
                "title": f.get("title"),
                "valid_until": f.get("valid_until"),
            }
            for f in facts
        ],
        data_date=d,
        as_of=as_of,
        source="hard_facts(latest_facts)",
        missing=None if facts is not None else "not_collected",
    )
    b.put(
        "stock.events_5td",
        evs,
        data_date=d,
        source="event_calendar ∪ hard_facts(unlock / earnings_date)",
        missing=None if evs is not None else "not_collected",
        basis=f"{days[0]} ~ {days[-1]}" if days else None,
    )
    # DEC-341 派工单 E1 · 票卡补四格盘中版(封单与开板次数取此刻 · 龙虎榜 / 股性截至昨天 · 监管距离取最近一版证据单或现算)
    from src.fetch.stock_card_cells import now_cells as e1_now_cells

    for name, cl in (
        _safe(conn, "票卡四格", lambda: e1_now_cells(conn, code, d, as_of), notes, default={}) or {}
    ).items():
        b.put(
            name,
            cl["v"],
            data_date=cl["data_date"],
            as_of=as_of,
            source=cl["source"],
            missing=cl["missing"],
            note=cl["note"],
            basis=cl.get("basis"),
            unit=cl["unit"],
            expect=False,
        )
    _carry_night(b, night, "stock")
    from src.fetch.stock_card_cells import mark_profile_basis as e1_mark_profile

    e1_mark_profile(
        b.cells, now=True
    )  # 夜里带过来的画像格标「昨收口径 · 盘中不更新」(有盘中版的写指向)
    if notes:
        inputs["notes"] = notes
    return b.cells, inputs


def build_now_card(
    conn: Any,
    kind: str,
    key: str,
    trade_date: date,
    as_of: datetime,
    *,
    night: Mapping[str, Any] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """此刻版一张卡(截至 as_of 的纯函数 · 不落表)· 返 (cells, inputs)."""
    if kind == "account":
        cells, inputs = account_now(conn, trade_date, as_of)
    elif kind == "market":
        cells, inputs = market_now(conn, trade_date, as_of)
    elif kind == "line":
        cells, inputs = line_now(conn, trade_date, as_of, key, night)
    elif kind == "stock":
        cells, inputs = stock_now(conn, trade_date, as_of, key, night)
    else:
        raise ValueError(f"kind ∈ {KINDS} · 收到 {kind!r}")
    return attach_job_notes(cells, inputs, trade_date), inputs


#: 判断栏缺时读口写的那一句(行为表二「缺判断栏」)
JUDGEMENT_MISSING_TEXT = "夜里判断缺"


def _night_row(conn: Any, kind: str, key: str, service_date: date) -> dict[str, Any] | None:
    with conn.cursor(row_factory=dict_row) as cur:
        return _one(
            cur,
            "SELECT cells, inputs, built_at FROM object_card_night WHERE service_date = %s AND kind = %s AND object_key = %s",
            (service_date, kind, key),
        )


def _missing_cards(conn: Any, kind: str, key: str, service_date: date) -> list[str]:
    """机器底图缺哪几张(行为表二「机器底图也缺」):整天一张都没有 ⇒ 四类全列;否则列这次要的那张(账户 / 市场卡另核彼此)."""
    with conn.cursor(row_factory=dict_row) as cur:
        have = {
            (r["kind"], r["object_key"])
            for r in _all(
                cur,
                "SELECT kind, object_key FROM object_card_night WHERE service_date = %s",
                (service_date,),
            )
        }
    if not have:
        return ["account:_", "market:_", "line:*", "stock:*"]
    want = [("account", SINGLE_KEY), ("market", SINGLE_KEY)]
    if kind in ("line", "stock"):
        want.append((kind, key))
    return [f"{k}:{o}" for k, o in want if (k, o) not in have]


def read_object_card(
    conn: Any,
    kind: str,
    key: str | None,
    when: str,
    trade_date: date,
    as_of: datetime,
) -> dict[str, Any]:
    """读口本体(MCP `query_object_card` 只是它的外壳)· 返回逐键见 W0-SPEC §1.5 + `inputs` · `as_of`.

    `missing_note`(台账 #1291 · 工单第二轮 R1 · R11 起线卡同样给):票卡没有夜版、而判断栏点到了这只票(线卡没有夜版、而研判场写了
    这条线的判断栏)⇒ 一句(截至 `as_of` 判 ·
    `object_cards_backfill.missing_card_note` 出字 · 与写口回执同一个函数):整份夜版还没建 ⇒ 要等下一次整份建卡 ·
    最近一条补建回执里它补建失败 ⇒ 连败拍数与原因 · 作业此刻不补它(窗外 / 服务日已不在补建面)⇒ 当它没有这张卡 ·
    其余 ⇒ 在补建队列里(由谁补 · 大约多久);每句都带「硬事实先查红旗与近 7 日公告」。其余情形 None。
    """
    from src.db.card_judgement import read_judgement

    if kind in GROUP_KINDS:
        return group_card(conn, kind, key, when, trade_date, as_of)
    if kind not in KINDS:
        raise ValueError(f"kind ∈ {' / '.join((*KINDS, *GROUP_KINDS))} · 收到 {kind!r}")
    if when not in ("night", "now"):
        raise ValueError(f"when ∈ night / now · 收到 {when!r}")
    k = SINGLE_KEY if kind in ("account", "market") else str(key or "").strip()
    if kind == "line" and not k.startswith("reason:"):
        raise ValueError(f"线卡 key 写规范线键 reason:<题材词> · 收到 {key!r}")
    if kind == "stock" and not (len(k) == 6 and k.isdigit()):
        raise ValueError(f"票卡 key 写 6 位代码 · 收到 {key!r}")
    night = _night_row(conn, kind, k, trade_date)
    missing = _missing_cards(conn, kind, k, trade_date)
    # 台账 #1291:这张票卡缺、而判断栏点到了它(线卡 roles ∪ 票卡)⇒ 一句(`missing_cards` 本身不变);
    # 第二轮 R11:线卡缺而研判场写了这条线的判断栏 ⇒ 同一个出字函数、同一套话
    missing_note: str | None = None
    if kind in ("stock", "line") and night is None:
        from src.fetch.object_cards_backfill import queue_note

        missing_note = queue_note(conn, trade_date, k, now=as_of, kind=kind)
    if when == "night":
        cells = dict((night or {}).get("cells") or {})
        inputs = dict((night or {}).get("inputs") or {})
        if night is None:
            inputs["night_jobs"] = {
                j: _receipt(conn, j, as_of) for j in ("object_cards_night", "object_cards_morning")
            }
    else:
        cells, inputs = build_now_card(conn, kind, k, trade_date, as_of, night=night)
    judgement: dict[str, Any] | None = None
    jmiss: str | None = None
    if kind in ("line", "stock"):
        j = read_judgement(conn, service_date=trade_date, kind=kind, object_key=k)
        if j is None:
            jmiss = JUDGEMENT_MISSING_TEXT
        else:
            judgement = {
                "fields": j["fields"],
                "by_task": j["by_task"],
                "written_at": j["written_at"],
                "settlement": j.get("settlement"),
            }
    elif kind == "market":
        ru = cells.get("market.state_ruling") or {}
        if ru.get("v") is None:
            jmiss = JUDGEMENT_MISSING_TEXT
        else:
            judgement = {"state_ruling": ru.get("v"), "source": "market_state_daily.ruling"}
    return {
        "kind": kind,
        "key": None if k == SINGLE_KEY else k,
        "when": when,
        "service_date": trade_date.isoformat(),
        "as_of": as_of.isoformat(timespec="seconds"),
        "cells": cells,
        "judgement": judgement,
        "judgement_missing": jmiss,
        "stale_cells": sorted(n for n, c in cells.items() if c.get("stale")),
        "missing_cards": missing,
        "missing_note": missing_note,
        "inputs": inputs,
    }


# ══ 🔴 DEC-341 · 簇卡与板块卡(派工单 B1 组 B5 第 5 条 · B6 第 2 条)══════════════════════════════════════

#: 簇 / 板块两种对象卡(`query_object_card(kind='cluster' | 'board')`)· 与四张卡同一个外形,另带 `object` 块
GROUP_KINDS: tuple[str, ...] = ("cluster", "board")


#: 簇卡 / 板块卡额外印的线表新列(包 B1 · 读数字典登记前也照印在 `object.readings`)
GROUP_EXTRA_COLS: tuple[str, ...] = (
    "sealed_share",
    "amount_yi",
    "peak10_ratio",
    "max_board",
    "prev_max_board",
    "member_absorb_share",
    "member_no_new_low_share",
    "member_pullback_median",
    "catalyst_level",
    "catalyst_fresh",
    "catalyst_date",
    "ladder",
    "ladder_shape",
    "leader_price",
    "front_vs_core_pp",
    "board_up_share",
    "seesaw_spread",
)
_SQL_GROUP_MEMBERS = """
SELECT DISTINCT ON (code) code, line_key, role, role_basis, pct_change, buyability, form_reseal, form_absorb,
       form_weak_to_strong, form_breakout, form_tail, form_no_new_low, cluster_key, board_keys, tick_ts,
       rel_obj_now_pct, rs5_obj, rs20_obj, dist_wave_start_pct, sealed_recent, entry_fit
  FROM line_member_tick WHERE trade_date = %s AND tick_ts <= %s AND code = ANY(%s)
 ORDER BY code, tick_ts DESC
"""


def _group_row(cur: Any, d: date, key: str, as_of: datetime, when: str) -> dict[str, Any] | None:
    if when == "night":
        return line_ticks_close(cur, d, as_of, [key]).get(key)
    got = _all(
        cur,
        "SELECT * FROM line_tick_5min WHERE trade_date = %s AND line_key = %s AND tick_kind = 'regular' "
        "AND tick_ts <= %s ORDER BY tick_ts DESC LIMIT 1",
        (d, key, as_of),
    )
    return got[0] if got else None


def group_card(
    conn: Any, kind: str, key: str | None, when: str, trade_date: date, as_of: datetime
) -> dict[str, Any]:
    """簇卡 / 板块卡 ⇒ 四张卡同一个外形 `{kind, key, when, service_date, as_of, cells, judgement, judgement_missing, stale_cells,
    missing_cards, missing_note, inputs}` + `object`:

    - `cells`:线表这一对象那一拍的读数格(键 = 读数字典 `line.*` · 三类对象同一套键)· `when='night'` = 收盘前最后一拍 · `now` = 截至 `as_of` 最近一拍
    - `object.state` = `{state, source, machine_state, machine_basis, ruled_by, ruled_at, valid_until, rejudge_due}`(机器初判 ‖ 模型裁定并排)
    - 簇卡 `object` = `{cluster_code, name, member_lines:[{line_key, name, n_sealed, member_pct_median, state}], pool:[{code, name, role, source,
      pct_change, buyability, forms{reseal, absorb, weak_to_strong, breakout, tail, no_new_low}, removed}], ruling:{ruled_by, ruled_on,
      first_ruled_on, valid_until, proposal_code, proposal_snapshot}}`
    - 板块卡 `object` = `{name, board_code, rank, on_board_now, members:[{code, name, pct_change, amount_yi, buyability, line_key,
      rel_obj_now_pct, rs5_obj, rs20_obj, dist_wave_start_pct, sealed_recent, entry_fit}], front:[按此刻涨幅排的码],
      etf:{code, rel_strength, amount_ratio_5m}}`(5 / 20 日等权涨幅 · 宽度 · 榜名次在 `cells` 的 `line.eq5_pct` / `line.eq20_pct` /
      `line.width` / `line.board_rank` · 收尾 A ②)
    - 对象读不到(簇已失效 / 板块当天没成立过)⇒ `cells={}` + `missing_note` 一句(不抛)。"""
    from src.db import theme_cluster as tc
    from src.db.desk_floors import object_state

    if when not in ("night", "now"):
        raise ValueError(f"when ∈ night / now · 收到 {when!r}")
    k = str(key or "").strip()
    pre = "cluster:" if kind == "cluster" else "board:"
    if not k.startswith(pre) or len(k) <= len(pre):
        raise ValueError(
            f"{'簇卡' if kind == 'cluster' else '板块卡'} key 写 {pre}<{'簇码' if kind == 'cluster' else '板块名'}> · 收到 {key!r}"
        )
    b = CardBuilder(now=as_of, expect_data_date=trade_date)
    obj: dict[str, Any] = {}
    note: str | None = None
    with conn.cursor(row_factory=dict_row) as cur:
        row = _group_row(cur, trade_date, k, as_of, when)
        put_tick_cells(
            b,
            "line",
            LINE_TICK_COLS,
            row,
            data_date=trade_date,
            table="line_tick_5min",
            missing_note=f"线表这一天没有 {k} 的行(对象当天没成立过)",
        )
        members: list[str] = []
        if kind == "cluster":
            c = next((x for x in tc.valid_clusters(conn, as_of) if x["cluster_key"] == k), None)
            if c is None:
                note = f"{k} 此刻不是有效簇(没认过 / 已过期 / 已失效)· 成员线各自为对象"
            else:
                pool = tc.pool_of(conn, k, as_of)
                ml = (
                    line_ticks_close(cur, trade_date, as_of, c["member_lines"])
                    if when == "night"
                    else {
                        lk: r
                        for lk in c["member_lines"]
                        if (r := _group_row(cur, trade_date, lk, as_of, "now")) is not None
                    }
                )
                obj.update(
                    {
                        "cluster_code": c["cluster_code"],
                        "name": c["name"],
                        "member_lines": [
                            {
                                "line_key": lk,
                                "name": (ml.get(lk) or {}).get("line_name"),
                                "n_sealed": (ml.get(lk) or {}).get("n_sealed"),
                                "member_pct_median": (ml.get(lk) or {}).get("member_pct_median"),
                                "state": (ml.get(lk) or {}).get("state")
                                or (ml.get(lk) or {}).get("machine_state"),
                            }
                            for lk in c["member_lines"]
                        ],
                        "ruling": {
                            "ruled_by": c["ruled_by"],
                            "ruled_on": str(c["ruled_on"]),
                            "first_ruled_on": str(c["first_ruled_on"]),
                            "valid_until": str(c["valid_until"]),
                            "proposal_code": c.get("proposal_code"),
                            "proposal_snapshot": c.get("proposal_snapshot") or {},
                        },
                    }
                )
                members = [str(p["code"]) for p in pool]
                obj["pool"] = [
                    {"code": str(p["code"]), "role": p["role"], "source": p["source"]} for p in pool
                ]
        else:
            from src.fetch.board_objects import BOARD_CARD_TOP_N, top_boards_at

            name = k.split(":", 1)[1]
            tops = {x["key"]: x for x in top_boards_at(conn, trade_date, as_of, n=10**6)}
            t0 = tops.get(k)
            obj.update(
                {
                    "name": name,
                    "board_code": (t0 or {}).get("code"),
                    "rank": (t0 or {}).get("rank"),
                    "on_board_now": t0 is not None,
                    "etf": {
                        "code": (row or {}).get("etf_code"),
                        "rel_strength": (row or {}).get("etf_rel_strength"),
                        "amount_ratio_5m": (row or {}).get("etf_amount_ratio_5m"),
                    },
                }
            )
            got = _all(
                cur,
                "SELECT DISTINCT code FROM line_member_tick WHERE trade_date = %s AND tick_ts <= %s AND %s = ANY(coalesce(board_keys, '{}'))",
                (trade_date, as_of, k),
            )
            members = sorted(str(r["code"]) for r in got)
            if row is None:
                note = f"{k} 当天没建过板块对象(板块强度榜前 {BOARD_CARD_TOP_N} 名才建)"
        mrows = (
            {str(r["code"]): r for r in _all(cur, _SQL_GROUP_MEMBERS, (trade_date, as_of, members))}
            if members
            else {}
        )
        names = (
            {
                str(r["code"]): r.get("name")
                for r in _all(cur, "SELECT code, name FROM stocks WHERE code = ANY(%s)", (members,))
            }
            if members
            else {}
        )
    det = [
        {
            "code": c,
            "name": names.get(c),
            "role": (mrows.get(c) or {}).get("role"),
            "line_key": (mrows.get(c) or {}).get("line_key"),
            "pct_change": _jsonable((mrows.get(c) or {}).get("pct_change")),
            "buyability": (mrows.get(c) or {}).get("buyability"),
            # 收尾 A ②:找票三列(此刻相对对象强多少 · 离这一波起点多远 · 能不能买)与 5 / 20 日相对 · 近 3 日封过板 · 能走的入场类别
            "rel_obj_now_pct": _jsonable((mrows.get(c) or {}).get("rel_obj_now_pct")),
            "rs5_obj": _jsonable((mrows.get(c) or {}).get("rs5_obj")),
            "rs20_obj": _jsonable((mrows.get(c) or {}).get("rs20_obj")),
            "dist_wave_start_pct": _jsonable((mrows.get(c) or {}).get("dist_wave_start_pct")),
            "sealed_recent": (mrows.get(c) or {}).get("sealed_recent"),
            "entry_fit": _jsonable((mrows.get(c) or {}).get("entry_fit")),
            "forms": {
                f: (mrows.get(c) or {}).get(f"form_{f}")
                for f in ("reseal", "absorb", "weak_to_strong", "breakout", "tail", "no_new_low")
            },
        }
        for c in members
    ]
    if kind == "cluster" and "pool" in obj:
        by = {d["code"]: d for d in det}
        obj["pool"] = [
            {
                **p,
                **{
                    kk: vv for kk, vv in by.get(p["code"], {}).items() if kk not in ("code", "role")
                },
            }
            for p in obj["pool"]
        ]
    elif kind == "board":
        obj["members"] = det
        # 收尾 A ②:板块的「前排」= 成员按此刻涨幅排(与 `board_objects.front_by_strength` 同序 · 涨幅缺的不排)
        obj["front"] = [
            x["code"]
            for x in sorted(
                (x for x in det if x.get("pct_change") is not None),
                key=lambda x: (-float(x["pct_change"]), str(x["code"])),
            )
        ]
    st = object_state(conn, k, as_of)
    obj["state"] = {
        "state": st["state"],
        "source": st["source"],
        "machine_state": st.get("machine_state"),
        "machine_basis": _jsonable((row or {}).get("machine_basis") or {}),
        "ruled_by": st.get("ruled_by"),
        "ruled_at": _jsonable(st.get("ruled_at")),
        "valid_until": _jsonable(st.get("valid_until")),
        "rejudge_due": st.get("rejudge_due"),
        "detail": st.get("detail"),
    }
    obj["readings"] = {c: _jsonable((row or {}).get(c)) for c in GROUP_EXTRA_COLS}
    cells = dict(b.cells)
    return {
        "kind": kind,
        "key": k,
        "when": when,
        "service_date": trade_date.isoformat(),
        "as_of": as_of.isoformat(timespec="seconds"),
        "cells": cells,
        "judgement": None,
        "judgement_missing": JUDGEMENT_MISSING_TEXT,
        "stale_cells": sorted(n for n, c in cells.items() if c.get("stale")),
        "missing_cards": [],
        "missing_note": note,
        "inputs": {"object": "line_tick_5min", "tick_ts": _jsonable((row or {}).get("tick_ts"))},
        "object": obj,
    }


def next_service_date(conn: Any, today: date) -> date | None:
    """今晚的卡服务哪一天 = today 之后的第一个交易日(周五 / 周六 / 周日夜都服务下周一)."""
    with conn.cursor(row_factory=dict_row) as cur:
        days = next_trading_days_db(cur, today, 1, include=False)
    return days[0] if days else None


def run_night_cards(
    service_date: date | None = None, *, as_of: datetime | None = None, conn: Any = None
) -> dict[str, Any]:
    """作业层:取「现在」当 as_of、建卡、提交、记回执(构建层 `build_night_cards` 不读墙钟)."""
    from src.core.time_utils import court_day, now_cn
    from src.db.job_receipts import note_receipt

    as_of = as_of or now_cn()

    def _go(c: Any) -> dict[str, Any]:
        # 🔴 缺省按庭日(18:00 前归昨天)算,不按日历今天:23:40 正点跑与过了 00:00 的补跑建的是同一天的卡
        sd = service_date or next_service_date(c, court_day(as_of))
        if sd is None:
            return {"error": "交易日历取不到服务日"}
        out = build_night_cards(c, sd, as_of)
        c.commit()
        return out

    if conn is not None:
        out = _go(conn)
    else:
        from src.db.pool import db_session

        with db_session() as c:
            out = _go(c)
    dd = out.get("data_date")
    note_receipt(
        rows_written=int(out.get("written") or 0),
        covers_date=date.fromisoformat(dd) if dd else None,
        source="object_card_night ← 证据包段函数 · line_tick_5min · line_member_tick · hard_facts · env_gear_daily",
        degraded=dd is None or "error" in out,
    )
    logger.info(f"object_cards · 服务 {out.get('service_date')} · 数据日 {dd} · {out.get('n')}")
    return out


@scheduled_job(
    trigger="cron",
    operation="object_cards_night",
    hour=23,
    minute=40,
)
def job_object_cards_night() -> dict[str, Any]:
    """每晚 23:40(证据包夜链前重建 23:35 · 硬事实 23:05 之后)· 服务下一个交易日 · 夜链跑不跑都出."""
    return run_night_cards()


@scheduled_job(
    trigger="cron",
    operation="object_cards_morning",
    trading_day_only=True,
    day_of_week="mon-fri",
    hour=7,
    minute=20,
)
def job_object_cards_morning() -> dict[str, Any]:
    """交易日 07:20(硬事实次晨班 07:10 之后)· 再出一次服务今天的卡(把隔夜新落的硬事实与公告带进票卡)."""
    from src.core.time_utils import today_cn

    return run_night_cards(today_cn())


__all__ = [
    "ACCOUNT_ID",
    "CARD_JOBS",
    "EVENT_AHEAD_TD",
    "KINDS",
    "LINE_TICK_COLS",
    "MEMBER_COLS",
    "NIGHT_LINE_PAGE_ROWS",
    "SINGLE_KEY",
    "CardBuilder",
    "REASON_LINE_ROLE",
    "REASON_THESIS",
    "append_night_line_cards",
    "append_night_stock_cards",
    "build_night_cards",
    "job_note",
    "line_ticks_close",
    "member_ticks_close",
    "night_line_set",
    "prev_trading_day_db",
]
