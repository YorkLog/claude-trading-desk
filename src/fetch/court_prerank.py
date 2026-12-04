"""庭前 0-LLM 机械预裁 · 主线页全员一行式 verdict(DEC-239 D1 · DEC-243 · 2026-09-25)

## 病(AUDIT-2026-09-25 §2.3 / §9 ①)

09-16 ~ 09-23 主线页涨停成员 380 码日当夜被裁 17、强候选 357 被裁 2、龙头 181 被裁 8,其余**零 verdict 行**;
机会对账当年把它们叫「闸拦了」(`gate_blocked`),而没有任何闸拦过它们 —— 是上桌了没人裁。庭一晚裁不完 100~200 只,
而它没有任何机械面告诉它「先裁谁」—— 于是它裁自己看见的前几只,其余无声落地。
(DEC-338 起庭不再裁候选票;机会对账在视野里的漏票改按执行官那一栏归因 —— 被底线拦 / 看过并放过 / 在视野里没人答 · DEC-340。)

## 治法(用户2026-09-25 拍板 D1(略)· 不重议)

每个开庭夜(DEC-240 口径)对**候选面全员**(主线页 hit ∪ surge ∪ leader ∪ 研判场建议 fast_track ∪ 证据包「方向内点火榜」
∪ 「方向外机械点火簇」上桌成员)每票落一行 `decisions`:`source='mechanical'` · `action='observe'` · `task_id='court_prerank'` ·
`candidate_source='mechanical_prerank'` · 免五件套(它不是判断)· **不进胜率分母**(`decision_observations` 视图排除 · 0267)。
按机械读数排序(`prerank_key` · 纯函数 · 每项都印在 `update_log.prerank.readings`)。🔴 DEC-327 A-1(2026-11-05用户拍板(略)):
名次照算、照落 `update_log`,**只进读数**(周会名次桶检验排序有没有区分力);不再有「必裁 top-N」,证据包不印名次;
庭的必答面只剩 持仓 · 主线龙头留席(本模块 `seat_picks`)· 研判场最强票。

🔴 **红线 8**:本模块 0-LLM · 不写 `trade_plans` · 不武装任何腿 · 不产生新判断 —— 它只答「上桌了 · 机械读数是这些 · 排第几」;
LLM 的 verdict 覆盖同码机械行的语义(庭行是判断,机械行是名单)。守卫 `tests/unit/fetch/test_dec243_court_prerank.py`。

## 为什么直 INSERT 不经 MCP 五道闸

record-intraday server 的说明已明写本地 job 不经闸;闸门 12「stock_name 真核」是 MCP 层的 ⇒ 本模块自己从 `stocks.name` 抄名
落 `source_chain.stock_name`,不留空。幂等键 `court_prerank:<庭日>:<code>` ⇒ 同夜重跑(20:10 / 21:10 / 01:10)只刷新读数与名次。

## 排序键(D1.1 · 每项可为假 · 全部印在行上 · DEC-300 同批 2026-10-20用户拍板(略))

`(否决档, 派发档, 主线页角色档, D2 资格档, −昨停溢价, 簇名次, code)` 逐项升序:
- 否决档:红旗 hard flag / no_data ⇒ 9(排最后 · 印 `veto`)· 红旗表 stale / 缺行 ⇒ 8 · 干净 / advisory ⇒ 0;
- 派发档:机械段位 `distribute`(🔴 DEC-312 线状态派发确认 · 题材簇 / 原因词线默认拦 · 谓词 `no_new_buy`)⇒ 1,其余段位一律 0。
  🔴 **线待分流不进这一档**(全盘复盘收尾 A · 2026-12-04):DEC-300 A-3 当晚 22:0x 的实现订正曾把待分流并进来(理由「禁新买」——
  10-20 首夜前 18 名里 7 只待分流,当时写口硬拒买,必裁名额落在买不了的票上);DEC-341 / DEC-342 起待分流 = 必答读数、不拦,
  那道写口闸已删 ⇒ 订正的前提不在了,推翻的只是那半句:待分流的票照常排序、照进留席,依据句照印「线待分流…」(读数);
  **段位(`early_markup` / `unknown` / `accumulate` / 无簇读数)与距点火只印不排**:DEC-300 A-1 时前 N 名是必裁面(🪦 DEC-327 起名次只进读数),排序键里
  留「拉升早段在前」「距点火越近越前」就等于替庭先验决定「只买早的」—— 前者是 DEC-287 E-1 已退役的「拉升早段才是下注面」,
  后者是 DEC-298 已降为必答读数的点火钟。7 个庭夜(09-28 ~ 10-13)按存档键重排:前 18 名 T+5 超额 旧 均 −1.16 / 中 −4.03 ⇒
  新 均 +1.56 / 中 −2.03,换入 63 只 +1.55 vs 换出 63 只 −3.88(7 晚 5 晚变好 · 换入的多是分歧 / 高潮簇成员);
- 主线页角色档(`_ROLE_RANK`):龙头 0 · 二板 / 高位板 1 · 首板 / 涨停成员 2 · 强候选(未涨停)3 · 不在主线页(仅点火榜 / 簇上桌 / 研判场建议)4
  —— 「龙头」档 = **同波龙头**(DEC-257 方案 2 · top-12 同波簇的领涨票 · `market_mainline_daily.wave_leaders_of` · 写方记在
  `hit_codes[].wave_rank`);不是同波龙头的概念簇龙头按自己的板位退到二板 / 高位板 / 首板(派发 / 待分流看本线线状态 · 龙头断板只是读数 · DEC-312);当日行没有
  同波读数键 ⇒ 退回本行龙头(`leader_basis='concept'`);
- D2 资格档(`ignition.breakout_qualification` qualified 0 / unknown 1 / unqualified 2 · DEC-298 起 unqualified 只剩跌势两条:
  价 ≤ MA20 · pre5 < p10)· 昨停溢价高先 · 簇名次(主线页 rank)· code。
技术因子追高读数(`risk_penalty` · DEC-248)与距点火一样只印在机器依据行(DEC-289 P6:追高是平均结局,不替庭决定谁先裁)。
机械段位本身照旧算、照旧印(庭写口的簇级软棘轮基准 · 夜闸 / 派发判定);高潮龙头通道 `CLIMAX_LEADER_CHANNEL_OPEN` 关闭,
climax 龙头印 `unknown` + 🧯 过热五项(DEC-298 R-3)。

## 主线龙头留席(DEC-270 ④ · 2026-10-04用户拍板(略))

排好之后,`seat_picks` 选至多 `MAINLINE_LEADER_SEATS` 只必进 top-N:候选面最高板(≥3 板 · 至多 `SEAT_TOP_BOARD_MAX` 只)
先,再按同波名次取同波龙头(≤ `SEAT_WAVE_RANK_MAX`);否决 / 派发段不留。自然名次在 N 外的顶掉自然名次最靠后的几只。
每张留席行印「依据 · 自然名次 → 名次 · 龙头接力快读数」(`market_panorama` 20:01 · 快读数不是开关 · 证据见那个模块头)。
⚠️ 名次桶 `1~N` 从此混有被提上来的留席行 —— 判排序键对不对时按 `update_log.dec243_prerank.seat` 把它们分出来。

## 验收(能为假的数 · 周会念)

① 主线页当日 codes : 本 task 行 = 1:1(`receipt.face_n == rows_n`);② 🪦 top-N 裁完率(DEC-327 A-1 撤 · 改核留席 / 最强票裁完率
· `court_face_check`);③ `opportunity_audit` 每行 detail 照收 `prerank_rank`(窗内最好名次)—— **只作读数,没有目标值**
(庭不再裁候选票 · 机器不排名 `prerank.no_stage_prior` · DEC-340:原「上桌未裁里名次 ≤ N 的只数应为 0」是冲着庭必裁前 N 名定的);
④ `winrate_strata(population='mechanical_prerank', dim='prerank_rank_bucket')`
的 t5 按桶 —— 若 `1~N` 桶与 `>30` 桶 t5 无差,排序键就是错的(交接件 ③:回来定要不要换键,不自动改)。
"""

from __future__ import annotations

import argparse
import contextlib
import json
from datetime import date as date_type
from datetime import timedelta
from pathlib import Path
from typing import Any

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from src.core.logging import get_logger
from src.core.time_utils import court_day, is_council_night, now_cn
from src.core.veto_class import BASE_RATE_BACKGROUND_TAG
from src.db.decision_observations import MECHANICAL_SOURCE
from src.db.ignition import (
    board_limit_pct_from_code,
    breakout_qualification,
    dist_ignition_bucket,
    load_entry_contexts,
    pre5_bucket,
)
from src.db.pool import db_session
from src.db.redflag_gate import read_redflags_bulk, redflag_verdict
from src.fetch.direction_phase_leg_guard import (
    _SQL_MAINLINE_LATEST_TWO,
    _codes_of,
    compute_split_states,
    distribute_why_for,
)
from src.fetch.market_mainline_daily import (
    MEMBER_ONLY_KEY,
    load_wave_leaders,
    outside_concept_wave_leaders,
    row_wave_leader,
    wave_display_name,
    wave_leader_map,
)
from src.fetch.market_panorama import LEADER_FAST_KEYS, LEADER_MIN_BOARDS
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

_ROOT = Path(__file__).resolve().parents[2]
OUTPUTS_DIR = _ROOT / "var" / "outputs"
PACK_DIR = _ROOT / "var" / "evidence_pack"

COURT_RULE_TOP_N = 18
CLIMAX_LEADER_MAX_CLUSTER_RANK = 10
CLIMAX_LEADER_CHANNEL = "climax_leader"
CLIMAX_LEADER_CHANNEL_OPEN = False
CLIMAX_LEADER_SHADOW = "climax_leader_shadow"
#: DEC-272 ⑦ · 「过热五项」(数据日收盘可知 · 判据五件登记 `constant_registry` 键 `court_prerank.OVERHEAT_*`):
#:   封单 / 流通市值 > 1.5% · 换手 > 15% · 量比(当日量 ÷ 前 5 日均量)> 2.2 · 5 日涨幅 > 38% · 距 MA20(含当日)> 37%。
#:   切点 = 上面 577 笔的上三分位取整;同一批样本踩 0 / 1 / 2 / ≥3 项 t5 超额中位 +0.19 / −4.54 / −3.28 / −8.89(三年同号)。
OVERHEAT_FD_RATIO_PCT = 1.5
OVERHEAT_TURNOVER_PCT = 15.0
OVERHEAT_VOL_RATIO_5D = 2.2
OVERHEAT_PRE5_PCT = 38.0
OVERHEAT_MA20_DIST_PCT = 37.0
#: 印给庭的全市场结构基率(不是本系统的成绩 · DEC-272 ① 允许)—— 改切点必须同时重算这句
# rule:reading.base_rate_background_only(群体基率行首标背景 · DEC-316)
OVERHEAT_BASE_RATE_TEXT = (
    BASE_RATE_BACKGROUND_TAG
    + "全市场基率(2024-02~2026-09 · 主线前 10 簇 climax 同波龙头 n=577 · 次日开盘入场 t5 超额中位):"
    "过热五项踩 0 项 +0.19%(n151)· 1 项 −4.54%(n159)· 2 项 −3.28%(n96)· ≥3 项 −8.89%(n171);"
    "次日一字盘中开板按涨停价买 −9.24%(n116);情绪 / 簇读数 / 涨停原因分不开好坏"
)
MAINLINE_LEADER_SEATS = 4
#: 留席资格之一:同波龙头的同波名次 ≤ 此(主线前几波 · 同波读数缺时按概念簇名次)
SEAT_WAVE_RANK_MAX = 5
#: 留席里「最高板」最多占几席(并列最高板很多时给同波龙头留位置)
SEAT_TOP_BOARD_MAX = 2
TASK_ID = "court_prerank"
SOURCE = MECHANICAL_SOURCE
CANDIDATE_SOURCE = "mechanical_prerank"
AUDIT = "dec243_prerank"
#: 名次桶(strata 第 18 维 `prerank_rank_bucket` · 与 `COURT_RULE_TOP_N` 同源)
RANK_BUCKET_MID = 30

_VETO_RANK: dict[str, int] = {
    "": 0,
    "hard_flag": 9,
    "hard_no_data": 9,
    "data_stale": 8,
    "no_daily_data": 8,
    "no_rows_for_code": 8,
}
_D2_RANK: dict[str, int] = {"qualified": 0, "unknown": 1, "unqualified": 2}
#: 主线页角色档(DEC-243 §5 拍板 B · 2026-09-25)· 不在主线页 ⇒ 4
_ROLE_RANK: dict[str, int] = {
    "龙头": 0,
    "二板": 1,
    "高位板": 1,
    "首板": 2,
    "涨停成员": 2,
    "强候选": 3,
}
#: 主线页角色的优先序(同一 code 落在多簇时取名次最好的簇;同簇内角色按此序取一个)
_ROLE_ORDER: tuple[tuple[str, str], ...] = (
    ("leader", "龙头"),
    ("first_boards", "首板"),
    ("second_boards", "二板"),
    ("high_boards", "高位板"),
    ("hit_codes", "涨停成员"),
    ("surge_codes", "强候选"),
)

