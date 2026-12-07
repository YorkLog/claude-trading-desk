"""交易日历模块(A-5 · Round 2 E1 · DEC-022)

数据源(DEC-230 · 2026-09-17 单一源):
- **唯一源 · iFinD `get_trade_dates`**(交易所官方口径 · 零消耗接口 · 2026-08-29 实测)
- 取不到 ⇒ `sync_calendar` 直接抛(季度手跑的命令,失败了人会看见并重跑)· **没有备用源**
  (原 AKShare 新浪应急腿随 DEC-230 原则 3 删除 · 2025 年 243/243、2026 年 242/242 与 iFinD 零差异,
  已落的 yaml 不需要重取)

存储层:
- 主路径 · yaml 缓存 `config/trade_calendar_{year}.yaml`(跨进程快读)
- 辅路径 · PG `trade_calendar` 表(供 SQL JOIN · 未来业务用)
- 内存 · 启动时显式 load_calendar_into_memory · 模块变量 frozenset 加速查询

反偷懒:
- is_trading_day / next_trading_day 调用时日历必须已加载
  → 未加载直接 raise DataSourceError(不 silent True / False)
- sync_calendar 数据量 < 200 天 → raise(反偷懒硬门)
- 缓存文件损坏(YAML 解析失败 / 缺 year 字段)→ raise ConfigSchemaError

接口清单:
- load_calendar_into_memory(years=None)        启动时调用 · 加载 yaml 到内存
- is_trading_day(d: date) -> bool
- next_trading_day(d: date) -> date            跨年自动往下找最多 30 天
- get_trade_dates(year: int) -> list[date]     拿某年交易日清单(从内存)
- sync_calendar(year: int)                     重建某年 yaml + PG · 用户手跑
"""

from __future__ import annotations

import datetime as _dt
from pathlib import Path
from typing import cast

import yaml

from src.core.exceptions import (
    ConfigSchemaError,
    DataSourceError,
)
from src.core.logging import get_logger

logger = get_logger("fetch")

ROOT = Path(__file__).resolve().parents[2]
CACHE_DIR = ROOT / "config"

MIN_TRADING_DAYS_PER_YEAR = 200

_CALENDAR_IN_MEMORY: dict[int, frozenset[_dt.date]] = {}
_SORTED_CACHE: dict[int, list[_dt.date]] = {}


def _cache_path(year: int) -> Path:
    return CACHE_DIR / f"trade_calendar_{year}.yaml"


def _load_yaml(path: Path) -> list[_dt.date]:
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        raise ConfigSchemaError(
            component="calendar/yaml",
            operation="load",
            root_cause=f"yaml parse error in {path.name}: {e}",
        ) from e
    if not isinstance(raw, dict) or "year" not in raw or "trade_dates" not in raw:
        raise ConfigSchemaError(
            component="calendar/yaml",
            operation="load",
            root_cause=f"{path.name} missing required keys (year / trade_dates)",
        )
    dates_raw = raw["trade_dates"]
    if not isinstance(dates_raw, list):
        raise ConfigSchemaError(
            component="calendar/yaml",
            operation="load",
            root_cause=f"{path.name} trade_dates must be a list",
        )
    result: list[_dt.date] = []
    for d in dates_raw:
        if isinstance(d, _dt.date):
            result.append(d)
        elif isinstance(d, str):
            try:
                result.append(_dt.date.fromisoformat(d))
            except ValueError as e:
                raise ConfigSchemaError(
                    component="calendar/yaml",
                    operation="load",
                    root_cause=f"bad date '{d}' in {path.name}: {e}",
                ) from e
        else:
            raise ConfigSchemaError(
                component="calendar/yaml",
                operation="load",
                root_cause=f"unsupported date value type {type(d).__name__} in {path.name}",
            )
    if len(result) < MIN_TRADING_DAYS_PER_YEAR:
        raise ConfigSchemaError(
            component="calendar/yaml",
            operation="load",
            root_cause=(
                f"{path.name} has {len(result)} dates · expected >= "
                f"{MIN_TRADING_DAYS_PER_YEAR} trading days per year"
            ),
        )
    return sorted(result)


def load_calendar_into_memory(years: list[int] | None = None) -> dict[int, int]:
    """启动时加载 yaml 缓存到内存 · 反偷懒硬门(未加载禁 is_trading_day 调用)

    参数:
        years · 要加载的年度清单 · 默认加载 CACHE_DIR 下所有 trade_calendar_*.yaml

    返回:
        {year: count} 加载摘要 · 调用方可 logger 打印

    抛:
        DataSourceError · 指定 year 的 yaml 不存在
        ConfigSchemaError · yaml 损坏 / 缺 key / 数据量 < 200
    """
    global _CALENDAR_IN_MEMORY, _SORTED_CACHE
    summary: dict[int, int] = {}

    if years is None:
        years = sorted(
            {
                int(p.stem.split("_")[-1])
                for p in CACHE_DIR.glob("trade_calendar_*.yaml")
                if p.stem.split("_")[-1].isdigit()
            }
        )
        if not years:
            raise DataSourceError(
                component="calendar/load",
                operation="discover",
                root_cause=(
                    f"no trade_calendar_*.yaml found under {CACHE_DIR} · "
                    "run scripts/scheduler/sync_trade_calendar.py first"
                ),
            )

    for year in years:
        path = _cache_path(year)
        if not path.exists():
            raise DataSourceError(
                component="calendar/load",
                operation="read_cache",
                root_cause=(
                    f"{path} missing · run scripts/scheduler/sync_trade_calendar.py --year {year}"
                ),
            )
        dates = _load_yaml(path)
        _CALENDAR_IN_MEMORY[year] = frozenset(dates)
        _SORTED_CACHE[year] = dates
        summary[year] = len(dates)
        logger.info(f"calendar loaded year={year} count={len(dates)}")
    return summary


