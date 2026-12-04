"""时间工具 · 全系统 UTC+8 业务日期统一钦定(2026-05-07 ship)

DEC-047 D-5(throttle.py UTC+8)+ 2026-05-07 全系统时间校准审计 钦定:

| 用途 | 时区 | 函数 |
|---|---|---|
| A 股交易日 / 持仓 today / 决策 cutoff / 当日数据查询 | **UTC+8 北京时间** | today_cn() |
| 盘中时段判断 / 业务时间戳显示 | **UTC+8 北京时间** | now_cn() |
| 夜链庭日(产物命名 / 取数 / 补跑 · DEC-218 D1) | **UTC+8 · 18:00 前归昨天** | court_day() |
| audit 时序对齐(HookContext.triggered_at) | UTC tz-aware | datetime.now(UTC)(本模块不提供) |

防回归(铁律 11 + 14):

任何业务代码不允许用:
- date.today() / datetime.now() (无 tz)· 用 OS 本地时区(隐式契约)
- datetime.now(UTC).date() 当业务 today(UTC date != 北京 date · 北京 0-7:59 期间会偏 1 天)

业务代码必须用本模块:today_cn() / now_cn() / is_intraday_cn() / is_auction_cn()

跟 src/scheduler/throttle.py 关系:
- throttle.py 是历史先行实现(_CN_TZ + _today_local + _is_intraday)· DEC-047 钦定 · 仍兼容
- 本模块是统一公共抽象 · 各处迁来用本模块函数
- _CN_TZ 跟 throttle._CN_TZ 同款定义 · 等价

跟 audit timestamp(UTC)区分:
- now_cn() = 业务时间(显示给用户 · 比较盘中时段 · 北京)
- datetime.now(UTC) = audit 绝对时序(HookContext.triggered_at 钦定 · base.py:48 强制 tz-aware UTC)
- 真核同一瞬间 · 只是显示时区不同 · 业务用 now_cn / audit 用 datetime.now(UTC)
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta, timezone

# DEC-047 D-5 钦定:中国 A 股市场 UTC+8 · 不允许凭感觉改 UTC
_CN_TZ = timezone(timedelta(hours=8))

# A 股交易时段(北京时间 · 2018-08-20 起 · 上交所 / 深交所 / 北交所一致)
_INTRADAY_MORNING_START = time(9, 30)
_INTRADAY_MORNING_END = time(11, 30)
_INTRADAY_AFTERNOON_START = time(13, 0)
_INTRADAY_AFTERNOON_END = time(15, 0)
_AUCTION_START = time(9, 15)
_AUCTION_END = time(9, 25)


def today_cn() -> date:
    """北京 today(UTC+8 · 业务日期入口)

    DEC-047 D-5 钦定 · 跟 throttle._today_local() 同款 · 全系统业务日期统一入口。

    用途:
    - 交易日判断:is_trading_day(today_cn())
    - 持仓 / 决策 cutoff:WHERE date >= today_cn() - timedelta(days=30)
    - 当日数据查询:WHERE trade_date = today_cn()
    - 当日股价同步:fetch_intraday(code, today_cn(), '5min')

    禁用替代品(2026-05-07 全系统校准钦定):
    - date.today() · 用 OS 本地时区(隐式契约 host=UTC+8 · 跨时区部署即爆)
    - datetime.now(UTC).date() · 当业务 today(北京 0-7:59 期间会比北京 today 早 1 天)
    """
    return datetime.now(_CN_TZ).date()


def now_cn() -> datetime:
    """北京 now(UTC+8 tz-aware · 业务时间戳)

    用途:
    - 盘中时段判断:now_cn().time() vs 9:30-15:00
    - ISO 时间戳显示:now_cn().isoformat()
    - 业务事件时间记录(decision_time / fetched_at 等)

    跟 datetime.now(UTC) 区分(2026-05-07 钦定):
    - now_cn() = 业务时间(显示 · 比较 · 业务记录)
    - datetime.now(UTC) = audit 时序对齐(HookContext.triggered_at · base.py:48 钦定)
    - 真核同一瞬间 · 显示时区不同 · 业务用本函数 / audit 用 UTC
    """
    return datetime.now(_CN_TZ)


def as_cn(dt: datetime) -> datetime:
    """任意时刻换成北京时刻(印面用)· naive 一律当**本机当地**时刻(`fromtimestamp()` / WMI 给的就是它 · 本机不在 +08).

    2026-10-26 夜:19:50 版本漂移那行印「最早启动 10-26 20:16 ≥ 源码 10-26 20:11」,两个都是本机 +11 时刻(北京 17:16 / 17:11)——
    比较没错(两边同为本机时刻),错在印面;同款换算 `p0_now._bj` 已在卡面用(D.12 L4)。
    """
    return (dt.astimezone() if dt.tzinfo is None else dt).astimezone(_CN_TZ)


#: 「注入时钟」认法的门槛(秒 · 评审 events S8 · 12-04):作业手里的此刻与真墙钟差超过它 ⇒ 回放 / 验收 / 用例注入的模拟时刻。
#: 定义 = |作业此刻 − 真墙钟|;口径 = 秒(naive 按北京时刻);初值来源 = 生产作业从取此刻到写库最慢约十几秒(分钟盯盘一拍
#: 最长 13 s · 回执 §5)⇒ 留到 10 分钟仍远小于回放 / 用例的模拟时刻(多为别的交易日 / 别的钟点);修正触发 = 生产出现一行
#: `written_at` 早于库钟超过这个数(作业从取此刻到写库超过 10 分钟)。工程容差,不是投资判据(不流到任何买卖判断)⇒ 不进常数表
#: (`constant_registry` · 主会话 12-04 定:回放 / 用例注入时钟的工程容差 · 种子行撤)。
INJECTED_CLOCK_SKEW_SEC = 600.0


def injected_clock(now: datetime | None) -> datetime | None:
    """事件行「写完那一刻」(`intraday_analysis.written_at`)用哪个钟(评审 events S8 · 纯函数 · 读真墙钟)⇒
    作业手里的此刻是注入的模拟时刻(与真墙钟差 > `INJECTED_CLOCK_SKEW_SEC`)⇒ 返回它(回放 / 验收里写完时刻 = 那一拍);
    生产(此刻就是真钟)/ 没给 ⇒ None(写口用库钟 `clock_timestamp()` · 写完那一刻 · M085 / M086)。"""
    if now is None:
        return None
    n = now if now.tzinfo is not None else now.replace(tzinfo=_CN_TZ)
    real = datetime.now(UTC)
    return n if abs((n - real).total_seconds()) > INJECTED_CLOCK_SKEW_SEC else None


def is_intraday_cn(now: datetime | None = None) -> bool:
    """A 股盘中(连续竞价)· 9:30-11:30 / 13:00-15:00 北京时间

    不含集合竞价(用 is_auction_cn())· 午休 11:30-13:00 返回 False

    args:
        now: 可选 · 测试时注入(默认 now_cn())· 必须 tz-aware 否则 ValueError
    """
    n = now or now_cn()
    if n.tzinfo is None:
        raise ValueError("is_intraday_cn 接收 tz-aware datetime · 防 host 时区凭感觉错")
    t = n.astimezone(_CN_TZ).time()
    return (
        _INTRADAY_MORNING_START <= t <= _INTRADAY_MORNING_END
        or _INTRADAY_AFTERNOON_START <= t <= _INTRADAY_AFTERNOON_END
    )


def is_auction_cn(now: datetime | None = None) -> bool:
    """A 股集合竞价 · 9:15-9:25 北京时间(精确撮合窗口)

    ⚠️ DEC-122 复审 B45-F5 注记:本函数是**精确撮合时段**判定(硬止 9:25:00)·
    scheduler job 守卫请用 `src.fetch.intraday_jobs._is_auction_time`(带 9:27 宽限 ·
    DEC-122 批5-2:9:25 整点 fire 被前轮 ~70s 挤后用本函数会恒 skip = INFRA-6 复发)。
    当前 src 内 0 调用方 · 留作时段语义官方入口。

    args:
        now: 可选 · 测试时注入(默认 now_cn())· 必须 tz-aware 否则 ValueError
    """
    n = now or now_cn()
    if n.tzinfo is None:
        raise ValueError("is_auction_cn 接收 tz-aware datetime · 防 host 时区凭感觉错")
    t = n.astimezone(_CN_TZ).time()
    return _AUCTION_START <= t <= _AUCTION_END


# DEC-218 D1 钦定:庭日 = 开链那晚的北京日 · 18:00 前归昨天(夜链跨午夜,today_cn() 命名必错)
_COURT_DAY_ROLLOVER_HOUR = 18


def court_day(now: datetime | None = None) -> date:
    """庭日(DEC-218 D1 · 2026-09-04 · 夜链全部 0-LLM job 与 spec 产物命名的唯一日期口径)

    **庭日 = 开链那晚的北京日**:北京时 < 18:00 取昨天,≥ 18:00 取今天。
    研判场 23:00 起、庭 01:30 起、哨兵 07:30 起、晨间 0-LLM 06:30~06:55、`night_chain_status` 08:50、
    `sentinel_card_guard` 09:00 —— 同一晚的链,全部落在同一个庭日;补跑同此,不再是例外条款。

    为什么是 18:00 不是 20:00(旧 `night_chain_jobs._court_date` 用 20:00):
    18:00 是收盘后、任何夜链 job 起跑前的最早整点;`night_readiness` 20:20 起、
    `evening_delta_pack` 22:50、证据包 refresh 22:00 起(当时止于 05:55 · 2026-10-14 起延到次日 17:55,正是借本口径「18:00 前恒指向开链那晚」)在两个口径下结果相同,
    18:00~20:00 之间没有夜链 job,所以换口径对现有调用方零影响,只是把边界从「碰巧没人跑的时刻」
    挪到「语义上属于当晚的时刻」。

    禁用替代品:`today_cn() - timedelta(days=1)`(04:30 / 05:10 那类「查昨晚」的 job 在 18:00 后手动
    直调会指向错误的一天)· `now.date()`(跨午夜后指向 D+1 ⇒ 找不到研判场 D 日产物 ⇒ 判「未收工」)。

    args:
        now: 可选 · 测试时注入(默认 now_cn())· 必须 tz-aware 否则 ValueError
    """
    n = now or now_cn()
    if n.tzinfo is None:
        raise ValueError("court_day 接收 tz-aware datetime · 防 host 时区凭感觉错")
    n = n.astimezone(_CN_TZ)
    return n.date() if n.hour >= _COURT_DAY_ROLLOVER_HOUR else (n - timedelta(days=1)).date()


def is_council_night(d: date) -> bool:
    """当晚有没有庭(DEC-239 D11 · DEC-240 · 2026-09-25 · 夜链开链闸的**单一真相**)

    **开庭 ⟺ 庭日 `d` 的次一日历日是交易日。** 夜链(研判场 + 裁决庭 + 次晨哨兵)与它的 0-LLM 前置层
    (`night_readiness` / `ignition_cluster_leads` / `kill_precheck` / `evening_delta_pack` / `evidence_pack_refresh` /
    `direction_phase_leg_guard`)只在这样的夜开:周日夜(周一开市)开,周一~周四夜开,
    **周五夜 / 节前夜 / 假日夜不开**(次日不开市 ⇒ 裁的是同一份最后交易日数据,周日夜或长假最后一夜再裁)。

    为什么不再是「周六以外」(2026-08-31 批5 A-12 的旧判据):那条判据让 09-24(节前夜)/ 09-25(假日夜)/
    每个周五夜各开一次全套 LLM 链,裁同一份数据,周日夜第三次 ——用户09-24:(略)。

    退路:日历没加载 / 该年没灌 ⇒ 尝试按需加载次日那一年;仍不成 ⇒ **退周历近似(次日是周一~周五 ⇒ 开)并 warning**
    —— 近似只比旧判据多排掉周五夜,不会比旧判据更差;节假日在近似下会照旧空转一夜,代价 = 一个没人读的空文件。
    `court_day()` 的 18:00 翻转口径不动;0-LLM 交易日 job 的 `trading_day_only` 闸不动(D11 不做清单)。

    args:
        d: 庭日(`court_day()` 口径 · 北京 <18:00 归昨天)
    """
    nxt = d + timedelta(days=1)
    verdict = trading_day_or_none(nxt)
    if verdict is None:
        from src.core.logging import get_logger

        get_logger("fetch").warning(
            f"is_council_night · 交易日历不可用 ⇒ 退周历近似 · 庭日 {d} 次日 {nxt} weekday={nxt.weekday()}"
        )
        return nxt.weekday() < 5
    return verdict


def prev_council_night(d: date, *, max_back: int = 40) -> date | None:
    """庭日 `d` 之前最近的开庭夜(「昨庭」)· 日历不可用 / 回看 `max_back` 天找不到交易日 ⇒ None(调用方自己退路并说破).

    开庭 ⟺ 次一日历日是交易日(`is_council_night`)⇒ 开庭夜集合 = {交易日 − 1 天};
    **`d` 当天及以前最近一个交易日的前一天**就是 `d` 之前最近的开庭夜(交易日 T ≤ d ⟺ T − 1 < d)。
    例:庭日 09-28(周一)⇒ 09-27;庭日 09-27(周日 · 中秋 + 周末)⇒ 09-24 是最近交易日 ⇒ 09-23;
    庭日 10-07(国庆最后一夜)⇒ 09-30 ⇒ 09-29(隔 8 天)。

    为什么要它(2026-09-28 · 09-28 首个交易日核对):「昨庭同码行」曾用 `now() - interval '4 days'` 近似,
    09-24 02:45 写的上一庭行到 09-28 06:56 本庭已隔 4 天 4 小时 ⇒ 读不到 ⇒ XXXXXX 连 2 庭命中被当成首夜放过闸门 22。
    """
    for k in range(max_back):
        t = d - timedelta(days=k)
        v = trading_day_or_none(t)
        if v is None:
            return None
        if v:
            return t - timedelta(days=1)
    return None


#: SQL 版「昨庭起点」(无参执行的体检 SQL 内联用 · 与 `prev_council_night` 同一把尺):
#: 庭日 = 北京时刻 − 18 小时的日期(`court_day` 翻转口径)· 昨庭 = 庭日当天及以前最近一个交易日的前一天 · 起点 = 那天 18:00 北京。
#: 日历表空 ⇒ 退回旧近似 `now() - 4 days`(不静默成 0 行)。
#: 🔴 `#1104 ②` 同根(2026-11-06):日历上的上一开庭夜**没开庭**(库里 0 行庭行)⇒ 再取「今夜起点之前最后一条庭行」
#: 那夜的 18:00,两者取更早(LEAST 忽略 NULL:没有庭行时就是日历起点)。回看 14 天。
PREV_COURT_NIGHT_START_SQL = (
    "LEAST(COALESCE(((SELECT max(tc.trade_date) FROM trade_calendar tc WHERE tc.is_trading_day"
    " AND tc.trade_date <= ((now() AT TIME ZONE 'Asia/Shanghai') - interval '18 hours')::date)"
    " - 1 + time '18:00') AT TIME ZONE 'Asia/Shanghai', now() - interval '4 days'),"
    " (SELECT ((((max(pc.created_at) AT TIME ZONE 'Asia/Shanghai') - interval '18 hours')::date"
    " + time '18:00') AT TIME ZONE 'Asia/Shanghai') FROM decisions pc"
    " WHERE pc.task_id = 'daily_council' AND pc.domain = 'stocks' AND pc.voided_at IS NULL"
    " AND pc.created_at >= now() - interval '14 days'"
    " AND pc.created_at < ((((now() AT TIME ZONE 'Asia/Shanghai') - interval '18 hours')::date"
    " + time '18:00') AT TIME ZONE 'Asia/Shanghai')))"
)


def trading_day_or_none(d: date) -> bool | None:
    """`d` 是不是交易日 · 日历没加载就按需加载一次 · **整体不可用返 None**(调用方自己决定退路并说破).

    与 `src.calendar.is_trading_day` 的区别只有一条:那个函数在日历未加载时 raise(反偷懒 · 抓取 job 该 skip),
    而夜链开链闸 / 非交易日建包这类**必须给出一个答案**的调用方需要「答不出」这一格来退周历近似。
    ⚠️ 不要在抓取类 job 里用它替代 `trading_day_only` —— 那些 job 的正确退路是 skip,不是近似。
    """
    try:
        from src.calendar import is_trading_day, load_calendar_into_memory

        try:
            return is_trading_day(d)
        except Exception:  # noqa: BLE001 · 该年未加载 ⇒ 按需加载一次再判(MCP / 测试进程没走 wiring)
            load_calendar_into_memory([d.year])
            return is_trading_day(d)
    except Exception:  # noqa: BLE001 · yaml 缺 / 坏 / 该年没灌 ⇒ 答不出
        return None


def data_day(now: datetime | None = None, *, max_back: int = 15) -> date:
    """数据日 = ≤ 庭日(`court_day` · 北京 <18:00 归昨天)的最近交易日 · 写「这份读数是哪天的」时间戳的默认值.

    为什么不能用 `today_cn()`(2026-10-27 研判场终稿未完成清单实证):夜链 00:00~04:00 写四价时 `today_cn()` 已是 D+1,
    交易日 D 收盘后定的四价被戳成 D+1 ⇒ ①「锚日严格早于最近披露日」(`four_price_readings`)把 D+1 当天的披露当成锚已纳入 ·
    ② 除权折算(`ignition_watch_materialize` 以锚日为坐标日)在 D+1 除权时漏折。周日 ICR 同理(庭日周日 ⇒ 数据周五)。
    日历不可用 ⇒ 退庭日并 warning(与修前相比只会早一天,不会更晚)。
    """
    cd = court_day(now)
    for k in range(max_back):
        t = cd - timedelta(days=k)
        v = trading_day_or_none(t)
        if v is None:
            break
        if v:
            return t
    from src.core.logging import get_logger

    get_logger("db").warning(f"data_day · 交易日历不可用或 {max_back} 天内无交易日 ⇒ 退庭日 {cd}")
    return cd


__all__ = [
    "_CN_TZ",
    "as_cn",
    "court_day",
    "INJECTED_CLOCK_SKEW_SEC",
    "data_day",
    "injected_clock",
    "is_auction_cn",
    "is_council_night",
    "is_intraday_cn",
    "now_cn",
    "today_cn",
    "trading_day_or_none",
]