_SQL_DATA_DAY = "SELECT max(trade_date) AS d FROM market_mainline_daily WHERE trade_date <= %(d)s"
_SQL_NEXT_TRADING_DAY = (
    "SELECT min(trade_date) AS d FROM trade_calendar WHERE is_trading_day AND trade_date > %(d)s"
)
_SQL_FAST_TRACK = (
    "SELECT code FROM candidate_pool WHERE early_signals->>'fast_track_date' = ANY(%(days)s)"
)
_SQL_NAMES = "SELECT code, name FROM stocks WHERE code = ANY(%(codes)s)"
_SQL_UPSERT = f"""
INSERT INTO decisions (
    decision_date, stock_code, action_type, reasons, falsification,
    source, domain, task_id, candidate_source, decision_class, account_id,
    idempotency_key, update_log, source_chain
) VALUES (
    %(decision_date)s, %(code)s, 'observe', %(reasons)s, %(falsification)s,
    '{SOURCE}', 'stocks', '{TASK_ID}', '{CANDIDATE_SOURCE}', 'candidate_verdict', 'main',
    %(idem)s, %(update_log)s, %(source_chain)s
)
ON CONFLICT (idempotency_key) WHERE idempotency_key IS NOT NULL DO UPDATE SET
    decision_date = EXCLUDED.decision_date,
    reasons = EXCLUDED.reasons,
    update_log = EXCLUDED.update_log,
    source_chain = EXCLUDED.source_chain,
    voided_at = NULL, void_reason = NULL
RETURNING decision_id, (xmax = 0) AS inserted
"""
#: 🔴 upsert 清作废标记:前一班下桌、后一班又上桌的票(01:10 并进研判场快车道的最常见)复活 —— 机械行每班重算,不留人工作废语义

#: 同庭日后一班候选面里已没有的旧行 ⇒ 作废(下桌)· 读方(庭后必答 `court_face_check` /
#: 写口通道豁免 `record_decision._SQL_PRERANK_REF`)都只读 `voided_at IS NULL`
#: 🔴 2026-09-27 治本(DEC-254 施工中重建今夜预裁碰出 · DEC-243 上线起就在):同夜重跑候选面变小(21:10 164 只 → 22:06 140 只)时,
#:    前几班多出的 29 行带着旧名次留在本庭日行里 ⇒ 两套名次混排,「前 12 必裁」可能指到已经下桌的票
OFF_FACE_VOID_REASON = (
    "预裁下桌:同庭日后一班候选面里已没有它(DEC-243 幂等重跑 · 旧名次不许留在名次表)"
)
_SQL_VOID_OFF_FACE = f"""
UPDATE decisions SET voided_at = now(), void_reason = %(why)s
WHERE task_id = '{TASK_ID}' AND source = '{SOURCE}' AND voided_at IS NULL
  AND idempotency_key LIKE %(prefix)s AND NOT (stock_code = ANY(%(codes)s))
"""
_FALSIFICATION = (
    "机械预裁行(DEC-243 D1)· 不是判断:只答「上桌了 · 机械读数是这些 · 排第几」。"
    "名次只进读数(DEC-327 · 庭必答只剩持仓 / 主线龙头留席 / 研判场线级最强票 · DEC-330 B1),LLM 行覆盖同码机械行的语义;本行不进胜率分母、不武装腿、不进任何下注通道。"
)


# ────────────────────────────── 纯函数 ──────────────────────────────


def idem_key(court_d: date_type, code: str) -> str:
    return f"{TASK_ID}:{court_d.isoformat()}:{code}"


def rank_bucket(rank: int | None, top_n: int = COURT_RULE_TOP_N) -> str | None:
    """名次桶(strata 第 18 维)· `1~N` / `N+1~30` / `>30` · None ⇒ 不点亮."""
    if rank is None:
        return None
    r = int(rank)
    if r <= top_n:
        return f"1~{top_n}"
    if r <= RANK_BUCKET_MID:
        return f"{top_n + 1}~{RANK_BUCKET_MID}"
    return f">{RANK_BUCKET_MID}"


def face_from_mainline(
    rows: list[dict[str, Any]], homes: dict[str, Any] | None = None
) -> dict[str, dict[str, Any]]:
    """主线页当日行 ⇒ {code: 线读数}(纯函数)· 角色按 `_ROLE_ORDER` 取一个.

    `rows` = 当日行(已按 rank)· 每项带 hit_codes(`[{code,name,boards,wave_rank?,wave_key?}]`)/ first / second / high /
    surge_codes / leader_code …
    🔴 DEC-257 方案 2(2026-09-29用户拍板(略)· 派发 DEC-307 起按题材行判):角色「龙头」= **同波龙头**(top-12 同波簇的
    领涨票);不是同波龙头的本行龙头按自己的板位退到 二板 / 高位板 / 首板;当日行没有任何同波读数键 ⇒ 退回概念龙头(旧口径)。
    🔴 DEC-306(2026-10-26 · 一票一源):`homes`(`home_line.load_homes` · 全系统同一份)给了 ⇒
    ① 每只票挂在**自己那条线**上(本行列出、且归本行的票);② 列在别行、而归属线没列它的票(按原因 / 主驱动归来的)⇒ 角色按它
    所在的第一行取,读数挂归属线的(`listed_in` 记它挂名在哪行);③ 无线的票 ⇒ 照样上候选面,**不带任何线的读数**(`no_line` ·
    段位不从挂名簇取)。`homes` 缺 ⇒ 按名次挂第一条含它的簇(旧行为 · 只给单测)。
    """
    wave = wave_leader_map(rows)
    order = _ROLE_ORDER if wave is None else tuple(x for x in _ROLE_ORDER if x[0] != "leader")
    out: dict[str, dict[str, Any]] = {}
    srows = sorted(rows, key=lambda x: int(x.get("rank") or 999))
    if homes is None:
        for r in srows:
            _face_row(r, out, wave, order, None)
        return out
    by_key = {str(r.get("cluster_key") or ""): r for r in srows}
    for r in srows:
        ck = str(r.get("cluster_key") or "")
        _face_row(
            r,
            out,
            wave,
            order,
            {c for c, h in homes.items() if h.cluster_key == ck},
            homes_mode=True,
        )
    for r in srows:
        _face_row(r, out, wave, order, None, homes_mode=True, homes=homes, by_key=by_key)
    return out


PHASE_OVERRIDE_SOURCE = "mainline_review"
#: `apply_phase_overrides` 往主线行上加的派生键(不是 SQL 列 · 主线 SQL 守卫按此扣除并反核只有它产这两键)
OVERRIDE_DERIVED_KEYS: tuple[str, ...] = ("phase_reading_machine", "phase_override")
_SQL_PHASE_OVERRIDES = """
SELECT DISTINCT ON (cluster_id) cluster_id, machine_phase, override_phase, new_readings, basis, created_at
  FROM cluster_phase_override
 WHERE trade_date = %(d)s AND source_task = %(src)s
 ORDER BY cluster_id, created_at DESC
"""


def apply_phase_overrides(
    rows: list[dict[str, Any]], overrides: dict[int, dict[str, Any]], data_day: date_type
) -> list[dict[str, Any]]:
    """把研判场的簇相位改写套到数据日主线行上(纯函数 · DEC-277 ②)· 返新列表(不改入参).

    🔴 为什么:10-08 研判场把固态电池簇从 diverge 改判 ferment(带页上没有的新增读数),预裁仍按机器读数
    把它的票排到 118~146 名 —— DEC-239 D4 4.3 当时定「改写只登记、不改判据」,研判场要捞的票只能靠逐只
    「建议进庭」。改后:**数据日**行 `phase_reading` = 改写相位(机器读数留在 `phase_reading_machine`),
    庭写口的簇级软棘轮基准(预裁行 `machine_phase`)读改写后的相位;页面并排印机器读数。排序键自 DEC-300 同批
    (2026-10-20)起只分「派发 / 其余」⇒ 改写相位不再挪名次(当年把改判 ferment 的簇排到 118~146 名的那条路径已不存在)。
    ⚠️ 只改相位一格:派发判据(DEC-312 线状态)不读相位 ⇒ 夜闸降腿 / 盘中撤腿照旧只认线状态。
    改写相位 = 现机器读数(主线表重算后两者一致)⇒ 不标改写。前一日行不动(派发判据要读它的龙头)。
    """
    if not overrides:
        return rows
    out: list[dict[str, Any]] = []
    for r in rows:
        cid = r.get("cluster_id")
        ov = (
            overrides.get(int(cid)) if cid is not None and r.get("trade_date") == data_day else None
        )
        machine = str(r.get("phase_reading") or "")
        if not ov or str(ov.get("override_phase") or "") in ("", machine):
            out.append(r)
            continue
        out.append(
            {
                **r,
                "phase_reading": str(ov["override_phase"]),
                "phase_reading_machine": machine or None,
                "phase_override": {
                    "phase": str(ov["override_phase"]),
                    "machine_phase": machine or None,
                    "new_readings": list(ov.get("new_readings") or [])[:3],
                    "source": PHASE_OVERRIDE_SOURCE,
                },
            }
        )
    return out


def load_phase_overrides(conn: Any, data_day: date_type) -> dict[int, dict[str, Any]]:
    """数据日研判场改写(每簇取最新一条)· 读失败 ⇒ {}(预裁照机器读数跑 · 不阻断)."""
    try:
        return {
            int(r["cluster_id"]): r
            for r in _rows(
                conn, _SQL_PHASE_OVERRIDES, {"d": data_day, "src": PHASE_OVERRIDE_SOURCE}
            )
        }
    except Exception as e:  # noqa: BLE001
        logger.warning(
            f"court_prerank · 簇相位改写读取失败(按机器读数)· {type(e).__name__}: {e!s:.100}"
        )
        return {}


def _face_row(
    r: dict[str, Any],
    out: dict[str, dict[str, Any]],
    wave: dict[str, Any] | None,
    order: tuple[tuple[str, str], ...],
    only: set[str] | None,
    *,
    homes_mode: bool = False,
    homes: dict[str, Any] | None = None,
    by_key: dict[str, dict[str, Any]] | None = None,
) -> None:
    """一个簇行把它的成员挂进 `out`(已挂的不覆盖 · `only` 给了 ⇒ 只挂这些码)· `face_from_mainline` 的循环体.

    `homes_mode`(DEC-306)⇒ 不看 `member_only`(归属已由 `only` / `homes` 定);`homes` + `by_key` 给了(第二遍)⇒
    读数挂这只票的**归属线**那一行,无线 ⇒ 线读数全空 + `no_line`(角色仍按本行取)。"""
    boards_of: dict[str, int | None] = {}
    # 🔴 DEC-287 M-1(W1-F F.1)· 旧行:`hit_codes[].member_only` = 这只票是别簇的龙头 ⇒ 本行不挂它;
    #    DEC-306 起该键表示「不归本线」,归属模式下由 `only` / `homes` 决定,不再读它
    member_only: set[str] = set()
    for e in r.get("hit_codes") or []:
        if isinstance(e, dict) and e.get("code"):
            boards_of[str(e["code"])] = int(e["boards"]) if e.get("boards") is not None else None
            if e.get(MEMBER_ONLY_KEY) and not homes_mode:
                member_only.add(str(e["code"]))
    concept_leader = str(r.get("leader_code") or "")
    members: dict[str, str] = {}
    if wave is not None:
        for c in sorted(_codes_of(r.get("hit_codes"))):
            if c in wave and c not in member_only:
                members[c] = "龙头"
    for key, label in order:
        codes = {concept_leader} if key == "leader" else _codes_of(r.get(key))
        for c in sorted(codes):
            if c and c not in members and c not in member_only:
                members[c] = label
    for code, role in members.items():
        if code in out or (only is not None and code not in only):
            continue
        boards = boards_of.get(code, 0 if role == "强候选" else None)
        if homes is not None:
            h = homes.get(code)
            hr = (by_key or {}).get(h.cluster_key) if h is not None and h.cluster_key else None
            if hr is None:
                out[code] = _no_line_fields(
                    code, role, boards, wave, h, str(r.get("cluster_name") or "")
                )
                continue
            if hr is not r:  # 归属线那一行没列它(按原因 / 主驱动归来的)⇒ 本行的角色、归属线的读数
                out[code] = _cluster_fields(hr, wave, code, role, boards)
                out[code]["listed_in"] = str(r.get("cluster_name") or "")
                continue
        out[code] = _cluster_fields(r, wave, code, role, boards)