def _require_loaded(year: int) -> frozenset[_dt.date]:
    cal = _CALENDAR_IN_MEMORY.get(year)
    if cal is None:
        raise DataSourceError(
            component="calendar/query",
            operation="is_trading_day",
            root_cause=(f"year {year} not loaded · call load_calendar_into_memory([{year}]) first"),
        )
    return cal


def is_trading_day(d: _dt.date) -> bool:
    """判断日期是否为 A 股交易日

    反偷懒:
    - 日历未加载该年度 → raise DataSourceError
    - 不 silent True(防周末误当交易日跑抓取 job)
    """
    cal = _require_loaded(d.year)
    return d in cal


def next_trading_day(d: _dt.date, max_lookahead: int = 30) -> _dt.date:
    """找严格大于 d 的下一个交易日 · 最多向后看 max_lookahead 天

    跨年自动加载下一年(若下一年已加载)· 否则 raise DataSourceError。
    """
    cur = d + _dt.timedelta(days=1)
    for _ in range(max_lookahead):
        cal = _CALENDAR_IN_MEMORY.get(cur.year)
        if cal is None:
            raise DataSourceError(
                component="calendar/query",
                operation="next_trading_day",
                root_cause=(f"year {cur.year} not loaded while searching next_trading_day for {d}"),
            )
        if cur in cal:
            return cur
        cur = cur + _dt.timedelta(days=1)
    raise DataSourceError(
        component="calendar/query",
        operation="next_trading_day",
        root_cause=f"no trading day found within {max_lookahead} days after {d}",
    )


def prev_trading_day(d: _dt.date, max_lookback: int = 30) -> _dt.date:
    """找严格小于 d 的上一个交易日 · 最多向前看 max_lookback 天(与 `next_trading_day` 对称).

    🔴 2026-10-08:散在各模块的「逐天回退 max 7 天」helper 在国庆(10-01~10-07 · 恰 7 个非交易日)后首日
    全部落兜底 —— `intel_jobs._prev_trading_day` 兜底「昨天」= 10-07 ⇒ morning_backfill 把约 30 张表全判过期、
    白跑 260 秒补数后报「假成功检出」ERROR。春节同理。⇒ 统一走这里,30 天窗口。
    未加载年份 raise DataSourceError(不 silent 猜)。
    """
    cur = d - _dt.timedelta(days=1)
    for _ in range(max_lookback):
        cal = _CALENDAR_IN_MEMORY.get(cur.year)
        if cal is None:
            raise DataSourceError(
                component="calendar/query",
                operation="prev_trading_day",
                root_cause=(f"year {cur.year} not loaded while searching prev_trading_day for {d}"),
            )
        if cur in cal:
            return cur
        cur = cur - _dt.timedelta(days=1)
    raise DataSourceError(
        component="calendar/query",
        operation="prev_trading_day",
        root_cause=f"no trading day found within {max_lookback} days before {d}",
    )


def get_trade_dates(year: int) -> list[_dt.date]:
    """拿某年交易日清单(从内存 · 有序)"""
    _require_loaded(year)
    return list(_SORTED_CACHE[year])


#: 源标识 → yaml 里写死的那个字符串(行级留痕:跨进程读缓存的人只看得到这一格)
_SOURCE_LABEL = {"ifind": "ifind.get_trade_dates"}


