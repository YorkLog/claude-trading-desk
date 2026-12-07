"""运维日报的两个机器出口 · 18:20 `ops_digest` 收尾时跑(AUDIT-2026-10-29 A15 / M4 · 0-LLM).

## 为什么出口是待办不是日报

18:20 日报没有处置人(现查 10-29:没有任何 spec / 钩子 / 技能读它的红项;`ops_digest` 自写的
「处置人 = Claude 周读」这个任务不存在)⇒ 只「进日报」= 放进没人读的地方。本模块把两类信号**自动转
`pending_work` 机器待办**(`src/db/pending_work.file_machine_defect` · `machine:<job>` · `defect`),
周日「系统维护会」(开发会话)按 `source_doc LIKE 'machine:%'` 逐条处置;日报照样印一段读数。

## ① NAS 备份健康(A15)

`scripts/backup/backup_to_nas.py` 成功时写 NAS 根 `.last_success`(北京 `YYYYmmdd_HHMMSS`)+ 本地镜像
`var/.backup_last_success`;NAS 不通时写 `var/.nas_unreachable` 并 **exit 0**(任务计划里看着是成功)。
此前 `.last_success` **零读方** ⇒ 备份停了没人知道(备份日志现查:10-23 后下一条是 10-25 13:32)。
本段读两处取较新那份,距今(扣掉落在休市停机窗里的小时 · 电脑可关着)> `NAS_BACKUP_MAX_AGE_HOURS` ⇒ 🔴 + 转待办;
两处都读不到 ⇒ 🔴 + 转待办 —— 例外:NAS 读不到(`NAS_READ_TIMEOUT_S` 内没读出 / 不可达)**且**本地镜像文件还没生成
(上线后首次备份前)⇒ ⚪ 缺位、不判(独立评审 2026-10-29 #6:否则上线首夜必误报一条)。

## ② 日报段连红 / 恒绿恒同(M4)

每份日报切段(`ops_digest_html.parse_sections` · 与 HTML 附件同一把刀)后按段记一行「严重度 + 内容指纹」进
`.state/ops_digest_sections.json`(按日 · 留 60 份)。
- **连红**:同一段在最近 `RED_STREAK_MIN_REPORTS` 份日报里都是 🔴 ⇒ 转待办(点名段 + 首红日 + 今天的红行)
- **恒绿恒同**:同一段最近 `STATIC_GREEN_MIN_REPORTS` 份都不红不黄、内容指纹一字不变 ⇒ 转待办
  「核它守的对象还在不在」(`instructions_drift` 对死文件天天报绿的形状 · 铁律 43.3)
- 「无处置」由写口状态机判:已开着的只更新证据;人销账后又连红 ⇒ 新开复发条;人判 dropped ⇒ 不再登
  (🔴 台账 #1247 / #1271 · 2026-11-23:恒绿段判过 dropped 的连汇总待办也不进 —— `static_green_dropped` 先摘出跨线名单;
  恒绿段销账要判 **dropped**,判 resolved 会在下一轮跨线时按「复发」再登)
- 🔴 **连红起点认销账**(台账 #1116 · 2026-11-11):连红只从「该键最近一次 resolved / dropped 的次日」起数
  (`find_streaks(red_since=…)` · 读 `pending_work` 同键最近一次关账日)⇒ 销账后要**重新攒满**
  `RED_STREAK_MIN_REPORTS` 份才复登。此前从最早一份红数起,11-02 销 #1089~#1092 → 11-03 #1096 / #1097 / #1099
  原样复登(首红仍写 10-30)、11-08 销 #1096 等 → 同日 18:20 又登 #1129~#1132 ⇒ 维护会销了等于没销。
- 🔴 **段级出口表**(`SECTION_OUTLETS` · 台账 #1116 ②):投资读数段与已有专职出口的段**只印不登**开发台账
  (印「出口 = 谁」)—— 它们的红是庭 / 执行官 / 周会要读的读数或台账里已有条目未清,不是开发缺陷;
  登进 `machine:` 台账只会让维护会逐条判「不归开发侧」(#1097 / #1101 实证)。恒绿恒同照旧登(那问的是守的对象还在不在)。
- 恒绿恒同**只在跨线那一份转待办**(n 恰 = 线 · 一段恒绿一轮只登一次);同一份里跨线的段 ≥ `_GREEN_BATCH_MIN`
  ⇒ 合成**一条汇总待办**逐段列名(独立评审 2026-10-29 #6:段历史首次攒满 14 份那天,所有从头没变过的段同时跨线,
  逐段登会一次灌几十条)

⚠️ **判据无法区分的情况(如实)**:恒绿恒同分不出「守的对象已死」与「守的东西本来就很少变」—— 所以它只转待办
交人判(判 dropped 即永久不再登),不自动删任何东西;段名里的数字归一成 `#` 再比,段头改写过 = 新段(重新起算)。
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import threading
from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from src.core.logging import get_logger

logger = get_logger("fetch")

ROOT = Path(__file__).resolve().parents[2]
_BJ = timezone(timedelta(hours=8))

#: NAS 备份健康标记的最大可接受龄(小时 · 已扣休市停机窗)· 初值来源:备份每日一次(本机 08:30 = 北京 05:30 夏令时 /
#: 06:30 标准时),18:20 日报读 ⇒ 当天成功时龄 ≈ 11.8~12.8h · 漏一次 ≈ 35.8~36.8h · 连漏两次 ≈ 59.8~60.8h。
#: 首版 36h 恰落在「漏一次」上(夏令时漏一次 36.8h 即越线 · 与「漏一次仍在线内」的本意相反 · 独立评审 2026-10-29 #6)
#: ⇒ 50h:漏一次稳在线内(余 13h 给晚启动 / 跑得久)、连漏两次必越线(余 ~10h)
#: (判据五件登记 `constant_registry:ops.NAS_BACKUP_MAX_AGE_HOURS`)
NAS_BACKUP_MAX_AGE_HOURS = 50
#: 读 NAS UNC 路径的超时(秒)· NAS 关机 / 断网时 SMB 读会挂到系统超时(几十秒)拖住 18:20 日报 ⇒ 超时 = 读不到 = 缺位
#: (登记 `ops.NAS_READ_TIMEOUT_S`)
NAS_READ_TIMEOUT_S = 5.0
#: 日报段连红几份转待办(登记 `ops.RED_STREAK_MIN_REPORTS`)
RED_STREAK_MIN_REPORTS = 3
#: 日报段恒绿且内容一字不变几份转待办(登记 `ops.STATIC_GREEN_MIN_REPORTS`)
STATIC_GREEN_MIN_REPORTS = 14
#: 同一份日报里同时跨恒绿线的段 ≥ 这么多 ⇒ 合成一条汇总待办(段历史首次攒满那天的一次性洪峰)
_GREEN_BATCH_MIN = 3
#: 段历史保留份数
_HISTORY_KEEP = 60
#: 连红转待办写口的 job 名(`pending_work.source_doc = machine:<job>`)
STREAK_JOB = "ops_digest_streak"
#: 与 `src.db.pending_work.MACHINE_SOURCE_PREFIX` 同值(不在模块顶层 import src.db · 出口失败不拖垮日报)
MACHINE_PREFIX = "machine:"

#: 段级出口表(台账 #1116 ②)· (段键前缀, 真出口, 读数型红行白名单正则)· 命中 ⇒ 连红只印「出口 = …」不登开发台账。
#: 只收**红的含义是投资读数或已有专职出口**的段;判不准的不收(宁可登了让维护会判,也不让开发缺陷静默)。
#: 🔴 每段都带白名单(第三轮评审 2026-11-11 中 1):今天这段的红行**每一行**都要命中白名单才只印;
#:   认不出的红(读不到数 / 表空 / 没落库这类真缺陷)⇒ 照登。红行取段内**全部**红行(`snapshot_sections` 当场判),不止展示用的前 3 行。
SECTION_OUTLETS: tuple[tuple[str, str, str], ...] = (
    (
        "候选面机械核",
        "庭段 B 首行 / 执行官纪要第一条必答(自评反向读数 · 维护会 11-08 #1101 判不归开发侧)",
        # 读数型红 = 庭 / 执行官自评反向(`night_chain_status` 自评段 · `court_selfcheck` · `desk_selfcheck`),例:
        #   「🪞 自评:🔴 有判断在反向(…)」「· 执行官:🔴 **「放过 · 转正条件未成立」之后 5 日平均 +21.07%…」
        #   「· 庭:🔴 **反向**:被你判「否」的票之后 5 日中位与均值都好于你买的」;
        #   越出候选面(N3)/ 必答未答 / 未裁 / 梯队 lines 为空(没落库?)不在白名单 ⇒ 照登
        r"有判断在反向|之后 5 日平均|之后次日平均|放弃那一分钟到当日收盘平均|好于你买的",
    ),
    (
        "承诺总账",
        "周日周会到期清算 + 系统维护会逐条处置(红 = 台账里已有条目未清 · 再登一条是自我引用 · #1097)",
        # 例:「【承诺总账】🔴 **缺陷 23 条未清**」「🔴 **3 条已到期**(date 型 …)」
        r"缺陷 \d+ 条未清|\d+ 条已到期",
    ),
    (
        "投资读数",
        "周会 / 庭段 A 读投资读数文件(DEC-287 L-8);集中度判不了另由写方自登欠账(#1137)",
        # 例:「【投资读数 · 摘要】对冲命中 2/4 · 🔴 **集中度本轮判不了** · …」(判不了本身已由写方自登 machine:invest_readings)
        r"集中度本轮判不了",
    ),
    (
        "底线读数",
        "作战计划 / 执行官(停手线与快闸由本地快核程序执行 · 红 = 已触发的读数 · DEC-283 K3)",
        # 例:「本周 -17.92%(…)· ⛔ 本周停手已触发」「盘中快闸 ⛔ 已触发 @14:30(锁存 · 停新开仓与加仓)」
        r"停手已触发|快闸 ⛔ 已触发",
    ),
)


def listed_outlet_section(key: str) -> bool:
    """段键在不在段级出口表里(不论今天的红认不认得)."""
    return any(key.startswith(p) for p, _o, _r in SECTION_OUTLETS)


def defect_run(
    hist: dict[str, dict[str, dict[str, str]]], key: str, cutoff: str | None = None
) -> int:
    """出口段从今天往回数:连续几份是红**且**带白名单外红行(`outlet` 空)· 销账日及以前不算.

    🔴 2026-11-12 全面审计(walk-3 F8):出口键上线之前的旧记录**没有 `outlet` 这把键** = 当时没判过认不认得(不是「认不出」)
    ⇒ 不计入、到此停数(原先按认不出算 ⇒ 今天冒一行白名单外的红 + 旧记录 6 份 = 一次性满 3 份,误登开发缺陷)。
    """
    n = 0
    for d in sorted(hist, reverse=True):
        if cutoff is not None and d <= cutoff:
            break
        rec = hist[d].get(key)
        if rec is None or rec.get("sev") != "red" or "outlet" not in rec or rec.get("outlet"):
            break
        n += 1
    return n


def section_outlet(key: str, red: str | list[str] = "") -> str | None:
    """段键(+ 今天这段的红行 · 列表或 `a | b` 串)→ 真出口 · 不在表里 / 红行有白名单外的 ⇒ None = 照登开发台账."""
    lines = red if isinstance(red, list) else (red or "").split(" | ")
    lines = [x for x in lines if x.strip()]
    for prefix, outlet, red_re in SECTION_OUTLETS:
        if not key.startswith(prefix):
            continue
        if any(not re.search(red_re, x) for x in lines):
            return None
        return outlet
    return None


NAS_MARKER = Path(r"\\NAS\share\股市数据库") / ".last_success"
LOCAL_MARKER = ROOT / "var" / ".backup_last_success"
UNREACHABLE_MARKER = ROOT / "var" / ".nas_unreachable"
_STAMP_RE = re.compile(r"(\d{8})_(\d{6})")


def _state_dir() -> Path:
    override = os.environ.get("CHINA_INVEST_STATE_DIR")
    return Path(override) if override else ROOT / ".state"


def _history_path() -> Path:
    return _state_dir() / "ops_digest_sections.json"


def _file_defect(**kw: Any) -> dict[str, Any] | None:
    """转待办 · fail-open(写不进去 ⇒ 日报照印 + 日志留痕 · 返回 None)."""
    try:
        from src.db.pending_work import file_machine_defect
        from src.db.pool import db_session

        with db_session() as conn:
            return file_machine_defect(conn, **kw)
    except Exception as e:  # noqa: BLE001 · 出口失败不拖垮日报
        logger.warning(
            f"ops_outlets · 转待办失败 · {kw.get('key')} · {type(e).__name__}: {e!s:.120}"
        )
        return None


# ════════════════════════════════════════════════════════════════
# ① NAS 备份健康(A15)
# ════════════════════════════════════════════════════════════════


def parse_stamp(text: str) -> datetime | None:
    """`20261029_053002` → 北京 aware datetime · 认不出 ⇒ None."""
    m = _STAMP_RE.search(text or "")
    if not m:
        return None
    try:
        return datetime.strptime(m.group(1) + m.group(2), "%Y%m%d%H%M%S").replace(tzinfo=_BJ)
    except ValueError:
        return None


def _read_marker(p: Path, timeout_s: float | None = None) -> datetime | None:
    """读标记文件 → 时刻 · 读不到 / 认不出 / 超时 ⇒ None.

    `timeout_s` 给了就在守护线程里读(UNC 路径:NAS 关机时 SMB 读会挂几十秒 · 超时即放弃,线程随进程退出)。
    """
    if timeout_s is None:
        try:
            return parse_stamp(p.read_text(encoding="utf-8"))
        except OSError:
            return None
    box: dict[str, str] = {}

    def _go() -> None:
        with contextlib.suppress(OSError):
            box["text"] = p.read_text(encoding="utf-8")

    t = threading.Thread(target=_go, name="ops-outlets-marker-read", daemon=True)
    t.start()
    t.join(timeout_s)
    if t.is_alive():
        logger.warning(f"ops_outlets · 读 {p} 超过 {timeout_s}s 未返回 ⇒ 按读不到(缺位)")
        return None
    return parse_stamp(box.get("text", ""))


def break_overlap_hours(
    start: datetime,
    end: datetime,
    *,
    window_of: Callable[[date], tuple[datetime, datetime] | None] | None = None,
    max_days: int = 60,
) -> float:
    """`[start, end)` 与休市停机窗(`src.core.market_break` · 电脑可关着)重叠的小时数.

    停机窗内备份不跑是设计(用户 10-16(略))⇒ 这段不算「漏备份」。日历答不出的那天不豁免
    (`window_of` 返 None ⇒ 照常计龄 · 宁可报不漏)。超过 `max_days` 的部分不再逐日查(那么久必是真漏)。
    """
    if window_of is None:
        from src.core.market_break import window_of as _wo

        window_of = _wo
    if end <= start:
        return 0.0
    seen: set[tuple[datetime, datetime]] = set()
    total = 0.0
    d = start.astimezone(_BJ).date()
    last_d = min(end.astimezone(_BJ).date(), d + timedelta(days=max_days))
    while d <= last_d:
        w = window_of(d)
        if w is not None and w not in seen:
            seen.add(w)
            lo, hi = max(start, w[0]), min(end, w[1])
            if hi > lo:
                total += (hi - lo).total_seconds() / 3600
        d += timedelta(days=1)
    return round(total, 1)


def judge_backup_age(
    now: datetime,
    nas: datetime | None,
    local: datetime | None,
    unreachable: datetime | None,
    *,
    local_exists: bool = True,
    excused_h: float = 0.0,
    max_age_h: float = NAS_BACKUP_MAX_AGE_HOURS,
) -> dict[str, Any]:
    """纯函数 → {ok, age_h, eff_age_h, last, source, detail} · `ok=None` = 缺位(不判 · 不转待办).

    `excused_h` = 最近成功之后落在休市停机窗里的小时数(`break_overlap_hours`),判线用 `age_h − excused_h`。
    """
    cands = [(t, s) for t, s in ((nas, "NAS"), (local, "本地镜像")) if t is not None]
    if not cands:
        if not local_exists:
            return {
                "ok": None,
                "age_h": None,
                "eff_age_h": None,
                "last": None,
                "source": None,
                "detail": "NAS `.last_success` 读不到(超时 / 不可达)且本地镜像还没生成(首次备份前)⇒ 缺位 · 不判",
            }
        return {
            "ok": False,
            "age_h": None,
            "eff_age_h": None,
            "last": None,
            "source": None,
            "detail": "NAS `.last_success` 与本地镜像都读不到",
        }
    last, src = max(cands, key=lambda x: x[0])
    age_h = round((now - last).total_seconds() / 3600, 1)
    eff = round(max(0.0, age_h - excused_h), 1)
    detail = f"最近成功 {last:%Y-%m-%d %H:%M} 北京({src})· 距今 {age_h}h"
    if excused_h > 0:
        detail += f"(其中 {excused_h}h 落在休市停机窗 · 不计 ⇒ 计龄 {eff}h)"
    if unreachable is not None and unreachable > last:
        detail += f" · 其后 {unreachable:%m-%d %H:%M} 记过「NAS 不可达」(那次 exit 0 · 任务计划看着是成功)"
    return {
        "ok": eff <= max_age_h,
        "age_h": age_h,
        "eff_age_h": eff,
        "last": last,
        "source": src,
        "detail": detail,
    }


def render_nas_backup_section(now: datetime) -> list[str]:
    """日报段 + 越线转待办(NAS 读带超时 · 停机窗豁免 · 首夜缺位不登)."""
    nas = _read_marker(NAS_MARKER, NAS_READ_TIMEOUT_S)
    local = _read_marker(LOCAL_MARKER)
    newest = max([t for t in (nas, local) if t is not None], default=None)
    try:
        excused = break_overlap_hours(newest, now) if newest is not None else 0.0
    except Exception as e:  # noqa: BLE001 · 日历故障 ⇒ 不豁免(宁可报不漏)
        logger.warning(f"ops_outlets · 停机窗豁免算不出 · {type(e).__name__}: {e!s:.120}")
        excused = 0.0
    j = judge_backup_age(
        now,
        nas,
        local,
        _read_marker(UNREACHABLE_MARKER),
        local_exists=LOCAL_MARKER.exists(),
        excused_h=excused,
    )
    if j["ok"] is None:
        return [f"──────────\n【NAS 备份】⚪ {j['detail']}(线 {NAS_BACKUP_MAX_AGE_HOURS}h)"]
    if j["ok"]:
        return [f"──────────\n【NAS 备份】✅ {j['detail']}(线 {NAS_BACKUP_MAX_AGE_HOURS}h)"]
    got = _file_defect(
        job="nas_backup_health",
        key="nas_backup_stale",
        title=f"NAS 备份健康标记超过 {NAS_BACKUP_MAX_AGE_HOURS}h 没更新(或读不到)",
        evidence=f"{now:%Y-%m-%d %H:%M} · {j['detail']}",
        first_seen=now.date(),
    )
    tail = f" · 已转待办 #{got['id']}" if got else " · ⚠️ 转待办没写进去(看日志)"
    return [
        f"──────────\n【NAS 备份】🔴 {j['detail']}(线 {NAS_BACKUP_MAX_AGE_HOURS}h){tail}",
        "　· 查 `\\\\NAS\\share\\股市数据库\\backup_history.log` 尾部 + Windows 任务计划「China-Invest-Backup」上次结果",
    ]


# ════════════════════════════════════════════════════════════════
# ② 日报段连红 / 恒绿恒同(M4)
# ════════════════════════════════════════════════════════════════


def section_key(title: str) -> str:
    """段名归一:数字串 → `#`(日期 / 计数天天变,段还是那一段)· 压空白 · 截 60."""
    t = re.sub(r"\d+(?:[.:/-]\d+)*", "#", title or "")
    return re.sub(r"\s+", " ", t).strip()[:60]


def snapshot_sections(lines: list[str]) -> dict[str, dict[str, str]]:
    """日报行 → {段键: {sev, sig, title, red}}(与 HTML 附件同一把刀切段)."""
    from src.fetch.ops_digest_html import line_severity, parse_sections

    out: dict[str, dict[str, str]] = {}
    for sec in parse_sections(lines):
        k = section_key(sec.title)
        if not k or k in out:
            continue
        sig = hashlib.sha1("\n".join(sec.all_lines).encode("utf-8")).hexdigest()[:12]  # noqa: S324 · 指纹非加密
        red_all = [ln for ln in sec.all_lines if line_severity(ln) == "red"]
        out[k] = {
            "sev": sec.severity,
            "sig": sig,
            "title": sec.title[:80],
            "red": " | ".join(red_all[:3])[:400],
            # 段级出口(#1116 ②)按**全部**红行判白名单(展示只留前 3 行 · 判定不许只看前 3 行)
            "outlet": section_outlet(k, red_all) or "",
        }
    return out


def load_history(path: Path | None = None) -> dict[str, dict[str, dict[str, str]]]:
    p = path or _history_path()
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {}
    except (OSError, ValueError):
        return {}


def save_history(hist: dict[str, Any], path: Path | None = None) -> None:
    p = path or _history_path()
    keep = dict(sorted(hist.items())[-_HISTORY_KEEP:])
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(keep, ensure_ascii=False), encoding="utf-8")
    except OSError as e:
        logger.warning(f"ops_outlets · 段历史写失败 · {e}")


def find_streaks(
    hist: dict[str, dict[str, dict[str, str]]],
    *,
    red_n: int = RED_STREAK_MIN_REPORTS,
    green_n: int = STATIC_GREEN_MIN_REPORTS,
    red_since: dict[str, str] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """纯函数:按日排序的段历史 → {red: [...], static_green: [...]}(只看最近一份里出现的段).

    `red_since`:段键 → 该键最近一次关账日(`YYYY-MM-DD` · resolved / dropped)⇒ 连红只数**严格晚于**它的那几份
    (连红起点 = max(首红, 关账次日) · 台账 #1116)。
    """
    days = sorted(hist)
    if not days:
        return {"red": [], "static_green": []}
    today = hist[days[-1]]
    red: list[dict[str, Any]] = []
    green: list[dict[str, Any]] = []
    since = red_since or {}
    for k, cur in today.items():
        run: list[str] = []
        cutoff = since.get(k)
        for d in reversed(days):
            if cutoff is not None and d <= cutoff:
                break
            rec = hist[d].get(k)
            if rec is None or rec.get("sev") != "red":
                break
            run.append(d)
        if len(run) >= red_n:
            red.append({"key": k, "n": len(run), "first": run[-1], **cur})
        if cur.get("sev") in ("ok", "none"):
            same = 0
            for d in reversed(days):
                rec = hist[d].get(k)
                if (
                    rec is None
                    or rec.get("sev") not in ("ok", "none")
                    or rec.get("sig") != cur["sig"]
                ):
                    break
                same += 1
            if same >= green_n:
                green.append({"key": k, "n": same, "first": days[-same], **cur})
    return {"red": red, "static_green": green}


_CLOSED_SQL = (
    "SELECT source_section, max(resolved_at) AS closed_at FROM pending_work "
    "WHERE source_doc = %s AND source_section = ANY(%s) AND status IN ('resolved', 'dropped') "
    "AND resolved_at IS NOT NULL GROUP BY source_section"
)


def red_closed_since(keys: list[str], conn: Any = None) -> dict[str, str] | None:
    """段键 → 该键连红待办最近一次关账日(北京 `YYYY-MM-DD`)· 读不成 ⇒ None(调用方印「没核成」· 不假装认过).

    键 = `red_streak:<段键>`(与 `track_digest_sections` 登记时同一个 `source_section`)。
    `conn` 缺省 ⇒ 自取连接池(tuple / dict_row 两种行形都认)。
    """
    if not keys:
        return {}
    sections = [f"red_streak:{k}"[:200] for k in keys]
    params = (f"{MACHINE_PREFIX}{STREAK_JOB}", sections)
    try:
        if conn is not None:
            with conn.cursor() as cur:
                cur.execute(_CLOSED_SQL, params)
                rows = cur.fetchall()
        else:
            from src.db.pool import db_session

            with db_session() as c, c.cursor() as cur:
                cur.execute(_CLOSED_SQL, params)
                rows = cur.fetchall()
    except Exception as e:  # noqa: BLE001 · 出口失败不拖垮日报
        logger.warning(f"ops_outlets · 读连红关账日失败 · {type(e).__name__}: {e!s:.120}")
        return None
    out: dict[str, str] = {}
    for r in rows:
        sec, at = (r["source_section"], r["closed_at"]) if isinstance(r, dict) else (r[0], r[1])
        if at is None:
            continue
        k = str(sec).removeprefix("red_streak:")
        at_bj = at.astimezone(_BJ) if at.tzinfo is not None else at
        out[k] = at_bj.date().isoformat()
    return out


_GREEN_DROPPED_SQL = (
    "SELECT DISTINCT ON (source_section) source_section, status FROM pending_work "
    "WHERE source_doc = %s AND source_section = ANY(%s) ORDER BY source_section, id DESC"
)


def static_green_dropped(keys: list[str], conn: Any = None) -> set[str] | None:
    """段键里哪些的恒绿待办**最近一条**被人判了 dropped(确属健康常绿 · 不再登)· 读不成 ⇒ None(调用方照登 · 不假装认过).

    🔴 台账 #1247 / #1271(2026-11-23):单段待办走写口状态机,dropped 即 `skip_dropped` 永不再登;但同一天 ≥ `_GREEN_BATCH_MIN`
    段一起跨线时合成的汇总待办(键 `static_green_batch:<日>` · 每天一个新键)不看单段判没判过 ⇒ 判了 dropped 的段每逢下一轮恒绿
    跟别的段同日跨线,就借汇总那条再长出来。月度类的段(「月度动作」)读数一个月才变一次,每个月都会跨一次线 ⇒ 必然撞上。
    键 = `static_green:<段键>`(与单段登记同一个 `source_section`)。
    """
    if not keys:
        return set()
    sections = [f"static_green:{k}"[:200] for k in keys]
    params = (f"{MACHINE_PREFIX}{STREAK_JOB}", sections)
    try:
        if conn is not None:
            with conn.cursor() as cur:
                cur.execute(_GREEN_DROPPED_SQL, params)
                rows = cur.fetchall()
        else:
            from src.db.pool import db_session

            with db_session() as c, c.cursor() as cur:
                cur.execute(_GREEN_DROPPED_SQL, params)
                rows = cur.fetchall()
    except Exception as e:  # noqa: BLE001 · 出口失败不拖垮日报
        logger.warning(f"ops_outlets · 读恒绿已判 dropped 失败 · {type(e).__name__}: {e!s:.120}")
        return None
    out: set[str] = set()
    for r in rows:
        sec, st = (r["source_section"], r["status"]) if isinstance(r, dict) else (r[0], r[1])
        if str(st) == "dropped":
            out.add(str(sec).removeprefix("static_green:"))
    return out


def track_digest_sections(day: str, lines: list[str], *, file_pending: bool = True) -> list[str]:
    """记今天这份的段快照 → 找连红 / 恒绿恒同 → 转待办 → 返回日报段行."""
    hist = load_history()
    hist[day] = snapshot_sections(lines)
    save_history(hist)
    # 连红起点认销账(#1116 ①):先找出今天红着的段,再读它们各自最近一次关账日
    today_red = [k for k, v in hist[day].items() if v.get("sev") == "red"]
    closed = red_closed_since(today_red)
    st = find_streaks(hist, red_since=closed or {})
    out = [
        f"──────────\n【日报出口 · 自动转待办】连红 ≥{RED_STREAK_MIN_REPORTS} 份 {len(st['red'])} 段 · "
        f"恒绿且一字不变 ≥{STATIC_GREEN_MIN_REPORTS} 份 {len(st['static_green'])} 段 · 处置 = 周日系统维护会"
        f"(已记 {len(hist)} 份日报 · 连红从该段上次销账次日起数)"
    ]
    if closed is None:
        out.append(
            "　· ⚠️ 本轮没读成连红待办的销账日 —— 连红按最早一份红数(可能把销账前的红算进来复登 · 不是全正常)"
        )
    for r in st["red"]:
        outlet = (
            str(r.get("outlet") or "") or None
        )  # 今天这一份按全部红行判过白名单(snapshot_sections)
        if outlet is not None:
            # 段级出口表(#1116 ②):投资读数 / 已有专职出口 ⇒ 只印不登开发台账
            out.append(
                f"　· 🔴 连红 {r['n']} 份「{r['title']}」(首红 {r['first']})· 出口 = {outlet} · 只印不登开发台账"
            )
            continue
        if listed_outlet_section(r["key"]):
            # 出口段冒出白名单外的红:只数「带白名单外红行」的连续份数(此前几份只有读数型红不算 · 第三轮评审中 1)
            n_bad = defect_run(hist, r["key"], (closed or {}).get(r["key"]))
            if n_bad < RED_STREAK_MIN_REPORTS:
                out.append(
                    f"　· 🔴 连红 {r['n']} 份「{r['title']}」· 白名单外的红已连 {n_bad} 份"
                    f"(满 {RED_STREAK_MIN_REPORTS} 份才登)"
                )
                continue
        got = (
            _file_defect(
                job=STREAK_JOB,
                key=f"red_streak:{r['key']}",
                title=f"日报段「{r['title']}」连红 {r['n']} 份(首红 {r['first']})没人处置",
                evidence=f"{day} · 连红 {r['n']} 份 · 今天的红行:{r['red'] or '(段内无单独红行)'}",
                first_seen=datetime.strptime(r["first"], "%Y-%m-%d").date(),
            )
            if file_pending
            else None
        )
        out.append(
            f"　· 🔴 连红 {r['n']} 份「{r['title']}」(首红 {r['first']})"
            + (f" ⇒ 待办 #{got['id']}" if got else "")
        )
    # 恒绿只在跨线那一份登(n 恰 = 线);之前已跨线的只印不再登(一轮恒绿登一次 · 判 dropped 照写口状态机尊重)
    crossing = [g for g in st["static_green"] if g["n"] == STATIC_GREEN_MIN_REPORTS]
    # 🔴 #1247 / #1271:人判过 dropped(确属健康常绿)的段先摘出跨线名单 —— 汇总待办每天一个新键,不摘就借汇总再长出来
    dropped: set[str] = set()
    if file_pending and crossing:
        got_dropped = static_green_dropped([g["key"] for g in crossing])
        if got_dropped is None:
            out.append(
                "　· ⚠️ 本轮没读成恒绿段的 dropped 裁定 —— 跨线的段照登(可能把已判健康常绿的段再登一次 · 不是全正常)"
            )
        else:
            dropped = got_dropped
    crossing = [g for g in crossing if g["key"] not in dropped]
    batched = len(crossing) >= _GREEN_BATCH_MIN
    batch_got: dict[str, Any] | None = None
    if file_pending and batched:
        names = " · ".join(f"「{g['title']}」" for g in crossing)
        batch_got = _file_defect(
            job=STREAK_JOB,
            key=f"static_green_batch:{day}",
            title=(
                f"日报 {len(crossing)} 段同时跨恒绿线(连续 {STATIC_GREEN_MIN_REPORTS} 份不红不黄且内容一字不变)"
                "—— 逐段核它守的对象还在不在(合成一条 · 段历史首次攒满时的一次性洪峰;"
                "确属健康常绿的在正文里注明即可,整条判 dropped 不影响以后单段再登)"
            ),
            evidence=f"{day} · {names}"[:2000],
            first_seen=min(datetime.strptime(g["first"], "%Y-%m-%d").date() for g in crossing),
        )
    for g in st["static_green"]:
        got = None
        if file_pending and g in crossing:
            if batched:
                got = batch_got
            else:
                got = _file_defect(
                    job=STREAK_JOB,
                    key=f"static_green:{g['key']}",
                    title=(
                        f"日报段「{g['title']}」连续 {g['n']} 份恒绿且内容一字不变 —— 核它守的对象还在不在"
                        "(恒绿 = 对象已死的形状 · 铁律 43.3;确属健康常绿就判 dropped,之后不再登)"
                    ),
                    evidence=f"{day} · 自 {g['first']} 起 {g['n']} 份同一指纹 {g['sig']}",
                    first_seen=datetime.strptime(g["first"], "%Y-%m-%d").date(),
                )
        out.append(
            f"　· ⚪ 恒绿恒同 {g['n']} 份「{g['title']}」"
            + (f" ⇒ 待办 #{got['id']}" if got else "")
            + ("(已判健康常绿 · 不再登)" if g["key"] in dropped else "")
        )
    return out


__all__ = [
    "NAS_BACKUP_MAX_AGE_HOURS",
    "NAS_READ_TIMEOUT_S",
    "RED_STREAK_MIN_REPORTS",
    "SECTION_OUTLETS",
    "STATIC_GREEN_MIN_REPORTS",
    "STREAK_JOB",
    "break_overlap_hours",
    "find_streaks",
    "judge_backup_age",
    "parse_stamp",
    "red_closed_since",
    "render_nas_backup_section",
    "section_key",
    "section_outlet",
    "snapshot_sections",
    "static_green_dropped",
    "track_digest_sections",
]