def _cluster_fields(
    r: dict[str, Any], wave: dict[str, Any] | None, code: str, role: str, boards: int | None
) -> dict[str, Any]:
    """一只票挂在线 `r` 上的读数字典(纯函数 · `_face_row` 两条路共用)."""
    concept_leader = str(r.get("leader_code") or "")
    cw = row_wave_leader(r)[1] if wave is not None else None
    w = wave.get(code) if wave is not None else None
    return {
        "cluster_rank": int(r.get("rank") or 999),
        "cluster_id": (int(r["cluster_id"]) if r.get("cluster_id") is not None else None),
        "cluster_key": str(r.get("cluster_key") or ""),
        "cluster_name": str(r.get("cluster_name") or ""),
        "phase_reading": str(r.get("phase_reading") or "") or None,
        # DEC-277 ② · 研判场改写时并排留机器读数(页面两个都印 · 记分按两者分开念)
        "phase_reading_machine": r.get("phase_reading_machine"),
        "phase_override": r.get("phase_override"),
        "premium_yesterday": _f(r.get("premium_yesterday")),
        # DEC-272 ② · 溢价的样本数 / 全市场基线 / 显著性一起摆(单看溢价会把 1~3 只票的噪声当派发)
        "premium_n": _i(r.get("premium_n")),
        "market_premium": _f(r.get("market_premium")),
        "premium_negative_sig": r.get("premium_negative_sig"),
        "blowup_rate": _f(r.get("blowup_rate")),
        "streak_days": _i(r.get("streak_days")),
        "days_in_window": _i(r.get("days_in_window")),
        "peak_up_in_window": _i(r.get("peak_up_in_window")),
        "n_up": _i(r.get("n_up")),
        "leader_code": str(r.get("leader_code") or "") or None,
        "leader_boards": _i(r.get("leader_boards")),
        "role": role,
        "boards": boards,
        "leader_basis": "concept" if wave is None else "wave",
        "concept_leader": bool(concept_leader) and code == concept_leader,
        "wave_leader": w is not None,
        "wave_rank": w["wave_rank"] if w else None,
        "wave_key": w["wave_key"] if w else None,
        "cluster_wave_leader": cw["code"] if cw else None,
        "cluster_wave_leader_boards": cw["boards"] if cw else None,
        "cluster_wave_leader_rank": cw["wave_rank"] if cw else None,
        # 本票 = 这条线**自己的**同波龙头(线内同波名次最前的那只)· 高潮龙头通道只认它(见 `prerank_channel`)
        "is_cluster_wave_leader": cw is not None and str(cw["code"]) == code,
    }


def _no_line_fields(
    code: str, role: str, boards: int | None, wave: dict[str, Any] | None, home: Any, listed_in: str
) -> dict[str, Any]:
    """无线的票(DEC-306):照样上候选面,线读数全空 —— 段位不从挂名的簇取(`machine_phase_hint` 认 `no_line`)."""
    w = wave.get(code) if wave is not None else None
    return {
        "no_line": True,
        "home_text": home.text() if home is not None else "无线",
        "listed_in": listed_in,
        "cluster_rank": 999,
        "cluster_id": None,
        "cluster_key": None,
        "cluster_name": None,
        "phase_reading": None,
        "phase_reading_machine": None,
        "phase_override": None,
        "n_up": None,
        "leader_code": None,
        "leader_boards": None,
        "role": role,
        "boards": boards,
        "leader_basis": "concept" if wave is None else "wave",
        "concept_leader": False,
        "wave_leader": w is not None,
        "wave_rank": w["wave_rank"] if w else None,
        "wave_key": w["wave_key"] if w else None,
        "cluster_wave_leader": None,
        "cluster_wave_leader_boards": None,
        "cluster_wave_leader_rank": None,
        "is_cluster_wave_leader": False,
    }


FACE_SOURCE_WAVE_OUTSIDE = "mainline_wave"
FACE_SOURCE_OFFPAGE_HIGH = "mainline_offpage_high"
#: 簇外高标板数门槛(≥3 连板)· 与证据包 `evidence_pack_render.OFFPAGE_HIGH_BOARD_MIN` 同值(单测钉两处相等)
OFFPAGE_HIGH_BOARD_MIN = 3
_SQL_OFFPAGE_HIGH = (
    "SELECT code, stock_name, limit_times, first_time, open_times FROM limit_list_daily "
    "WHERE trade_date = %(d)s AND limit_status = 'U' AND limit_times >= %(n)s "
    "ORDER BY limit_times DESC, first_time"
)


def outside_high_cluster(r: dict[str, Any]) -> dict[str, Any]:
    """簇外高标 ⇒ 候选面「簇归属读数」一格(纯函数 · DEC-276).

    角色 = 高位板(主线页角色档 1 · 与二板 / 高位板同档);**没有簇读数** ⇒ 段位 / 派发 / 通道都不适用
    (`machine_phase_hint` 给 unknown「不定段」· `dist_by_key` 查不到);`boards` 填当日连板数 ⇒ 可占「最高板」留席。
    """
    boards = _i(r.get("limit_times"))
    return {
        "cluster_rank": None,
        "cluster_id": None,
        "cluster_key": "",
        "cluster_name": "簇外高标",
        "phase_reading": None,
        "premium_yesterday": None,
        "premium_n": None,
        "market_premium": None,
        "premium_negative_sig": None,
        "blowup_rate": None,
        "streak_days": None,
        "peak_up_in_window": None,
        "n_up": None,
        "leader_code": None,
        "leader_boards": None,
        "role": "高位板",
        "boards": boards,
        "leader_basis": "offpage",
        "concept_leader": False,
        "wave_leader": False,
        "wave_rank": None,
        "wave_key": None,
        "cluster_wave_leader": None,
        "cluster_wave_leader_boards": None,
        "cluster_wave_leader_rank": None,
        "is_cluster_wave_leader": False,
        "offpage_high": True,
        "first_time": r.get("first_time"),
        "open_times": _i(r.get("open_times")),
    }


def outside_wave_cluster(w: dict[str, Any]) -> dict[str, Any]:
    """不在主线页任何一行的同波龙头 ⇒ 候选面「簇归属读数」一格(纯函数 · 2026-09-29用户拍板(略)).

    角色 = 龙头(同波认的);**没有簇读数** ⇒ 段位 / 派发 / 高潮通道都不适用:`phase_reading` / `cluster_key` 留空
    (`machine_phase_hint` 返 None 不猜段 · `dist_by_key` 查不到 · `prerank_channel` 不成立),簇名印同波簇。
    """
    code = str(w.get("leader_code") or "")
    boards = _i(w.get("leader_boards"))
    rank = _i(w.get("rank"))
    return {
        "cluster_rank": None,
        "cluster_id": None,
        "cluster_key": "",
        "cluster_name": f"同波#{rank if rank is not None else '?'} {wave_display_name(w)}",
        "phase_reading": None,
        "premium_yesterday": None,
        "premium_n": None,
        "market_premium": None,
        "premium_negative_sig": None,
        "blowup_rate": None,
        "streak_days": None,
        "peak_up_in_window": None,
        "n_up": _i(w.get("hit_n")),
        "leader_code": None,
        "leader_boards": None,
        "role": "龙头",
        "boards": boards,
        "leader_basis": "wave",
        "concept_leader": False,
        "wave_leader": True,
        "wave_rank": rank,
        "wave_key": w.get("wave_key"),
        "cluster_wave_leader": code,
        "cluster_wave_leader_boards": boards,
        "cluster_wave_leader_rank": rank,
        "is_cluster_wave_leader": True,
        "outside_concept": True,
        "wave_span": w.get("first_time_span"),
    }


def role_text(cl: dict[str, Any] | None) -> str:
    """本票角色一格(纯函数 · 预裁行 / 证据包预裁页共用)· 两种龙头都印,排序只认 `role`(DEC-257 方案 2).

    例:`龙头 2 板(同波#3 · 亦本行龙头)` / `二板 2 板(本行龙头 · 非同波龙头)` / `首板 1 板`。
    """
    if not cl:
        return "—"
    txt = f"{cl.get('role') or '—'}" + (f" {cl['boards']} 板" if cl.get("boards") else "")
    tags: list[str] = []
    if cl.get("leader_basis") == "wave":
        if cl.get("wave_leader"):
            tags.append(f"同波#{cl.get('wave_rank')}")
            if cl.get("outside_concept"):
                tags.append("不在主线页任何一行")
            if cl.get("concept_leader"):
                tags.append("亦本行龙头")
        elif cl.get("concept_leader"):
            tags.append("本行龙头 · 非同波龙头")
    elif cl.get("leader_basis") == "concept" and cl.get("role") == "龙头":
        tags.append("本行龙头 · 同波读数缺")
    elif cl.get("offpage_high"):
        tags.append("簇外高标 · 不在任何簇")
    return txt + (f"({' · '.join(tags)})" if tags else "")


def prerank_channel(cluster: dict[str, Any] | None, distribute_why: str | None) -> str | None:
    """本票落在哪条机械通道(DEC-253 P3 · 纯函数)· 目前只有高潮龙头通道 `CLIMAX_LEADER_CHANNEL`.

    判据全部能为假:簇未判派发(三判据 / ebb 都没命中)∧ 簇读数 climax ∧ 本票 = 龙头 ∧
    簇名次 ≤ `CLIMAX_LEADER_MAX_CLUSTER_RANK`(证据只在这群上测过)。任一缺读数 ⇒ None(不猜)。
    🔴 DEC-257 方案 2(2026-09-29用户拍板)· DEC-307:(略)= 本票所在的主线页行(DEC-307 起 = 本票归属的**题材行** ·
    `face_from_mainline` 的归属 · 名次 / climax / 派发都按这一行);「本票 = 龙头」= 本票是**这一行自己的同波龙头**(`is_cluster_wave_leader`:
    簇内同波名次最前的那只)。只「是某个同波簇的龙头」不够 —— 09-24 干跑:002238 天威视讯在「华」字辈 climax 簇里是
    3 板成员,自己领的是一个 2 家的「数据中心」同波簇;climax 读数属于「华」字辈,不属于它领的那一波,它不是那个簇的龙头。
    同波读数缺(`leader_basis` ≠ wave)⇒ 旧口径:本票在该概念簇的角色 = 龙头。
    """
    if distribute_why or not cluster:
        return None
    if cluster.get("leader_basis") == "wave":
        is_leader = bool(cluster.get("wave_leader")) and bool(cluster.get("is_cluster_wave_leader"))
    else:
        is_leader = cluster.get("role") == "龙头"
    if str(cluster.get("phase_reading") or "") != "climax" or not is_leader:
        return None
    rank = cluster.get("cluster_rank")
    if rank is None or int(rank) > CLIMAX_LEADER_MAX_CLUSTER_RANK:
        return None
    # DEC-272 ⑦:通道关 ⇒ 判据照算、只打影子标(周会照样记分 · 写口追高豁免只认 `CLIMAX_LEADER_CHANNEL` ⇒ 不豁免)
    return CLIMAX_LEADER_CHANNEL if CLIMAX_LEADER_CHANNEL_OPEN else CLIMAX_LEADER_SHADOW


#: DEC-262 C6 · 预裁行上的博弈读数子集(写口 / 候选面核 / C8 都读这几格 · 与 `stock_game_state_daily` 同名)
GAME_KEYS: tuple[str, ...] = (
    "trade_date",
    "buyer_20d",
    "seller_20d",
    "eff_turnover_pct",
    "eff_float_basis",
    "eff_turnover_pctile_60d",
    "px_vs_strong_cost_pct",
    "px_vs_chip_cost_pct",  # 0322 · 筹码均价与真强手分开印(用户2026-10-30)
    "retail_absorb_score",
    "retail_absorb_pctile_60d",
    "retail_absorb_delta",
    "margin_buy_share_pctile_60d",
    "overhead_chip_pct_5",
    "pullback_support",
    "pullback_support_kind",
    "distribute_sig",
    "accumulate_sig",
    "sig_basis",  # 2026-10-03 升级质量复核:✘ 旁印「成立 / 可算」条数(`game_state_lines.sig_text`)
    # DEC-263 E2(2026-10-03):C8 拥挤读数「卖方过度共识」与 Q3 读数从预裁子集读
    "sellside_stage",
    "sellside_cov_90d",
    "sellside_cov_30d_delta",
    "inst_attention_stage",
)


def game_basis_line(game: dict[str, Any] | None) -> str:
    """机械依据第三行(DEC-262 C6)· 博弈读数一句带数字 · 缺印 —(与前两行同款 · 单测钉)."""
    from src.fetch.game_state_lines import IDENTITY_ZH, sig_text

    if not game:
        return "博弈 —(当日无博弈行)"

    def _n(v: Any, fmt: str) -> str:
        try:
            return format(float(v), fmt) if v is not None else "—"
        except (TypeError, ValueError):
            return "—"

    basis = str(game.get("eff_float_basis") or "")
    mark = "" if basis == "top10_locked" else ("ᶠ" if basis.startswith("free_share") else "ᵒ")
    return (
        f"博弈 {IDENTITY_ZH.get(str(game.get('buyer_20d')), '?')}买/{IDENTITY_ZH.get(str(game.get('seller_20d')), '?')}卖 · "
        f"有效换手 {_n(game.get('eff_turnover_pct'), '.1f')}%{mark}(60 日分位 {_n(game.get('eff_turnover_pctile_60d'), '.2f')})· "
        f"强手 {_n(game.get('px_vs_strong_cost_pct'), '+.0f')}% · 筹码均价 {_n(game.get('px_vs_chip_cost_pct'), '+.0f')}% · "
        f"弱手 {_n(game.get('retail_absorb_score'), '.0f')}"
        f"(分位 {_n(game.get('retail_absorb_pctile_60d'), '.2f')} · Δ {_n(game.get('retail_absorb_delta'), '+.0f')})· "
        f"签名 派{sig_text(game, 'distribute')} 建{sig_text(game, 'accumulate')} · "
        f"压5 {_n(game.get('overhead_chip_pct_5'), '.0f')}% · 支撑 {_n(game.get('pullback_support'), '.2f')}({game.get('pullback_support_kind') or '—'})"
    )[:200]