def _dump_yaml(year: int, dates: list[_dt.date], source: str = "ifind") -> Path:
    """写 yaml 缓存 · **source 字段必须如实**

    🔴 这一格是「静默换口径」的最后一道痕:一份 akshare 补出来的日历与 iFinD 取的
    **长得一模一样**,而 yaml 是跨进程的唯一缓存 —— 不记 source,半年后没人答得出
    「2027 年那份日历到底是谁给的」。
    """
    path = _cache_path(year)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "year": year,
        "source": _SOURCE_LABEL.get(source, source),
        "count": len(dates),
        "trade_dates": [d.isoformat() for d in dates],
    }
    path.write_text(
        yaml.safe_dump(payload, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )
    return path


def _fetch_from_ifind(year: int) -> list[_dt.date]:
    """调 iFinD `get_trade_dates`(**主源** · 交易所官方口径)· 失败 raise 交上层降级"""
    from src.fetch.ifind_http import ths_get_trade_dates

    try:
        raw = ths_get_trade_dates(f"{year}-01-01", f"{year}-12-31")
    except Exception as e:
        raise DataSourceError(
            component="calendar/ifind",
            operation="get_trade_dates",
            root_cause=f"{type(e).__name__}: {e}",
        ) from e
    dates = sorted({_dt.date.fromisoformat(str(d)[:10]) for d in raw})
    if len(dates) < MIN_TRADING_DAYS_PER_YEAR:
        raise DataSourceError(
            component="calendar/ifind",
            operation="validate",
            root_cause=(
                f"year {year} got only {len(dates)} dates · expected >= {MIN_TRADING_DAYS_PER_YEAR}"
            ),
        )
    return dates


def _write_to_pg(dates: list[_dt.date]) -> int:
    """把交易日写入 PG trade_calendar 表 · 返回 upsert 行数"""
    from src.db.pool import transactional

    @transactional(operation="calendar_upsert", level="READ COMMITTED")
    def _inner(conn: object, dates: list[_dt.date]) -> int:
        from psycopg import Connection

        c = cast(Connection[object], conn)
        rows = [
            (d, True)  # 只插交易日 · is_trading_day=True
            for d in dates
        ]
        c.cursor().executemany(
            "INSERT INTO trade_calendar(trade_date, is_trading_day) VALUES (%s, %s) "
            "ON CONFLICT (trade_date) DO UPDATE SET is_trading_day=EXCLUDED.is_trading_day",
            rows,
        )
        # 批量更新 previous/next_trading_day · 单 SQL 窗口函数
        c.execute(
            """
            WITH ordered AS (
                SELECT trade_date,
                       LAG(trade_date) OVER (ORDER BY trade_date) AS prev_td,
                       LEAD(trade_date) OVER (ORDER BY trade_date) AS next_td
                FROM trade_calendar
                WHERE is_trading_day = TRUE
            )
            UPDATE trade_calendar t
            SET previous_trading_day = o.prev_td,
                next_trading_day = o.next_td
            FROM ordered o
            WHERE t.trade_date = o.trade_date
            """
        )
        return len(rows)

    return _inner(dates)


def sync_calendar(year: int, write_pg: bool = True) -> dict[str, object]:
    """用户每季度手跑 · 重建某年 yaml 缓存 + 写 PG trade_calendar 表(iFinD 单一源 · DEC-230)

    参数:
        year     · 要同步的年度
        write_pg · 是否写入 PG(测试可关)

    返回:
        {"year", "count", "yaml_path", "pg_rows", "source"}

    抛:
        DataSourceError · iFinD 取不到 / 不足 200 天(**不写任何东西** · 旧 yaml 原样保留)
    """
    logger.info(f"calendar sync started year={year}")
    source = "ifind"
    dates = _fetch_from_ifind(year)
    yaml_path = _dump_yaml(year, dates, source=source)
    pg_rows: int | None = None
    if write_pg:
        pg_rows = _write_to_pg(dates)
    logger.info(
        f"calendar sync done year={year} count={len(dates)} source={source} "
        f"yaml={yaml_path.name} pg_rows={pg_rows}"
    )
    return {
        "year": year,
        "count": len(dates),
        "yaml_path": str(yaml_path),
        "pg_rows": pg_rows,
        "source": source,
    }


__all__ = [
    "MIN_TRADING_DAYS_PER_YEAR",
    "get_trade_dates",
    "is_trading_day",
    "load_calendar_into_memory",
    "next_trading_day",
    "sync_calendar",
]


def lookback_floor(as_of: _dt.date, max_back_days: int) -> _dt.date:
    """回看下沿 = 「as_of − max_back_days 自然日」与「同等交易日数之前那个交易日」取更早者(纯日期 · 读内存日历).

    🔴 长假盲区(2026-10-08 博弈行 · 10-09 推荐复盘 / 研报日更 / 题材反查 …… 一夜普查 15 处同型):按自然日回看
    「上一交易日 / 最近几个交易日」的读写口,在国庆(相邻交易日隔 8~9 天)、春节(隔 11 天)后首日静默读不到 —— 不报错,
    只是少了一截。交易日数 = ⌊自然日 × 5/7⌋:平常周两条下沿相同(7 自然日 ≡ 5 交易日 · 5 ≡ 3),只在跨长假时放宽到
    同样多的交易日;日历读不出 ⇒ 退回自然日下沿(与修前同,不更差)。全仓单一写法(原住 `src/db/game_state.py`)。
    """
    lo = as_of - _dt.timedelta(days=max_back_days)
    n_td = max(1, (int(max_back_days) * 5) // 7)

    def _back(d: _dt.date) -> _dt.date:
        for _ in range(n_td):
            d = prev_trading_day(d)
        return d

    try:
        try:
            td_lo = _back(as_of)
        except Exception:  # noqa: BLE001 · 本进程还没加载该年份(MCP 子进程常见)⇒ 现加载一次再试
            load_calendar_into_memory(sorted({as_of.year - 1, as_of.year}))
            td_lo = _back(as_of)
    except Exception:  # noqa: BLE001 · 日历不可用 ⇒ 自然日下沿(修前口径)
        return lo
    return min(lo, td_lo)
