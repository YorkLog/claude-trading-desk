"""v6 夜链 0-LLM 编排(2026-08-27 · v6-construction 组T · 主持裁定归 T · DEC-218 D4 收成三件)

⚠️ v6 拍板钦定(2026-08-27 · 00-PLAN §0(略))
产物路径与 json 键结构 = INTERFACES.md §5 [D] 登记(D 组 spec 已按此引用,不许改路径)

三件:
1. `night_readiness`(20:00 起每 5 分钟核到次日 17:55 = 庭日翻日前 · 带警告的 ready 每轮复核):核「雷达/红旗/证据包」三件
   当日落库+渲染完成 → 写 `var/outputs/night_readiness-<YYYYMMDD>.json`
   {status: ready/blocked, blocking: [缺件清单], checks: 各件时点戳}。
   夜链主干(00:01 · 研判场段 ①)开场读它,过即拉、blocked 即每 5 分钟重读 —— **就绪就跑,不设绝对截止时刻**(#1094 ·用户11-08
   「改:删掉绝对时刻」· 原「人工起跑最晚等到起跑后 60 分钟、且不晚于 04:30」的 04:30 是已退役的 03:30 重试槽的等待上限,
   DEC-318 撤槽后只剩副作用:额度重置后 05:00 补跑若读到 blocked 当场一行退 ⇒ 当夜无庭;而本 job 原只写到 04:55,05:00 后的补跑
   读到的是一份不会再变的文件)⇒ 本 job 跟证据包重渲同一个窗:到 17:55(`court_day` 18:00 前恒指向开链那晚),补跑何时起都读得到新状态。
   **留给 LLM 的是什么**:无——本 job 是纯交接守卫;研判内容全在 mainline_review。

2. `evening_delta_pack`(**22:50** · DEC-202 已从 23:05 前移):研报 EOD(21:30)+
   投关 delta(22:30)+ 盘后快讯 + **交易所正式公告**(批5 补 · 段4)打包 →
   `var/evidence_pack/evening_delta-<YYYYMMDD>.md`,
   供研判场(00:01 起)与裁决庭(研判场收工后 · 约 01:0x)读 —— 「庭移晚开拿到更新数据面」承诺的实际载体。
   **覆盖窗 = 上一份包生成之后到现在**(不是「当日 15:00 起」· 见 `_delta_window_start`),
   于是周日那份自动覆盖整个周末,漏跑一晚也会被下一晚自动补回来。
   **留给 LLM 的是什么**:增量数据的语义解读(研报观点变化/投关问答含义/公告影响);
   本 job 只做过滤与打包,零判断。

3. 🔴 **`memo_batch_trigger` 已随备忘批退役(DEC-218 D2 / D4 · 2026-09-04)**:它用「两段有行 ∧
   静默 30 分钟」猜庭收工,再用 05:00 兜底拿半成品叫醒下游 —— 「等」被做成了「到点就动」。
   「庭 DONE」判据现在只有一条:summary / 终稿首行 `SEG_STATUS:` 的 DONE 行(`summary_ts_fresh`),
   读方 = 哨兵与 `night_chain_status`;没有任何 0-LLM job 再写它或替它猜。

4. `evidence_pack_refresh`(22:00 起每 5 分钟轮询到次日 17:55 = 庭日翻日前 · AUDIT-2026-08-31 批1 B-03 · W1-6 / 2026-10-14 延窗):
   检测 `MR_STATUS: DONE` → **重建证据包 + 重渲当晚 F0 几何**(幂等 · marker
   `pack_refresh-<日>.json`)。治 `ISSUE-0823A`:证据包 20:08 建包,而方向图 20:30 之后
   才被研判场改写 ⇒ 庭读到的目标价永远是**前一轮**研究的。
   🔴 **DEC-208 ②(2026-08-31)补上了「重建」那一半** —— 此前只重渲不重建,于是
   研判场当晚**新进 `key_stocks` 的票根本没有包**(包的宇宙第三源就是 `key_stocks`)。
   实证:2026-08-30 主线 66 只里 12 只无包,而无包 ⇒ `entry_ref=None` ⇒ `rr=None`
   ⇒ 无仓位 ⇒ 庭看到一行没有任何数字的票(反例 0 个)。缺包率 08-27 **24%**。
   🔴 **2026-09-29 补上「预裁」那一环**(用户追问(略)查出):庭前机械预裁(庭的裁决顺序榜)
   三班是**定时**的(20:10 / 21:10 / 01:10),而研判场没有时间上限 ⇒ 研判场晚于 01:10 收工时,
   它刚标的「建议进庭」(`fast_track_date`)进不了榜。实证:09-15~09-27 八个开庭夜里七夜研判场晚于 01:10
   收工(09-27 夜 05:15),09-27 夜研判场给 09-28 建议 4 只,庭读到的预裁榜里 0 只。
   ⇒ 收工事件驱动:重建 → 重渲 → **预裁一班**(读刚渲好的包与刚标的快车道)→ **再重渲**(预裁页带上它)。
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import psycopg
from psycopg.rows import dict_row

from src.core.logging import get_logger
from src.core.time_utils import court_day, is_council_night, now_cn, today_cn
from src.db.pool import db_session, transactional
from src.fetch.telegraph_roles import load_names, render_code_tag
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

_ROOT = Path(__file__).resolve().parents[2]
_OUTPUTS_DIR = _ROOT / "var" / "outputs"
_EVIDENCE_DIR = _ROOT / "var" / "evidence_pack"


def _is_council_night(d: date) -> bool:
    """当晚有没有庭 · **庭日 `d` 的次一日历日是交易日**(DEC-239 D11 · 转调 `time_utils.is_council_night`)."""
    return is_council_night(d)


# ────────────────────────────── 1 · night_readiness ──────────────────────────────

#: F0 段「红旗读取失败」占比上限 —— **这个数是实测定的,不是拍的**。
#:
#: 两晚逐行扫已渲染的证据包(当时的解析):
#:   · 2026-08-27(0827B 发作那晚):60 行 · 读取失败 **60/60 = 100%**
#:   · 2026-08-28(修好之后)   :92 行 · 读取失败 **0/92 = 0%**
#: ⇒ 两端相距 100 个百分点,线画在中间任何位置都一样有效;取 30% 是给
#:   「个别票缺数」留的自然余量(那是常态,不是故障)。
_F0_RF_FAIL_MAX_RATE = 0.30

#: F0 段标题前缀(`evidence_pack_render.render_pack_file` 印的「## F0 入围名单(…」)——
#: 守卫只扫这一段里的那张表:证据包里别的表也有「红旗」列(如机械预裁榜),不能混进分母
_F0_SECTION_PREFIX = "## F0 入围名单"
#: 表头认红旗门列的字样(渲染方现印「红旗门」)· 数据格文案也都以「红旗」开头(✓ / ✗ / 缺数 / 读取失败 …)
_F0_RF_TOKEN = "红旗"
#: markdown 表格按**未转义**竖线切格 —— 渲染方多档并印用 `\|` 连接,那不是列分隔
_MD_CELL_SPLIT = re.compile(r"(?<!\\)\|")


def _md_cells(line: str) -> list[str]:
    return [c.strip() for c in _MD_CELL_SPLIT.split(line.strip().strip("|"))]


def _f0_table(text: str) -> tuple[list[str] | None, list[list[str]]]:
    """切出 F0 段那张表 → (表头格, 数据行格)。

    F0 段 = `## F0 入围名单` 起、到下一个 `## ` 标题止;段内第一条管道行 = 表头,分隔行(`|---|`)跳过,
    其余管道行 = 数据行(表头与数据行之间夹的 `>` 注记行不是管道行,自然跳过)。
    没有 F0 段 / 段内没有管道行 ⇒ 表头 None —— 交给调用方判「守卫失效」,不许读成「当晚无入围」。
    """
    header: list[str] | None = None
    rows: list[list[str]] = []
    in_f0 = False
    for ln in text.splitlines():
        if ln.startswith("## "):
            if in_f0:
                break
            in_f0 = ln.startswith(_F0_SECTION_PREFIX)
            continue
        if not in_f0 or not ln.lstrip().startswith("|"):
            continue
        cells = _md_cells(ln)
        if header is None:
            header = cells
        elif not all(set(c) <= set("-: ") for c in cells):
            rows.append(cells)
    return header, rows


def _f0_rf_col(header: list[str] | None) -> int | None:
    """红旗门列号 = **表头文字**里含「红旗」的那一列(不写死列号 · 见 `_check_f0_render` 的 09-28 注)。"""
    if not header:
        return None
    return next((i for i, c in enumerate(header) if _F0_RF_TOKEN in c), None)


#: 证据包文件写于庭日这一刻之后 = 23:35 / 研判场收工后的重建版(20:08 / 20:15 首版缺票是设计内)
REBUILD_FROM = (23, 30)
_RENDER_MISSING_RE = re.compile(r"render_missing=(\d+)")


def _rebuilt_render_missing(pack_file: Path, d: date) -> int:
    """重建版证据包头行的 `render_missing=N`(首版 / 读不到 ⇒ 0 · 纯读文件)."""
    try:
        if not pack_file.exists():
            return 0
        written = datetime.fromtimestamp(pack_file.stat().st_mtime, tz=now_cn().tzinfo)
        if written < datetime(d.year, d.month, d.day, *REBUILD_FROM, tzinfo=now_cn().tzinfo):
            return 0
        with pack_file.open(encoding="utf-8", errors="replace") as fh:
            m = _RENDER_MISSING_RE.search(fh.readline())
        return int(m.group(1)) if m else 0
    except (OSError, ValueError) as e:
        logger.warning(
            f"night_chain_jobs · 证据包头行读失败 ⇒ render_missing 按 0 处理,不出「重建后 F0 入围无渲染包」警告 · "
            f"{pack_file.name} · {type(e).__name__}: {e!s:.100}"
        )
        return 0


def _check_f0_render(pack_file: Path) -> dict[str, Any]:
    """扫**已渲染**的证据包 F0 段:红旗列成片读取失败 ⇒ blocked(ISSUE-0827B 疫苗)。

    ## 它补的是哪个洞

    0827B 发作那晚,本 job 的 `redflag` 项是**绿的**(`ok=true / rows=83535`)——
    因为它只数 `redflag_daily` 的**采集侧行数**。而坏的是**渲染侧**:一个
    `AttributeError` 让 F0 的红旗列整列变成「红旗读取失败」,并且因为共用前置
    `if rf_ok`,同时吃掉了 **红旗 / RR / 保本胜率 / size_hint 四项**。
    🔑 **「上游表有行」和「下游读得出来」是两件事,而庭看见的是后者。**

    ## 🔴 为什么只有一条判据(交接件建议的第二条被实测否掉了)

    交接件建议「扫 F0 段红旗读取失败比例 **∧ RR 空值率**」。第二条**不成立** ——
    实测两晚 RR 空值率是 **100%(坏) vs 98%(好)**,两端几乎重合:
    F0 里绝大多数是没有目标价的候选票,RR 本来就该是空。
    拿它当判据只会得到一条**恒红**的守卫,而恒红与恒绿一样是坏守卫(铁律 38⑤)。
    同批还试了轨 / 目标权重 / 保本胜率 / 依据四列的空值率,**四列在两晚都是 ~100%**,
    同样分不开。⇒ 如实只留一条真能分开的。

    ## 🔴 2026-09-28 修:列号按表头文字找,找不到 ⇒ 明说「守卫失效」

    原解析硬取 `cells[5]`,而 `6d11a816`(09-04 · DEC-218 D7)删掉 F0 首列「带内#」后红旗门落到
    `cells[4]` ⇒ **09-06 起每晚 0 行命中 ⇒ 恒走「F0 段无数据行(当晚无入围票)」skipped**
    (实测 09-06~09-28 共 19 包,F0 每晚 81~442 行,守卫一行没读到)—— 死守卫长得和
    「当晚没入围」一模一样。现在:
    - 列号 = F0 表头里含「红旗」的那一列(列再挪也跟得上);
    - 找不到 F0 段 / 表头 / 红旗列,或红旗列一格都不含「红旗」⇒ `guard_broken=True` + `why`
      (**不阻塞**:守卫自己坏了 ≠ 数据坏了;由 `_check_night_readiness` 进 warnings 并打 ERROR 进 errors.db);
    - 表头在而 0 数据行 ⇒ 才是真正的「当晚无入围」skipped。

    文件不存在时不重复报(`evidence_pack` 那一项已经在报)。
    """
    if not pack_file.exists():
        return {"ok": True, "skipped": "证据包文件未渲染(evidence_pack 项已报)"}
    try:
        text = pack_file.read_text(encoding="utf-8", errors="replace")
    except OSError as e:
        return {"ok": False, "why": f"渲染文件读不出:{type(e).__name__}"}
    header, rows = _f0_table(text)
    col = _f0_rf_col(header)
    if col is None:
        if header is None:
            where = f"证据包里找不到「{_F0_SECTION_PREFIX}」段的表"
        else:
            where = f"F0 表头里没有含「{_F0_RF_TOKEN}」的列(表头前 8 列 {header[:8]})"
        return {"ok": True, "guard_broken": True, "why": f"{where} ⇒ 表头变了 · 守卫失效"}
    if not rows:
        return {"ok": True, "skipped": "F0 表头在 · 0 数据行(当晚无入围票)", "rf_col": col}
    cells = [r[col] if col < len(r) else "" for r in rows]
    if not any(_F0_RF_TOKEN in c for c in cells):
        return {
            "ok": True,
            "guard_broken": True,
            "why": (
                f"F0 红旗列(第 {col + 1} 列「{header[col] if header else '?'}」){len(rows)} 行"
                f"一格都不含「{_F0_RF_TOKEN}」⇒ 列位或文案变了 · 守卫失效"
            ),
        }
    fail_n = sum(1 for c in cells if "读取失败" in c)
    rate = fail_n / len(rows)
    ok = rate <= _F0_RF_FAIL_MAX_RATE
    return {
        "ok": ok,
        "why": (
            ""
            if ok
            else (
                f"F0 红旗列成片读取失败 {fail_n}/{len(rows)}={rate:.0%} "
                f"> {_F0_RF_FAIL_MAX_RATE:.0%} —— 采集侧有行不代表渲染侧读得出"
            )
        ),
        "f0_rows": len(rows),
        "rf_col": col,
        "rf_fail_n": fail_n,
        "rf_fail_rate": round(rate, 4),
    }


#: 数据日回看上限(自然日)· 🔴 2026-10-09 订正:春节相邻交易日隔 11 天(2024-02-08→19 · 2027-02-04→15)⇒ 原 10 天
#: 在春节后首日会让 `night_readiness` 报假 blocked · 取 20 留余量(窗内仍取最近一个有行情的交易日)
_DATA_DATE_LOOKBACK_DAYS = 20


def _data_date(cur: Any, d: date) -> date:
    """机械层数据日 = **≤ 今天的最近一个有行情的交易日**(非交易日走它,交易日就是它自己).

    🔴 **批5 A-12 施工中必须补的一半**:把 `night_readiness` 放开到周日之后,
    如果三项判据还写死 `= 今天`,周日就会**永远 blocked** —— 那不是把洞补上,
    是把一个「不跑」换成一个「每周日报一次假故障」,而**假故障是训练人忽略告警最快的方式**。
    ⇒ 周日无新行情本来就该用周五的数据(审计原文:「`redflag_daily` 最新
    `as_of=2026-08-28` 用周五的**就是对的**」)。范式与 `evidence_pack._detect_data_date` 同源。
    """
    try:
        cur.execute(
            "SELECT max(trade_date) AS d FROM daily_quotes "
            "WHERE trade_date <= %s AND trade_date >= %s",
            (d, d - timedelta(days=_DATA_DATE_LOOKBACK_DAYS)),
        )
        row = cur.fetchone() or {}
        got = row.get("d")
        return got if got is not None else d
    except Exception as e:  # noqa: BLE001 · 取不到就退回今天(与放开前行为一致)
        logger.warning(f"[night_readiness] 数据日探测失败,退回今天 · {type(e).__name__}: {e}")
        return d


#: DEC-289(2026-10-16)新表 · 夜就绪只作 warning 的那几张(键 · 表 · 日期列)
DEC289_READINESS_TABLES: tuple[tuple[str, str, str], ...] = (
    ("main_driver", "stock_main_driver_daily", "trade_date"),
    ("structure_night", "stock_structure_price", "trade_date"),
    ("consensus", "stock_consensus_daily", "trade_date"),
    ("segment_lifecycle", "direction_segment_lifecycle_daily", "trade_date"),
    ("driver_board_lifecycle", "driver_board_lifecycle_daily", "trade_date"),  # DEC-292 · 20:03
    ("forward_calibration", "forward_calibration_daily", "calc_date"),
)


def _dec289_tables(
    conn: psycopg.Connection[Any], cur: Any, dd: date
) -> tuple[dict[str, Any], list[str]]:
    """DEC-289 主驱动 20:05 / 结构价夜价 20:06 / 一致看多 20:05 / 环节谱 20:05 / 前瞻校准表 18:50 —— **缺 = warning 不阻塞**.

    读方(证据包主驱动 · 敞口页 · 快审包 · line_key 并线 · 环节谱块)都按缺位降级,但写方晚于读方必须有人知道 ⇒
    进 warnings(就绪 JSON 留痕 · 08:50 对账卡读得到)。表未建(迁移 0308 未跑)/ 读失败如实标,每张一个保存点。
    """
    checks: dict[str, Any] = {}
    warns: list[str] = []
    for key, tbl, col in DEC289_READINESS_TABLES:
        try:
            with conn.transaction():
                cur.execute(f"SELECT count(*) AS n FROM {tbl} WHERE {col} = %s", (dd,))
                n = int((cur.fetchone() or {}).get("n") or 0)
        except Exception as e:  # noqa: BLE001 · 表未建 / 读失败 ⇒ 只记 warning
            checks[key] = {"informational": True, "rows": None, "error": type(e).__name__}
            warns.append(
                f"{key}({tbl} 读失败 {type(e).__name__} · 迁移 0308 未跑或表坏 · 读方按缺位降级)"
            )
            continue
        checks[key] = {"informational": True, "rows": n}
        if n == 0:
            warns.append(
                f"{key}({tbl} @数据日 {dd} 0 行 · 写方没跑或晚于读方 · 读方按缺位降级 · 不阻塞)"
            )
    return checks, warns


def _check_night_readiness(conn: psycopg.Connection[Any], d: date) -> dict[str, Any]:
    """核三件:雷达(eod 行)/红旗/证据包(落库+渲染文件)· 纯读.

    ⚠️ 三项行情类判据走 **`_data_date(d)`**(非交易日 = 上一个交易日),
    而**证据包与渲染文件仍按 `d`**(它每天都产,非交易日 ∧ 次日开市的夜有 `evidence_pack_build_offday` · 原名 `_sunday`)。
    两套日期不是分叉:行情问「最新一份行情是哪天的」,包问「今晚这一份在不在」。
    """
    checks: dict[str, Any] = {}
    blocking: list[str] = []
    warnings: list[str] = []
    with conn.cursor(row_factory=dict_row) as cur:
        dd = _data_date(cur, d)
        checks["data_date"] = {
            "informational": True,
            "value": dd.isoformat(),
            "court_date": d.isoformat(),
        }
        # 雷达:sector_state_daily 数据日行。
        # 🔴 2026-09-18用户拍板 B(基础池烧穿周五 · 行业/概念资金流停在 09-16 ⇒ 全是 partial 行,
        #    旧判据「partial 不算就绪」会让今晚与周日两夜研判场 / 庭整段一行退,周一 09:25 窗只有既有腿):
        #    **partial 行 = 就绪 + 拉红**,不阻塞 —— 写方在 partial 模式已经沿用前态、不判翻转(假翻转的
        #    风险在写方就关掉了,门上再当缺席是同一风险防两遍);代价由三处知情承接:本 JSON `warnings`、
        #    证据包包头红行(`evidence_pack_render._radar_partial_banner`)、方向页雷达格 `⚠沿用<日>`,
        #    研判场 / 庭 spec 要求资金维度按缺位处理并自行联网搜索补。**零行**(写方没跑)仍阻塞。
        cur.execute(
            "SELECT count(*) FILTER (WHERE data_time_point='eod') AS eod_n, "
            "count(*) AS total_n, max(computed_at) AS at, "
            "max(metrics->'partial_reason'->>'latest_snap') AS latest_snap "
            "FROM sector_state_daily WHERE trade_date=%s",
            (dd,),
        )
        r = cur.fetchone() or {}
        _eod_n = int(r.get("eod_n") or 0)
        _total_n = int(r.get("total_n") or 0)
        checks["radar"] = {
            "ok": _total_n > 0,
            "eod_rows": _eod_n,
            "total_rows": _total_n,
            "partial": _total_n > 0 and _eod_n == 0,
            "latest_snap": str(r.get("latest_snap") or ""),
            "at": str(r.get("at") or ""),
        }
        if _total_n == 0:
            blocking.append(f"radar(sector_state_daily 行=0 @数据日 {dd} · 写方没跑)")
        elif _eod_n == 0:
            warnings.append(
                f"radar_partial(sector_state_daily @数据日 {dd} 全是 partial 行 · "
                f"行业/概念资金流最新 {r.get('latest_snap') or '?'} · 状态沿用不判翻转 · 资金维度按缺位处理)"
            )

        # 红旗:redflag_daily 当日行
        cur.execute(
            "SELECT count(*) AS n, max(computed_at) AS at FROM redflag_daily WHERE as_of=%s",
            (dd,),
        )
        r = cur.fetchone() or {}
        checks["redflag"] = {
            "ok": bool(r.get("n")),
            "rows": int(r.get("n") or 0),
            "at": str(r.get("at") or ""),
        }
        if not checks["redflag"]["ok"]:
            blocking.append(f"redflag(redflag_daily as_of={dd} 无行)")

        # 证据包:落库 + 渲染文件双核
        cur.execute(
            "SELECT count(*) AS n, max(created_at) AS at "
            "FROM evidence_pack_daily WHERE trade_date=%s",
            (d,),
        )
        r = cur.fetchone() or {}
        pack_file = _EVIDENCE_DIR / f"evidence_pack-{d.strftime('%Y%m%d')}.md"
        checks["evidence_pack"] = {
            "ok": bool(r.get("n")) and pack_file.exists(),
            "rows": int(r.get("n") or 0),
            "rendered_file": pack_file.exists(),
            "at": str(r.get("at") or ""),
        }
        if not checks["evidence_pack"]["ok"]:
            why = []
            if not r.get("n"):
                why.append("evidence_pack_daily 当日行=0")
            if not pack_file.exists():
                why.append(f"{pack_file.name} 不存在")
            blocking.append(f"evidence_pack({' · '.join(why)})")

        # 审计 F12 ② / F15(2026-11-05):重建过的包(23:35 起写的)仍有 F0 入围票没渲染包 ⇒ 警告(不阻塞 · 研判场照开)
        #   首版(20:08 / 20:15)缺票是设计内(原宇宙外的票 23:35 才并入)⇒ 不报
        _rm = _rebuilt_render_missing(pack_file, d)
        checks["render_missing"] = {"informational": True, "n": _rm}
        if _rm:
            warnings.append(
                f"render_missing(重建后 F0 入围仍有 {_rm} 只无渲染包 · 研判场收工后的重建再补)"
            )
        # ISSUE-0827B 疫苗:渲染侧也要核一遍(采集侧行数看不见渲染失败 · 见 _check_f0_render)
        checks["f0_render"] = _check_f0_render(pack_file)
        if not checks["f0_render"]["ok"]:
            blocking.append(f"f0_render({checks['f0_render']['why']})")
        elif checks["f0_render"].get("guard_broken"):
            # 🔴 2026-09-28:守卫失效 ≠ 数据坏 ⇒ 不阻塞夜链,但必须有人知道(09-06~09-28 它静默死了 19 晚):
            #    进 warnings(就绪 JSON 留痕)+ ERROR 进 errors.db ⇒ 次日 18:20 运维日报 errors.db 段
            warnings.append(f"f0_render_guard_broken({checks['f0_render']['why']})")
            logger.error(f"f0_render_guard_broken · {d} · {checks['f0_render']['why']}")

        # 信息性(不阻塞):kill 晚间预核是否已产(T 组 20:10 job)
        cur.execute(
            "SELECT count(*) AS n, max(created_at) AS at FROM mechanical_precheck_daily "
            "WHERE trade_date=%s AND scope='kill_evening'",
            (dd,),
        )
        r = cur.fetchone() or {}
        checks["kill_precheck"] = {
            "informational": True,
            "rows": int(r.get("n") or 0),
            "at": str(r.get("at") or ""),
        }
        # DEC-261 批 3 后半(2026-10-02):博弈状态两表(19:54 市场级 / 19:57 票级)—— **缺 = warning 不阻塞**:
        #    F0 博弈格 / 深页博弈行 / 回踩窗页两格印「—」,读方都已按缺位降级(方案 §7 风险表「读方缺位印「—」不猜」;市场级仓位系数随 DEC-283 R8 退役,不再有「仓位档按 1.0」这一降级);
        #    但必须有人知道写方晚于读方,所以进 warnings(就绪 JSON 留痕 · 08:50 对账卡读得到)。
        cur.execute(
            "SELECT count(*) AS n, max(computed_at) AS at FROM stock_game_state_daily WHERE trade_date=%s",
            (dd,),
        )
        r = cur.fetchone() or {}
        cur.execute(
            "SELECT regime_label, computed_at FROM market_game_state_daily WHERE trade_date=%s",
            (dd,),
        )
        mr = cur.fetchone() or {}
        checks["game_state"] = {
            "informational": True,
            "stock_rows": int(r.get("n") or 0),
            "market_label": mr.get("regime_label"),
            "at": str(r.get("at") or mr.get("computed_at") or ""),
        }
        if not r.get("n") or not mr:
            warnings.append(
                f"game_state(票级 {int(r.get('n') or 0)} 行 / 市场级 {'有' if mr else '无'} @数据日 {dd} · "
                "F0 博弈格 / 深页博弈行 / 回踩窗页印「—」· 不阻塞)"
            )
        _c289, _w289 = _dec289_tables(conn, cur, dd)
        checks.update(_c289)
        warnings.extend(_w289)
    return {
        "date": d.isoformat(),
        "status": "ready" if not blocking else "blocked",
        "blocking": blocking,
        "warnings": warnings,
        "checks": checks,
        "generated_at": now_cn().isoformat(),
    }


def _pack_newer_than(marker: Path, d: date) -> bool:
    """证据包文件比就绪文件新 = 首次 ready 之后重建过(23:35 / 研判场收工后)⇒ 要复核一次(审计 F15)."""
    pack = _EVIDENCE_DIR / f"evidence_pack-{d.strftime('%Y%m%d')}.md"
    try:
        return pack.exists() and pack.stat().st_mtime > marker.stat().st_mtime
    except OSError:
        return False


@transactional(operation="night_readiness_run")
def run_night_readiness(conn: psycopg.Connection[Any]) -> dict[str, Any]:
    d = court_day()
    out = _OUTPUTS_DIR / f"night_readiness-{d.strftime('%Y%m%d')}.json"
    prev: dict[str, Any] | None = None
    if out.exists():
        try:
            prev = json.loads(out.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, ValueError) as e:  # noqa: BLE001
            # 🔴 2026-09-03(`pending_work#356`)· 原来是 `except Exception: pass` **一声不吭**。
            #    重写本身是对的(坏标记不该卡住夜链),但**坏标记这件事必须有人知道** ——
            #    它与 `ISSUE-0903B`(深备忘 payload 写到一半停住)是同一个病:
            #    有进程在写这些文件时被打断。吞掉 ⇒ 每晚重跑一次就绪检查而没人看得见。
            logger.warning(
                f"[night_readiness] 标记文件损坏,按重写处理 · {out.name} · {type(e).__name__}: {e}"
            )
            prev = None
        if (
            prev is not None
            and prev.get("status") == "ready"
            and not prev.get("warnings")
            and not _pack_newer_than(out, d)
        ):
            return {"status": "already_ready", "file": str(out)}
    result = _check_night_readiness(conn, d)
    if prev is not None and prev.get("status") == "ready":
        if result["status"] != "ready":
            logger.warning(
                f"[night_readiness] 已 ready(带警告)后复核变 blocked · 不降级 · 保留旧文件 · "
                f"{'; '.join(result['blocking'])}"
            )
            out.touch()  # 复核过了 ⇒ 包再变之前不再复核(否则包比标记新时每 5 分钟都做一次全量复核)
            return {"status": "already_ready", "file": str(out), "recheck": "blocked_kept_ready"}
        if list(result.get("warnings") or []) == list(prev.get("warnings") or []):
            out.touch()
            return {"status": "already_ready", "file": str(out)}
        logger.info(
            f"[night_readiness] 带警告的 ready 复核后警告变化 ⇒ 重写 · 旧 {prev.get('warnings')} → "
            f"新 {result.get('warnings')}"
        )
    _OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
    # 原子写:夜链会话可能正在读(先写临时文件再 replace,读方永远读到完整的一版)
    tmp = out.with_name(out.name + ".tmp")
    tmp.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(out)
    if result["status"] == "blocked":
        logger.warning(f"[night_readiness] blocked: {'; '.join(result['blocking'])}")
    elif result.get("warnings"):
        logger.warning(
            f"[night_readiness] ready **带警告** @ {result['generated_at']} · {'; '.join(result['warnings'])}"
        )
    else:
        logger.info(f"[night_readiness] ready @ {result['generated_at']}")
    return {
        "status": result["status"],
        "blocking": result["blocking"],
        "warnings": result.get("warnings", []),
        "file": str(out),
    }


@scheduled_job(
    trigger="cron",
    operation="night_readiness",
    # 🔴 批5 A-12:从 `mon-fri + trading_day_only` 放开到**开庭夜**(周六除外)——
    #    DEC-202 的「20:20 机械就绪」本身,此前周日庭一个就绪信号都没有。
    # 🔴 DEC-239 D11(2026-09-25):cron 放开到每天,**开庭夜由函数内 `_is_council_night` 一处判**
    #    (次一日历日是交易日 · 周五夜 / 节前夜 / 假日夜不开);cron 的星期字段不再承担任何判据。
    trading_day_only=False,
    day_of_week="*",
    hour="0-17,20-23",
    minute="*/5",
)
def job_night_readiness() -> dict[str, Any]:
    """20:00 起每 5 分钟核就绪到次日 17:55(庭日翻日前 · 夜链主干就绪就跑、不设绝对截止 · #1094),ready 且无警告后幂等 skip.

    ⚠️ 只在开庭夜跑(DEC-239 D11:次一日历日是交易日)· 周日夜照跑(周一开市 —— `evidence_pack_build_offday`
    为非交易日 ∧ 次日开市的夜产包,而核它有没有产好的这一环之前只在 mon-fri)。
    """
    d = court_day()
    if not _is_council_night(d):
        return {"status": "skip", "why": f"非开庭夜(庭日 {d} 次一日历日非交易日 · DEC-239 D11)"}
    return run_night_readiness()


# ────────────────────────────── 2 · evening_delta_pack ──────────────────────────────


def _watch_universe(conn: psycopg.Connection[Any], d: date) -> dict[str, str]:
    """过滤面:主线 key_stocks ∪ 活跃持仓 ∪ 当日 shortlist · 返 {code: 来源标注}."""
    uni: dict[str, str] = {}
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            "SELECT direction_key, jsonb_array_elements(key_stocks)->>'code' AS code "
            "FROM active_directions WHERE status='active'"
        )
        for r in cur.fetchall():
            c = str(r["code"] or "")
            if len(c) == 6:
                uni.setdefault(c, f"主线:{r['direction_key']}")
        cur.execute("SELECT code FROM holdings WHERE closed_at IS NULL")
        for r in cur.fetchall():
            uni[str(r["code"])] = "持仓"
        cur.execute("SELECT DISTINCT code FROM shortlist_daily WHERE trade_date=%s", (d,))
        for r in cur.fetchall():
            uni.setdefault(str(r["code"]), "F0")
    return uni


#: 上次没产包时的兜底窗口起点(当日 15:00 = 盘后)· 与原实现一致
_DELTA_FALLBACK_HOUR = 15


def _delta_window_start(d: date) -> tuple[datetime, str]:
    """本包该覆盖到哪一刻起 —— **上一份增量包生成之后的全部时间**.

    ## 🔴 只把 job 放开到周日是**不够的**(批5 施工中实测)

    原窗口是「**当日** 15:00 起」。即使周日照跑,一份周日的包也只看得见**周日** 15:00 之后
    的快讯 ⇒ **周六发的公告仍然一条都进不来**,而 A-12 的实害正是周六的三份公告
    (000938 半年报 + 计提资产减值 + 总裁离任,**全在 2026-08-29 周六**)。
    ⇒ 「周日不跑」和「跑了但窗口只有当天」是**两个独立的洞**,补一个不解决另一个。

    ## 修法:锚在**上一份包**上,不锚在钟上

    找 `evening_delta-*.md` 里日期小于今天的最新一份,读它页脚的 `_generated_at=`。
    ⇒ 周五晚 22:50 产完 → 周日晚 22:50 的窗口自然是 **周五 22:50 → 现在**,整个周末全覆盖。
    ⇒ 万一某晚没跑成,下一晚的窗口自动加长把它补回来(**自愈**),
    并把窗口印在包头上 —— 「这份包覆盖了多长时间」必须看得见,不能靠读者猜。

    找不到上一份 ⇒ 退回当日 15:00(冷启动 · 与原行为一致),并如实标注。
    """
    prev: tuple[date, Path] | None = None
    for f in _EVIDENCE_DIR.glob("evening_delta-*.md"):
        try:
            fd = datetime.strptime(f.stem.split("-")[-1], "%Y%m%d").date()
        except ValueError:
            continue
        if fd < d and (prev is None or fd > prev[0]):
            prev = (fd, f)
    if prev is None:
        return (
            datetime.combine(d, datetime.min.time()).replace(hour=_DELTA_FALLBACK_HOUR),
            f"冷启动兜底 · 当日 {_DELTA_FALLBACK_HOUR}:00 起(未找到上一份增量包)",
        )
    try:
        tail = prev[1].read_text(encoding="utf-8", errors="replace")[-400:]
        for part in tail.split("_generated_at=")[1:]:
            ts = datetime.fromisoformat(part.split(" ")[0].strip())
            return ts, f"上一份增量包({prev[0]})生成之后"
    except (OSError, ValueError, IndexError):
        pass
    # 上一份存在但页脚读不出 ⇒ 用它那天的 15:00(仍比「当日 15:00」宽,不会漏周末)
    return (
        datetime.combine(prev[0], datetime.min.time()).replace(hour=_DELTA_FALLBACK_HOUR),
        f"上一份增量包日({prev[0]}){_DELTA_FALLBACK_HOUR}:00 起(页脚时刻读不出,取更宽的一侧)",
    )


#: 🔴 2026-10-04 全链演练修复项 16:四段原是固定上限(研报 120 / 投关 60 / 快讯 60 / 公告 80),
#:    不随覆盖窗跨天放宽 ⇒ 4 天长假窗 qa = 60、announcements = 60 恰好顶格(截断且不提示)。
#:    ⇒ 上限按跨天数放大(封顶 `_DELTA_SPAN_MULT_CAP` 倍 · 庭的注意力也是成本),顶格时印「窗内共 N 条」+ 取全量的工具。
_DELTA_SPAN_MULT_CAP = 4


#: ══ 2026-10-04 全链演练修复项 19 · 段5「无码政策快讯」词表(判据五件 · 铁律 50)══
#: ① 定义:不带个股代码(matched_codes 空)的中文快讯里,标题指向**国内**政策机构 / 工具的那些 —— 庭的「材料面」,不是即时推送
#:    (即时推送那张严表在 `event_sentinel._POLICY_CN_*`,30 天约 15 条,做材料面几乎为空,故另立宽表)
#: ② 口径:只看标题;国内专属词直接收;有歧义的词须同时带国内限定词;含外国国名而无强国内词的一律排除;按标题(【】内优先)前 20 字去重
#: ③ 初值来源:2026-10-04 回放 cls_telegraph 两个 4 天窗(09-25 / 09-29 22:50 起 · 无码中文快讯各约 5,800 条 ⇒ 命中去重 171 / 105)
#:    抽样剔除外国财政部 / 美国国务院后定稿;事件收件箱假期零写、增量包段 3 只收带码快讯 ⇒ 节后首夜庭机械面看不到国庆政策新闻
#: ④ 修正触发:周会若念到「段5 噪声 > 一半」或「庭引用的政策新闻不在段5」任一 ⇒ 改词表并在提交里写修前修后命中数
#: ⑤ 变更日志:2026-10-04 初版 · 2026-10-08 「国内生产总值」不再充当国内限定词(10-07 夜增量包段5 79 条里
#:    「肯尼亚央行 … 国内生产总值」两条靠歧义词「央行」+「国内」(GDP 的「国内」)混进来 · 修后这两条出、其余 77 条不变)
POLICY_MATERIAL_UNAMBIGUOUS = (
    "国务院",
    "国常会",
    "人民银行",
    "人行",
    "发改委",
    "国家发展改革委",
    "证监会",
    "金融监管总局",
    "国家金融监督管理总局",
    "工信部",
    "工业和信息化部",
    "国资委",
    "政治局",
    "中央经济工作",
    "中央财经",
    "特别国债",
    "专项债",
    "降准",
    "LPR",
    "MLF",
    "国家统计局",
    "外汇局",
    "住建部",
    "住房城乡建设部",
    "求是",
)
POLICY_MATERIAL_AMBIGUOUS = ("财政部", "商务部", "央行", "降息", "加息", "关税")
POLICY_MATERIAL_CN_MARKERS = (
    "中国",
    "我国",
    "国内",
    "全国",
    "中央",
    "国债",
    "国补",
    "以旧换新",
    "人民币",
    "十五五",
)
POLICY_MATERIAL_CN_STRONG = (
    "中国",
    "我国",
    "中方",
    "发改委",
    "证监会",
    "工信部",
    "工业和信息化部",
    "人民银行",
    "国常会",
)
POLICY_MATERIAL_FOREIGN = (
    "美国",
    "日本",
    "韩国",
    "法国",
    "德国",
    "英国",
    "意大利",
    "巴西",
    "印度",
    "俄罗斯",
    "欧盟",
    "欧洲",
    "加拿大",
    "海外",
    "斯洛伐克",
    "爱尔兰",
    "马来西亚",
    "沙特",
    "津巴布韦",
    "土耳其",
    "越南",
    "以色列",
    "伊朗",
    "乌克兰",
    "墨西哥",
    "阿根廷",
    "西班牙",
    "瑞士",
    "新加坡",
    "泰国",
    "印尼",
    "菲律宾",
    "特朗普",
    "美联储",
)


def is_policy_material(title: str) -> bool:
    """段5 判据(纯函数 · 单测 / 回放用)· 见上方判据五件."""
    t = title or ""
    if any(f in t for f in POLICY_MATERIAL_FOREIGN) and not any(
        m in t for m in POLICY_MATERIAL_CN_STRONG
    ):
        return False
    if any(k in t for k in POLICY_MATERIAL_UNAMBIGUOUS):
        return True
    # 「国内生产总值」(GDP)是通用术语,不是国内限定 —— 外国央行的 GDP 预测靠它混进来(2026-10-08)
    t_cn = t.replace("国内生产总值", "")
    return any(k in t for k in POLICY_MATERIAL_AMBIGUOUS) and any(
        m in t_cn for m in POLICY_MATERIAL_CN_MARKERS
    )


def policy_material_sql_pattern() -> str:
    """段5 取数的 SQL 预筛正则(纯函数):标题含任一国内专属词或歧义词才取回 Python 判(评审补 · 2026-10-04).

    原取数是「窗内全部无码快讯按时间倒序 LIMIT 6000」再在 Python 里筛 —— 国庆窗(09-29 22:50 起)10-04 已 5,905 行、
    到 10-07 预计 8,000+,**最旧的 09-30 交易日**先被丢(当时 70 条命中里 59 条在那天),而截断提示只数 LIMIT 之后的行 ⇒ 静默。
    """
    return "|".join(
        re.escape(k) for k in (*POLICY_MATERIAL_UNAMBIGUOUS, *POLICY_MATERIAL_AMBIGUOUS)
    )


#: 段5 预筛后取回行数的安全上限(预筛后 4 天窗实测几百行级;顶格 ⇒ 印截断提示,不静默)
_POLICY_SQL_ROW_CAP = 5000


def policy_material_rows(rows: list[dict[str, Any]], cap: int) -> tuple[list[dict[str, Any]], int]:
    """按判据筛 + 标题去重(【】内优先 · 前 20 字 · 同一条会在 sina / ths / em / futu 重复出现)· 返 (前 cap 条, 去重后总数)."""
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for r in rows:
        title = str(r.get("title") or "")
        if not is_policy_material(title):
            continue
        # 新浪等源的标题是「【headline】正文…」,其余源只有 headline ⇒ 先取【】里那段再比前 20 字
        m = re.match(r"\s*【([^】]+)】", title)
        k = re.sub(r"\W", "", m.group(1) if m else title)[:20]
        if k in seen:
            continue
        seen.add(k)
        out.append(r)
    return out[:cap], len(out)


def _delta_limit(base: int, span_d: int) -> int:
    """覆盖窗跨 `span_d` 天时的单段条数上限(纯函数 · 单测)."""
    return base * max(1, min(int(span_d), _DELTA_SPAN_MULT_CAP))


def _truncation_note(shown: int, total: int, how: str) -> str | None:
    """顶格 ⇒ 截断说明(「没列出」≠「没有」);未顶格 ⇒ None."""
    if total <= shown:
        return None
    return f"> ⚠️ **已截断**:窗内共 {total} 条,本段只列最新 {shown} 条 —— 其余走 {how}"


@transactional(operation="evening_delta_pack_run")
def run_evening_delta_pack(conn: psycopg.Connection[Any]) -> dict[str, Any]:
    d = court_day()  # 与 night_readiness 同口径(22:50 班两者相等;补跑跨午夜时不再指向 D+1)
    uni = _watch_universe(conn, d)
    codes = sorted(uni)
    win_start, win_why = _delta_window_start(d)
    _span_d = max(0, (d - win_start.date()).days)
    lines: list[str] = [
        f"# 22:50 增量包 · {d.isoformat()}(0-LLM 机械打包 · evening_delta_pack)",
        "",
        f"> 过滤面 = 主线 key_stocks ∪ 持仓 ∪ 当日 F0,共 {len(codes)} 只。",
        f"> 🕐 **覆盖窗:{win_start:%Y-%m-%d %H:%M} → 现在**(跨 {_span_d} 天 · {win_why})"
        + ("· ⚠️ **本包跨了周末**,里面的公告可能是周六/周日发的" if _span_d >= 2 else ""),
        "> 本包只做打包不做判断;语义解读归裁决庭。",
        "",
    ]
    n_rr = n_qa = n_ann = 0
    with conn.cursor(row_factory=dict_row) as cur:
        # 段1 · 研报 EOD(当日新入库,含 21:30 EOD 批)
        cur.execute(
            """
            SELECT code, org, title, rating, rating_change, publish_date
            FROM research_reports
            WHERE code = ANY(%s)
              AND (publish_date >= %s OR created_at >= %s)
            ORDER BY publish_date DESC, code, org LIMIT %s
            """,
            (codes, win_start.date(), win_start, _delta_limit(120, _span_d)),
        )
        rows = cur.fetchall()
        n_rr = len(rows)
        cur.execute(
            "SELECT count(*) AS n FROM research_reports WHERE code = ANY(%s) "
            "AND (publish_date >= %s OR created_at >= %s)",
            (codes, win_start.date(), win_start),
        )
        _tot = int((cur.fetchone() or {}).get("n") or 0)
        lines.append(f"## 段1 · 覆盖窗内研报({n_rr} 条)")
        if _note := _truncation_note(n_rr, _tot, "`query_research_reports(code=…, days=…)` 按票取"):
            lines.append(_note)
        if not rows:
            lines.append("(无)")
        for r in rows:
            rc = f" · 评级变化:{r['rating_change']}" if r.get("rating_change") else ""
            lines.append(
                f"- {r['code']}[{uni.get(str(r['code']), '')}] {r['org'] or '?'}"
                f"《{(r['title'] or '')[:60]}》评级 {r['rating'] or '—'}{rc}"
            )
        lines.append("")

        # 段2 · 投关问答 delta(当日新答复)
        cur.execute(
            """
            SELECT code, stock_name, question, answer, answer_time
            FROM investor_qa
            WHERE code = ANY(%s)
              AND (answer_time >= %s OR created_at >= %s)
            ORDER BY answer_time DESC, code LIMIT %s
            """,
            (codes, win_start, win_start, _delta_limit(60, _span_d)),
        )
        rows = cur.fetchall()
        n_qa = len(rows)
        cur.execute(
            "SELECT count(*) AS n FROM investor_qa WHERE code = ANY(%s) "
            "AND (answer_time >= %s OR created_at >= %s)",
            (codes, win_start, win_start),
        )
        _tot = int((cur.fetchone() or {}).get("n") or 0)
        lines.append(f"## 段2 · 覆盖窗内投关问答({n_qa} 条)")
        if _note := _truncation_note(n_qa, _tot, "`query_investor_qa(stock_code=…)` 按票取"):
            lines.append(_note)
        if not rows:
            lines.append("(无)")
        for r in rows:
            q = (r["question"] or "").replace("\n", " ")[:80]
            a = (r["answer"] or "").replace("\n", " ")[:160]
            lines.append(f"- {r['code']} {r['stock_name'] or ''} 问:{q}")
            lines.append(f"  答:{a}")
        lines.append("")

        # 段3 · 盘后公告/快讯增量(15:00 后,matched_codes 命中过滤面)
        cur.execute(
            """
            SELECT publish_ts, title, matched_codes, source
            FROM cls_telegraph
            WHERE publish_ts >= %s AND matched_codes && %s::text[]
            ORDER BY publish_ts DESC LIMIT %s
            """,
            (win_start, codes, _delta_limit(60, _span_d)),
        )
        rows = cur.fetchall()
        n_ann = len(rows)
        cur.execute(
            "SELECT count(*) AS n FROM cls_telegraph WHERE publish_ts >= %s AND matched_codes && %s::text[]",
            (win_start, codes),
        )
        _tot = int((cur.fetchone() or {}).get("n") or 0)
        lines.append(f"## 段3 · 盘后快讯增量(中文快讯 + 路透 / 彭博外媒 · 覆盖窗内 · {n_ann} 条)")
        if _note := _truncation_note(
            n_ann, _tot, "`get_cls_telegraph(keywords=[代码或股名], hours=…)` 按票取(上限 168 小时)"
        ):
            lines.append(_note)
        # 🔴 AUDIT-2026-09-16 N1(`#647`):码后括号印它在这条快讯里是**主体**还是**被提及**,
        #    且印 `stocks` 真名 —— 09-15 哨兵卡一把「600547(山东黄金 · 被提及的客户)」写成
        #    「600547 森合高科」,就是因为这里只印了 `[600547]` 三个字。
        lines.append(
            "> 码后括号 = 这条快讯里它是**主体**还是**被提及**(客户 / 同行 / 对手)。"
            "「被提及」的票:快讯主体的名字与叙事**不归它**,写它时只能写「被 X 点名」。"
        )
        if not rows:
            lines.append("(无)")
        _names = load_names(conn, [c for r in rows for c in (r["matched_codes"] or [])])
        from src.fetch.news_entities import foreign_title_codes

        for r in rows:
            mc = [str(c) for c in (r["matched_codes"] or [])]
            title = str(r["title"] or "")
            _en = foreign_title_codes(r["source"], title)  # DEC-230 §6.23 · 外媒主体按英文名
            hit = " / ".join(
                render_code_tag(c, mc, title=title, names=_names, en_title_codes=_en)
                for c in mc
                if c in uni
            )
            lines.append(f"- {str(r['publish_ts'])[5:16]} [{hit}] {title[:90]}")
        lines.append("")

        # ══ 段4 · **交易所正式公告**(AUDIT-2026-08-31 批5 施工中现查补 · 不在原登记里)══
        #
        # 🔴 **A-12 的诊断只对了一半,而错的那一半更严重。**
        # 审计写的是「周末公告真有内容:000938 的半年报 + 计提资产减值 + 总裁离任
        # **三份全是 2026-08-29 周六发的**,而周日不跑 ⇒ 漏了」。
        # 现查订正两处:
        #   ① 那三份的 `ann_date` 是周六,而 **`published_at` 是 2026-08-28 16:11(周五盘后)**
        #      ⇒ **周五晚那份增量包的窗口本来就覆盖它们**;
        #   ② 真正的原因是本段以前**根本不读公告表** —— 段3 读的是 `cls_telegraph`
        #      (财联社快讯),而正式公告在 `company_announcement`(iFinD)。
        # ⇒ 「周日不跑」是真洞,但**它不是这三份公告漏掉的原因**;
        #   漏掉的原因是**这条管子上从来没有接过公告表**,而且它是**每晚**都在漏,不只周末。
        # 🔑 又一次「查部件永远查不到」:段3 自己写着「盘后公告/快讯增量」,
        #   名字里有「公告」两个字,而它一条公告都没读过。**名字对,接线不对。**
        cur.execute(
            """
            SELECT COALESCE(published_at, ann_date::timestamptz) AS ts, code, sec_name, title
            FROM company_announcement
            WHERE code = ANY(%s)
              AND COALESCE(published_at, ann_date::timestamptz) >= %s
            ORDER BY ts DESC LIMIT %s
            """,
            (codes, win_start, _delta_limit(80, _span_d)),
        )
        rows = cur.fetchall()
        n_formal = len(rows)
        cur.execute(
            "SELECT count(*) AS n FROM company_announcement WHERE code = ANY(%s) "
            "AND COALESCE(published_at, ann_date::timestamptz) >= %s",
            (codes, win_start),
        )
        _tot = int((cur.fetchone() or {}).get("n") or 0)
        lines.append(f"## 段4 · 交易所正式公告(iFinD · 覆盖窗内 · {n_formal} 条)")
        if _note := _truncation_note(
            n_formal, _tot, "`search_announcement(code=…, days=…)` 按票取"
        ):
            lines.append(_note)
        if not rows:
            lines.append("(无)")
        for r in rows:
            lines.append(
                f"- {str(r['ts'])[5:16]} [{r['code']}{uni.get(str(r['code']), '')}] "
                f"{r['sec_name'] or ''}《{(r['title'] or '')[:70]}》"
            )

        # ══ 段5 · 无码政策快讯(2026-10-04 全链演练修复项 19)══
        # 段3 只收命中过滤面代码的快讯 ⇒ 部委 / 央行 / 国常会这类**不带个股代码**的政策快讯从没进过庭的读物;
        # 事件收件箱只在交易时段写 ⇒ 长假(10-01~10-07)政策新闻机械面完全看不到。判据见 `is_policy_material`。
        cur.execute(
            """
            SELECT publish_ts, title, source
            FROM cls_telegraph
            WHERE publish_ts >= %s
              AND (matched_codes IS NULL OR cardinality(matched_codes) = 0)
              AND source NOT IN ('reuters', 'bloomberg')
              AND title ~ %s
            ORDER BY publish_ts DESC LIMIT %s
            """,
            (win_start, policy_material_sql_pattern(), _POLICY_SQL_ROW_CAP),
        )
        _pol_raw = list(cur.fetchall())
        _pol, _pol_total = policy_material_rows(_pol_raw, _delta_limit(40, _span_d))
        n_policy = len(_pol)
        lines.append("")
        lines.append(f"## 段5 · 无码政策快讯(国内部委 / 央行 / 国常会 · 覆盖窗内 · {n_policy} 条)")
        lines.append(
            "> 不带个股代码、标题指向国内政策机构或工具的中文快讯(外媒与外国机构已排除 · 同题去重)。"
            "这是材料面不是结论:哪条影响哪个方向由研判场 / 庭判断。"
        )
        if _note := _truncation_note(
            n_policy, _pol_total, "`get_cls_telegraph(keywords=[机构或政策词], hours=…)` 现查"
        ):
            lines.append(_note)
        if len(_pol_raw) >= _POLICY_SQL_ROW_CAP:
            lines.append(
                f"> ⚠️ **取数顶格**:预筛后窗内快讯超过 {_POLICY_SQL_ROW_CAP} 行,最早的部分没有取回 —— "
                "窗口前段的政策新闻走 `get_cls_telegraph` 现查"
            )
        if not _pol:
            lines.append("(无)")
        for r in _pol:
            lines.append(
                f"- {str(r['publish_ts'])[5:16]} [{r['source']}] {str(r['title'] or '')[:90]}"
            )
    lines.append("")
    lines.append(
        f"_generated_at={now_cn().isoformat()} · 数据窗 = {win_start.isoformat()} 起({win_why})_"
    )
    _EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    out = _EVIDENCE_DIR / f"evening_delta-{d.strftime('%Y%m%d')}.md"
    out.write_text("\n".join(lines), encoding="utf-8")
    logger.info(
        f"[evening_delta_pack] {out.name} 研报={n_rr} 投关={n_qa} 快讯={n_ann} "
        f"正式公告={n_formal} 政策快讯={n_policy} 窗口={win_start:%m-%d %H:%M}起"
    )
    return {
        "file": str(out),
        "reports": n_rr,
        "qa": n_qa,
        "announcements": n_ann,
        "formal_announcements": n_formal,
        "policy_flash": n_policy,
        "window_start": win_start.isoformat(),
        "window_days": _span_d,
    }


@scheduled_job(
    trigger="cron",
    operation="evening_delta_pack",
    trading_day_only=False,
    day_of_week="*",
    hour=22,
    minute=50,
)
def job_evening_delta_pack() -> dict[str, Any]:
    """22:50 增量包:研报 EOD + 投关 delta + 盘后公告 → 裁决庭开庭读物.

    ⚠️ 只在开庭夜跑(DEC-239 D11:次一日历日是交易日);周日夜跑,且**窗口自动覆盖整个周末**
    (见 `_delta_window_start`);长假最后一夜同理覆盖整个长假。

    ⚠️ DEC-202 时序订正(2026-08-27 切换夜主持核出 · 原定 23:05):
    (历史:原裁决庭最早 23:00、本包原排 23:05 ⇒ 庭准时开读不到当晚增量包 · 现夜链主干 00:01 起跑 · 22:50 早一个多小时落盘)
    (spec 有降级分支不会硬失败,但等于每晚都丢研报 EOD + 投关 delta 这一维)。
    上游可用性:研报 EOD 21:30 / 投关 22:30 ⇒ 22:50 打包来得及,且留 10 分钟余量
    (用户明令(略))。
    """
    d = today_cn()
    if not _is_council_night(d):
        return {"status": "skip", "why": f"非开庭夜(庭日 {d} 次一日历日非交易日 · DEC-239 D11)"}
    return run_evening_delta_pack()


# ──────────────────── 4 · evidence_pack_refresh(AUDIT-2026-08-31 批1 · B-03)────────────────────
#
# ## 病:当晚研判的结论,结构上进不了当晚 F0 的几何
#
# 证据包 **20:08** 建包;F0 的 RR 三价里的目标价第一优先级是
# `active_directions.key_stocks[].target_price` —— 而那张方向图是**当晚 20:30 之后**
# 由 `mainline_review` 改写的。实测 2026-08-31:14 条方向的 `updated_at` 全部落在
# **00:25:53 ~ 02:13:59**,而庭 23:00 之后才开。
# ⇒ 庭每晚读到的目标价永远是**前一轮**研究的结论(000938:旧 46.2 vs 当晚新锚 48.00)。
# `ISSUE-0823A` **2026-08-23 就登记了**,8 个交易日未修;渲染侧至今标着「仍开放」。
#
# ## 为什么是「重渲」而不是「把建包挪晚」
#
# 20:08 建包产的是 122 份**数据包**(行情/资金/筹码/情绪七段),它们的输入是当日 EOD,
# 挪晚一分钱好处没有,还会撞掉 20:20 的 retry watchdog 与一串按交易日对账的下游。
# 真正过期的只有 **F0 那一层几何**(它读方向图),而 `render_pack_file` 本来就是
# **幂等覆盖写、每次全部从 PG 重读** ⇒ 重渲一次即可,成本 = 一次渲染,不动数据层。
#
# ## 为什么是轮询上游状态而不是再加一个 cron 时刻
#
# 研判场是**事件驱动**的(DEC-202「最早时刻制」),它什么时候收工不由钟决定。
# 轮询的是**上游自己写的终态**(`MR_STATUS:` DONE 行),不是猜;本 job 永不替上游写终态。
# ⚠️ 与批 4「时序改上游完成驱动」同向:本 job 没有时间上限意义上的降级 ——
# 上游没 DONE 就是不重渲,而**不重渲的后果是包头那行显示 🕗**(如实,不是静默)。
#: 北京时区 —— `ts` 带 tz 时先换算到北京墙钟再与「今晚 20:00」比(判据必须与戳同坐标系)
_CN_TZ = timezone(timedelta(hours=8))

#: DEC-218 D13(2026-09-05 · 阶段 3 第 3 批 b):研判场收尾只写一份终稿 `-final.md`。
#: `-summary.md` 过渡期兼容已于 2026-09-11 退役(上游自 D13 起只产 `-final.md` · 实查 0 份 summary)。
#: 🔴 教训留着:spec 改名那一晚若本 job 只认旧名,它会整夜「等」一份永远不会出现的文件
#:    ⇒ F0 几何永远 🕗 —— 读不到旧的不报错(铁律 43.1 最毒的失效形态)。再改终稿名时先改这里。
_MR_FINAL_GLOB = "mainline_review-{d}-final.md"
_COWORK_OUT_DIR = _ROOT / "var" / "cowork_outputs"


#: `MR_STATUS: DONE links=15/15 ts=2026-08-31T23:10:00+08:00` 里的那个 ts(spec 格式合约)
_SUMMARY_TS_RE = re.compile(r"ts\s*=\s*(\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2})?)")
#: 「今晚」的起点(**公开常量** · W2-B 的开庭守卫按名字取,兜底 20)——
#: 研判场现 00:01 起跑(DEC-269 · 原 DEC-202 最早 20:30)⇒ 20:00 仍是安全的下界。
#: 🔴 一个数只能有一处真相:庭那侧**不许再写一个 20**,写了两处就会各漂各的。
SUMMARY_TS_FLOOR_HOUR = 20

#: 首行状态标记的前缀(研判场 `MR_STATUS:` · 庭那侧的标记名由调用方传)
_DEFAULT_STATUS_PREFIX = "MR_STATUS:"


def summary_ts_fresh(
    path: Path, day: date, *, status_prefix: str = _DEFAULT_STATUS_PREFIX
) -> tuple[bool, str]:
    """一份 `<task>-<日>-summary.md` 的首行是不是**那一晚**的 DONE(判据本体 · 单一真相).

    🔴 PLAN 8.3 / DEC-210(L6 F-01)· 它加的那一半是:**这份 DONE 是不是今晚的**。
    原判据只问「写没写 DONE」,而 09-02 晨间的手工补跑把 ckpt / summary / 17 份分链
    全写成了**补跑当日**(`FILING_DATE: 2026-09-02` 而 `D_DATA: 2026-09-01`)⇒
    当晚 22:00 起的 refresh 轮询立刻读到那份**晨间**的 DONE,重建重渲并写下 marker
    (`pack_refresh-<日>.json` 之后整夜 `already_refreshed` 跳过)⇒
    **今晚 F0 的几何按昨天的研究定死**,而今晚真跑出来的研判不再触发第二次。

    判据一句话:一份自称「今晚收工」的 summary,它的 `ts` **不可能早于今晚 20:00**。
    早于 ⇒ 标 `STALE_SUMMARY` 不当 DONE(不改文件、不猜是谁写的 —— ckpt 里本来就
    没有「谁写的」这个字段,靠猜「是不是补跑」等于又一次让判断层做核对层的活)。

    ⚠️ **刻意不加上限**(「ts 也不许晚于次日某点」):真会造成伤害的只有「今晚的 refresh
    被昨天的产物提前触发」这一种;而「D+1 早上补写 D 那晚的 summary」伤不到谁 ——
    D+1 18:00 前 `court_day` 仍是 D,refresh(轮询到 17:55)读到的正是被补那晚的终稿,
    这就是要的(补跑的研判场收工 ⇒ 给补跑的庭重建);18:00 后 `court_day` 指向 D+1,不会再读 D 那份。
    加一条抓不到新东西的上限,只会多一种误红(铁律 38⑤:守卫的覆盖面也要审计)。

    ⚠️ 四种「不是 DONE」的理由必须**分得开**(不存在 / 没写 DONE / STALE / 缺 ts):
    处置完全不同 —— STALE 要人去核补跑日期,缺 ts 要人去核 spec 格式合约。

    🔴 **本函数是判据的唯一真相**:研判场(`_mr_status_done`)与裁决庭的开庭守卫
    (W2-B)都调它,只是传不同的 `path` / `status_prefix`。判据别另发明第二套 ——
    两套判据必然在某一晚给出相反的答案,而那一晚没有人会知道该信哪个。
    """
    if not path.exists():
        return False, f"{path.name} 不存在"
    try:
        head = path.read_text(encoding="utf-8", errors="replace")[:600]
    except OSError as e:
        return False, f"读取失败 {type(e).__name__}"
    for line in head.splitlines()[:5]:  # 首屏几行(pusher 会在最前面插 <!-- pushed --> 注释)
        if not line.strip().startswith(status_prefix):
            continue
        brief = line.strip()[:120]
        if "DONE" not in line.upper():
            return False, brief
        m = _SUMMARY_TS_RE.search(line)
        if m is None:
            return False, f"{brief} ⇒ 首行缺 `ts=<ISO8601>`,判不出是不是今晚的(spec 格式合约)"
        try:
            ts = datetime.fromisoformat(m.group(1).replace(" ", "T"))
        except ValueError:
            return False, f"{brief} ⇒ `ts` 解析不出,判不出是不是今晚的"
        tonight = datetime.combine(day, datetime.min.time()).replace(hour=SUMMARY_TS_FLOOR_HOUR)
        if ts.tzinfo is not None:  # 戳带 tz ⇒ 换算到北京墙钟再比(判据与戳同坐标系)
            ts = ts.astimezone(_CN_TZ).replace(tzinfo=None)
        if ts < tonight:
            return False, (
                f"STALE_SUMMARY · ts={m.group(1)} 早于 {day} {SUMMARY_TS_FLOOR_HOUR}:00 ⇒ "
                "这是**补跑产物**不是今晚的 DONE(补跑必须沿用被补那晚的日期 · L6 F-01)"
            )
        return True, brief
    return False, f"首屏无 {status_prefix} 行"


def _mr_status_done(court_d: date) -> tuple[bool, str]:
    """研判场收工判据(**只做定位** · 判据本体见 `summary_ts_fresh`,庭那侧调同一个).

    终稿 `-final.md`(DEC-218 D13)是**那一晚**的 DONE 即收工(`-summary.md` 兼容已退役)。
    不是时回执给出理由(`STALE_SUMMARY` / 缺 ts / 不存在 分得开 · 处置不同)。
    """
    d = court_d.strftime("%Y%m%d")
    done, why = summary_ts_fresh(_COWORK_OUT_DIR / _MR_FINAL_GLOB.format(d=d), court_d)
    return done, why


def _pack_data_date(court_d: date) -> date:
    """证据包这一庭日用的数据日(与 `evidence_pack._detect_data_date` 同一把尺 · 周日 / 休市段 = 上一交易日)· 读不到 ⇒ 庭日."""
    try:
        from src.fetch.evidence_pack import _detect_data_date

        with db_session() as c:
            dd, _note = _detect_data_date(c, court_d)
        return dd
    except Exception as e:  # noqa: BLE001 · 探不到就按庭日(工作日两者相同)
        logger.warning(
            f"[night_chain] 数据日探测失败,按庭日 {court_d} · {type(e).__name__}: {e!s:.120}"
        )
        return court_d


def _rebuild_extra_codes(court_d: date, *, tag: str) -> list[str]:
    """重建证据包时并入的宇宙:当日 `shortlist_daily` ∪ 当晚机械预裁候选面(取不到就空 · 退回原宇宙不阻断).

    研判场收工后的重建(`run_evidence_pack_refresh`)与研判场开工前的重建(`job_evidence_pack_pre_mr_rebuild`)共用一份,
    免得两处宇宙口径漂开。
    🔴 2026-11-09(#1149 同批):预裁候选面按**数据日**记(`court_prerank` 写 `update_log.data_date = 数据日`)⇒ 周日庭日 11-08 按庭日取
    一只都取不到(现查 11-08 夜预裁行 data_date = 11-06)⇒ 周日重建的包少了预裁面那批票 ⇒ 按数据日取(工作日两者相同)。
    """
    extra: list[str] = []
    try:
        with (
            db_session() as _c,
            _c.execute(
                "SELECT DISTINCT code FROM shortlist_daily WHERE trade_date = %s", (court_d,)
            ) as _cur,
        ):
            extra = [str(r["code"]) for r in _cur.fetchall() if r["code"]]
        # 🔴 2026-10-09:再并当晚机械预裁候选面(21:10 那班已有)—— 原只并 F0 ⇒ 10-08 预裁 175 只里 15 只
        #    (主线页解析出来的 `board` 源 · 名次 28~117)上庭桌却没有证据包
        from src.db.decision_observations import prerank_face_codes

        dd = _pack_data_date(court_d)
        with db_session() as _c2:
            _seen = set(extra)
            for day in dict.fromkeys((court_d, dd)):
                for c in prerank_face_codes(_c2, day):
                    if c not in _seen:
                        _seen.add(c)
                        extra.append(c)
    except Exception as e:  # noqa: BLE001 · 取不到 shortlist 不阻断重建(退回原宇宙)
        logger.warning(
            f"[{tag}] 取当日 shortlist / 预裁候选面失败,重建退回原宇宙 · {type(e).__name__}: {e!s:.120}"
        )
    # 🔴 整链 1.2 / 1.4(DEC-331 · 2026-11-11 补接):研判场点名的冒头线龙头 / 前排并入宇宙 —— 上面的预裁候选面是研判场
    #    点名**之前**那一班的(01:10 / 23:35),收工后这次重建若不直接并,冒头票要等下一夜才有包;读失败只少这一路
    try:
        from src.fetch.emergent_candidates import load_emergent_fronts

        with db_session() as _c3:
            _fronts, _why = load_emergent_fronts(_c3, court_d)
        _seen = set(extra)
        extra += [c for c in sorted(_fronts) if c not in _seen]
        if _fronts:
            logger.info(f"[{tag}] 冒头线龙头 / 前排并入宇宙 {len(_fronts)} 只 · {_why}")
    except Exception as e:  # noqa: BLE001
        logger.warning(f"[{tag}] 冒头线前排读取失败(只少这一路)· {type(e).__name__}: {e!s:.120}")
    return extra


def _persona_before_rebuild(
    court_d: date, codes: list[str], *, tag: str, with_universe: bool = True
) -> dict[str, Any]:
    """重建证据包前,对包里还没有**数据日**筹码画像的票补算(#1149 · 2026-11-09 · 失败不阻断重建 · 结果进回执).

    病:21:50 画像补算按「庭日 d」取宇宙、按 d 落标签;周日庭日 11-08 ≠ 数据日 11-06,而补算在周日 14:xx 停机补跑里就跑了
    (早于周锚轻会改关键票、早于当晚 shortlist)⇒ 11-08 23:35 / 00:04 两次重建的包 36 / 61 只(约 13%)筹码画像段降级,
    全是周锚轻会改的关键票与当晚 shortlist 新进的票。工作日同一个洞小一些:研判场当晚新进 key_stocks 的票。
    ⇒ 宇宙 = 证据包这次要建的整个面(`select_persona_universe` ∪ 并入的 `codes` ∪ 本庭日已落包行 · 与 `run_evidence_pack` 同一组源)·
    按数据日补(已有标签的票不重算 · 幂等)。`with_universe=False` ⇒ 只补 `codes`(新入围补建那一轮)。"""
    try:
        from src.fetch.chip_persona import run_chip_persona_supplement, select_persona_universe

        dd = _pack_data_date(court_d)
        pool: list[str] = []
        if with_universe:
            from src.fetch.evidence_pack import _prior_pack_codes

            with db_session() as c:
                pool = [str(u.get("code") or "") for u in select_persona_universe(c)]
                pool += _prior_pack_codes(c, court_d)
        res = run_chip_persona_supplement(court_d, data_date=dd, extra_codes=[*pool, *codes])
        out = {
            "data_date": dd.isoformat(),
            "universe_n": res.get("universe_n"),
            "scored_n": res.get("scored_n"),
        }
        logger.info(f"[{tag}] {court_d} 重建前按数据日补算筹码画像 · {out}")
        return out
    except Exception as e:  # noqa: BLE001 · 补算挂了照建包(画像段如实降级 · 不静默)
        logger.warning(
            f"[{tag}] {court_d} 重建前画像补算失败(照建包 · 画像段降级)· {type(e).__name__}: {e!s:.150}"
        )
        return {"error": f"{type(e).__name__}: {e!s:.150}"}


@scheduled_job(
    trigger="cron",
    operation="evidence_pack_pre_mr_rebuild",
    trading_day_only=False,  # 开庭夜(周日 / 长假最后一夜也开)· 函数内按庭日判
    hour=23,
    minute=35,
    day_of_week="*",
)
def job_evidence_pack_pre_mr_rebuild() -> dict[str, Any]:
    """23:35 · 研判场开工(00:01)前重建 → 重渲 → 预裁 → 再重渲一次证据包(开庭夜 · 研判场未收工时).

    🔴 2026-10-18(旧设计残留审计 A-1):研判场原 20:30 开工,所以 20:15 那班重渲是它读的最后一版;
    DEC-269 起研判场 00:01 开工,而 21:10 ~ 22:55 的晚到重算(21:15 `main_driver_daily_late` · 21:40 / 21:50 筹码 /
    画像补算 · 22:00 博弈表 · 22:05 一致看多 · 22:55 业绩预告补源)只进研判场收工后那次重建 ⇒ **庭看得到、研判场看不到**。
    实证:10-16 主驱动行 394 行(周五 20:05 板块行为 0 时算的)· 10-15 是 N 行 ⇒ 10-18 夜研判场读残缺版、庭读 21:15 重算版。
    23:35 = 22:55 之后、00:01 之前(建包 p90 约 74 秒);23:58 催化事实仍只进收工后那次重建(到庭)。
    研判场已收工(早上 `Run now` 等)⇒ 不跑,交 `evidence_pack_refresh`。
    """
    d = court_day()
    if not _is_council_night(d):
        return {"status": "skip", "why": f"非开庭夜(庭日 {d} 次一日历日非交易日 · DEC-239 D11)"}
    done, why = _mr_status_done(d)
    if done:
        return {"status": "skip", "why": f"研判场已收工 · 交 evidence_pack_refresh · {why}"}
    from src.fetch.evidence_pack import run_evidence_pack
    from src.fetch.evidence_pack_render import render_pack_file

    extra = _rebuild_extra_codes(d, tag="evidence_pack_pre_mr_rebuild")
    persona = _persona_before_rebuild(d, extra, tag="evidence_pack_pre_mr_rebuild")
    try:
        rebuild = dict(run_evidence_pack(d, extra_codes=extra) or {})
    except Exception as e:  # noqa: BLE001 · 重建失败照旧重渲(晚到重算的表已落库,渲染照样读得到一部分)
        rebuild = {"status": "failed", "error": f"{type(e).__name__}: {e!s:.200}"}
        logger.error(f"[evidence_pack_pre_mr_rebuild] {d} 重建失败(仍重渲)· {rebuild['error']}")
    res = render_pack_file(d)
    late = [c for c in ((res or {}).get("missing_codes") or []) if c not in set(extra)]
    if late and rebuild.get("status") != "failed":
        logger.info(
            f"[evidence_pack_pre_mr_rebuild] {d} 渲染时新入围 {len(late)} 只无包 {late[:10]} ⇒ 并入再建"
        )
        try:
            extra = extra + late
            _persona_before_rebuild(
                d, late, tag="evidence_pack_pre_mr_rebuild", with_universe=False
            )
            rebuild = dict(run_evidence_pack(d, extra_codes=extra) or {})
            res = render_pack_file(d)
        except Exception as e:  # noqa: BLE001 · 补建失败不阻断(包已在 · 研判场收工后的重建还会再补)
            logger.error(
                f"[evidence_pack_pre_mr_rebuild] {d} 新入围补建失败 · {type(e).__name__}: {e!s:.200}"
            )
    # 研判场照抄「机械预裁榜」的离点火位 / qualified 列(spec §2 ③)⇒ 预裁也要吃到晚到重算再重渲一次;
    # 与 refresh 同序(重建 → 重渲 → 预裁 → 再重渲)· 失败不阻断(包已重渲 · 预裁页仍是 21:10 那班)。
    prerank: dict[str, Any] = {}
    try:
        from src.fetch.court_prerank import run_court_prerank

        pr = run_court_prerank(d)
        prerank = {"status": pr.get("status"), "rows_n": pr.get("rows_n")}
        res = render_pack_file(d)
    except Exception as e:  # noqa: BLE001
        prerank = {"status": "failed", "error": f"{type(e).__name__}: {e!s:.200}"}
        logger.error(f"[evidence_pack_pre_mr_rebuild] {d} 预裁失败(包已重渲)· {prerank['error']}")
    out = {
        "trade_date": str(d),
        "prerank_status": prerank.get("status"),
        "prerank_rows": prerank.get("rows_n"),
        "rebuild_status": rebuild.get("status"),
        "rebuild_written": rebuild.get("written"),
        "rebuild_total": rebuild.get("total"),
        "rebuild_error": rebuild.get("error"),
        "render_status": (res or {}).get("status") if isinstance(res, dict) else None,
        "extra_codes": len(extra),
        "persona_before_rebuild": persona,
        "late_f0_codes": late,
        "render_missing": len((res or {}).get("missing_codes") or [])
        if isinstance(res, dict)
        else None,
    }
    logger.info(f"[evidence_pack_pre_mr_rebuild] {d} 研判场开工前重建重渲 · {out}")
    if rebuild.get("error"):
        out["error"] = f"重建失败 · {rebuild['error']}"
    return out


def run_evidence_pack_refresh(now: Any | None = None) -> dict[str, Any]:
    """研判场收工后重渲一次 F0 几何 · 幂等(marker 存在即跳过)· 纯机械零判断."""
    now = now or now_cn()
    court_d = court_day(now)
    out = _OUTPUTS_DIR / f"pack_refresh-{court_d.strftime('%Y%m%d')}.json"
    if out.exists():
        try:
            prev = json.loads(out.read_text(encoding="utf-8"))
            if prev.get("refreshed"):
                return {"status": "skip", "why": "already_refreshed", "trade_date": str(court_d)}
        except (OSError, json.JSONDecodeError):
            pass  # marker 坏了就当没有(重渲一次的代价 = 一次渲染)
    done, why = _mr_status_done(court_d)
    if not done:
        logger.info(f"[evidence_pack_refresh] 研判场未收工,不重渲 · {why}")
        return {"status": "waiting", "why": why, "trade_date": str(court_d)}

    chain_archive: dict[str, Any] = {}
    try:
        from src.fetch.chain_archive_job import run_chain_archive

        chain_archive = run_chain_archive("研判场收工 · 重建证据包前")
    except Exception as e:  # noqa: BLE001 · 归档是重建的前置优化,失败只记
        chain_archive = {"error": f"{type(e).__name__}: {e!s:.150}"}
        logger.warning(
            f"[evidence_pack_refresh] 链图归档失败(照旧读 KB 现值重建)· {chain_archive['error']}"
        )

    # 🔴 DEC-306(评审 M8):研判场裁过归属 ⇒ 先按裁定重建主线页(龙头 / 名单 / 名次 / 成员归属标签),
    #    下面的证据包重建与预裁重跑读到的就是裁过的那一页;重建失败不阻断(照旧按 20:02 那页 · 派发判断本来就现算归属)
    mainline_rebuild: dict[str, Any] = {}
    try:
        from src.fetch.market_mainline_daily import rebuild_after_rulings

        mainline_rebuild = rebuild_after_rulings(court_d)
        logger.info(
            f"[evidence_pack_refresh] 主线页按归属裁定重建 · {mainline_rebuild.get('status')}"
        )
    except Exception as e:  # noqa: BLE001
        mainline_rebuild = {"error": f"{type(e).__name__}: {e!s:.150}"}
        logger.warning(
            f"[evidence_pack_refresh] 主线页按裁定重建失败(照旧读 20:02 那页)· {mainline_rebuild['error']}"
        )

    from src.fetch.evidence_pack import run_evidence_pack
    from src.fetch.evidence_pack_render import render_pack_file

    rebuild: dict[str, Any] = {}
    persona: dict[str, Any] = {}
    try:
        # 🔴 PLAN 1.17(DEC-210 · L1 F-06)· 第二遍宇宙 = `select_persona_universe` ∪
        #    **当日 shortlist_daily**。原来只跑前者,而它有 200 硬顶 ⇒ DEC-208 ②
        #    「重建补新票」在结构上补不进来:08-31 实测第二遍只多产 **1 包**,
        #    而当晚 F0 277 行里 156 行 `📄缺`,主体是点火席 157 行。
        #    shortlist 里的票是**今晚真的会上庭桌**的行 —— 让排队规则把它们挡在包外,
        #    等于让庭看一行没有任何数字的票。
        _extra = _rebuild_extra_codes(court_d, tag="evidence_pack_refresh")
        # 🔴 #1149:研判场新进的关键票 / 当晚 shortlist 新进的票先按数据日补算筹码画像,再建包
        persona = _persona_before_rebuild(court_d, _extra, tag="evidence_pack_refresh")
        rebuild = dict(run_evidence_pack(court_d, extra_codes=_extra) or {})
        rebuild["shortlist_merged"] = len(_extra)
        logger.info(
            f"[evidence_pack_refresh] {court_d} 按研判场结论重建证据包 · "
            f"status={rebuild.get('status')} written={rebuild.get('written')}"
            f"/{rebuild.get('total')} shortlist_merged={len(_extra)}"
        )
    except Exception as e:  # noqa: BLE001 · 重建失败不阻断重渲
        rebuild = {"status": "failed", "error": f"{type(e).__name__}: {e!s:.200}"}
        logger.error(
            f"[evidence_pack_refresh] {court_d} 证据包重建失败(**仍会重渲旧包**)· "
            f"新 key_stocks 本晚将以 `📄缺` 形态上桌(DEC-208 ① fail-safe 生效)· "
            f"{type(e).__name__}: {e!s:.200}"
        )

    res = render_pack_file(court_d)

    # 🔴 2026-09-29 · 研判场收工事件驱动的一班预裁(模块头第 4 条):定时班(20:10 / 21:10 · 10-18 起另有 23:35 开工前一班)追不上
    #    没有时间上限的研判场 ⇒ 在这里、重渲之后再跑一班(预裁的候选面读刚渲好的包 + 研判场刚标的快车道),
    #    再重渲一次让证据包「机械预裁榜」页带上研判场建议。预裁失败不阻断(包已重渲;研判场建议在庭后覆盖核里
    #    本来就是必答源),失败如实进回执。
    prerank: dict[str, Any] = {}
    try:
        from src.fetch.court_prerank import run_court_prerank

        pr = run_court_prerank(court_d)
        prerank = {
            "status": pr.get("status"),
            "rows_n": pr.get("rows_n"),
            "written": pr.get("written"),
            "suggest_ft": (pr.get("sources") or {}).get("suggest_ft"),
        }
        res = render_pack_file(court_d)
        logger.info(
            f"[evidence_pack_refresh] {court_d} 研判场收工后预裁一班 · rows={prerank['rows_n']} "
            f"· 研判场建议并入 {prerank['suggest_ft']} 只 · 预裁页已重渲"
        )
    except Exception as e:  # noqa: BLE001 · 预裁失败不阻断重渲结果(如实进回执)
        prerank = {"status": "failed", "error": f"{type(e).__name__}: {e!s:.200}"}
        logger.error(
            f"[evidence_pack_refresh] {court_d} 研判场收工后预裁失败(证据包已重渲 · 预裁页仍是上一班)· "
            f"{type(e).__name__}: {e!s:.200}"
        )

    payload = {
        "refreshed": res.get("status") != "absent",
        "render_status": res.get("status"),
        # 🔴 PLAN 1.17:回执读 `written/total/render_failed` —— 原来读的是
        #    `status`/`packs` 两个 `run_evidence_pack` **从来不返**的键 ⇒ `rebuild_status`
        #    恒 null,而「回执里 null」长得跟「重建没跑」一模一样(它其实每晚都在跑)。
        "chain_archive_archived": chain_archive.get("archived_keys"),
        "chain_archive_error": chain_archive.get("error"),
        "rebuild_status": rebuild.get("status"),
        "rebuild_written": rebuild.get("written"),
        "rebuild_total": rebuild.get("total"),
        "rebuild_render_failed": rebuild.get("render_failed"),
        "rebuild_shortlist_merged": rebuild.get("shortlist_merged"),
        "rebuild_error": rebuild.get("error"),
        "persona_before_rebuild": persona,
        "prerank_status": prerank.get("status"),
        "prerank_rows": prerank.get("rows_n"),
        "prerank_suggest_ft": prerank.get("suggest_ft"),
        "prerank_error": prerank.get("error"),
        "mr_status_line": why,
        "refreshed_at": now.isoformat(),
        "trade_date": str(court_d),
    }
    _OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    logger.info(
        f"[evidence_pack_refresh] {court_d} F0 几何已按研判场结论重渲 · "
        f"render={res.get('status')} · {why}"
    )
    return payload


@scheduled_job(
    trigger="cron",
    operation="evidence_pack_refresh",
    # 🔴 与 memo_batch_trigger 同款:庭日在函数内自判,不能用 today 闸
    #    (周五晚的研判场跨到周六凌晨 · 且 v6 起周日照常开庭)
    trading_day_only=False,
    hour="22,23,0-17",
    minute="*/5",
)
def job_evidence_pack_refresh() -> dict[str, Any]:
    """22:00 起每 5 分钟轮询 `MR_STATUS: DONE` 到次日 17:55(庭日翻日前)→ 重建 + 重渲 + 预裁一班 + 再重渲(幂等 · 0-LLM).

    ⚠️ DEC-239 D11:非开庭夜(庭日次一日历日非交易日)一行 skip —— 研判场那晚不开,轮询 `MR_STATUS` 只会
    在 108 个 tick 上各写一行「未收工」。按 `court_day()` 判(本 job 跨午夜,`today_cn()` 在 00:00 后指向 D+1)。
    """
    d = court_day()
    if not _is_council_night(d):
        return {"status": "skip", "why": f"非开庭夜(庭日 {d} 次一日历日非交易日 · DEC-239 D11)"}
    return run_evidence_pack_refresh()