def side_cluster_note(code: str, states: dict[str, Any], name_by_key: dict[str, str]) -> str | None:
    """挂名读数一句(纯函数 · DEC-306):本票挂名(不归属)的簇线待分流 / 派发确认 ⇒ 只印读数 · 不改段位."""
    from src.fetch.direction_phase_leg_guard import distribute_why_for

    notes = [
        f"挂名「{name_by_key.get(h[0], h[0])}」{h[1]}"
        for h in (
            distribute_why_for(code, states.get(k) or {})
            for k in ("distribute_side", "pending_side")
        )
        if h
    ]
    return f"ⓘ {' / '.join(notes)} —— 只印读数(DEC-306 只认归属线)" if notes else None


def machine_phase_hint(
    cluster: dict[str, Any] | None,
    distribute_why: str | None,
    *,
    split_pending_why: str | None = None,
    split_reclaim_why: str | None = None,
) -> tuple[str | None, str]:
    """机械段位默认行的「段」(D2.1)· 返 (phase | None, 依据一句).

    - 簇判派发(与 leg guard 同一把尺 · DEC-312 线状态连续两天 ≥2 类(第一天 = 线待分流))⇒ `distribute`;launch / ferment ⇒ `early_markup`;
      diverge / climax / ebb ⇒ `unknown`(ebb 自 DEC-274 起只印读数)
      (分歧日 / 高潮日不单独定段 · 「连板高位」是主升期形状不构成派发 · DEC-233);无簇读数 ⇒ None(不猜)。
    - 🔴 例外 = 高潮龙头通道(DEC-253 P3 · `prerank_channel`):主线前 `CLIMAX_LEADER_MAX_CLUSTER_RANK` 簇的 climax 龙头
      ⇒ `early_markup`;入场口径 = 次日竞价直入、开盘封涨停不追(扳机「一字板买不进」机械判);同簇成员仍 unknown
      (成员 · climax 次日开盘 t1 −1.14% / 31%)。launch / ferment 映射照旧(拍板不改 · 周会按(略)念)。
    - 它是**输入不是裁决**:LLM 只能在它之上加读数,或带 ≥1 条新增 D0 硬读数改判(`record_decision` 簇级软棘轮)。
    """
    if distribute_why:
        return "distribute", f"簇判派发({distribute_why})"
    # 🔴 DEC-312(2026-10-28):线状态 ≥2 类当天 = 线待分流(段 unknown · 必答读数不拦 · DEC-341 / DEC-342 · 次日看线状态确认);
    #    次日收回 = 再吸筹(early_markup · 战法 ③ 弱转强 · 庭 / 执行官仍须 ≥2 条读数)
    if split_pending_why:
        # 🔴 DEC-312:依据句已以「线待分流」开头(`line_state.PENDING_MARK`)· 不再套「断板待分流(…)」
        from src.fetch.line_state import PENDING_MARK

        w = str(split_pending_why)
        return "unknown", (w if w.startswith(PENDING_MARK) else f"{PENDING_MARK}({w})")
    if split_reclaim_why:
        return "early_markup", str(split_reclaim_why)
    if cluster and cluster.get("no_line"):
        return None, (
            f"{cluster.get('home_text') or '无线'} ⇒ 不从挂名的「{cluster.get('listed_in') or '?'}」取段(DEC-306 · 不猜段)"
        )
    if cluster and cluster.get("outside_concept"):
        return None, "同波龙头 · 不在主线页任何一行 ⇒ 无簇读数(不猜段)"
    if cluster and cluster.get("offpage_high"):
        return "unknown", (
            f"簇外高标 {cluster.get('boards') or '?'} 板 · 不在任何簇 ⇒ 无簇读数 · 不定段(DEC-276 · 只保证被裁到)"
        )
    if not cluster or not cluster.get("phase_reading"):
        return None, "无簇读数(不猜段)"
    ph = str(cluster["phase_reading"])
    if ph in ("launch", "ferment"):
        return "early_markup", f"簇读数 {ph}"
    if ph == "ebb":
        # 🔴 DEC-274(2026-10-08):退潮 ebb 降为读数(定义里要求的昨停溢价显著转负已不构成派发 · 机械派发只剩龙头断板)
        return "unknown", "簇读数 ebb(退潮 · 只印读数 · 不判派发 · DEC-274)"
    _ch = prerank_channel(cluster, distribute_why)
    if _ch == CLIMAX_LEADER_SHADOW:
        return (
            "unknown",
            f"簇读数 climax · 本票={'同波龙头' if cluster.get('leader_basis') == 'wave' else '龙头'}"
            # rule:reading.base_rate_background_only(群体基率标背景 · DEC-316)
            " · 高潮龙头 · 机器不替你定段(unknown)· DEC-298 起不再默认否决:读数照印、庭必答"
            f"({BASE_RATE_BACKGROUND_TAG}全体基率 t5 中位 −4.31% · 分年 2026 −0.1)· 过热五项读数见本页通道块",
        )
    if _ch == CLIMAX_LEADER_CHANNEL:
        return (
            "early_markup",
            f"簇读数 climax · 本票={'同波龙头' if cluster.get('leader_basis') == 'wave' else '龙头'}"
            f" · 高潮龙头通道(DEC-253 · 主线前 {CLIMAX_LEADER_MAX_CLUSTER_RANK} 簇)"
            " · 次日竞价直入 · 开盘封涨停不追",
        )
    return "unknown", f"簇读数 {ph} · 分歧 / 高潮日不单独定段"


# rule:line.to_stock_default
def line_source_tail(cl: dict[str, Any] | None, data_day: date_type | None) -> str:
    """线级默认段的来源尾巴(纯函数 · DEC-313 S-J):依据句写明来自哪条线、哪一天 —— 它是背景,庭用本票读数确认或推翻.

    🔴 只能**追加在句末**:依据句开头的「线待分流」(`line_state.PENDING_MARK`)是读数方认待分流的标记,放前缀就把它打坏。
    无簇读数(概念外龙头 / 簇外高标 / 无线)⇒ 空(那几种本来就不从线取段)。
    """
    if (
        not cl
        or cl.get("cluster_id") is None
        or cl.get("outside_concept")
        or cl.get("offpage_high")
        or cl.get("no_line")
    ):
        return ""
    day = f" @{data_day:%m-%d}" if data_day else ""
    return (
        f" · 线级默认(来源 #{cl['cluster_id']} {cl.get('cluster_name') or ''}{day}"
        " · 背景 · 庭以本票读数确认或推翻 · DEC-313)"
    )


def prior_wave_note(streak: Any, in_window: Any) -> str:
    """窗内点火天数多于本波连续天数 ⇒「非首波」一句(纯函数 · 只是读数 · 2026-10-14 监控会话).

    10-13 染料 #398 预裁行印「launch · 第 1 天」,而 15 日窗内已点火 4 天(09-28 起一波 · 价格龙头 301190 +133%)
    ⇒ 研判场照「第 1 天」写主攻 launch。相位判据不动,只让「第 1 天 ≠ 题材第 1 天」在行里看得见。
    """
    try:
        s, w = int(streak), int(in_window)
    except (TypeError, ValueError):
        return ""
    return f" · ⚠️ 非首波读数(窗内 {w} 天 ≥2 只涨停 · 原因可能不同)" if w > s >= 0 else ""


def premium_text(cl: dict[str, Any]) -> str:
    """昨停溢价一格(DEC-272 ②):溢价 · 样本数 · 全市场基线 · 是否显著转负 —— 缺印 —(纯函数)."""
    prem = cl.get("premium_yesterday")
    if prem is None:
        return "—"
    n = cl.get("premium_n")
    mkt = cl.get("market_premium")
    tail = f"n{n}" if n is not None else "n?"
    if mkt is not None:
        tail += f" · 全市场{mkt:+.1f}%"
    if cl.get("premium_negative_sig") is True:
        tail += " · 显著转负"
    elif prem < 0:
        tail += " · 未达显著(只印不判)"
    return f"{prem:+.1f}%({tail})"


def machine_basis_lines(reading: dict[str, Any]) -> list[str]:
    """机械默认行两条(D2.1 · 写进 `cycle_phase_basis` 前两条)· 每条一句带数字 · 缺印 —(不猜)."""
    cl = reading.get("cluster") or {}
    if cl.get("outside_concept"):
        l1 = (
            f"{cl.get('cluster_name') or '同波簇 ?'}({cl.get('n_up') if cl.get('n_up') is not None else '—'} 家"
            f" · 首封 {cl.get('wave_span') or '—'})· 不在主线页任何一行 ⇒ 无簇读数(段位 / 派发 / 高潮通道不适用)"
        )
        lead = "本行龙头 —(不在主线页任何一行)/ 同波龙头 = 本票"
        role = f"本票 {role_text(cl)}"
    elif cl.get("offpage_high"):
        ot = cl.get("open_times")
        l1 = (
            f"簇外高标 {cl.get('boards') or '?'} 板 · 首封 {cl.get('first_time') or '—'}"
            f" · 开板 {ot if ot is not None else '—'} 次 · 不在主线页任何簇 ⇒ 无簇读数(段位 / 派发判据不适用 · DEC-276)"
        )
        lead = "本行龙头 —(不在任何簇)"
        role = f"本票 {role_text(cl)}"
    elif cl:
        blow = cl.get("blowup_rate")
        l1 = (
            f"簇 {cl.get('cluster_name') or '?'}#{cl.get('cluster_id') if cl.get('cluster_id') is not None else '?'}"
            f" · 读数 {cl.get('phase_reading') or '—'}"
            + (
                f"(研判场改写 · 机器 {cl.get('phase_reading_machine') or '—'})"
                if cl.get("phase_override")
                else ""
            )
            + f" · 主线第 {cl.get('streak_days') if cl.get('streak_days') is not None else '—'} 天"
            f"(峰 {cl.get('peak_up_in_window') if cl.get('peak_up_in_window') is not None else '—'} 家)"
            + prior_wave_note(cl.get("streak_days"), cl.get("days_in_window"))
            + f" · 昨停溢价 {premium_text(cl)}"
            f" · 炸板率 {f'{blow * 100:.0f}%' if blow is not None else '—'} · 家数 {cl.get('n_up') if cl.get('n_up') is not None else '—'}"
        )
        lead = (
            f"本行龙头 {cl.get('leader_code')} {cl.get('leader_boards') if cl.get('leader_boards') is not None else '—'} 板"
            + (
                f" · {reading['distribute_why']}"
                if reading.get("distribute_why")
                else " 在位(未断板)"
            )
            if cl.get("leader_code")
            else "本行龙头 —"
        )
        if cl.get("leader_basis") == "wave":
            cw, cwb = cl.get("cluster_wave_leader"), cl.get("cluster_wave_leader_boards")
            lead += (
                f" / 同波龙头 {cw} {cwb if cwb is not None else '—'} 板"
                if cw
                else " / 同波龙头 —(本簇无)"
            )
        elif cl.get("leader_basis") == "concept":
            lead += " / 同波读数缺(按本行龙头)"
        role = f"本票 {role_text(cl)}"
    else:
        l1 = f"无簇读数(来源 {'+'.join(reading.get('face_sources') or []) or '—'} · 不在主线页)"
        lead = "龙头 —"
        role = "本票 —"
    dist = reading.get("dist_ignition_td")
    pre5 = reading.get("pre5_pct")
    # 2026-10-27 夜用户拍板:点火前安静期吸筹脚印只印读数(不进排序键 · 不是闸)· 紧跟距点火,免被 200 字截掉
    _pis = reading.get("pre_ign_fp")
    l2 = (
        f"{lead} · {role} · 距点火 {dist if dist is not None else '—'}td"
        + (f"(点火前吸筹脚印 {_pis})" if _pis else "")
        + f" · pre5 {f'{pre5:+.1f}%' if pre5 is not None else '—'}({reading.get('pre5_bucket') or '—'})"
        f" · D2 {reading.get('d2') or '—'}"
        f" · 追高读数 {reading.get('risk_penalty') if reading.get('risk_penalty') is not None else '—'}/3(只印 · DEC-289 P6)"
    )
    return [l1[:200], l2[:200]]


# rule:prerank.no_stage_prior
def no_new_buy(reading: dict[str, Any]) -> bool:
    """预裁排序 / 留席谓词(纯函数):只认机械段位派发(`distribute`)⇒ 排后、不占留席(DEC-270 ④「派发段不留」).

    🔴 全盘复盘收尾 A(2026-12-04):线待分流**不再**算进来 —— DEC-300 A-3 22:0x 实现订正那半句的前提(写口硬拒待分流买入)
    DEC-341 / DEC-342 已撤(待分流 = 必答读数、不拦 · 写口闸 `_gate_r3_split_pending_no_new_buy` 已删);待分流的票照排照留席,
    依据句的「线待分流」前缀(`line_state.PENDING_MARK`)只作读数。原先认待分流的两个前缀常量随之删(零读方)。
    """
    return reading.get("machine_phase") == "distribute"


