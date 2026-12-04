"""夜版票卡 / 线卡补建作业 `object_cards_backfill`(台账 #1291 · 盯盘报告 2026-11-24 F1 / F2 · 线卡 = 工单第二轮 R11 · DEC-338 底图 · 0 LLM).

## 它守的对象(铁律 53)

`object_card_night` 里**判断栏点到的票与线**那一面:研判场线卡 `roles` 点的票 ∪ 庭写了票卡判断栏(`card_judgement.kind='stock'`)的票
—— 庭按线卡的龙头写票卡、要读它的硬事实格;执行官白天读票卡;以及研判场写了线卡判断栏(`kind='line'`)而 23:40 那一版名单里没有的线
(工单第二轮 R11 · 庭日 11-23 `reason:光模块` 是主攻线、主线页第 16 名、不在升温线 ⇒ 线卡 `cells={}`)。两张表(`card_judgement` ·
`object_card_night` · 迁移 0341)任一退役、或判断栏不再点票 / 点线 ⇒ 本作业是死件。

## 为什么是作业、不在写口里同步建

原先线卡写入那一刻同步补建(`card_judgement._ensure_role_stock_cards` · 集成评审 N10):一只约 25 秒(群体基率格
`form_base_rate` 约 20 秒 · `stock_extra_readings` 约 4 秒 · 只读试算 603127),缺 4 只就 ≥100 秒 > MCP 60 秒时限 ⇒
庭日 11-23 夜影视 / 创新药两张带 `roles` 的线卡写口次次超时(台账 #1291 · 逐只补建实测 24 ~ 52 秒一只);
庭自己挑的票写票卡判断栏时根本不补建(82 只里 2 只没有夜版卡 · F2)。
⇒ 写口只落判断栏、立即返回(回执 `stock_cards.queued` 点名排队的票 · `src/db/card_judgement.py`),缺的卡由本作业补。

## 行为(工单 `docs/audits/WO-2026-11-24-watch-fix-batch.md` A 项行为表)

- 每 `EVERY_MIN` 分钟一拍,北京 20:00 ~ 次日 09:20(夜链窗 + 晨间 · 不限交易日:周日夜也开庭);cron 盖整点小时,
  窗外那几拍(09:22 ~ 09:58)进来就返回(`in_window`)。
- 补建面(`pending_backfill` · 一条 SQL):`service_date >= surface_since(此刻)` 的线卡 `roles` 里的票 ∪ 有票卡判断栏的票,
  扣掉该服务日已有 `object_card_night` 票卡的;没有缺的 ⇒ 就此返回。起点 `surface_since`(工单第二轮 R6):北京 ≤ 09:20 ⇒ 今天,
  其余(20:00 开窗之后 · 以及作业不跑的白天)⇒ **明天**(日历日)—— 晚上不给已经收盘的当天补卡(白耗一只 25 ~ 50 秒,连败的票还会整晚重试)。
- 线卡(R11):补建面另一路 = `service_date >= surface_since(此刻)` 有线卡判断栏而没有夜版线卡的线(`pending_line_backfill` ·
  与票卡同一条 SQL 出 · 同样只补整份建过的服务日);逐条调 `object_cards.append_night_line_cards`(照票卡那一个:只补缺的 · 同一把咨询锁 ·
  `ON CONFLICT DO NOTHING RETURNING`);一张约 1 秒 ⇒ **线卡排在票卡前面补**;失败 / 连败 / 告警 / 回执与票卡同一套
  (回执里线卡那一项写 `{service_date, kind: 'line', line_key}`)。
- 🔴 只补「整份夜版已经建过」的服务日(那天有账户卡 `account:_`):整份还没建 ⇒ 不先补零散票卡(记进回执 `waiting_base`)——
  23:40 / 07:20 整份建卡本来就把判断栏点到的票收进名单(`object_cards.night_stock_set` 最后两路),而零散票卡会让读方以为
  底图在(`night_base_map.base_missing` = 四类卡全 0 · `object_cards._missing_cards` 整天没有才四类全列)⇒ 盖掉「机器底图也缺」。
- 逐只调 `object_cards.append_night_stock_cards`(只补缺的 · 已有的一格不动 · `ON CONFLICT DO NOTHING`)、**逐只提交**:
  一只抛异常只回滚它自己、记日志与回执 `failed_cards`,其余照建,下一拍重试;上一拍失败过的票排到这一拍最后
  (同一只连续失败不拖慢别的票 · 连败计数在进程内存 `_FAIL_STREAK`,重启清零)。
- 🔴 坏了要有人知道(工单第二轮 R2):某只票连续失败满 `FAIL_ALERT_STREAK` 拍(约 6 分钟)⇒ 作业返回值顶层带
  `backfill_failed: True` 与 `error`(「服务日 码 ×N 拍:原因」· 截 200 字)⇒ 调度器现有软失败路径
  (`registry._detect_soft_fail` 只认顶层 `*_failed is True` / `skipped_reason` / 裸 `error`)记 `soft_fail` 回执并推运维告警
  (每作业 1 小时节流 · 3 日升级);1 ~ 2 拍的瞬时失败不告警(回执 `degraded` 照旧 · 读口 / 写口那句照实说补建失败)。
- 🔴 与整份建卡并发的**正确性由锁保证**(工单第二轮 R3):整份建卡(`object_cards._upsert` · 先删整天再逐张插)在 DELETE 之前、
  补建(`append_night_stock_cards`)在 INSERT 之前(算完卡之后)取同一把事务级咨询锁(`object_cards.lock_night_service_date` ·
  键 = hashtext('object_card_night:' || 服务日))⇒ 同一服务日两边串行,任何次序都不撞主键:补建先拿锁 ⇒ 整份建卡等它提交后再删再插;
  整份建卡先拿锁 ⇒ 补建等它提交后 `ON CONFLICT DO NOTHING`。
- 整份建卡那两班(23:40 `object_cards_night` · 周一到周五 07:20 `object_cards_morning`)这一轮还没落库时不补(`_builder_busy`)——
  **等待只为省工**:它整天重建会把判断栏点到的票一并建进去(`night_stock_set` 最后两路),这时补出来的卡转眼被它删了重插,白算;
  拍头核一次,建卡中途每只之前再核一次。最多等 `BUILDER_WAIT_MAX_S`,等满照跑并把这句写进回执(照跑也不会撞主键 · 锁在)。
- 每拍 `note_receipt(rows_written=建成张数, covers_date=服务日)`;单实例:调度器缺省 `max_instances=1 · coalesce=True`
  (上一拍没跑完,下一拍合并 · `scripts/scheduler/main.py`)。
- 23:40 建卡与 07:20 晨版的算法不动(群体基率格慢是同一路径 · 不在这一批)。
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from datetime import date, datetime, time, timedelta
from typing import Any

from psycopg.rows import dict_row

from src.core.logging import get_logger
from src.core.time_utils import _CN_TZ  # noqa: PLC2701
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

#: 作业名(= `@scheduled_job` 的 operation · 写口回执与读口说明里点名)
BACKFILL_JOB = "object_cards_backfill"
#: 一拍的间隔(分钟 · 与下面 cron 的 `minute="*/2"` 同值 · 用例钉)
EVERY_MIN = 2
#: 作业窗(北京):WINDOW_START 起到次日 WINDOW_END 止(含两端)
WINDOW_START, WINDOW_END = time(20, 0), time(9, 20)
#: 一只票卡补建实测秒数(写口回执估「大约多久」用 · 只读试算 603127 25.5 秒 · 2026-11-24 逐只补建 24 ~ 52 秒)
SECONDS_PER_CARD = (24, 52)
#: 一张线卡补建秒数(写口回执估「大约多久」用 · 2026-11-24 派单方生产只读试算 1.2 秒 · 36 格)
SECONDS_PER_LINE_CARD = 1.2
#: 整份建卡的两班:(作业名 · 触发时刻 · 只在周一到周五跑)—— 与 `object_cards` 两个 `@scheduled_job` 同值(用例钉)
BUILDERS: tuple[tuple[str, time, bool], ...] = (
    ("object_cards_night", time(23, 40), False),
    ("object_cards_morning", time(7, 20), True),
)
#: 等整份建卡这一轮落库最多等多久(秒 · 实测整份 41 张 3 ~ 4 分钟 · 2026-11-24 回执)· 等满照跑并写明
BUILDER_WAIT_MAX_S = 1200

#: (服务日 ISO, 代码) → 连续失败拍数(进程内存 · 重启清零)· 排序用:连败的排到最后
_FAIL_STREAK: dict[tuple[str, str], int] = {}
#: 同一只连续失败满这么多拍(× EVERY_MIN ≈ 6 分钟)⇒ 返回值顶层带软失败键 ⇒ 运维告警(R2 · 1 ~ 2 拍的瞬时失败不告警)
FAIL_ALERT_STREAK = 3
#: 告警那句 `error` 截多少字(与 `registry._detect_soft_fail` 拼原因时截的 200 字同值)
FAIL_ALERT_CHARS = 200

_SQL_SURFACE = """
WITH want AS (
    SELECT cj.service_date, r.elem ->> 'code' AS code, %(via_role)s::text AS via
    FROM card_judgement cj
    CROSS JOIN LATERAL jsonb_array_elements(
        CASE WHEN jsonb_typeof(cj.fields -> 'roles') = 'array' THEN cj.fields -> 'roles' ELSE '[]'::jsonb END
    ) AS r(elem)
    WHERE cj.kind = 'line' AND cj.service_date >= %(d0)s
      AND (%(d1)s::date IS NULL OR cj.service_date <= %(d1)s::date)
    UNION
    SELECT cj.service_date, cj.object_key AS code, %(via_thesis)s::text AS via
    FROM card_judgement cj
    WHERE cj.kind = 'stock' AND cj.service_date >= %(d0)s
      AND (%(d1)s::date IS NULL OR cj.service_date <= %(d1)s::date)
), stock_rows AS (
    SELECT w.service_date, 'stock'::text AS kind, w.code AS object_key, array_agg(DISTINCT w.via) AS via
    FROM want w
    WHERE %(want_stock)s
      AND w.code ~ '^[0-9]{6}$'
      AND (%(code)s::text IS NULL OR w.code = %(code)s::text)
      AND NOT EXISTS (
          SELECT 1 FROM object_card_night o
          WHERE o.service_date = w.service_date AND o.kind = 'stock' AND o.object_key = w.code
      )
    GROUP BY w.service_date, w.code
), line_rows AS (
    -- 第二轮 R11:研判场写了线卡判断栏、而这个服务日没有夜版线卡的线
    SELECT cj.service_date, 'line'::text AS kind, cj.object_key, ARRAY[]::text[] AS via
    FROM card_judgement cj
    WHERE %(want_line)s
      AND cj.kind = 'line' AND cj.service_date >= %(d0)s
      AND (%(d1)s::date IS NULL OR cj.service_date <= %(d1)s::date)
      AND (%(line_key)s::text IS NULL OR cj.object_key = %(line_key)s::text)
      AND NOT EXISTS (
          SELECT 1 FROM object_card_night o
          WHERE o.service_date = cj.service_date AND o.kind = 'line' AND o.object_key = cj.object_key
      )
)
SELECT x.service_date, x.kind, x.object_key, x.via,
       EXISTS (
           SELECT 1 FROM object_card_night b
           WHERE b.service_date = x.service_date AND b.kind = 'account'
       ) AS base_built