# rule:phase.line_state
def apply_game_signature(
    reading: dict[str, Any], game: dict[str, Any] | None, phase_why: str
) -> None:
    """票级派发 / 建仓签名**只并排印、不改机械段位**(就地改 `reading` · 纯函数).

    🔴 DEC-314 A-2(2026-10-29用户(略)· 取代 DEC-262 C6「签名直接作段位依据」):
    机械段位只按本线线状态(DEC-312 · DEC-313 线 → 票默认段只是背景);签名(现价 vs 强手成本 · 卖方身份 · 弱手接盘 ·
    超大单 · 20 日涨幅)是票级卖出 / 拥挤读数,照印在依据里、可作推翻依据之一,**不定段**。
    修前:派发签名 true ⇒ 机械段位改 distribute ⇒ 排出必裁名额,庭照抄时写口 `_gate_distribute_signal` 还按「机器已判派发
    (线状态)」免查本线读数 —— 一组票级读数单独定了派发(规则时效审计 T1 #59 / C3)。
    """
    g = game or {}
    sigs = [
        label
        for key, label in (("distribute_sig", "派发"), ("accumulate_sig", "建仓"))
        if str(g.get(key)) == "true"
    ]
    if sigs:
        reading["machine_phase_why"] = (
            f"{phase_why} · 票级{' / '.join(sigs)}签名 true 并排(只作读数 · 不定段 · DEC-314 A-2)"
        )


# rule:prerank.no_stage_prior
def prerank_key(reading: dict[str, Any]) -> tuple[Any, ...]:
    """排序键(逐项升序 · 每项都印在行上 · 见模块头)· 纯函数 · 单测钉."""
    cl = reading.get("cluster") or {}
    prem = cl.get("premium_yesterday")
    role_rank = _ROLE_RANK.get(str(cl.get("role") or ""), 4) if cl else 4
    # 段位只分「派发 / 其余」(线待分流照排 · 收尾 A)、距点火不进键:两者都只印(模块头「排序键」· DEC-300 同批)
    return (
        _VETO_RANK.get(str(reading.get("veto") or ""), 9),
        1 if no_new_buy(reading) else 0,
        role_rank,
        _D2_RANK.get(str(reading.get("d2") or "unknown"), 1),
        -float(prem) if prem is not None else 0.0,
        int(cl.get("cluster_rank") or 999),
        str(reading.get("code") or ""),
    )


def _seat_wave_pos(cl: dict[str, Any]) -> tuple[int, str] | None:
    """同波龙头的名次与标签(纯函数)· 同波读数缺(leader_basis ≠ wave)⇒ 概念龙头按概念簇名次 · 不是龙头 ⇒ None."""
    if cl.get("leader_basis") == "wave":
        if cl.get("wave_leader") and cl.get("wave_rank") is not None:
            return int(cl["wave_rank"]), f"同波龙头 #{int(cl['wave_rank'])}"
        return None
    if cl.get("role") == "龙头" and cl.get("cluster_rank") is not None:
        return int(cl["cluster_rank"]), f"本行龙头(簇 #{int(cl['cluster_rank'])} · 同波读数缺)"
    return None


# rule:prerank.no_stage_prior
def seat_picks(
    ordered: list[dict[str, Any]], seats: int = MAINLINE_LEADER_SEATS
) -> list[tuple[dict[str, Any], str]]:
    """主线龙头留席人选(DEC-270 ④ · 纯函数)· 返 [(读数行, 依据)] 按优先序,至多 `seats` 个.

    资格:有簇读数 ∧ 未被红旗否决 ∧ 非派发段(`no_new_buy` · DEC-270 ④「派发段不留」· 线待分流照进留席 · 收尾 A 2026-12-04);且
    ① 候选面当日最高板(≥ `LEADER_MIN_BOARDS` · 并列按排序键取前 `SEAT_TOP_BOARD_MAX` 只)—— 先排;
    ② 同波龙头,同波名次 ≤ `SEAT_WAVE_RANK_MAX`(按同波名次)。`ordered` 须已按 `prerank_key` 排好。
    """
    if seats <= 0:
        return []
    elig = [r for r in ordered if r.get("cluster") and not r.get("veto") and not no_new_buy(r)]
    boards = [_i((r["cluster"] or {}).get("boards")) for r in elig]
    top = max((b for b in boards if b is not None), default=None)
    picks: list[tuple[dict[str, Any], str]] = []
    seen: set[str] = set()
    if top is not None and top >= LEADER_MIN_BOARDS:
        for r, b in zip(elig, boards, strict=True):
            if b == top and len(picks) < SEAT_TOP_BOARD_MAX:
                picks.append((r, f"最高板 {top} 板"))
                seen.add(str(r.get("code")))
    waves: list[tuple[int, int, dict[str, Any], str]] = []
    for i, r in enumerate(elig):
        if str(r.get("code")) in seen:
            continue
        wp = _seat_wave_pos(r["cluster"] or {})
        if wp is not None and wp[0] <= SEAT_WAVE_RANK_MAX:
            waves.append((wp[0], i, r, wp[1]))
    picks += [(r, label) for _, _, r, label in sorted(waves, key=lambda x: (x[0], x[1]))]
    return picks[:seats]


# rule:prerank.no_stage_prior
def assign_ranks(
    readings: list[dict[str, Any]],
    top_n: int = COURT_RULE_TOP_N,
    seats: int = MAINLINE_LEADER_SEATS,
) -> list[dict[str, Any]]:
    """按 `prerank_key` 排序并就地写 rank / key / in_top_n(否决行排最后 · 不进 top-N).

    DEC-270 ④ 主线龙头留席:`seat_picks` 选出的至多 `seats` 只必进 top-N;不在自然前 N 的顶掉自然名次最靠后的几只,
    top-N 内部仍按排序键排。每行印 `natural_rank`(没有留席时的名次)与 `seat`(依据 · 是否被提上来)。
    """
    natural = sorted(readings, key=prerank_key)
    nat_rank = {id(r): i for i, r in enumerate(natural, start=1)}
    picks = seat_picks(natural, min(seats, top_n))
    why = {id(r): w for r, w in picks}
    others = [r for r in natural if id(r) not in why]
    fill = max(top_n - len(why), 0)
    head = sorted([r for r, _ in picks] + others[:fill], key=prerank_key)
    ordered = head + others[fill:]
    for i, r in enumerate(ordered, start=1):
        r["rank"] = i
        r["n"] = len(ordered)
        r["key"] = list(prerank_key(r))
        r["in_top_n"] = i <= top_n and not r.get("veto")
        r["rank_bucket"] = rank_bucket(i, top_n)
        r["natural_rank"] = nat_rank[id(r)]
        r["seat"] = (
            {
                "basis": why[id(r)],
                "natural_rank": nat_rank[id(r)],
                "promoted": nat_rank[id(r)] > top_n,
            }
            if id(r) in why
            else None
        )
    return ordered


def _f(v: Any) -> float | None:
    try:
        return None if v is None else float(v)
    except (TypeError, ValueError):
        return None


def _i(v: Any) -> int | None:
    try:
        return None if v is None else int(v)
    except (TypeError, ValueError):
        return None


# ────────────────────────────── IO ──────────────────────────────


def _rows(conn: Any, sql: str, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, params or {})
        return [dict(r) for r in cur.fetchall()]


def load_tech_penalty(conn: Any, codes: list[str], data_day: date_type) -> dict[str, int]:
    """W7 · {code: 追高读数 0~3}(只印 · 不进排序 · DEC-289 P6 · `tushare_dimensions.SQL_TECH_PR` 同一把尺)· 表未建 / 读失败 ⇒ {}(行印 None 不猜)."""
    from src.fetch.tushare_dimensions import SQL_TECH_PR, tech_chase_hits

    if not codes:
        return {}
    try:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute("SELECT to_regclass('public.tech_factor_daily') AS t")
            r0 = cur.fetchone()
            if not r0 or not r0.get("t"):
                return {}
            cur.execute(SQL_TECH_PR, {"codes": codes, "d": data_day})
            rows = [dict(r) for r in cur.fetchall()]
    except Exception as e:  # noqa: BLE001 · 追高读数读失败不拖垮预裁(行印 None)
        logger.warning(
            f"court_prerank · 技术因子追高读数读取失败(按 None)· {type(e).__name__}: {e!s:.100}"
        )
        return {}
    out: dict[str, int] = {}
    for r in rows:
        h = tech_chase_hits(r)
        if h is not None:
            out[str(r["code"])] = h
    return out


_SQL_OVERHEAT_LIMIT = (
    "SELECT code, fd_amount, float_mv, turnover_ratio FROM limit_list_daily "
    "WHERE trade_date = %(d)s AND code = ANY(%(codes)s) AND limit_status = 'U'"
)
_SQL_OVERHEAT_QUOTES = """
SELECT code, trade_date, close, volume FROM (
    SELECT code, trade_date, close, volume,
           row_number() OVER (PARTITION BY code ORDER BY trade_date DESC) AS rn
    FROM daily_quotes_qfq
    WHERE code = ANY(%(codes)s) AND trade_date <= %(d)s AND trade_date >= %(d)s - 60
) x WHERE rn <= 20
ORDER BY code, trade_date
"""


def overheat_from(
    *,
    fd_amount: float | None,
    float_mv: float | None,
    turnover_pct: float | None,
    closes: list[float | None],
    volumes: list[float | None],
) -> dict[str, Any]:
    """过热五项(DEC-272 ⑦ · 纯函数 · 与 2026-10-07 回建同一口径):closes / volumes 为 qfq 逐交易日升序、末元素 = 数据日.

    两列等长(同一交易日一格);窗内任一格缺 ⇒ 用到它的那一项印 None(不拿更早的日子补位 —— 那会把窗口挪走)。

    封单比 = 封单额 ÷ 流通市值 ×100 · 换手 = 涨停表 turnover_ratio · 量比 = 当日量 ÷ 前 5 日均量 ·
    5 日涨幅 = 收盘 ÷ 5 个交易日前收盘 −1 · 距 MA20 = 收盘 ÷ 近 20 日(含当日)均收 −1。缺的项印 None、不计入踩中数。
    """
    v6 = [x for x in volumes[-6:] if x is not None]
    c6 = closes[-6:]
    c20 = [x for x in closes[-20:] if x is not None]
    c_first, c_last = (c6[0], c6[-1]) if len(c6) == 6 else (None, None)
    vals: dict[str, float | None] = {
        "fd_ratio_pct": (
            round(float(fd_amount) / float(float_mv) * 100, 2)
            if fd_amount is not None and float_mv
            else None
        ),
        "turnover_pct": None if turnover_pct is None else round(float(turnover_pct), 2),
        # 窗内任一格缺 ⇒ 过滤后不足 6 / 20 格 ⇒ None(不拿更早的日子补位)
        "vol_ratio_5d": (
            round(v6[-1] / (sum(v6[:-1]) / 5), 2)
            if len(v6) == 6 and len(volumes) >= 6 and sum(v6[:-1]) > 0
            else None
        ),
        "pre5_pct": (
            round((c_last / c_first - 1) * 100, 2) if c_last is not None and c_first else None
        ),
        "ma20_dist_pct": (
            round((c20[-1] / (sum(c20) / 20) - 1) * 100, 2)
            if len(c20) == 20 and closes[-1] is not None
            else None
        ),
    }
    lines = {
        "fd_ratio_pct": OVERHEAT_FD_RATIO_PCT,
        "turnover_pct": OVERHEAT_TURNOVER_PCT,
        "vol_ratio_5d": OVERHEAT_VOL_RATIO_5D,
        "pre5_pct": OVERHEAT_PRE5_PCT,
        "ma20_dist_pct": OVERHEAT_MA20_DIST_PCT,
    }
    hot = [k for k, line in lines.items() if vals[k] is not None and float(vals[k] or 0) > line]
    missing = [k for k, v in vals.items() if v is None]
    return {**vals, "hot": hot, "hot_n": len(hot), "missing": missing}


def load_overheat(conn: Any, codes: list[str], data_day: date_type) -> dict[str, dict[str, Any]]:
    """数据日每票过热五项(读失败 ⇒ {} · 只少一块读数,不挡预裁)."""
    if not codes:
        return {}
    try:
        lim = {
            str(r["code"]): r
            for r in _rows(conn, _SQL_OVERHEAT_LIMIT, {"codes": codes, "d": data_day})
        }
        series: dict[str, tuple[list[float | None], list[float | None]]] = {}
        for r in _rows(conn, _SQL_OVERHEAT_QUOTES, {"codes": codes, "d": data_day}):
            cs, vs = series.setdefault(str(r["code"]), ([], []))
            cs.append(_f(r.get("close")))  # 缺格照占位 · 不跳行(跳行会把窗口往前挪)
            vs.append(_f(r.get("volume")))
    except Exception as e:  # noqa: BLE001
        logger.warning(
            f"court_prerank · 过热五项读取失败(通道块印 —)· {type(e).__name__}: {e!s:.100}"
        )
        return {}
    out: dict[str, dict[str, Any]] = {}
    for code in codes:
        lr = lim.get(code) or {}
        cs, vs = series.get(code, ([], []))
        out[code] = overheat_from(
            fd_amount=_f(lr.get("fd_amount")),
            float_mv=_f(lr.get("float_mv")),
            turnover_pct=_f(lr.get("turnover_ratio")),
            closes=cs,
            volumes=vs,
        )
    return out


_OVERHEAT_LABEL = {
    "fd_ratio_pct": ("封单/流通", "%", OVERHEAT_FD_RATIO_PCT),
    "turnover_pct": ("换手", "%", OVERHEAT_TURNOVER_PCT),
    "vol_ratio_5d": ("量比", "", OVERHEAT_VOL_RATIO_5D),
    "pre5_pct": ("5 日", "%", OVERHEAT_PRE5_PCT),
    "ma20_dist_pct": ("距 MA20", "%", OVERHEAT_MA20_DIST_PCT),
}


def overheat_text(oh: dict[str, Any] | None) -> str:
    """一句话:踩中几项 + 五项读数(踩中的标 🔺)· 缺读数印 —."""
    if not oh:
        return "过热五项 —(读数缺)"
    parts = []
    for k, (label, unit, line) in _OVERHEAT_LABEL.items():
        v = oh.get(k)
        mark = "🔺" if k in (oh.get("hot") or []) else ""
        parts.append(f"{mark}{label} {v:g}{unit}(线 {line:g})" if v is not None else f"{label} —")
    miss = len(oh.get("missing") or [])
    return f"过热五项踩 {oh.get('hot_n', 0)} 项{f'(缺 {miss} 项)' if miss else ''}:" + " · ".join(
        parts
    )


# rule:face.candidate_surface
# rule:face.research_window
def load_face(conn: Any, court_d: date_type, *, pack_dir: Path = PACK_DIR) -> dict[str, Any]:
    """候选面全员 + 每源读到 / 读不到(与 `court_face_check` 同一套来源定义 · 读不到 ≠ 空).

    返 {data_day, rows(两日主线行), face:{code: {cluster?, face_sources}}, sources:{key: n|None}, why:{key: str}}。
    """
    dd = _rows(conn, _SQL_DATA_DAY, {"d": court_d})
    data_day: date_type | None = dd[0]["d"] if dd and dd[0].get("d") else None
    sources: dict[str, int | None] = {}
    why: dict[str, str] = {}
    face: dict[str, dict[str, Any]] = {}
    rows: list[dict[str, Any]] = []
    if data_day is None:
        why["mainline"] = "主线表无 ≤ 庭日的行"
        sources["mainline"] = None
    else:
        rows = _rows(conn, _SQL_MAINLINE_LATEST_TWO, {"today": data_day})
        # DEC-277 ② · 研判场簇相位改写进排序与机械段位默认(软棘轮基准)· 夜链 evidence_pack_refresh 研判场收工后重跑本预裁
        rows = apply_phase_overrides(rows, load_phase_overrides(conn, data_day), data_day)
        today_rows = [r for r in rows if r["trade_date"] == data_day]
        from src.fetch.home_line import load_homes, row_codes

        _univ: set[str] = set()
        for _r in today_rows:
            _univ |= row_codes(_r)
        homes = load_homes(conn, today_rows, _univ, data_day)
        for code, cl in face_from_mainline(today_rows, homes).items():
            face[code] = {"cluster": cl, "face_sources": ["mainline"]}
        try:
            with conn.transaction():
                wl = load_wave_leaders(conn, data_day)
            if wl is None:
                why["mainline_wave"] = (
                    "摘要行无同波龙头读数(簇外同波龙头这班未上桌 · 页上行内的照常按 hit_codes 认)"
                )
            else:
                outside = [
                    wv
                    for wv in outside_concept_wave_leaders(wl)
                    if str(wv["leader_code"]) not in face
                ]
                for wv in outside:
                    face[str(wv["leader_code"])] = {
                        "cluster": outside_wave_cluster(wv),
                        "face_sources": ["mainline", FACE_SOURCE_WAVE_OUTSIDE],
                    }
                why["mainline_wave"] = (
                    f"同波龙头 {len(wl)} 只 · 不在主线页任何一行而上桌 {len(outside)} 只"
                    + (f"({' '.join(str(wv['leader_code']) for wv in outside)})" if outside else "")
                )
        except Exception as e:  # noqa: BLE001 · 单源读失败只少这一格(如实报)
            why["mainline_wave"] = f"同波龙头读取失败 {type(e).__name__}: {e!s:.80}"
        # 🔴 DEC-276:簇外高标(≥3 连板 · 不在主线页任何簇 · 也不是簇外同波龙头)上桌 · 可占「最高板」留席
        try:
            with conn.transaction():
                hi = _rows(conn, _SQL_OFFPAGE_HIGH, {"d": data_day, "n": OFFPAGE_HIGH_BOARD_MIN})
            added = [r for r in hi if str(r["code"]) not in face]
            for r in added:
                face[str(r["code"])] = {
                    "cluster": outside_high_cluster(r),
                    "face_sources": ["mainline", FACE_SOURCE_OFFPAGE_HIGH],
                }
            why[FACE_SOURCE_OFFPAGE_HIGH] = (
                f"当日 ≥{OFFPAGE_HIGH_BOARD_MIN} 板 {len(hi)} 只 · 不在任何簇而上桌 {len(added)} 只"
                + (
                    f"({' '.join(f'{r["code"]}·{r.get("limit_times")}板' for r in added)})"
                    if added
                    else ""
                )
            )
        except Exception as e:  # noqa: BLE001 · 单源读失败只少这一格(如实报 · 读不到 ≠ 没有簇外高标)
            why[FACE_SOURCE_OFFPAGE_HIGH] = f"簇外高标读取失败 {type(e).__name__}: {e!s:.80}"
        sources["mainline"] = len(face)
        if data_day != court_d:
            why["mainline"] = f"数据日 {data_day}(庭日 {court_d} 非交易日 · 读最近一日主线页)"
    # 研判场建议:fast_track_date = 庭日次一交易日(court_face_check 同口径 · 23:00 槽标完后 01:10 那班才读得到)
    try:
        nxt = _rows(conn, _SQL_NEXT_TRADING_DAY, {"d": court_d})
        days = {(court_d + timedelta(days=1)).isoformat()}
        if nxt and isinstance(nxt[0].get("d"), date_type):
            days.add(nxt[0]["d"].isoformat())
        ft = {str(r["code"]) for r in _rows(conn, _SQL_FAST_TRACK, {"days": sorted(days)})}
        sources["suggest_ft"] = len(ft)
        why["suggest_ft"] = f"fast_track_date ∈ {{{', '.join(sorted(days))}}}"
        for c in ft:
            face.setdefault(c, {"cluster": None, "face_sources": []})["face_sources"].append(
                "suggest_ft"
            )
    except Exception as e:  # noqa: BLE001 · 单源读失败只少这一源(如实报)
        sources["suggest_ft"] = None
        why["suggest_ft"] = f"读取失败 {type(e).__name__}: {e!s:.80}"
    # 证据包两页(20:08 建包 · 20:10 首班能读到;读不到就如实标)
    from src.fetch.court_face_check import parse_board, parse_seats

    pack_p = pack_dir / f"evidence_pack-{court_d.strftime('%Y%m%d')}.md"
    pack_text: str | None = None
    if pack_p.is_file():
        try:
            pack_text = pack_p.read_text(encoding="utf-8", errors="replace")
        except OSError as e:
            why["pack"] = f"{pack_p.name} 读取失败 {type(e).__name__}"
    else:
        why["pack"] = f"{pack_p.name} 不存在(20:08 未建包 / 非本夜)"
    for key, parser in (("board", parse_board), ("seats", parse_seats)):
        if pack_text is None:
            sources[key] = None
            continue
        codes, w = parser(pack_text)
        if codes is None:
            sources[key] = None
            why[key] = w
            continue
        sources[key] = len(codes)
        if w:
            why[key] = w
        for c in codes:
            face.setdefault(c, {"cluster": None, "face_sources": []})["face_sources"].append(key)
    # 🔴 DEC-257 ① 候选面第七源「研究选票回踩窗」(🔴 DEC-314 A-1 改准入):本轮有点火、已过点火当日的研究选票都上桌
    #    (点火当日已在点火榜 · 距点火 / 离点火位只印读数)。庭**必答**(`court_face_check` 按本源在预裁行上的标记核)。
    #    读数日 = ≤ 庭日的最近交易日(周日夜 / 长假末夜读节前最后一个交易日 · 与主线页数据日同规)。
    try:
        from src.fetch.research_window import data_day_on_or_before, load_research_window

        win_day = data_day_on_or_before(conn, court_d)
        if win_day is None:
            sources["pullback_window"] = None
            why["pullback_window"] = "交易日历无 ≤ 庭日的交易日"
        else:
            with conn.transaction():
                win = load_research_window(conn, win_day)
            sources["pullback_window"] = len(win)
            why["pullback_window"] = f"读数日 {win_day}"
            for c in win:
                face.setdefault(c, {"cluster": None, "face_sources": []})["face_sources"].append(
                    "pullback_window"
                )
    except Exception as e:  # noqa: BLE001 · 单源读失败只少这一源(如实报 · 读不到 ≠ 空)
        sources["pullback_window"] = None
        why["pullback_window"] = f"读取失败 {type(e).__name__}: {e!s:.80}"
    from src.fetch.board_movers import FACE_SOURCE_BOARD_MOVERS, load_board_movers

    if data_day is None:
        sources[FACE_SOURCE_BOARD_MOVERS] = None
        why[FACE_SOURCE_BOARD_MOVERS] = "无数据日"
    else:
        try:
            with conn.transaction():
                movers = load_board_movers(conn, data_day)
            n_new = 0
            for m in movers:
                ent = face.setdefault(m["code"], {"cluster": None, "face_sources": []})
                ent["face_sources"].append(FACE_SOURCE_BOARD_MOVERS)
                ent["board_mover"] = m
                n_new += int(len(ent["face_sources"]) == 1)
            sources[FACE_SOURCE_BOARD_MOVERS] = len(movers)
            why[FACE_SOURCE_BOARD_MOVERS] = (
                f"读数日 {data_day} · 入选 {len(movers)} 只 · 其中新上桌 {n_new} 只"
            )
        except Exception as e:  # noqa: BLE001 · 单源读失败只少这一源(如实报 · 读不到 ≠ 空)
            sources[FACE_SOURCE_BOARD_MOVERS] = None
            why[FACE_SOURCE_BOARD_MOVERS] = f"读取失败 {type(e).__name__}: {e!s:.80}"
    # 🔴 整链 1.2 / 1.4(DEC-331 · 2026-11-11 补接):研判场点名的冒头线(终稿 `EMERGENT:` ∪ 冒头席裁定)的龙头 / 前排上桌 ——
    #    庭写 `emergent[].picks` 要有票级证据行,不能凭空写;许可面(必答的是「每条点名线写预案或写为什么不写」· 作战计划写口核)。
    #    时序:冒头候选 20:19 落表 · 研判场 00:1x 后点名 ⇒ 这一源在研判场收工后的 `evidence_pack_refresh` 那班才有票
    #    (同一班先把这批票并进证据包宇宙 `night_chain_jobs._rebuild_extra_codes`)· 之前各班读到 0 是对的。
    try:
        from src.fetch.emergent_candidates import FACE_SOURCE_EMERGENT, load_emergent_fronts

        with conn.transaction():
            em_fronts, em_why = load_emergent_fronts(conn, court_d)
        for code, line_key in em_fronts.items():
            ent = face.setdefault(code, {"cluster": None, "face_sources": []})
            if FACE_SOURCE_EMERGENT not in ent["face_sources"]:
                ent["face_sources"].append(FACE_SOURCE_EMERGENT)
            ent["emergent_line"] = line_key
        sources["emergent"] = len(em_fronts)
        why["emergent"] = em_why
    except Exception as e:  # noqa: BLE001 · 单源读失败只少这一源(如实报 · 读不到 ≠ 没有冒头线)
        sources["emergent"] = None
        why["emergent"] = f"读取失败 {type(e).__name__}: {e!s:.80}"
    return {"data_day": data_day, "rows": rows, "face": face, "sources": sources, "why": why}