FROM (SELECT * FROM stock_rows UNION ALL SELECT * FROM line_rows) x
ORDER BY x.service_date, x.kind, x.object_key
"""


def _surface(
    conn: Any,
    since: date,
    *,
    until: date | None = None,
    code: str | None = None,
    line_key: str | None = None,
    stocks: bool = True,
    lines: bool = True,
) -> list[dict[str, Any]]:
    """补建面(票卡一路 + 线卡一路 · 一条 SQL)· 票卡行 `{service_date, code, via, base_built}` ·
    线卡行 `{service_date, kind: 'line', line_key, base_built}`(按服务日 · 类 · 键排)."""
    from src.fetch.object_cards import REASON_LINE_ROLE, REASON_THESIS

    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            _SQL_SURFACE,
            {
                "d0": since,
                "d1": until,
                "code": code,
                "line_key": line_key,
                "want_stock": stocks,
                "want_line": lines,
                "via_role": REASON_LINE_ROLE,
                "via_thesis": REASON_THESIS,
            },
        )
        out: list[dict[str, Any]] = []
        for r in cur.fetchall():
            if r["kind"] == "line":
                out.append(
                    {
                        "service_date": r["service_date"],
                        "kind": "line",
                        "line_key": str(r["object_key"]),
                        "base_built": bool(r["base_built"]),
                    }
                )
                continue
            out.append(
                {
                    "service_date": r["service_date"],
                    "code": str(r["object_key"]),
                    "via": [v for v in (REASON_THESIS, REASON_LINE_ROLE) if v in (r["via"] or [])],
                    "base_built": bool(r["base_built"]),
                }
            )
        return out


def pending_line_backfill(
    conn: Any, since: date, *, until: date | None = None, key: str | None = None
) -> list[dict[str, Any]]:
    """补建面里还没有夜版线卡的线(研判场写了线卡判断栏 · 第二轮 R11)· `[{service_date, kind: 'line', line_key, base_built}]`."""
    return _surface(conn, since, until=until, line_key=key, stocks=False)


def pending_backfill(
    conn: Any, since: date, *, until: date | None = None, code: str | None = None
) -> list[dict[str, Any]]:
    """补建面里还没有夜版票卡的票 · `[{service_date, code, via, base_built}]`(按服务日 · 代码排).

    补建面 = `service_date` 在 [since, until] 的线卡 `roles` 里的票 ∪ 票卡判断栏的票;已有该服务日 `object_card_night`
    票卡的扣掉;`via` = 这只票是哪一路点到的(`thesis` 庭写了论点 · `line_role` 线卡点了角色 · 两样都有就两个 · 次序与整份建卡的
    名单 `object_cards.night_stock_set` 相同)—— 建卡时原样写进 `stock.card_reason`;`base_built` = 那个服务日整份夜版建过没有
    (有账户卡)。`code` 给了只看这一只(读口用)。两种行工厂都能用。
    """
    return _surface(conn, since, until=until, code=code, lines=False)


def eta_text(n: int, *, kind: str = "stock") -> str:
    """n 只(张)排队 ⇒ 一句「大约多久」(拍间隔 + 每只实测秒数 · 写口回执与读口说明共用 · `kind='line'` = 线卡 · R11)."""
    if kind == "line":
        m_hi = EVERY_MIN + max(1, -(-int(n * SECONDS_PER_LINE_CARD * 10) // 600))
        return (
            f"由本地作业 {BACKFILL_JOB} 补(每 {EVERY_MIN} 分钟一拍 · 线卡排在票卡前面 · 一张约 1 秒)· "
            f"{n} 张大约 1 ~ {m_hi} 分钟内补齐"
        )
    lo, hi = SECONDS_PER_CARD
    m_lo = max(1, round(n * lo / 60))
    m_hi = EVERY_MIN + max(1, -(-n * hi // 60))
    return (
        f"由本地作业 {BACKFILL_JOB} 补(每 {EVERY_MIN} 分钟一拍 · 一只实测 {lo} ~ {hi} 秒)· "
        f"{n} 只大约 {m_lo} ~ {m_hi} 分钟内补齐"
    )


#: 缺卡时的兜底动作(读口 `missing_note` 与写口 `warnings` 共用 · 补齐之前庭 / 执行官照这句查硬事实)
HARD_FACT_HINT = "硬事实先查 query_redflags 与近 7 日公告"
#: 写口那句的尾巴(庭读这几只的票卡在补齐前会得「无这张卡」)
WRITE_HINT = f"补齐前读这几只的票卡会得「无这张卡」⇒ {HARD_FACT_HINT}"
#: 线卡缺时的兜底(R11):夜版线卡的机器格先当缺,判断栏照常在;盘中读 when='now' 现拼的那一份(线表最新一拍)
LINE_HINT = "这条线的夜版机器格先当缺(判断栏照常在 · 盘中读 when='now' 现拼的那一份)"
#: 写口那句的尾巴(线卡 · R11)
LINE_WRITE_HINT = f"补齐前读这条线的夜版线卡只有判断栏 ⇒ {LINE_HINT}"
#: 整份夜版还没建(工单第二轮 R1-a)—— 补建作业不先补零散的卡(模块头 🔴 那一条),只能等下一次整份建卡 · `{noun}` = 票卡 / 线卡
_BASE_MISSING_TPL = (
    "这个服务日整份夜版还没建 —— 要等下一次整份建卡(23:40 · 周一到周五另有 07:20)才有这张卡,"
    "补建作业不先补零散{noun};在那之前当它没有这张卡,"
)
BASE_MISSING_TEXT = _BASE_MISSING_TPL.format(noun="票卡")
#: 整份夜版没建、而这个服务日的整份建卡班次都已过(复评必改 2)—— 不许再说「等下一次整份建卡」
_BASE_GONE_TPL = "这个服务日整份夜版没建,而它的整份建卡班次(前一晚 23:40 · 当天 07:20)都已过、不会再建{noun};当它没有这张卡,"


def more_whole_builds(service_date: date, now: datetime) -> bool:
    """这个服务日还有没有下一班整份建卡:服务日当天晨版那一班(`BUILDERS` 第二项 · 07:20)之前都还有(前一晚 23:40 · 当天 07:20).

    服务日 = 昨天、或 = 今天而晨版那一班已过 ⇒ False(之后的 23:40 建的是下一个服务日的卡)。
    """
    last = datetime.combine(service_date, BUILDERS[1][1], tzinfo=_CN_TZ)
    return now.astimezone(_CN_TZ) < last


#: 补建失败那一句里「原因」截多少字(R1-b)
FAIL_WHY_CHARS = 80


def _wall_now() -> datetime:
    """写口没有 as_of ⇒ 判「此刻在不在作业窗」用墙钟(用例 monkeypatch 这一个)."""
    from src.core.time_utils import now_cn

    return now_cn()


def _window_text(since: date) -> str:
    return f"窗 = 北京 {WINDOW_START:%H:%M} ~ 次日 {WINDOW_END:%H:%M} · 只补 {since.isoformat()} 起的服务日"


def _base_built(conn: Any, service_date: date) -> bool:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT EXISTS (SELECT 1 FROM object_card_night WHERE service_date = %s AND kind = 'account') AS b",
            (service_date,),
        )
        row = cur.fetchone()
    return bool(row and row["b"])


def _fail_key(f: Mapping[str, Any]) -> str:
    """回执 `failed_cards` 一项是谁:票卡 `code` · 线卡 `line_key`(R11)."""
    return str(f.get("code") or f.get("line_key") or "")


def latest_failures(
    conn: Any, service_date: date, codes: Sequence[str], *, as_of: datetime
) -> dict[str, dict[str, Any]]:
    """截至 `as_of` 最近一条补建回执的 `detail.failed_cards` 里,这个服务日这几只(条)的失败记录 · {码或线键: {streak, why, …}}."""
    from src.db.job_receipts import latest_receipt

    r = latest_receipt(conn, BACKFILL_JOB, as_of=as_of)
    det = (r or {}).get("detail") or {}
    rows = det.get("failed_cards") if isinstance(det, Mapping) else None
    want = {str(c) for c in codes}
    out: dict[str, dict[str, Any]] = {}
    for f in rows if isinstance(rows, list) else []:
        if not isinstance(f, Mapping):
            continue
        c = _fail_key(f)
        if c in want and str(f.get("service_date") or "")[:10] == service_date.isoformat():
            out[c] = dict(f)
    return out


def _fail_text(f: Mapping[str, Any]) -> str:
    why = str(f.get("why") or "")[:FAIL_WHY_CHARS]
    return f"补建失败 · 连续 {f.get('streak') or '?'} 拍 · 原因 {why} —— 当它今天没有这张卡"


def missing_card_note(
    conn: Any,
    service_date: date,
    codes: Sequence[str],
    *,
    now: datetime | None = None,
    writer: bool = False,
    base_built: bool | None = None,
    kind: str = "stock",
) -> str:
    """缺夜版票卡 / 线卡时那一句(工单第二轮 R1 · R11 · 读口 `missing_note` 与写口 `warnings` 都从这里出字 · 判法一套).

    依次判:① 这个服务日整份夜版还没建 ⇒ 要等下一次整份建卡(R1-a)② 截至此刻最近一条补建回执的 `detail.failed_cards`
    里有这只票(这条线)这个服务日 ⇒ 补建失败 · 连败拍数 · 原因(R1-b)③ 这个服务日已不在补建面里(`service_date < surface_since(此刻)`)
    或此刻不在作业窗 ⇒ 补建作业此刻不补它(R1-c)④ 其余 ⇒ 在补建队列里 · 由谁补 · 大约多久(R1-d)。
    `now` = 判的那一刻(读口传它的 `as_of` · 写口缺省墙钟 `_wall_now`);`writer=True` 出写口那一句(R1-e:点名这几只 ·
    ③ 里「只是不在作业窗、服务日还在补建面里」说「北京 20:00 才再开」);`base_built` 调用方已查过就传进来(省一条 SQL);
    `kind='line'` = 线卡(R11 · `codes` 放线键 · 主语与兜底那半句换成线卡的 · 判法不变)。
    """
    line = kind == "line"
    now = (now or _wall_now()).astimezone(_CN_TZ)
    codes = [str(c) for c in codes]
    if base_built is None:
        base_built = _base_built(conn, service_date)
    since = surface_since(now)
    off_surface = service_date < since
    off_window = not in_window(now)
    hint = LINE_HINT if line else HARD_FACT_HINT
    base_missing = (
        _BASE_MISSING_TPL if more_whole_builds(service_date, now) else _BASE_GONE_TPL
    ).format(noun="线卡" if line else "票卡")
    if not writer:
        if not base_built:
            who = "研判场写了这条线的判断栏" if line else "判断栏点到了这只票"
            return f"{who},但{base_missing}{hint}"
        fails = latest_failures(conn, service_date, codes, as_of=now)
        if codes and codes[0] in fails:
            return f"{_fail_text(fails[codes[0]])};{hint}"
        if off_surface:
            # 窗内而这个服务日已不在补建面里 ⇒ 作业在跑、只是不补它(「此刻不跑」在这一格字面不对 · 与写口那一句同一个说法)
            return f"补建作业不补这个服务日({_window_text(since)})—— 当它没有这张卡;{hint}"
        if off_window:
            return f"补建作业此刻不跑({_window_text(since)})—— 当它没有这张卡;{hint}"
        return f"在补建队列里({eta_text(1, kind=kind)});补齐前{hint}"
    head = (
        f"这条线还没有夜版线卡:{' / '.join(codes)} · "
        if line
        else f"这几只还没有夜版票卡:{codes} · "
    )
    tail = LINE_WRITE_HINT if line else WRITE_HINT
    if not base_built:
        who = "研判场写了这条线的判断栏" if line else "判断栏点到了这几只"
        return f"{head}{who},但{base_missing}{hint}"
    fails = latest_failures(conn, service_date, codes, as_of=now)
    parts = [f"{c} {_fail_text(fails[c])}" for c in codes if c in fails]
    rest = [c for c in codes if c not in fails]
    if rest:
        if off_surface:
            parts.append(f"补建作业不补这个服务日({_window_text(since)})—— 当它没有这张卡")
        elif off_window:
            parts.append(f"已进补建队列 · 补建作业 {BACKFILL_JOB} 北京 {WINDOW_START:%H:%M} 才再开")
        else:
            parts.append(f"已进补建队列,{eta_text(len(rest), kind=kind)}")
    return f"{head}{' · '.join(parts)};{tail}"


def queue_note(
    conn: Any, service_date: date, code: str, *, now: datetime, kind: str = "stock"
) -> str | None:
    """读口用:判断栏点到了这只票(研判场写了这条线的判断栏 · `kind='line'` · R11)而这个服务日还没有夜版卡 ⇒ 一句
    (`missing_card_note` · 判法见那里);否则 None.

    `now` = 读口的 `as_of`(读口是截至 as_of 的纯函数 · 回放也照那一刻判窗与回执)。
    """
    rows = (
        pending_line_backfill(conn, service_date, until=service_date, key=code)
        if kind == "line"
        else pending_backfill(conn, service_date, until=service_date, code=code)
    )
    if not rows:
        return None
    return missing_card_note(
        conn, service_date, [code], now=now, base_built=bool(rows[0]["base_built"]), kind=kind
    )


def in_window(now: datetime) -> bool:
    """北京 WINDOW_START ~ 次日 WINDOW_END(含两端)之内."""
    t = now.astimezone(_CN_TZ).time().replace(second=0, microsecond=0)
    return t >= WINDOW_START or t <= WINDOW_END


def surface_since(now: datetime) -> date:
    """补建面的起点服务日(工单第二轮 R6 · 作业与读口 / 写口的说明共用):北京 ≤ WINDOW_END ⇒ 今天;其余 ⇒ 明天(日历日).

    20:00 开窗之后,今天这个交易日已经收盘,它的夜版票卡没人再读 ⇒ 只补明天起的服务日;白天(09:20 之后、20:00 之前)作业不跑,
    下一次开窗(今晚 20:00)起点就是明天 ⇒ 同样答明天(说明里「只补 <起点日> 起的服务日」照这一格说真话)。
    分钟口径与 `in_window` 相同(09:20:59 仍算 09:20)。
    """
    n = now.astimezone(_CN_TZ)
    t = n.time().replace(second=0, microsecond=0)
    return n.date() if t <= WINDOW_END else n.date() + timedelta(days=1)


def _builder_busy(conn: Any, now: datetime) -> tuple[str | None, str | None]:
    """整份建卡这一轮还没落库 ⇒ (作业名, None):本拍不补、下一拍再补;等满上限 ⇒ (None, 一句说明):照跑;否则 (None, None).

    「这一轮落库」= 该作业有一条 `started_at` 不早于这一班触发时刻的回执(任何状态:成功 · 失败 · 被跳过都算这一轮完了)。
    这一班 = 不晚于此刻的最近一次触发(23:40 那班等过了午夜也认昨天那一班);离触发超过「上限 + 两拍」⇒ 不查库直接放行。
    🔴 正确性由锁保证,等待只为省工(工单第二轮 R3):与整份建卡并发写同一服务日不会撞主键(`object_cards.lock_night_service_date`
    两处共用);这里等,只是因为整份建卡这一轮会把判断栏点到的票一并重建,先补的那几张转眼被删了重插 —— 白算。
    """
    from src.db.job_receipts import latest_receipt

    n = now.astimezone(_CN_TZ)
    for job, at, weekdays_only in BUILDERS:
        fire = datetime.combine(n.date(), at, tzinfo=_CN_TZ)
        if fire > n:
            fire -= timedelta(days=1)
        if weekdays_only and fire.weekday() >= 5:
            continue
        if n >= fire + timedelta(seconds=BUILDER_WAIT_MAX_S + EVERY_MIN * 60 * 2):
            continue
        r = latest_receipt(conn, job)
        landed = r is not None and r.get("started_at") is not None and r["started_at"] >= fire
        if landed:
            continue
        if n < fire + timedelta(seconds=BUILDER_WAIT_MAX_S):
            return job, None
        return None, f"等满 {BUILDER_WAIT_MAX_S} 秒没等到 {job} {at:%H:%M} 这一轮的回执 · 照跑"
    return None, None


def _is_line(row: Mapping[str, Any]) -> bool:
    return row.get("kind") == "line"


def _row_key(row: Mapping[str, Any]) -> str:
    """补建面一行是谁:票卡 = 代码 · 线卡 = 线键(R11)."""
    return str(row["line_key"]) if _is_line(row) else str(row["code"])


def _streak_key(row: Mapping[str, Any]) -> tuple[str, str]:
    sd = str(row["service_date"])[:10]
    return (sd, f"line:{row['line_key']}") if _is_line(row) else (sd, str(row["code"]))


def _order(todo: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """上一拍失败过的排到最后(连败越多越靠后)· 同档线卡在前(一张约 1 秒 · R11)· 再按服务日 · 代码 / 线键."""
    return sorted(
        todo,
        key=lambda r: (
            _FAIL_STREAK.get(_streak_key(r), 0),
            0 if _is_line(r) else 1,
            str(r["service_date"]),
            _row_key(r),
        ),
    )


def backfill_cards(
    conn: Any,
    todo: Sequence[Mapping[str, Any]],
    as_of: datetime,
    *,
    build: Callable[..., Mapping[str, Any]] | None = None,
    build_line: Callable[..., Mapping[str, Any]] | None = None,
    busy: Callable[[], str | None] | None = None,
) -> dict[str, Any]:
    """逐只补建 · 逐只提交(一只失败只回滚它自己 · 其余照建)· 返 {built, already, failed_cards, waiting_base, stopped_for}.

    `build` 缺省 `object_cards.append_night_stock_cards` · `build_line` 缺省 `object_cards.append_night_line_cards`(线卡行 ·
    R11 · 用例注入假的);`busy()` 每只之前问一次「整份建卡是不是在跑」,返作业名 ⇒ 这一拍就停在这里(剩下的下一拍补)。
    `todo` 行里 `base_built=False` 的不建(整份夜版还没建 · 见模块头)。线卡行的回执项写 `{service_date, kind: 'line', line_key}`;
    线卡建卡函数没出这张卡(`not_built`)⇒ 记失败(下一拍重试 · 连败照样告警),不当成「已有」。
    """
    if build is None:
        from src.fetch.object_cards import append_night_stock_cards

        build = append_night_stock_cards
    if build_line is None:
        from src.fetch.object_cards import append_night_line_cards

        build_line = append_night_line_cards
    built: list[dict[str, str]] = []
    already: list[dict[str, str]] = []
    failed: list[dict[str, str]] = []
    waiting_base: list[dict[str, str]] = []
    stopped_for: str | None = None
    for row in _order(todo):
        sd = row["service_date"]
        sd = sd if isinstance(sd, date) else date.fromisoformat(str(sd)[:10])
        line = _is_line(row)
        code = _row_key(row)
        key = _streak_key(row)
        one = (
            {"service_date": sd.isoformat(), "kind": "line", "line_key": code}
            if line
            else {"service_date": sd.isoformat(), "code": code}
        )
        if not row.get("base_built", True):
            waiting_base.append(one)
            continue
        if busy is not None:
            stopped_for = busy()
            if stopped_for:
                break
        try:
            if line:
                out = build_line(conn, sd, [code], as_of)
                if code not in (out.get("built") or []) and code not in (out.get("already") or []):
                    raise RuntimeError(
                        "线卡建卡函数没出这张卡(不在整份建卡的线名单里 · 判断栏写入时刻晚于这一拍?)"
                    )
            else:
                # `via` 原样写进票卡的「为什么在」格(庭写了论点的票不许印成「线卡点了角色」)· 没带(旧形状)⇒ 建卡函数的缺省词
                via = [str(v) for v in row.get("via") or []]
                out = (
                    build(conn, sd, [code], as_of, reason=via)
                    if via
                    else build(conn, sd, [code], as_of)
                )
            conn.commit()
        except Exception as e:  # noqa: BLE001 · 一只失败不许拖垮别的票(行为表「某只建卡失败」)
            try:
                conn.rollback()
            except Exception as e2:  # noqa: BLE001 · 回滚本身失败也只记日志,下一只照试
                logger.warning(f"{BACKFILL_JOB} · 回滚失败 · {type(e2).__name__}: {e2!s:.120}")
            _FAIL_STREAK[key] = _FAIL_STREAK.get(key, 0) + 1
            failed.append(
                {**one, "why": f"{type(e).__name__}: {e!s:.160}", "streak": str(_FAIL_STREAK[key])}
            )
            logger.warning(
                f"{BACKFILL_JOB} · 夜版{'线卡' if line else '票卡'}补建失败 · 服务日 {sd} · {code} · 连续 {_FAIL_STREAK[key]} 拍 · "
                f"{type(e).__name__}: {e!s:.200}"
            )
            continue
        _FAIL_STREAK.pop(key, None)
        if code in (out.get("built") or []):
            built.append(one)
        else:
            already.append(one)
    return {
        "built": built,
        "already": already,
        "failed_cards": failed,
        "waiting_base": waiting_base,
        "stopped_for": stopped_for,
    }


def run_backfill(
    now: datetime | None = None,
    *,
    conn: Any = None,
    build: Callable[..., Mapping[str, Any]] | None = None,
    build_line: Callable[..., Mapping[str, Any]] | None = None,
    clock: Callable[[], datetime] | None = None,
) -> dict[str, Any]:
    """作业层:窗外直接返回 → 等整份建卡这一轮 → 一条 SQL 取补建面(票卡 + 线卡)→ 逐只(条)建 · 记回执
    (`conn` / `build` / `build_line` / `clock` 给用例注入)."""
    from src.core.time_utils import now_cn
    from src.db.job_receipts import note_receipt

    if clock is None and now is not None:
        # 调用方钉了 now(用例 · 回放)而没给钟 ⇒ 拍中每只之前复核整份建卡也用这一刻(原先复核读墙钟:北京 07:20 ~ 07:40
        # 跑单测时晨版那一班「没回执」⇒ 用例里的补建一张都不建 · 第二轮整套单测两遍抓出)· 生产不传 now ⇒ 照旧墙钟
        fixed: datetime = now

        def _fixed_clock() -> datetime:
            return fixed

        clock = _fixed_clock
    clock = clock or now_cn
    now = (now or clock()).astimezone(_CN_TZ)
    if not in_window(now):
        return {"skipped_reason": "outside_window", "at": now.isoformat(timespec="seconds")}

    def _go(c: Any) -> dict[str, Any]:
        busy, note = _builder_busy(c, now)
        if busy:
            c.rollback()
            return {"waiting_for": busy, "pending": None, "built": []}
        todo = _surface(c, surface_since(now))  # 票卡 + 线卡(R11)· 一条 SQL
        c.commit()
        if not todo:
            return {"pending": 0, "built": [], "builder_note": note}
        out = backfill_cards(
            c,
            todo,
            now,
            build=build,
            build_line=build_line,
            busy=lambda: _builder_busy(c, clock())[0],
        )
        c.commit()
        return {"pending": len(todo), "builder_note": note, **out}

    if conn is not None:
        out = _go(conn)
    else:
        from src.db.pool import db_session

        with db_session() as c:
            out = _go(c)
    sds = sorted({r["service_date"] for r in out.get("built") or []})
    note_receipt(
        rows_written=len(out.get("built") or []),
        covers_date=date.fromisoformat(sds[-1]) if sds else None,
        degraded=bool(out.get("failed_cards")),
        source=(
            "object_card_night ← card_judgement(线卡 roles ∪ 票卡判断栏 ∪ 线卡判断栏的线)· "
            "object_cards.append_night_stock_cards / append_night_line_cards"
        ),
        **{
            k: out[k]
            for k in ("failed_cards", "waiting_base", "stopped_for", "waiting_for", "builder_note")
            if out.get(k)
        },
    )
    if out.get("pending"):
        logger.info(
            f"{BACKFILL_JOB} · 缺 {out['pending']} 只 · 建成 {len(out.get('built') or [])} · "
            f"失败 {len(out.get('failed_cards') or [])} · 等整份 {len(out.get('waiting_base') or [])}"
            + (f" · 停在 {out['stopped_for']}" if out.get("stopped_for") else "")
        )
    out.update(streak_alert(out.get("failed_cards") or []))
    return out


def streak_alert(failed: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """连续失败满 `FAIL_ALERT_STREAK` 拍的票 ⇒ `{backfill_failed: True, error: "<服务日 码 ×N 拍:原因> · …"}`;没有 ⇒ {}.

    两个键放在作业返回值顶层 ⇒ `registry._detect_soft_fail` 认得(`*_failed is True` · `error` 拼进原因)⇒ soft_fail 回执 + 运维告警
    (工单第二轮 R2)。1 ~ 2 拍的瞬时失败不进这里。
    """
    bad: list[str] = []
    for f in failed:
        try:
            n = int(str(f.get("streak") or 0))
        except ValueError:
            continue
        if n >= FAIL_ALERT_STREAK:
            bad.append(f"{f.get('service_date')} {_fail_key(f)} ×{n} 拍:{f.get('why') or ''}")
    if not bad:
        return {}
    return {"backfill_failed": True, "error": " · ".join(bad)[:FAIL_ALERT_CHARS]}


@scheduled_job(
    trigger="cron",
    operation="object_cards_backfill",
    hour="0-9,20-23",
    minute="*/2",
)
def job_object_cards_backfill() -> dict[str, Any]:
    """北京 20:00 ~ 次日 09:20 每 2 分钟(不限交易日)· 守 `object_card_night` 里判断栏点到的票与线那一面:线卡 roles ∪ 票卡判断栏的票
    缺夜版票卡就补 · 研判场写了线卡判断栏的线缺夜版线卡就补(线卡在前 · 逐只提交 · 整份建卡那两班在跑时等它落库 · 0 LLM · 台账 #1291 · R11)."""
    return run_backfill()


__all__ = [
    "BACKFILL_JOB",
    "BUILDERS",
    "BUILDER_WAIT_MAX_S",
    "EVERY_MIN",
    "FAIL_ALERT_STREAK",
    "SECONDS_PER_CARD",
    "SECONDS_PER_LINE_CARD",
    "WINDOW_END",
    "WINDOW_START",
    "backfill_cards",
    "eta_text",
    "in_window",
    "job_object_cards_backfill",
    "latest_failures",
    "missing_card_note",
    "pending_backfill",
    "pending_line_backfill",
    "queue_note",
    "run_backfill",
    "streak_alert",
    "surface_since",
]