# rule:bclass.ignition_distance_climax
# rule:redflag.hard_no_bet
def build_readings(
    conn: Any, data_day: date_type, rows: list[dict[str, Any]], face: dict[str, dict[str, Any]]
) -> list[dict[str, Any]]:
    """每票的机械读数(簇 / 派发 / 入场上下文 / D2 / 红旗 / 名字)· 缺的印 None 不猜."""
    codes = sorted(face)
    if not codes:
        return []
    # 🔴 DEC-306 · 派发 / 待分流三态:夜闸同一个函数(`compute_split_states` · 归属表 + 归属龙头 · 候选面这些票一并认线)
    latest = max((r["trade_date"] for r in rows), default=None)
    _states: dict[str, Any] = {}
    if rows:
        from psycopg.rows import dict_row

        with conn.cursor(row_factory=dict_row) as _cur:
            _q, _states = compute_split_states(_cur, rows, codes)
    dist = (_states or {}).get("distribute") or {}
    split_pending = (_states or {}).get("pending") or {}
    split_reclaim = (_states or {}).get("reclaim") or {}
    name_by_key = {
        str(r.get("cluster_key")): str(r.get("cluster_name") or "")
        for r in rows
        if r["trade_date"] == latest
    }
    ctxs = load_entry_contexts(conn, [(c, data_day) for c in codes])
    # 点火前安静期吸筹脚印(只印读数 · 2026-10-27 夜用户拍板)· 读失败只少这一格(保存点隔离 · 不拖垮预裁)
    pre_fp: dict[str, Any] = {}
    try:
        from src.db.pre_ignition_footprint import load_footprints

        with conn.transaction():
            pre_fp = load_footprints(
                conn,
                {
                    c: (ctx.ignition.ignition_date if ctx.ignition is not None else None)
                    for (c, _d), ctx in ctxs.items()
                },
            )
    except Exception as e:  # noqa: BLE001 · 读数缺 ⇒ 不印,不猜
        logger.warning(f"court_prerank · 点火前吸筹脚印读数失败 · {type(e).__name__}: {e!s:.120}")
    rfs = read_redflags_bulk(conn, codes, today=data_day)
    tech_hits = load_tech_penalty(
        conn, codes, data_day
    )  # W7 · 追高读数(只印 · 表未建 / 读失败 ⇒ {} · 印 None)
    overheat = load_overheat(
        conn, codes, data_day
    )  # DEC-272 ⑦ · 过热五项(全部票都算 · 通道块只印 climax 龙头)
    names = {
        str(r["code"]): str(r.get("name") or "") for r in _rows(conn, _SQL_NAMES, {"codes": codes})
    }
    # 🔴 DEC-306 v2 · 每票的线(全系统同一份 · 含研判场裁定 · 研判场收工后这一班重跑即带上)+ 待裁原因 ⇒ 预裁行印「所属线」
    homes_all: dict[str, Any] = {}
    if latest is not None:
        try:
            from psycopg.rows import dict_row as _dr

            from src.fetch.home_line import load_homes

            with conn.cursor(row_factory=_dr) as _hc:
                homes_all = load_homes(
                    _hc, [r for r in rows if r["trade_date"] == latest], codes, latest
                )
        except Exception as e:  # noqa: BLE001 · 归属读失败只少这一句(如实 warning)
            logger.warning(f"court_prerank · 归属读取失败 · {type(e).__name__}: {e!s:.100}")
    # DEC-262 C6 · 博弈行(≤ 数据日最近一行)· 读失败只少第三行与签名并排
    game_rows: dict[str, dict[str, Any]] = {}
    try:
        from src.db.game_state import stock_state_map_leq

        game_rows = stock_state_map_leq(data_day, codes)
    except Exception as e:  # noqa: BLE001
        logger.warning(
            f"court_prerank · 博弈行读取失败(第三行印 —)· {type(e).__name__}: {e!s:.100}"
        )
    # 设计稿 M4-5 · 流通市值在同簇(同簇候选 ≥3 只有市值)或整个候选面里的分位 + 对主驱动 β · 只印不排序
    from src.fetch.board_movers import mover_line, size_line, size_readings

    _by_cluster: dict[str, list[str]] = {}
    for _c, _f in face.items():
        _ck = str((_f.get("cluster") or {}).get("cluster_key") or "")
        if _ck:
            _by_cluster.setdefault(_ck, []).append(_c)
    sizes: dict[str, dict[str, Any]] = {}
    try:
        with conn.transaction():
            sizes = size_readings(
                conn,
                data_day,
                codes,
                {
                    c: _by_cluster.get(
                        str((face[c].get("cluster") or {}).get("cluster_key") or ""), []
                    )
                    for c in codes
                },
            )
    except Exception as e:  # noqa: BLE001 · 读数缺位只少这一格(印 —)
        logger.warning(f"court_prerank · 市值 / 弹性读数读取失败 · {type(e).__name__}: {e!s:.100}")
    out: list[dict[str, Any]] = []
    for code in codes:
        f = face[code]
        cl = f.get("cluster")
        ctx = ctxs.get((code, data_day))
        hit = distribute_why_for(code, dist)
        d_why = None
        if hit:
            ck, why = hit
            # DEC-306:`dist` 只含归这条线的票 ⇒ 命中的就是本票的线(候选面也挂在它上面 · 不一致时如实写线名)
            d_why = (
                why
                if cl and str(cl.get("cluster_key")) == ck
                else f"所属线「{name_by_key.get(ck, ck)}」{why}"
            )
        _pend = distribute_why_for(code, split_pending)
        _recl = distribute_why_for(code, split_reclaim)
        phase, phase_why = machine_phase_hint(
            cl,
            d_why,
            split_pending_why=_pend[1] if _pend else None,
            split_reclaim_why=_recl[1] if _recl else None,
        )
        # DEC-306(取代 DEC-302 ② 主簇判法):挂名簇(票只是概念成员 · 不归属)的线待分流 / 派发确认只印读数 · 不改段位
        _side = side_cluster_note(code, _states or {}, name_by_key)
        if _side:
            phase_why = f"{phase_why} · {_side}"
        if cl and cl.get("phase_override"):
            phase_why = (
                f"{phase_why}〔研判场改写 {cl.get('phase_reading_machine') or '—'}→{cl.get('phase_reading')}"
                " · DEC-277 ②〕"
            )
        if phase is not None:
            phase_why += line_source_tail(
                cl, data_day
            )  # DEC-313 S-J · 线 → 票只是背景(追加 · 不动前缀)
        channel = prerank_channel(cl, d_why)  # DEC-253 P3 · 通道单独打标记分
        lim = board_limit_pct_from_code(code, names.get(code, ""))
        d2, d2_notes = (
            breakout_qualification(
                close=ctx.close_qfq,
                ma20=ctx.ma20,
                pre5_pct=ctx.pre5_pct,
                dist_ignition_td=ctx.dist_ignition_td,
                limit_pct=lim,
                realize_basis="theme_ignition" if cl else None,
                overhead_chip_pct_5=ctx.overhead_chip_pct_5,  # DEC-262 C5 ①
                eff_turnover_pctile_60d=ctx.eff_turnover_pctile_60d,
            )
            if ctx is not None
            else ("unknown", ["无 K 线上下文(复权因子 / 行情缺)"])
        )
        rf = rfs.get(code)
        rv = redflag_verdict(rf) if rf is not None else None
        veto = "" if rv is None or rv.ok else str(rv.code)
        reading: dict[str, Any] = {
            "code": code,
            "name": names.get(code, ""),
            "face_sources": list(f.get("face_sources") or []),
            "cluster": cl,
            "distribute_why": d_why,
            "machine_phase": phase,
            "machine_phase_why": phase_why,
            "channel": channel,
            "entry_ref": ctx.close_raw if ctx is not None else None,
            "pre5_pct": ctx.pre5_pct if ctx is not None else None,
            "pre20_pct": ctx.pre20_pct if ctx is not None else None,
            # W1-E 评审 M3(2026-10-14):现价相对点火位(百分点 · None = 无点火位 / 价缺)· 反向证据门事实 ③ 与追高门同一把尺读它
            "price_vs_ignition_pct": ctx.price_vs_ignition_pct if ctx is not None else None,
            "pre5_bucket": pre5_bucket(ctx.pre5_pct, lim) if ctx is not None else None,
            "dist_ignition_td": ctx.dist_ignition_td if ctx is not None else None,
            "dist_bucket": dist_ignition_bucket(ctx.dist_ignition_td) if ctx is not None else None,
            "ignition_source": (ctx.ignition.source if ctx is not None else None),
            # DEC-257 #779:距点火 = 本轮首次;最近一次异动与本轮点火次数并印(只印不排序)
            "latest_dist_td": (ctx.ignition.latest_dist_td if ctx is not None else None),
            "run_n": (ctx.ignition.run_n if ctx is not None else None),
            "limit_pct": lim,
            "d2": d2,
            "d2_notes": [str(x)[:120] for x in d2_notes][:4],
            "veto": veto if veto and veto not in ("",) else "",
            "redflag_advisory": ([str(h.get("flag_id")) for h in rv.advisory_hits] if rv else []),
            "risk_penalty": tech_hits.get(code),  # W7 · DEC-248 · 三因子截面高分位个数(缺 ⇒ None)
            "overheat": overheat.get(code),  # DEC-272 ⑦
            "size": sizes.get(code),  # 设计稿 M4-5 · 市值分位 / 对线 β(只印)
            "size_line": size_line(sizes.get(code)),
            "board_mover": f.get("board_mover"),
            "mover_line": mover_line(f.get("board_mover")),
            "home": homes_all[code].text() if code in homes_all else None,
            "home_pending": homes_all[code].pending if code in homes_all else None,
            # 点火前安静期吸筹脚印(只印 · 不进排序键 · 2026-10-27 夜用户拍板)
            "pre_ign_fp": pre_fp[code].compact() if code in pre_fp else None,
        }
        # DEC-262 C6 · 博弈读数子集挂行上 + 第三行机械依据;签名只并排印在依据里、不改机械段位(DEC-314 A-2)
        g = game_rows.get(code)
        reading["game"] = {k: g.get(k) for k in GAME_KEYS} if g else None
        # 🔴 DEC-300 B-1(2026-10-20 · 取代 DEC-272 ③ 的「全部默认回踩」):分歧 / 无形态的票回踩腿为主 ⇒ 每行直接给回踩限价(与回踩窗页同一函数 ·
        #    支撑方最近一档 · 缺位退前收 ×0.97);现价 ≤ 回踩限价时次日开盘即成交 = 直接买
        from src.fetch.research_window import pullback_limit as _pullback_limit

        reading["pullback_limit"] = _pullback_limit(
            reading.get("entry_ref"), (g or {}).get("pullback_support") if g else None
        )
        apply_game_signature(reading, g, phase_why)
        # 红旗 hard 不算 veto 的只有 advisory;`redflag_verdict` 的非 ok code 全部进否决档(印出来)
        reading["machine_basis"] = [*machine_basis_lines(reading), game_basis_line(reading["game"])]
        out.append(reading)
    return out


def seat_line(seat: dict[str, Any], rank: int) -> str:
    """留席行的一句(DEC-270 ④ · 纯函数)· 依据 · 自然名次 → 名次 · 龙头接力快读数(缺印 —)."""
    from src.fetch.market_panorama_lines import leader_fast_text

    fast = seat.get("fast")
    fast_txt = (
        f"接力快读数(@{seat.get('fast_date')}):{leader_fast_text(fast)}"
        if fast
        else "接力快读数 —(全景表无行 · 20:01 job 未产)"
    )
    return (
        f"🪑 主线龙头留席(DEC-270 ④ · 常开 · 只保证被裁到)· {seat.get('basis')} · 自然名次 "
        f"{seat.get('natural_rank')} → {rank} · {fast_txt} · 快读数不是开关(2025-05 起与龙头随后表现多处反向)"
    )[:400]


def load_leader_fast(data_day: date_type) -> tuple[dict[str, Any] | None, str | None]:
    """≤ 数据日最近一行全景表的龙头接力快读数 · 读失败 / 无行 ⇒ (None, None)(行印 — · 不拦预裁)."""
    try:
        from src.fetch.market_panorama import latest_panorama

        p = latest_panorama(data_day)
    except Exception as e:  # noqa: BLE001 · 快读数是陪印,读失败不拖垮预裁
        logger.warning(
            f"court_prerank · 全景表读取失败(留席行快读数印 —)· {type(e).__name__}: {e!s:.100}"
        )
        return None, None
    if not p:
        return None, None
    rd = p.get("readings") or {}
    keys = (*LEADER_FAST_KEYS, "最高板", "龙头近5笔已成熟n")
    return {k: rd.get(k) for k in keys}, str(p.get("date"))


# rule:prerank.no_stage_prior
def upsert_rows(
    conn: Any, court_d: date_type, data_day: date_type, ranked: list[dict[str, Any]], *, run_at: Any
) -> dict[str, int]:
    """逐票 upsert(幂等键 · 同夜重跑刷新读数与名次)· 返 {inserted, updated}."""
    ins = upd = 0
    for r in ranked:
        entry = {
            "audit": AUDIT,
            "court_day": court_d.isoformat(),
            "data_date": data_day.isoformat(),
            "rank": r["rank"],
            "n": r["n"],
            "top_n": COURT_RULE_TOP_N,
            "in_top_n": bool(r["in_top_n"]),
            "rank_bucket": r["rank_bucket"],
            "key": r["key"],
            "machine_phase": r["machine_phase"],
            "machine_phase_why": r["machine_phase_why"],
            # DEC-277 ② · 本行段位默认是否吸收了研判场改写(周会把「改写后 t5」与机器读数分开念)
            "phase_override": (r["cluster"] or {}).get("phase_override"),
            "channel": r.get("channel"),
            "natural_rank": r.get("natural_rank"),
            "seat": r.get(
                "seat"
            ),  # DEC-270 ④ 主线龙头留席(依据 · 自然名次 · 是否被提上来 · 快读数)
            "machine_basis": r["machine_basis"],
            "entry_ref": r["entry_ref"],
            # DEC-300 B-1 · 分歧 / 无形态时的回踩限价读数(回踩腿 DEC-338 已退役 · 只作入场参考)
            "pullback_limit": r.get("pullback_limit"),
            "overheat": r.get("overheat"),  # DEC-272 ⑦ · 过热五项
            "veto": r["veto"],
            "face_sources": r["face_sources"],
            "cluster_id": (r["cluster"] or {}).get("cluster_id"),
            "game": r.get(
                "game"
            ),  # DEC-262 C6 · 博弈读数子集(写口 game_q 依据 / C8 游资出口日读它)
            "readings": {
                k: r.get(k)
                for k in (
                    "distribute_why",
                    "pre5_pct",
                    "pre20_pct",
                    "price_vs_ignition_pct",  # W1-E 评审 M3 · 反向证据门事实 ③
                    "pre5_bucket",
                    "dist_ignition_td",
                    "dist_bucket",
                    "ignition_source",
                    "latest_dist_td",
                    "run_n",
                    "limit_pct",
                    "d2",
                    "d2_notes",
                    "redflag_advisory",
                    "risk_penalty",
                    "size",
                    "size_line",
                    "mover_line",
                    "home",
                    "home_pending",
                    "pre_ign_fp",  # 点火前安静期吸筹脚印(只印 · 2026-10-27 夜)
                )
            },
            "cluster": r["cluster"],
            "at": run_at.isoformat(timespec="seconds"),
        }
        reasons = [
            *r["machine_basis"],
            f"预裁 rank {r['rank']}/{r['n']}(top-{COURT_RULE_TOP_N} {'内' if r['in_top_n'] else '外'}"
            f"{' · 🪑留席' if r.get('seat') else ''})· "
            f"机械段位 {r['machine_phase'] or '—'}({r['machine_phase_why']})· 来源 {'+'.join(r['face_sources'])}",
            *([seat_line(r["seat"], r["rank"])] if r.get("seat") else []),
            "红旗 "
            + (f"否决 {r['veto']}" if r["veto"] else "干净")
            + (f" · advisory {','.join(r['redflag_advisory'])}" if r["redflag_advisory"] else ""),
        ]
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                _SQL_UPSERT,
                {
                    "decision_date": run_at,
                    "code": r["code"],
                    "reasons": reasons,
                    "falsification": _FALSIFICATION,
                    "idem": idem_key(court_d, r["code"]),
                    "update_log": Jsonb([entry]),
                    "source_chain": Jsonb(
                        {
                            "stock_name": r["name"],
                            "schema_version": "dec243_prerank_v1",
                            "prerank": {"rank": r["rank"], "cluster_id": entry["cluster_id"]},
                        }
                    ),
                },
            )
            row = cur.fetchone()
        if row and row.get("inserted"):
            ins += 1
        else:
            upd += 1
    return {"inserted": ins, "updated": upd}


def void_off_face(conn: Any, court_d: date_type, codes: list[str]) -> int:
    """本庭日不在本班候选面的旧预裁行作废(下桌)· 返作废行数 · 调用方保证 `codes` 非空(空面不清场 —— 那更像数据坏了)."""
    if not codes:
        return 0
    with conn.cursor() as cur:
        cur.execute(
            _SQL_VOID_OFF_FACE,
            {
                "why": OFF_FACE_VOID_REASON,
                "prefix": f"{TASK_ID}:{court_d.isoformat()}:%",
                "codes": list(codes),
            },
        )
        return int(cur.rowcount or 0)


# rule:prerank.no_stage_prior
def run_court_prerank(
    court_d: date_type | None = None,
    *,
    dry_run: bool = False,
    pack_dir: Path = PACK_DIR,
    outputs_dir: Path = OUTPUTS_DIR,
) -> dict[str, Any]:
    """一次预裁:候选面 → 读数 → 排序 → upsert(dry_run 只算不写)· 返如实回执(空也报)."""
    d = court_d or court_day()
    run_at = now_cn()
    with db_session() as conn:
        f = load_face(conn, d, pack_dir=pack_dir)
        data_day = f["data_day"]
        if data_day is None:
            skip_rec: dict[str, Any] = {
                "status": "skip",
                "court_day": d.isoformat(),
                "why": "主线表无 ≤ 庭日的行 ⇒ 候选面第一项读不到,不预裁(不是 0 只)",
                "sources": f["sources"],
                "source_why": f["why"],
            }
            _write_receipt(outputs_dir, d, skip_rec)
            return skip_rec
        readings = build_readings(conn, data_day, f["rows"], f["face"])
        ranked = assign_ranks(readings)
        fast, fast_date = load_leader_fast(data_day)
        for r in ranked:
            if r.get("seat"):
                r["seat"]["fast"] = fast
                r["seat"]["fast_date"] = fast_date
        written = {"inserted": 0, "updated": 0}
        if not dry_run and ranked:
            written = upsert_rows(conn, d, data_day, ranked, run_at=run_at)
            # 本班之前落过、本班已不在候选面的行 ⇒ 下桌(名次表只留本班一套)
            written["voided_off_face"] = void_off_face(conn, d, [str(r["code"]) for r in ranked])
    top = [
        {
            "rank": r["rank"],
            "code": r["code"],
            "name": r["name"],
            "phase": r["machine_phase"],
            "d2": r["d2"],
            "dist": r["dist_ignition_td"],
            "role": (r["cluster"] or {}).get("role"),
            "role_text": role_text(r["cluster"]) if r["cluster"] else None,
            "channel": r.get("channel"),
            "cluster": (r["cluster"] or {}).get("cluster_name"),
            "cluster_rank": (r["cluster"] or {}).get("cluster_rank"),
            "veto": r["veto"],
            "entry_ref": r["entry_ref"],
            "pullback_limit": r.get("pullback_limit"),
            "overheat_n": (r.get("overheat") or {}).get("hot_n"),
            "seat": (r.get("seat") or {}).get("basis"),
            "natural_rank": r.get("natural_rank"),
        }
        for r in ranked[: max(COURT_RULE_TOP_N, 20)]
    ]
    rec: dict[str, Any] = {
        "status": "ok" if ranked else "empty",
        "court_day": d.isoformat(),
        "data_day": data_day.isoformat(),
        "run_at": run_at.isoformat(timespec="seconds"),
        "dry_run": dry_run,
        # DEC-257 方案 2 · 这班「龙头」档认的是哪一种(wave = 同波龙头 · concept = 同波读数缺 · 退回概念龙头)
        "leader_basis": next(
            (
                str(v["cluster"].get("leader_basis"))
                for v in f["face"].values()
                if v.get("cluster") and v["cluster"].get("leader_basis")
            ),
            None,
        ),
        "face_n": len(f["face"]),
        "rows_n": len(ranked),
        "written": written,
        "top_n": COURT_RULE_TOP_N,
        "sources": f["sources"],
        "source_why": f["why"],
        "veto_n": sum(1 for r in ranked if r["veto"]),
        # DEC-270 ④ · 留席:谁 · 依据 · 自然名次(被提上来的才顶掉了自然前 N 的票)
        "seats": [
            {
                "code": r["code"],
                "basis": r["seat"]["basis"],
                "natural_rank": r["seat"]["natural_rank"],
                "rank": r["rank"],
                "promoted": r["seat"]["promoted"],
            }
            for r in ranked
            if r.get("seat")
        ],
        "leader_fast_date": fast_date if ranked else None,
        "phase_dist": _count(r["machine_phase"] for r in ranked),
        "d2_dist": _count(r["d2"] for r in ranked),
        "top": top,
    }
    _write_receipt(outputs_dir, d, rec)
    logger.info(
        f"court_prerank · 庭日 {d} 数据日 {data_day} · 候选面 {rec['face_n']} 只 · 落行 {written} · "
        f"否决 {rec['veto_n']} · 段位 {rec['phase_dist']} · D2 {rec['d2_dist']} · 来源 {f['sources']}"
    )
    return rec


def _count(it: Any) -> dict[str, int]:
    out: dict[str, int] = {}
    for v in it:
        k = str(v) if v is not None else "None"
        out[k] = out.get(k, 0) + 1
    return dict(sorted(out.items()))


def _write_receipt(outputs_dir: Path, d: date_type, rec: dict[str, Any]) -> None:
    """`var/outputs/court_prerank-<庭日>.json` · 同夜多班追加到 `runs`(最新一班在 `latest`)."""
    try:
        outputs_dir.mkdir(parents=True, exist_ok=True)
        p = outputs_dir / f"{TASK_ID}-{d.strftime('%Y%m%d')}.json"
        doc: dict[str, Any] = {"court_day": d.isoformat(), "runs": []}
        if p.is_file():
            with contextlib.suppress(OSError, ValueError):
                doc = json.loads(p.read_text(encoding="utf-8"))
        doc.setdefault("runs", []).append({k: v for k, v in rec.items() if k != "top"})
        doc["latest"] = rec
        p.write_text(json.dumps(doc, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    except OSError as e:
        logger.warning(f"court_prerank · 回执写盘失败 · {type(e).__name__}: {e!s:.100}")


@scheduled_job(
    trigger="cron",
    operation="court_prerank",
    trading_day_only=False,  # 周日夜也要跑(周一开市)· 开庭夜由函数内 `is_council_night(court_day())` 判(DEC-240)
    # 🔴 2026-10-18(审计 A-5):撤 01:10 班 —— 它为「研判场 23:00 槽收工后并建议」而设,研判场 00:01 起跑后
    #    它落在庭开庭约 3 分钟后、与事件驱动班同输入重写一遍(10-14 / 10-15 两夜 161 / 116 行 face 全同),
    #    输入一变就会让庭读到的预裁页与 PG 名次不一致;晚到数据那一班改由 23:35 `evidence_pack_pre_mr_rebuild` 跑。
    hour="20,21",
    minute="10",
)
def job_court_prerank() -> dict[str, Any]:
    """开庭夜 20:10 / 21:10 · 庭前机械预裁(0-LLM · 幂等重跑刷新名次).

    定时两班:20:08 证据包建包后首班(主线页 + 点火榜 + 簇页);21:10 迟到数据补渲后重排。
    另两班不在本 cron:23:35 `night_chain_jobs.job_evidence_pack_pre_mr_rebuild`(研判场开工前吃晚到重算)·
    🔴 **研判场收工事件驱动**(2026-09-29):`night_chain_jobs.run_evidence_pack_refresh` 检测到
    `MR_STATUS: DONE` 后 重建 → 重渲 → 调本模块 `run_court_prerank` → 再重渲 —— 研判场没有时间上限,
    09-15~09-27 八夜七夜晚于 01:10 收工(09-27 夜 05:15),只靠 01:10 那班,研判场建议进不了榜。
    跨午夜按 `court_day()` 判庭日(01:10 北京 = 昨夜的庭)。
    """
    d = court_day()
    if not is_council_night(d):
        return {"status": "skip", "why": f"非开庭夜(庭日 {d} 次一日历日非交易日 · DEC-240)"}
    return run_court_prerank(d)


def _cli() -> None:
    ap = argparse.ArgumentParser(description="庭前机械预裁 · 手跑 / 回放(--dry-run 只算不写)")
    ap.add_argument("--date", help="庭日 YYYY-MM-DD(缺省 court_day())")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    d = date_type.fromisoformat(a.date) if a.date else None
    rec = run_court_prerank(d, dry_run=a.dry_run)
    print(json.dumps({k: v for k, v in rec.items() if k != "top"}, ensure_ascii=False, default=str))
    for t in rec.get("top") or []:
        seat_txt = f" 🪑{t['seat']}(自然 #{t.get('natural_rank')})" if t.get("seat") else ""
        print(
            f"  #{t['rank']:>3} {t['code']} {t['name']:<8} 段 {t['phase'] or '—':<12} D2 {t['d2']:<11} "
            f"距点火 {t['dist'] if t['dist'] is not None else '—':>3} {t['role'] or '—'} {t['cluster'] or ''}"
            f"{(' ⛔' + t['veto']) if t['veto'] else ''}{seat_txt}"
        )


if __name__ == "__main__":
    _cli()


__all__ = [
    "AUDIT",
    "CANDIDATE_SOURCE",
    "COURT_RULE_TOP_N",
    "SOURCE",
    "TASK_ID",
    "apply_game_signature",
    "assign_ranks",
    "build_readings",
    "face_from_mainline",
    "idem_key",
    "job_court_prerank",
    "load_face",
    "line_source_tail",
    "machine_basis_lines",
    "machine_phase_hint",
    "prerank_key",
    "rank_bucket",
    "FACE_SOURCE_WAVE_OUTSIDE",
    "outside_wave_cluster",
    "role_text",
    "run_court_prerank",
    "upsert_rows",
]
