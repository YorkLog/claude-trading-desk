"""裁决庭候选面机械核(DEC-218 首夜判据 N3 常驻化 + ISSUE-0823J 覆盖核)· 0-LLM · 只读 · 永不写终态

## 它补的是哪条断腿

庭 spec(`daily_council/SKILL.md` §2)、给庭的证据包提示词(F0-B 换仓议案段 · 方向外簇页)与
`MAP-DECISION` §3.1 三处都写着「`candidate_verdict` 的 code 集合越出候选面一只即红(N3)」——
2026-09-18 现查 `src/` + `scripts/` **没有任何实现**,N3 只在首夜回执里人工核过一次
(`docs/audits/receipts/DEC-218-first-night.md` §2)。⇒ 庭被告知有一道会报红的机械核,而它不存在。

同族 `ISSUE-0823J`:**丢失的席位不产生 verdict** ⇒ 胜率分层 / 执行率 / 漏机会扫描里一行都不会有,
是唯一在任何表里都不可见的漏机会形态。本模块首跑(2026-09-18 真库只读)就读出一例:
庭日 2026-09-13(周日)`002265` 的 `fast_track_date=2026-09-14` 命中那一庭的「今日」
(09-11 研判场建议进庭 · 09-11 庭三槽未开成),而庭只把它列进点火榜名单 —— 无决策、无落选行。

## 两问

- **ⓐ ⊆**:庭日 D 的 `candidate_verdict`(`task_id='daily_council'` · 幂等键日期 = D · 未 void)的 code
  ⊆ 候选面(下表「进候选面」打 ✓ 的来源之并)。夜里的买入裁决写口只收恐慌格成立那晚的宽基 ETF 恐慌腿
  (`record_decision._gate_night_no_buy_class` · DEC-338),本核是第二道:
  🔴 **买入类越出候选面一律红**,唯一例外 = 代码在 `board_rules.BETA_REBOUND_ETFS` 的买入(恐慌腿 · 单列「恐慌腿」通道)。
  非买入越出候选面、走 spec 写明的通道的**不判红、单列**:① 在场持仓 · ② 带 `parent_decision_id`(议案答复 / 在途承诺终态)·
  ③ 在「昨庭 observe / reject 复核」页上(DEC-262 C1)· ④ 在庭日 `verdict_falsified` 待裁队列里(DEC-262 C1)·
  ⑤ 研判场终稿 `STRONGEST_PICK:` 行的票(线级与研究方向席都算)。
- **ⓑ 覆盖**:必答面(下表「必答」打 ✓ 的来源之并 · 庭 spec §2.1)每只要有一样答复:
  ① 庭写的票卡判断栏(`card_judgement` · `kind='stock'` · `by_task='daily_council'` · `service_date` = 庭日下一个交易日)·
  ② 庭日决策行(`candidate_verdict` / `portfolio_action` · 猜测行不算)·
  ③ 庭终稿 / segB / segC 里它的答复行(spec 每只必答票一行 `<码> <名> · 不裁买卖 · 票卡:… · 死线 … · 硬事实 …`;认法见「落选行怎么认」)。
  三样都没有 ⇒ 红。持仓(段 A 每仓必答一格)另印「持仓 裁完 n/m」,不进红绿。

## 来源(读不到 = 「未核 + 原因」,不许印成绿)

| key | 来源 | 读哪里 | 进候选面(ⓐ) | 必答(ⓑ) |
|---|---|---|:-:|:-:|
| `line_leaders` | 研判场线卡里的龙头 | `card_judgement` `kind='line'` ∧ `by_task='mainline_review'` ∧ `service_date` = 庭日下一个交易日:`fields.roles` 里 `role='leader'` 的票;那张卡没写 leader ⇒ 线卡机器栏 `line.leader_code`(`line_tick_5min` 收盘那一拍 · 与夜版线卡同一把尺 `object_cards.line_ticks_close` · 数据日 = 服务日前一交易日,开庭的平日夜即庭日);取不到的线不补,`why` 写明几条;一张线卡判断栏都没有 ⇒ 读不到 | ✗ | ✓ |
| `leader_seats` | 证据包预裁页 🪑 主线龙头留席 | 本庭日预裁行上带 `seat` 的票(`court_prerank` 的 `seat_picks`)· 那夜无预裁行 ⇒ 读不到 | ✓ | ✓ |
| `strongest_pick` | 研判场终稿 `STRONGEST_PICK:` 线级票 | `mainline_review-<D>-final.md` · `battle_plan.strongest_pick_tiers` 的线级一半(研究方向席那一半只开 ⑤ 通道);终稿在而没有这种行 = 空集;终稿不在 ⇒ 读不到 | ✗ | ✓ |
| `suggest_ft` | 研判场建议(机器形态)| `candidate_pool.early_signals.fast_track_date` ∈ {庭日+1, 庭日次一交易日} | ✓ | ✗ |
| `suggest_block` | 研判场终稿「建议进庭」块 | `mainline_review-<D>-final.md` 表格首列 / 无表时列表项 | ✓ | ✗ |
| `queue_inherit` | `dead_court_inheritance` | `pending_rulings.LEDGER_CHECKS` 单一真相 · 按开庭时刻重建 | ✓ | ✗ |
| `queue_reached` | `ignition_reached_await_court` | 同上 | ✓ | ✗ |
| `seats` | 证据包「方向外机械点火簇」上桌成员 | `evidence_pack-<D>.md` 「上桌成员」行 | ✓ | ✗ |
| `board` | 证据包「方向内点火榜」| 同上 · 表格行首列 | ✓ | ✗ |
| `pullback_window` | 研究选票回踩窗 | 本庭日预裁行 `face_sources` 含它 · 定义单一真相 `research_window` | ✓ | ✗ |
| `mainline_wave` | 簇外同波龙头 | 本庭日预裁行 `face_sources` 含它 · 定义单一真相 `market_mainline_daily.outside_concept_wave_leaders` | ✓ | ✗ |
| `mainline_offpage_high` | 簇外高标(当日 ≥3 连板、不在主线页任何簇)| 本庭日预裁行 `face_sources` 含它 · 定义单一真相 `court_prerank.load_face` | ✓ | ✗ |
| `mainline_page` | 市场主线页成员 | 本庭日预裁行 `face_sources` 含 `mainline` | ✓ | ✗ |
| `board_movers` | 强概念 · 大涨不封板 | 本庭日预裁行 `face_sources` 含它 · 定义单一真相 `board_movers` | ✓ | ✗ |
| `emergent` | 研判场点名的冒头线的龙头 / 前排 | 本庭日预裁行 `face_sources` 含它 · 定义单一真相 `emergent_candidates.load_emergent_fronts` | ✓ | ✗ |

必答 ✗ 的是许可面:庭看值得写就写票卡,不写不罚(庭 spec §2.1)。

### 两行队列为什么要「按开庭时刻重建」

队列判据含「近 5 个交易日无 `candidate_verdict`」—— 庭一出 verdict 那行就清掉;事后直接跑会把
「被庭答掉的行」当成从未在候选面里(ⓐ 假红)。重建 = 同一条 SQL(不抄第二份判据)外面套一层
`WITH decisions AS (… created_at < 开庭时刻)` 遮住庭自己写的行,`CURRENT_DATE` / `now()` 钉到开庭时刻。
表是现值:08:50 / 18:20 在庭次日跑 = 精确;别的日子跑印「近似」注记(方向图 / 候选池可能已被后来的夜改过)。
`tests/unit/fetch/test_court_face_check.py` 钉「两条 SQL 仍按裸名 `decisions` 引用、且不再含未替换的时钟」,
上游 SQL 改写法时 CI 先红,而不是这里静默失效。

## 落选行怎么认(词表 = 2026-09-13/14/16 三晚真文本定的)

一行里有这只票的 6 位码,且满足其一:① 这一行有落选标记(`REJECT_MARKERS`)· ② 它紧跟在一个带标记的
冒号标签行之后(同一段,空行即断)· ③ 它所在小节的标题含「落选」。候选面**名单**行(只列码不答)不算。
庭 spec §2.1 的必答答复行 `<码> <名> · 不裁买卖 · …` 靠行内「不裁」按 ① 认出。
认出的每一行在卡上印节选,人一眼可核。

## 🔴 边界

- 只读:一个 `SET TRANSACTION READ ONLY` 事务里只跑 SELECT(ⓐ 的队列重建也在里面)。
- 不判断:不看 verdict 对不对、不看票卡论点成不成立;只核「有没有越界」「有没有答」。
- 不推卡、不写库:庭收工自检(postflight 检查 20)读 `postflight_coverage` 的 `missing` 拦收工;
  `check_court_face` 是全量核的入口,`render_lines` 出卡面 / 日报的行。
"""

from __future__ import annotations

import re
from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any

from psycopg.rows import dict_row

from src.core.board_rules import BETA_REBOUND_ETFS
from src.core.logging import get_logger
from src.core.time_utils import _CN_TZ, now_cn
from src.db.pool import db_session
from src.fetch.night_chain_jobs import _is_council_night

logger = get_logger("fetch")

_CN = _CN_TZ
_ROOT = Path(__file__).resolve().parents[2]
OUTPUTS_DIR = _ROOT / "var" / "cowork_outputs"
PACK_DIR = _ROOT / "var" / "evidence_pack"

COURT_TASK = "daily_council"
SUGGEST_TASK = "mainline_review"
#: 买入类动作 —— 越出候选面的买入没有任何通道可豁免(PG `action_type_enum` 2026-09-18 现查取值)
BUY_ACTIONS: frozenset[str] = frozenset({"buy", "conditional_buy", "switch"})
#: 庭日决策里算「答了」的类(`forecast` 猜测行 spec 明写不进候选面;`execution` 是成交回报)
ANSWER_CLASSES: frozenset[str] = frozenset({"candidate_verdict", "portfolio_action"})
#: 落选行标记(2026-09-13/14/16 三晚终稿 + 分段真文本:落选 43 · 不动 21 · 顺延 19 · 不裁 16 · 不进庭 2)
REJECT_MARKERS: tuple[str, ...] = ("落选", "不裁", "不动", "顺延", "不进庭")
#: 按开庭时刻重建的两行队列(`pending_rulings.LEDGER_CHECKS` 单一真相 · 庭 spec 候选面第一项并列读它)
QUEUE_KINDS: tuple[str, ...] = ("dead_court_inheritance", "ignition_reached_await_court")
#: 证据包两页的标题关键字(`direction_ignition.render_board` / `evidence_pack_render._render_cluster_leads`)
BOARD_HEADING = "方向内点火榜"
SEATS_HEADING = "方向外机械点火簇"
SUGGEST_HEADING = "建议进庭"
#: 卡面每类最多点名几只(其余印总数 · 全量在返回值里)
CARD_NAME_CAP = 8
#: 研判场线卡判断栏 `roles` 里的龙头角色(`card_judgement.ROLE_VALUES` 之一)
LEADER_ROLE = "leader"
#: 读不到时会让 ⓐ「判不出」的非候选面来源:撑着 ⑤ 通道的最强票名单(线卡龙头只是必答名单 · 不开通道)
_CHANNEL_SOURCES: frozenset[str] = frozenset({"strongest_pick"})

_CODE_RE = re.compile(r"(?<![0-9A-Za-z_])(\d{6})(?![0-9A-Za-z_])(?!\.TI)")
_A_SHARE_HEAD = ("0", "3", "6", "4", "8", "9")
_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$")
_BULLET_RE = re.compile(r"^(?:[-*+]|\d+[.、)])\s+")
_KEY_DAY_RE = re.compile(r"^daily_council:(\d{4}-\d{2}-\d{2}|\d{8}):")
#: 队列 SQL 重建后不许残留的时钟(只钉了 CURRENT_DATE / now() 两种;上游换写法 ⇒ 拒绝重建,不静默读成今天)
_UNPINNED_CLOCK_RE = re.compile(
    r"\b(?:current_date|current_timestamp|current_time|localtimestamp|localtime|"
    r"transaction_timestamp|statement_timestamp|clock_timestamp)\b|\bnow\s*\(",
    re.I,
)

_SQL_COURT_DECISIONS = """
SELECT d.decision_id::text AS decision_id, d.stock_code AS code, d.action_type::text AS action,
       d.decision_class, d.created_at, d.idempotency_key,
       d.parent_decision_id::text AS parent_id, p.task_id AS parent_task
FROM decisions d
LEFT JOIN decisions p ON p.decision_id = d.parent_decision_id
WHERE d.task_id = 'daily_council'
  AND d.voided_at IS NULL
  AND d.created_at >= %(lo)s AND d.created_at < %(hi)s
ORDER BY d.created_at
"""
_SQL_NEXT_TRADING_DAY = """
SELECT min(trade_date) AS d FROM trade_calendar WHERE is_trading_day AND trade_date > %(d)s
"""
#: 不按 `removed_at` 滤:标记那一刻 `mark_fast_track` 已把它复活;之后被移出池不改变「那晚被建议过」这个事实
_SQL_FAST_TRACK = """
SELECT code FROM candidate_pool WHERE early_signals->>'fast_track_date' = ANY(%(days)s)
"""
_SQL_HOLDINGS_AT = """
SELECT DISTINCT code FROM holdings
WHERE first_added_at < %(cut)s AND (closed_at IS NULL OR closed_at > %(cut)s)
"""
_SQL_NAMES = "SELECT code, name FROM stocks WHERE code = ANY(%(codes)s)"
#: DEC-243 D1.2 · 庭前机械预裁 top-N(`court_prerank` 行 · `update_log.dec243_prerank.in_top_n`)· 🔴 DEC-327 A-1 起不再是必答面,只用来认「那夜有没有预裁行」
_SQL_PRERANK_TOP = """
SELECT d.stock_code AS code
  FROM decisions d, jsonb_array_elements(COALESCE(d.update_log, '[]'::jsonb)) e
 WHERE d.task_id = 'court_prerank' AND d.source = 'mechanical' AND d.voided_at IS NULL
   AND d.idempotency_key LIKE %(prefix)s
   AND e->>'audit' = 'dec243_prerank' AND (e->>'in_top_n')::bool
"""
#: 🔴 DEC-327 A-2(2026-11-05):必答面里的「主线龙头留席」= 预裁那一班 `seat_picks` 选中的票(同波龙头 / 最高板 ·
#:   行上 `seat` 键非空)· 取代「预裁前 N 名必裁」(机器不排名 · 名次只进读数)
_SQL_PRERANK_SEATS = """
SELECT d.stock_code AS code
  FROM decisions d, jsonb_array_elements(COALESCE(d.update_log, '[]'::jsonb)) e
 WHERE d.task_id = 'court_prerank' AND d.source = 'mechanical' AND d.voided_at IS NULL
   AND d.idempotency_key LIKE %(prefix)s
   AND e->>'audit' = 'dec243_prerank' AND jsonb_typeof(e->'seat') = 'object'
"""


def _sql_prerank_marked(marker: str) -> str:
    """预裁那一班在行上记的来源标记 ⇒ 码集(同一把尺 · 不在这里重算第二份定义)."""
    return f"""
SELECT DISTINCT d.stock_code AS code
  FROM decisions d, jsonb_array_elements(COALESCE(d.update_log, '[]'::jsonb)) e
 WHERE d.task_id = 'court_prerank' AND d.source = 'mechanical' AND d.voided_at IS NULL
   AND d.idempotency_key LIKE %(prefix)s
   AND e->>'audit' = 'dec243_prerank'
   AND COALESCE(e->'face_sources', '[]'::jsonb) @> '["{marker}"]'::jsonb
"""


#: DEC-257 ①:研究选票回踩窗
_SQL_PRERANK_WINDOW = _sql_prerank_marked("pullback_window")
_SQL_PRERANK_WAVE_OUTSIDE = _sql_prerank_marked("mainline_wave")
_SQL_PRERANK_OFFPAGE_HIGH = _sql_prerank_marked("mainline_offpage_high")
#: 设计稿 DESIGN-2026-10-20 M4-5:强概念大涨不封板(许可面 · 庭裁它不判「越出候选面」· 不进必答面)
_SQL_PRERANK_BOARD_MOVERS = _sql_prerank_marked("board_movers")
#: 整链 1.2 / 1.4(DEC-331):研判场点名的冒头线龙头 / 前排(许可面 · 标记 = `emergent_candidates.FACE_SOURCE_EMERGENT`)
_SQL_PRERANK_EMERGENT = _sql_prerank_marked("emergent")
#: DEC-233:市场主线页成员(候选面第一项)· 🔴 2026-10-16 补:原来九个来源里没有它 ⇒ 庭裁到主线页上 top-N 外、又不在别的来源的
#:   成员(10-15 夜 002103 / 603237 / 002543 / 603366 / 300633 · 预裁行 `face_sources=["mainline"]` · 名次 99~106)一律判「越出候选面」
#:   假红(10-08 4 只 · 10-09 7 只 · 10-16 6 只)。许可面不进必答面(同点火榜口径 · 必答的那部分已在 top-N 里)。
_SQL_PRERANK_MAINLINE = _sql_prerank_marked("mainline")
#: DEC-262 C1:庭日 20:14 证伪预核命中 = 当晚 verdict_falsified 待裁队列(`pending_rulings` 同表同口径 · 庭日即 trade_date)
_SQL_VERDICT_FALSIFIED = """
SELECT DISTINCT code FROM mechanical_precheck_daily
 WHERE scope = 'verdict_falsifier' AND verdict = 'hit' AND trade_date = %(d)s
"""


@dataclass
class FaceSource:
    """候选面的一个来源 · `codes=None` = 读不到(与「读到了、是空的」分得开)."""

    key: str
    label: str
    must_answer: bool
    codes: set[str] | None = None
    why: str = ""
    #: 按现值近似重建(非庭次日跑 · PG 现值可能已被后来的夜改写)⇒ 只由它撑着的「未答」不判红
    approx: bool = False
    #: 是否算进候选面(⊆ 核的「面」)· False = 只是必答名单 / 答复通道,买单对它照旧判越出(研判场最强票 · DEC-327 评审 ①)
    in_face: bool = True


# ────────────────────────────── 纯函数 · 文本 ──────────────────────────────


def _codes_in(s: str) -> set[str]:
    return {c for c in _CODE_RE.findall(s) if c.startswith(_A_SHARE_HEAD)}


def heading_sections(text: str, keyword: str, *, max_level: int = 6) -> list[list[str]]:
    """标题含 `keyword` 的节:标题行起,到下一个同级或更高级标题止(代码围栏里的 `#` 不算标题)."""
    lines = text.splitlines()
    heads: list[tuple[int, int, str]] = []
    fence = False
    for i, ln in enumerate(lines):
        if ln.lstrip().startswith("```"):
            fence = not fence
            continue
        m = _HEADING_RE.match(ln) if not fence else None
        if m:
            heads.append((i, len(m.group(1)), m.group(2)))
    out: list[list[str]] = []
    for k, (i, lvl, title) in enumerate(heads):
        if lvl > max_level or keyword not in title:
            continue
        end = next((j for j, lv, _t in heads[k + 1 :] if lv <= lvl), len(lines))
        out.append(lines[i:end])
    return out


def parse_suggest_block(text: str) -> set[str] | None:
    """研判场终稿 →「建议进庭」块里的码 · 无该标题 ⇒ None(读不到,不是 0 只).

    每节先认表格数据行的**首列**(码列);该节一行表格码都没有才退回列表项(加粗码 / 行首码)——
    同一节里的引用块、段落、证伪列里提到的别的票(09-16「链主 603259 距点火 13 td」)一律不算。
    """
    secs = heading_sections(text, SUGGEST_HEADING)
    if not secs:
        return None
    got: set[str] = set()
    for sec in secs:
        table: set[str] = set()
        bullets: set[str] = set()
        for raw in sec[1:]:
            s = raw.strip()
            if s.startswith("|"):
                cells = s.strip("|").split("|")
                if cells:
                    table |= _codes_in(cells[0])
            elif _BULLET_RE.match(s):
                body = _BULLET_RE.sub("", s, count=1)
                lead = re.match(r"^[`*\s]*(\d{6})(?![\d.])", body)
                if lead and lead.group(1).startswith(_A_SHARE_HEAD):
                    bullets.add(lead.group(1))
                bullets |= {
                    c
                    for c in re.findall(r"\*\*`?(\d{6})(?![\d.])", body)
                    if c.startswith(_A_SHARE_HEAD)
                }
        got |= table or bullets
    return got


def parse_board(pack_text: str) -> tuple[set[str] | None, str]:
    """证据包 →「方向内点火榜」页上的码(表格行首列)· 页不在 / 页首拉红 ⇒ (None, 原因)."""
    secs = heading_sections(pack_text, BOARD_HEADING, max_level=2)
    if not secs:
        return None, f"证据包无「{BOARD_HEADING}」页"
    sec = secs[0]
    if any("读取失败" in ln for ln in sec[1:3]):
        return None, "点火榜读取失败(证据包页首拉红 · 不是「今日方向内无点火」)"
    codes: set[str] = set()
    for ln in sec:
        m = re.match(r"^\|\s*(\d{6})\s*\|", ln.strip())
        if m and m.group(1).startswith(_A_SHARE_HEAD):
            codes.add(m.group(1))
    return codes, ""


def parse_seats(pack_text: str) -> tuple[set[str] | None, str]:
    """证据包 →「方向外机械点火簇」页的上桌成员 · 页不在 / 读取失败 ⇒ (None, 原因);无簇行 = 空集 + 注记."""
    secs = heading_sections(pack_text, SEATS_HEADING, max_level=2)
    if not secs:
        return None, f"证据包无「{SEATS_HEADING}」页"
    sec = secs[0]
    body = "\n".join(sec)
    if "新簇页读取失败" in body:
        return None, "簇页读取失败(证据包页内拉红 · 不是「今天没有新簇」)"
    codes: set[str] = set()
    for ln in sec:
        s = ln.strip()
        if s.startswith("·") and "上桌成员" in s:
            codes |= _codes_in(s.split("上桌成员", 1)[1])
    note = (
        "簇页无行(20:12 那班没跑或零命中 · 庭看到的就是空)"
        if "无 `ignition_cluster_leads` 行" in body
        else ""
    )
    return codes, note


#: 落选行节选的宽度(卡面按此原样印 · 不再二次截断)
SNIPPET_WIDTH = 48


def _snippet_at(line: str, code: str, width: int = SNIPPET_WIDTH) -> str:
    """一行里以 `code` 为中心的节选:码落在行首 width 字内 ⇒ 行首截;否则「行首标签 … 码前后」。

    ⚠️ 2026-10-08 实证:庭终稿一行列 11 只落选码(`- 机械落选(…):603256 / 002080 / …`),
    旧写法每只都取行首 90 字、卡面再截 40 字 ⇒ 11 只全印成「…:603256」,后 10 只核不了自己那一格。
    """
    pos = line.find(code)
    if pos < 0 or pos + len(code) <= width:
        return line[:width]
    head = re.split(r"[:\uff1a]", line, maxsplit=1)[0][:16]
    tail_room = width - len(head) - 1
    lo = max(pos - 8, len(head))
    return f"{head}…{line[lo : lo + tail_room]}"


def reject_line_hits(texts: list[str], codes: set[str]) -> dict[str, str]:
    """终稿 / 分段文本里「这只答了、答案是不裁」的行 · 返 {code: 行节选}(规则见模块头「落选行怎么认」)."""
    want = set(codes)
    hits: dict[str, str] = {}
    for text in texts:
        heading = ""
        label = ""
        fence = False
        for raw in text.splitlines():
            s = raw.strip()
            if s.startswith("```"):
                fence = not fence
                continue
            if fence:
                continue
            if not s:
                label = ""
                continue
            hm = _HEADING_RE.match(s)
            if hm:
                heading, label = hm.group(2), ""
            line_marked = any(k in s for k in REJECT_MARKERS)
            ctx_marked = any(k in label for k in REJECT_MARKERS) or "落选" in heading
            for c in _codes_in(s) & want:
                if c not in hits and (line_marked or ctx_marked):
                    hits[c] = _snippet_at(s, c)
            if not hm and s.rstrip("*").endswith((":", ":")):
                label = s
    return hits


def key_court_day(key: str | None) -> date | None:
    """幂等键 `daily_council:<庭日>:…` 里的庭日(两种写法:`2026-09-16` / `20260916`)."""
    m = _KEY_DAY_RE.match(key or "")
    if not m:
        return None
    s = m.group(1)
    try:
        return date.fromisoformat(s) if "-" in s else datetime.strptime(s, "%Y%m%d").date()
    except ValueError:
        return None


def attribute_court_rows(rows: list[dict[str, Any]], court_d: date) -> list[dict[str, Any]]:
    """庭日 D 的决策行:幂等键日期 = D;无可解析键的行按开庭窗 [D 18:00, D+1 12:00) 归属(补跑沿用被补那晚的日期)."""
    lo = datetime.combine(court_d, time(18), tzinfo=_CN)
    hi = lo + timedelta(hours=18)
    out: list[dict[str, Any]] = []
    for r in rows:
        kd = key_court_day(r.get("idempotency_key"))
        if kd is not None:
            if kd == court_d:
                out.append(r)
            continue
        ca = r.get("created_at")
        if isinstance(ca, datetime) and lo <= ca.astimezone(_CN) < hi:
            out.append(r)
    return out


def shadow_anchor_ok(sql: str) -> bool:
    """上游队列 SQL 是否仍按**裸名** `decisions` 引用(外层 CTE 才遮得住)· 写成 `public.decisions` 就遮不住了."""
    return bool(re.search(r"\bFROM\s+decisions\s+d\b", sql)) and not re.search(
        r"\bpublic\s*\.\s*decisions\b", sql
    )


def as_of_queue_sql(kind: str, *, cutoff: datetime, run_date: date) -> str:
    """把 `LEDGER_CHECKS[kind]` 原样重建到开庭时刻(遮住庭自己写的决策行 + 时钟钉死)· 纯字符串变换.

    ⚠️ 不带参执行(拼进去的只有本函数自己格式化的日期 / 时刻字面量)⇒ psycopg 不解析占位符。
    """
    from src.db.pending_rulings import ledger_check_sql

    ts = cutoff.astimezone(_CN).isoformat()
    inner = ledger_check_sql(kind)
    if not shadow_anchor_ok(inner):
        raise ValueError(f"{kind} 的 SQL 不再按裸名引用 decisions ⇒ 遮不住庭自己写的行,不重建")
    inner = re.sub(r"\bCURRENT_DATE\b", f"DATE '{run_date.isoformat()}'", inner, flags=re.I)
    inner = re.sub(r"\bnow\(\)", f"TIMESTAMPTZ '{ts}'", inner, flags=re.I)
    if _UNPINNED_CLOCK_RE.search(inner):
        raise ValueError(f"{kind} 的 SQL 含本函数钉不住的时钟 ⇒ 重建出来的不是开庭那一刻,不重建")
    return (
        f"WITH decisions AS (SELECT * FROM public.decisions WHERE created_at < TIMESTAMPTZ '{ts}')\n"
        f"SELECT q.code AS code FROM (\n{inner}\n) q"
    )


# ────────────────────────────── 纯函数 · 判定 ──────────────────────────────


def judge(
    sources: list[FaceSource],
    decisions: list[dict[str, Any]],
    *,
    holdings: set[str] | None,
    texts: list[str] | None,
    texts_complete: bool = True,
    recheck: set[str] | None = None,
    falsified: set[str] | None = None,
    strongest: set[str] | None = None,
    cards: Collection[str] | None = frozenset(),
) -> dict[str, Any]:
    """来源 × 庭日决策 × 持仓 × 庭票卡 × 庭文本 → ⓐ ⊆ / ⓑ 覆盖 两份分类(不连库 · 单测钉判据).

    `cards` = 庭写的票卡判断栏的码(服务日 = 庭日下一个交易日)· None = 读不到 ⇒ 无决策又无答复行的必答票判不出(不判红)。
    `texts_complete=False`(终稿与 segB 缺其一)⇒ 找不到答复行的必答票判不出,不判红 ——
    答复行可能只写在缺的那一份里。
    """
    readable = [s for s in sources if s.codes is not None]
    unreadable = [s for s in sources if s.codes is None]
    # ⓐ 只认会改变「在不在面里 / 有没有通道」的来源读不到;线卡龙头读不到只让 ⓑ 少一源
    face_blind = [s for s in unreadable if s.in_face or s.key in _CHANNEL_SOURCES]
    face: dict[str, list[str]] = {}
    for s in readable:
        if not s.in_face:
            continue
        for c in sorted(s.codes or ()):
            face.setdefault(c, []).append(s.key)

    by_code: dict[str, list[dict[str, Any]]] = {}
    for r in decisions:
        if r.get("decision_class") == "candidate_verdict":
            by_code.setdefault(str(r["code"]), []).append(r)
    in_face: dict[str, list[str]] = {}
    channel: dict[str, str] = {}
    out: dict[str, str] = {}
    undetermined: dict[str, str] = {}
    for code in sorted(by_code):
        rows = by_code[code]
        if code in face:
            in_face[code] = face[code]
            continue
        buy = [r for r in rows if str(r.get("action")) in BUY_ACTIONS]
        brief = " / ".join(f"{r.get('action')}·{str(r.get('decision_id') or '')[:8]}" for r in rows)
        if buy and code in BETA_REBOUND_ETFS:
            # 恐慌腿(DEC-338 · 夜里唯一的买入决定 · 写口已核恐慌格)· 宽基 ETF 本来就不在任何候选面来源里
            channel[code] = f"恐慌腿({brief} · 宽基 ETF · DEC-338)"
            continue
        if holdings is not None and code in holdings:
            channel[code] = f"在场持仓({brief})"
            continue
        if not buy and recheck is not None and code in recheck:
            # ③ 昨庭 observe / reject 复核格(DEC-262 C1):spec 只要求写新行、不要求指回昨晚那条 ⇒ 不带 parent
            #   也是通道(10-13 夜 9 只被误判越出);买入照旧不豁免(上面 buy 非空就走不到这里)
            channel[code] = f"昨庭复核格({brief} · DEC-262 C1)"
            continue
        if not buy and falsified is not None and code in falsified:
            # ④ verdict_falsified 待裁(DEC-262 C1):队列口径「同票落新裁决即算答了 · 不靠 parent」⇒ 不带 parent 也是通道
            channel[code] = f"证伪待裁答复({brief} · DEC-262 C1)"
            continue
        if not buy and strongest is not None and code in strongest:
            channel[code] = f"研判场最强票答复({brief} · DEC-287 C-4)"
            continue
        if not buy and all(r.get("parent_id") for r in rows):
            p = rows[-1]
            channel[code] = (
                f"答复通道({brief} · parent {p.get('parent_task') or '?'}·"
                f"{str(p.get('parent_id') or '')[:8]})"
            )
            continue
        # 找不到 ≠ 越出:有来源读不到(它可能就在那一源里)· 持仓读不到(它可能是加仓议案)·
        # 有来源是近似重建(开庭那一刻它可能在队列里、而现值已被后来的夜改掉)⇒ 判不出
        approx = [s for s in readable if s.approx]
        if face_blind:
            undetermined[code] = f"{brief} · {'、'.join(s.label for s in face_blind)}读不到"
        elif holdings is None:
            undetermined[code] = f"{brief} · 持仓读不到"
        elif approx:
            undetermined[code] = f"{brief} · {'、'.join(s.label for s in approx)}为近似重建"
        else:
            out[code] = brief

    must: dict[str, list[str]] = {}
    exact_keys = {s.key for s in readable if not s.approx}
    for s in readable:
        if s.must_answer:
            for c in sorted(s.codes or ()):
                must.setdefault(c, []).append(s.key)
    answered = {str(r["code"]) for r in decisions if r.get("decision_class") in ANSWER_CLASSES}
    carded = {str(c) for c in cards} if cards is not None else set()
    pending = {c for c in must if c not in answered and c not in carded}
    hits = reject_line_hits(texts, pending) if texts is not None else {}
    unanswered = [c for c in sorted(pending) if c not in hits]
    # 票卡读不到 ⇒ 无决策又无答复行的票可能写了票卡 ⇒ 判不出
    judged = texts is not None and texts_complete and cards is not None
    coverage = {
        "verdict": sorted(c for c in must if c in answered),
        "card": sorted(c for c in must if c not in answered and c in carded),
        "reject_line": {c: hits[c] for c in sorted(pending) if c in hits},
        # 至少一个**精确**来源把它端上庭 ⇒ 红;只有近似来源撑着 ⇒ 单列,不判红
        "missing": {c: must[c] for c in unanswered if judged and set(must[c]) & exact_keys},
        "approx_missing": {
            c: must[c] for c in unanswered if judged and not set(must[c]) & exact_keys
        },
        "undetermined": {c: must[c] for c in unanswered if not judged},
    }
    subset = {"in_face": in_face, "channel": channel, "out": out, "undetermined": undetermined}
    # 🔴 台账 #1134 ④(2026-11-11 · 周会 11-08 D2):DEC-327 新版卡只印「龙头留席 n/m · 研判场最强票 n/m」,
    #   必答三类里的「持仓」(段 A 每仓必答一格 · CLAUDE.md 哲学 7)没有那一行 ⇒ 持仓漏裁卡面看不见。
    #   裁完 = 那一夜该仓有 `portfolio_action` 决策(段 A 的 hold / trim / reduce / sell / clear 都落这一类)。
    #   持仓读不到 ⇒ None(卡面印「判不出」,不印 0/0)。只印读数,不进红绿判据(判据改动另走拍板)。
    holdings_cov: dict[str, Any] | None = None
    if holdings is not None:
        ruled = {str(r["code"]) for r in decisions if r.get("decision_class") == "portfolio_action"}
        holdings_cov = {
            "n": len(holdings),
            "ruled": sorted(c for c in holdings if c in ruled),
            "left": sorted(c for c in holdings if c not in ruled),
        }
    red = bool(out) or bool(coverage["missing"])
    partial = (
        bool(unreadable)
        or bool(undetermined)
        or not judged
        or holdings is None
        or bool(coverage["approx_missing"])
    )
    return {
        "status": "red" if red else ("partial" if partial else "ok"),
        "subset": subset,
        "coverage": coverage,
        "must_n": len(must),
        "verdict_n": len(by_code),
        "holdings_coverage": holdings_cov,
    }


# ────────────────────────────── 渲染 ──────────────────────────────


_SOURCE_LABELS = {
    "suggest_ft": "研判场建议·fast_track",
    "suggest_block": "研判场终稿建议进庭块",
    "queue_inherit": "庭死继承",
    "queue_reached": "到价等庭",
    "seats": "簇上桌成员",
    "board": "方向内点火榜",
    "line_leaders": "研判场线卡龙头(必答 · 庭 spec §2.1)",
    "leader_seats": "主线龙头留席(必答 · DEC-327)",
    "strongest_pick": "研判场线级最强票(必答 · DEC-327 · DEC-330 B1)",
    "pullback_window": "研究回踩窗(许可面 · DEC-327)",
    "mainline_wave": "簇外同波龙头(许可面 · DEC-327)",
    "mainline_offpage_high": "簇外高标(许可面 · DEC-276)",
    "mainline_page": "市场主线页成员(许可面 · DEC-233)",
    "board_movers": "强概念大涨不封板(许可面 · 设计稿 M4-5)",
    "emergent": "冒头线龙头 / 前排(许可面 · 整链 1.2 · DEC-331)",
}


def render_lines(res: dict[str, Any]) -> tuple[list[str], bool]:
    """卡面 / 日报共用的行 · 返 (lines, 是否红)."""
    head = f"⚖️ 候选面机械核(N3 ⊆ + 覆盖 · 庭日 {res.get('court_day')})"
    st = res.get("status")
    if st == "skip":
        return [f"{head}:{res.get('why')}"], False
    if st == "unchecked":
        return [f"{head}:⚠️ 未核 —— {res.get('why')}(不是全绿)"], False
    names: dict[str, str] = res.get("names") or {}
    sub = res.get("subset") or {}
    cov = res.get("coverage") or {}
    out = sub.get("out") or {}
    missing = cov.get("missing") or {}
    tag = {"red": "🔴", "partial": "🟡 部分未核", "ok": "✅"}.get(str(st), "❓")
    lines = [
        f"{head} · {tag}"
        + (f" · 越出 {len(out)}" if out else "")
        + (f" · 必答未答 {len(missing)}" if missing else "")
    ]
    if out:
        lines.append(
            "  🔴 越出候选面(买入类或无通道 · N3):"
            + " · ".join(
                f"{c}{(' ' + names[c]) if names.get(c) else ''}({v})"
                for c, v in list(out.items())[:CARD_NAME_CAP]
            )
        )
    if missing:
        lines.append(
            "  🔴 必答未答(无票卡判断栏 · 无庭日决策 · 终稿与分段无答复行):"
            + " · ".join(
                f"{c}{(' ' + names[c]) if names.get(c) else ''}〔{'+'.join(_SOURCE_LABELS.get(k, k) for k in ks)}〕"
                for c, ks in list(missing.items())[:CARD_NAME_CAP]
            )
        )
    in_face = sub.get("in_face") or {}
    channel = sub.get("channel") or {}
    und = sub.get("undetermined") or {}
    lines.append(
        f"  ⊆ 庭日 verdict {res.get('verdict_n', 0)} 只:候选面内 {len(in_face)}"
        + (
            f" · 通道 {len(channel)}(" + " · ".join(f"{c} {v}" for c, v in channel.items()) + ")"
            if channel
            else ""
        )
        + (
            f" · ⚠️ 判不出 {len(und)}(" + " · ".join(f"{c} {v}" for c, v in und.items()) + ")"
            if und
            else ""
        )
    )
    rl = cov.get("reject_line") or {}
    cd = cov.get("card") or []
    cu = cov.get("undetermined") or {}
    am = cov.get("approx_missing") or {}
    # 必答各类(线卡龙头 · 留席 · 研判场线级最强票)各自答完率(能为假的数:分母 = 那夜该类只数 · 分子 = 有票卡 / 决策 / 答复行)
    _ans = set(cov.get("verdict") or []) | set(cd) | set(rl)
    # 台账 #1134 ④ · 必答三类的第一类:持仓(段 A)裁完 n/m(分母 = 开庭那一刻在场持仓 · 分子 = 有 portfolio_action)
    if "holdings_coverage" in res:
        _hc = res.get("holdings_coverage")
        if _hc is None:
            lines.append("  ⚖️ 持仓 裁完 判不出(持仓读不到)")
        elif _hc.get("n"):
            _hleft = list(_hc.get("left") or [])
            lines.append(
                f"  ⚖️ 持仓 裁完 {len(_hc.get('ruled') or [])}/{_hc['n']}"
                + ("" if not _hleft else f" · 🔴 未裁 {_hleft[:CARD_NAME_CAP]}")
            )
        else:
            lines.append("  ⚖️ 持仓 裁完 0/0(开庭时无在场持仓)")
    for _key, _name in (
        ("line_leaders", "线卡龙头"),
        ("leader_seats", "龙头留席"),
        ("strongest_pick", "研判场最强票"),
    ):
        _pt = next((s for s in res.get("sources") or [] if s.key == _key), None)
        if _pt is not None and _pt.codes is None and _key == "line_leaders":
            lines.append(f"  ⚖️ {_name} 答完 判不出(线卡判断栏读不到)")
        elif _pt is not None and _pt.codes:
            _left = sorted(c for c in _pt.codes if c not in _ans)
            lines.append(
                f"  ⚖️ {_name} 答完 {len(_pt.codes) - len(_left)}/{len(_pt.codes)}"
                + ("" if not _left else f" · 🔴 未答 {_left[:CARD_NAME_CAP]}")
            )
    lines.append(
        f"  覆盖 必答 {res.get('must_n', 0)} 只:票卡 {len(cd)} · 决策 {len(cov.get('verdict') or [])}"
        f" · 终稿答复行 {len(rl)}"
        + (
            f" · ⚠️ 判不出 {len(cu)}({res.get('texts_why') or '庭文本不全'} · "
            + " · ".join(list(cu)[:CARD_NAME_CAP])
            + ")"
            if cu
            else ""
        )
    )
    if am:
        lines.append(
            "  ⚠️ 未答但只由近似来源端上庭(非庭次日重建 · 不判红 · 人工核):"
            + " · ".join(
                f"{c}〔{'+'.join(_SOURCE_LABELS.get(k, k) for k in ks)}〕"
                for c, ks in list(am.items())[:CARD_NAME_CAP]
            )
        )
    if rl:
        lines.append(
            "  终稿答复行节选:"
            + " ‖ ".join(f"{c}「{v}」" for c, v in list(rl.items())[:CARD_NAME_CAP])
            + (f" …共 {len(rl)} 只" if len(rl) > CARD_NAME_CAP else "")
        )
    src_bits = []
    for s in res.get("sources") or []:
        n = "读不到" if s.codes is None else f"{len(s.codes)}"
        src_bits.append(f"{s.label} {n}" + ("(许可面 · 不计覆盖)" if s.key == "board" else ""))
    lines.append("  来源:" + " · ".join(src_bits))
    for s in res.get("sources") or []:
        if s.codes is None:
            lines.append(
                f"  ⚠️ 未核:{s.label} —— {s.why}"
                + ("(越出判定只对读得到的来源成立)" if s.in_face else "(必答覆盖少这一源)")
            )
        elif s.why:
            lines.append(f"  📐 {s.label}:{s.why}")
    for c in res.get("caveats") or []:
        lines.append(f"  📐 {c}")
    return lines, st == "red"


# ────────────────────────────── IO · 编排 ──────────────────────────────


def find_output(outputs_dir: Path, rel: str, *days: date) -> Path | None:
    """根目录优先,再找推送器副本 `archived/<YYYY-MM>/`(按给定日期所在月,庭日与次日可能跨月)."""
    bases = [outputs_dir] + [outputs_dir / "archived" / d.strftime("%Y-%m") for d in days]
    for base in bases:
        p = base / rel
        if p.is_file():
            return p
    return None


def _read_text(p: Path | None) -> str | None:
    if p is None:
        return None
    try:
        return p.read_text(encoding="utf-8", errors="replace")
    except OSError as e:
        logger.warning(f"court_face_check · 读取失败 {p} · {type(e).__name__}: {e}")
        return None


def _begin_read_only(conn: Any) -> None:
    conn.execute("SET TRANSACTION READ ONLY")
    conn.execute("SET LOCAL statement_timeout = 30000")


def _query(conn: Any, sql: str, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """一条 SELECT · 失败 rollback 并重开只读事务后抛出(调用方把那一个来源标读不到)."""
    try:
        cur = conn.execute(sql, params) if params is not None else conn.execute(sql)
        return [dict(r) for r in cur.fetchall()]
    except Exception:
        conn.rollback()
        _begin_read_only(conn)
        raise


def _guarded[T](conn: Any, fn: Callable[[], T]) -> T:
    """走游标的读(判断栏 / 线卡机器栏)· 失败同 `_query`:rollback 并重开只读事务后抛出."""
    try:
        return fn()
    except Exception:
        conn.rollback()
        _begin_read_only(conn)
        raise


def load_line_leaders(
    conn: Any, service_d: date, *, as_of: datetime
) -> tuple[set[str] | None, str]:
    """研判场线卡判断栏里的龙头 ⇒ (码集, 说明) · 只读 · 那晚一张线卡判断栏都没有 ⇒ (None, 原因)(读不到 ≠ 空).

    每张线卡取 `fields.roles` 里 `role='leader'` 的票;没写 leader 的线取线卡机器栏 `line.leader_code`
    (与夜版线卡同一把尺:`object_cards.line_ticks_close` · 数据日 = 服务日前一交易日);取不到的线不补,说明里写明几条。
    """
    from src.db.card_judgement import list_judgements
    from src.fetch.object_cards import line_ticks_close, prev_trading_day_db

    rows = [
        r
        for r in list_judgements(conn, service_date=service_d, kind="line")
        if str(r.get("by_task") or "") == SUGGEST_TASK
    ]
    if not rows:
        return None, f"服务日 {service_d} 无研判场线卡判断栏(读不到 ≠ 线卡龙头为空)"
    codes: set[str] = set()
    no_role: list[str] = []
    for r in rows:
        raw = r.get("fields")
        fields: Mapping[str, Any] = raw if isinstance(raw, Mapping) else {}
        leaders = {
            str(x.get("code"))
            for x in fields.get("roles") or []
            if isinstance(x, Mapping) and x.get("role") == LEADER_ROLE and x.get("code")
        }
        if leaders:
            codes |= leaders
        else:
            no_role.append(str(r.get("object_key")))
    machine: dict[str, str] = {}
    data_d: date | None = None
    if no_role:
        with conn.cursor(row_factory=dict_row) as cur:
            data_d = prev_trading_day_db(cur, service_d)
            ticks = line_ticks_close(cur, data_d, as_of, no_role) if data_d else {}
        for k in no_role:
            lc = str((ticks.get(k) or {}).get("leader_code") or "").strip()
            if lc:
                machine[k] = lc
        codes |= set(machine.values())
    why = f"线卡判断栏 {len(rows)} 张 · 写了龙头 {len(rows) - len(no_role)} 张 · 取机器龙头 {len(machine)} 张"
    lacking = [k for k in no_role if k not in machine]
    if lacking:
        where = (
            f"机器栏数据日 {data_d} 无这条线的收盘拍或龙头空"
            if data_d
            else "交易日历读不到 ⇒ 机器栏数据日判不出"
        )
        why += (
            f" · {len(lacking)} 条线没取到龙头({'、'.join(lacking[:CARD_NAME_CAP])}"
            + (" …" if len(lacking) > CARD_NAME_CAP else "")
            + f" · {where})"
        )
    return codes, why


def load_court_cards(conn: Any, service_d: date) -> set[str]:
    """庭写的票卡判断栏(`kind='stock'` ∧ `by_task='daily_council'` ∧ 服务日)的码 · 只读."""
    from src.db.card_judgement import list_judgements

    return {
        str(r.get("object_key"))
        for r in list_judgements(conn, service_date=service_d, kind="stock")
        if str(r.get("by_task") or "") == COURT_TASK
    }


def postflight_coverage(
    court_d: date,
    report_text: str,
    *,
    now: datetime | None = None,
    outputs_dir: Path = OUTPUTS_DIR,
    pack_dir: Path = PACK_DIR,
) -> dict[str, Any]:
    """庭收工自检用(用户2026-10-12 拍板 · DEC-285 ⑨):终稿还在草稿时就核(略).

    10-11 夜庭 12 只簇上桌成员无决策无落选行,收工 postflight PASS,08:50 状态卡才报 —— 庭早已收工。
    与全量核同一判据(`_check` · 不抄第二份):正在写的终稿草稿当作终稿读(根目录终稿此刻还不存在)。
    返 `missing`(精确来源端上庭 ∧ 无票卡 ∧ 无决策 ∧ 无答复行)与名字,`card` = 靠庭写的票卡判断栏答了的必答票;
    判不出 / 非开庭夜 ⇒ status 写明,不拦。
    """
    n = now or now_cn()
    if not _is_council_night(court_d):
        return {"status": "skip", "why": "非开庭夜", "missing": {}, "card": [], "names": {}}
    try:
        res = _check(
            court_d, now=n, outputs_dir=outputs_dir, pack_dir=pack_dir, report_text=report_text
        )
    except Exception as e:  # noqa: BLE001 · 自检面自己挂了只如实说没核
        return {
            "status": "unchecked",
            "why": f"{type(e).__name__}: {e!s:.120}",
            "missing": {},
            "card": [],
            "names": {},
        }
    cov = res.get("coverage") or {}
    return {
        "status": res.get("status"),
        "missing": {
            c: [_SOURCE_LABELS.get(k, k) for k in ks]
            for c, ks in (cov.get("missing") or {}).items()
        },
        "card": list(cov.get("card") or []),
        "names": dict(res.get("names") or {}),
        "why": str(res.get("texts_why") or ""),
    }


def _check(
    court_d: date,
    *,
    now: datetime,
    outputs_dir: Path,
    pack_dir: Path,
    report_text: str | None = None,
) -> dict[str, Any]:
    ymd = court_d.strftime("%Y%m%d")
    d1 = court_d + timedelta(days=1)
    caveats: list[str] = []
    # 庭的候选必答面 = 研判场线卡龙头 · 主线龙头留席 · 研判场终稿线级最强票(庭 spec §2.1 · 持仓归段 A);其余是许可面
    sources = {
        "line_leaders": FaceSource(
            "line_leaders", _SOURCE_LABELS["line_leaders"], True, in_face=False
        ),
        "suggest_ft": FaceSource("suggest_ft", _SOURCE_LABELS["suggest_ft"], False),
        "suggest_block": FaceSource("suggest_block", _SOURCE_LABELS["suggest_block"], False),
        "queue_inherit": FaceSource("queue_inherit", _SOURCE_LABELS["queue_inherit"], False),
        "queue_reached": FaceSource("queue_reached", _SOURCE_LABELS["queue_reached"], False),
        "seats": FaceSource("seats", _SOURCE_LABELS["seats"], False),
        "board": FaceSource("board", _SOURCE_LABELS["board"], False),
        "leader_seats": FaceSource("leader_seats", _SOURCE_LABELS["leader_seats"], True),
        "strongest_pick": FaceSource(
            "strongest_pick", _SOURCE_LABELS["strongest_pick"], True, in_face=False
        ),
        "pullback_window": FaceSource("pullback_window", _SOURCE_LABELS["pullback_window"], False),
        "mainline_wave": FaceSource("mainline_wave", _SOURCE_LABELS["mainline_wave"], False),
        # DEC-276:簇外高标 = 许可面(占到留席的已在 prerank_top 必裁里)
        "mainline_offpage_high": FaceSource(
            "mainline_offpage_high", _SOURCE_LABELS["mainline_offpage_high"], False
        ),
        # DEC-233:市场主线页成员 = 许可面(占到龙头留席的已在 leader_seats 必答里 · DEC-327 A-2)
        "mainline_page": FaceSource("mainline_page", _SOURCE_LABELS["mainline_page"], False),
        # 设计稿 DESIGN-2026-10-20 M4-5:强概念大涨不封板 = 许可面
        "board_movers": FaceSource("board_movers", _SOURCE_LABELS["board_movers"], False),
        # 整链 1.2 / 1.4(DEC-331):冒头线龙头 / 前排 = 许可面(庭裁它不判越出候选面)
        "emergent": FaceSource("emergent", _SOURCE_LABELS["emergent"], False),
    }

    # ── 文件面:研判场终稿「建议进庭」块 · 证据包两页 · 庭终稿与分段 ──
    mr_text = _read_text(find_output(outputs_dir, f"{SUGGEST_TASK}-{ymd}-final.md", court_d, d1))
    if mr_text is None:
        sources["suggest_block"].why = f"{SUGGEST_TASK}-{ymd}-final.md 不存在"
    else:
        blk = parse_suggest_block(mr_text)
        if blk is None:
            sources["suggest_block"].why = f"研判场终稿无「{SUGGEST_HEADING}」标题"
        else:
            sources["suggest_block"].codes = blk
    # ⑤ 通道:研判场终稿 `STRONGEST_PICK:` 行(庭写口 `line_level_picks` / `line_pick_coverage_errs` 同一个解析器)· 终稿缺 ⇒ 通道判不出
    strongest: set[str] | None = None
    if mr_text is not None:
        from src.db.battle_plan import strongest_pick_tiers

        # 🔴 DEC-330 B1:必答只给线级最强票(研判场 `pick_kind` ∈ main / line);研究方向席的最强票是许可面 ——
        #    答复通道照旧对全部最强票开(庭裁了它的 observe / reject 不算越出候选面)
        line_picks, research_picks = strongest_pick_tiers(mr_text)
        strongest = line_picks | research_picks
        # 终稿在而没有 `STRONGEST_PICK:` 行(新体制终稿不写它)⇒ (set(), set()) = 空集,不是读不到
        sources["strongest_pick"].codes = line_picks
    else:
        caveats.append("研判场终稿缺 ⇒ 最强票答复通道判不出")
        sources["strongest_pick"].why = f"{SUGGEST_TASK}-{ymd}-final.md 不存在"
    pack_p = pack_dir / f"evidence_pack-{ymd}.md"
    pack_text = _read_text(pack_p if pack_p.is_file() else None)
    if pack_text is None:
        for k in ("board", "seats"):
            sources[k].why = f"{pack_p.name} 不存在"
    else:
        for k, parser in (("board", parse_board), ("seats", parse_seats)):
            codes, why = parser(pack_text)
            sources[k].codes, sources[k].why = codes, why
    court_final, seg_b, seg_c = (
        _read_text(find_output(outputs_dir, rel, court_d, d1))
        for rel in (
            f"{COURT_TASK}-{ymd}-final.md",
            f"_work/{COURT_TASK}-{ymd}-segB.md",
            f"_work/{COURT_TASK}-{ymd}-segC.md",
        )
    )
    if court_final is None and report_text:
        court_final = report_text  # 收工自检:终稿还在 `_work/…final.draft.md`,用正在核的那份
    texts: list[str] | None = [t for t in (court_final, seg_b, seg_c) if t is not None] or None
    texts_why = " · ".join(
        f"{name} 读不到" for name, t in (("终稿", court_final), ("segB", seg_b)) if t is None
    )

    # ── PG 面(一个只读事务)──
    holdings: set[str] | None = None
    names: dict[str, str] = {}
    with db_session() as conn:
        _begin_read_only(conn)
        lo = datetime.combine(court_d, time(18), tzinfo=_CN)
        rows = _query(conn, _SQL_COURT_DECISIONS, {"lo": lo, "hi": lo + timedelta(days=2, hours=6)})
        decisions = attribute_court_rows(rows, court_d)
        created = [r["created_at"] for r in decisions if isinstance(r.get("created_at"), datetime)]
        cutoff = min(created) if created else now
        run_date = cutoff.astimezone(_CN).date()
        if now.astimezone(_CN).date() != run_date:
            # 08:50 / 18:20 都在开庭那一天跑 ⇒ 精确;别的日子跑,PG 现值可能已被后来的夜改写
            # (实测:09-13 庭重建出的 002396 是 09-16 才进 key_stocks 的;002897 的 fast_track 被 09-16 覆盖)
            for k in ("suggest_ft", "queue_inherit", "queue_reached"):
                sources[k].approx = True
            caveats.append(
                f"非庭次日现算(开庭 {run_date} · 现在 {now.astimezone(_CN).date()})"
                " ⇒ fast_track 与两行队列按 PG 现值近似重建:只由它们撑着的结论不判红"
            )
        service_d: date | None = None  # 庭日下一个交易日 = 线卡 / 票卡判断栏的服务日
        try:
            nxt = _query(conn, _SQL_NEXT_TRADING_DAY, {"d": court_d})
            days = {d1.isoformat()}
            if nxt and isinstance(nxt[0].get("d"), date):
                service_d = nxt[0]["d"]
                days.add(nxt[0]["d"].isoformat())
            sources["suggest_ft"].codes = {
                str(r["code"]) for r in _query(conn, _SQL_FAST_TRACK, {"days": sorted(days)})
            }
            sources["suggest_ft"].why = f"fast_track_date ∈ {{{', '.join(sorted(days))}}}"
        except Exception as e:  # noqa: BLE001 · 单源读失败只少这一源
            sources["suggest_ft"].why = f"读取失败 {type(e).__name__}"
        for key, kind in (("queue_inherit", QUEUE_KINDS[0]), ("queue_reached", QUEUE_KINDS[1])):
            try:
                sql = as_of_queue_sql(kind, cutoff=cutoff, run_date=run_date)
                sources[key].codes = {str(r["code"]) for r in _query(conn, sql)}
            except Exception as e:  # noqa: BLE001
                sources[key].why = f"按开庭时刻重建失败 {type(e).__name__}: {e!s:.80}"
        try:
            # 预裁行按庭日幂等键取(同夜各班刷新同一批行)· 留席 = `seat_picks` 选中的同波龙头 / 最高板(DEC-327 A-2)
            _pre_all = f"court_prerank:{court_d.isoformat()}:%"
            _seat = {str(r["code"]) for r in _query(conn, _SQL_PRERANK_SEATS, {"prefix": _pre_all})}
            if _seat or _query(conn, _SQL_PRERANK_TOP, {"prefix": _pre_all}):
                sources["leader_seats"].codes = _seat
            else:
                sources["leader_seats"].why = "那夜无预裁行(读不到 ≠ 留席为空)"
        except Exception as e:  # noqa: BLE001
            sources["leader_seats"].why = f"读取失败 {type(e).__name__}: {e!s:.80}"
        try:
            _pre = f"court_prerank:{court_d.isoformat()}:%"
            _any = _query(conn, _SQL_PRERANK_TOP, {"prefix": _pre}) or _query(
                conn, _SQL_PRERANK_WINDOW, {"prefix": _pre}
            )
            _win = {str(r["code"]) for r in _query(conn, _SQL_PRERANK_WINDOW, {"prefix": _pre})}
            if _any or _win:
                sources["pullback_window"].codes = _win
            else:
                sources["pullback_window"].why = "那夜无预裁行(读不到 ≠ 回踩窗为空)"
        except Exception as e:  # noqa: BLE001
            sources["pullback_window"].why = f"读取失败 {type(e).__name__}: {e!s:.80}"
        try:
            _pre = f"court_prerank:{court_d.isoformat()}:%"
            _wv = {
                str(r["code"]) for r in _query(conn, _SQL_PRERANK_WAVE_OUTSIDE, {"prefix": _pre})
            }
            if _wv or _query(conn, _SQL_PRERANK_TOP, {"prefix": _pre}):
                sources["mainline_wave"].codes = _wv
            else:
                sources["mainline_wave"].why = "那夜无预裁行(读不到 ≠ 簇外同波龙头为空)"
        except Exception as e:  # noqa: BLE001
            sources["mainline_wave"].why = f"读取失败 {type(e).__name__}: {e!s:.80}"
        try:
            _pre = f"court_prerank:{court_d.isoformat()}:%"
            _oh = {
                str(r["code"]) for r in _query(conn, _SQL_PRERANK_OFFPAGE_HIGH, {"prefix": _pre})
            }
            if _oh or _query(conn, _SQL_PRERANK_TOP, {"prefix": _pre}):
                sources["mainline_offpage_high"].codes = _oh
            else:
                sources["mainline_offpage_high"].why = "那夜无预裁行(读不到 ≠ 簇外高标为空)"
        except Exception as e:  # noqa: BLE001
            sources["mainline_offpage_high"].why = f"读取失败 {type(e).__name__}: {e!s:.80}"
        try:
            _pre = f"court_prerank:{court_d.isoformat()}:%"
            _mp = {str(r["code"]) for r in _query(conn, _SQL_PRERANK_MAINLINE, {"prefix": _pre})}
            if _mp or _query(conn, _SQL_PRERANK_TOP, {"prefix": _pre}):
                sources["mainline_page"].codes = _mp
            else:
                sources["mainline_page"].why = "那夜无预裁行(读不到 ≠ 主线页无成员)"
        except Exception as e:  # noqa: BLE001
            sources["mainline_page"].why = f"读取失败 {type(e).__name__}: {e!s:.80}"
        try:
            _pre = f"court_prerank:{court_d.isoformat()}:%"
            _bm = {
                str(r["code"]) for r in _query(conn, _SQL_PRERANK_BOARD_MOVERS, {"prefix": _pre})
            }
            if _bm or _query(conn, _SQL_PRERANK_TOP, {"prefix": _pre}):
                sources["board_movers"].codes = _bm
            else:
                sources["board_movers"].why = "那夜无预裁行(读不到 ≠ 新入口为空)"
        except Exception as e:  # noqa: BLE001
            sources["board_movers"].why = f"读取失败 {type(e).__name__}: {e!s:.80}"
        try:
            _pre = f"court_prerank:{court_d.isoformat()}:%"
            _em = {str(r["code"]) for r in _query(conn, _SQL_PRERANK_EMERGENT, {"prefix": _pre})}
            if _em or _query(conn, _SQL_PRERANK_TOP, {"prefix": _pre}):
                sources["emergent"].codes = _em
            else:
                sources["emergent"].why = "那夜无预裁行(读不到 ≠ 冒头线无前排)"
        except Exception as e:  # noqa: BLE001
            sources["emergent"].why = f"读取失败 {type(e).__name__}: {e!s:.80}"
        # 判断栏两样(服务日 = 庭日下一个交易日):研判场线卡龙头(必答来源)· 庭写的票卡(答复)
        cards: set[str] | None = None
        if service_d is None:
            sources["line_leaders"].why = "交易日历读不到 ⇒ 服务日(庭日下一个交易日)判不出"
            caveats.append("交易日历读不到 ⇒ 票卡判断栏判不出(无决策又无答复行的必答票不判红)")
        else:
            _sd = service_d
            try:
                lc, lwhy = _guarded(conn, lambda: load_line_leaders(conn, _sd, as_of=cutoff))
                sources["line_leaders"].codes, sources["line_leaders"].why = lc, lwhy
            except Exception as e:  # noqa: BLE001 · 单源读失败只少这一源
                sources["line_leaders"].why = f"读取失败 {type(e).__name__}: {e!s:.80}"
            try:
                cards = _guarded(conn, lambda: load_court_cards(conn, _sd))
            except Exception as e:  # noqa: BLE001
                caveats.append(
                    f"票卡判断栏读取失败 {type(e).__name__} ⇒ 无决策又无答复行的必答票判不出(不判红)"
                )
        try:
            holdings = {str(r["code"]) for r in _query(conn, _SQL_HOLDINGS_AT, {"cut": cutoff})}
        except Exception as e:  # noqa: BLE001
            caveats.append(f"持仓读取失败 {type(e).__name__} ⇒ 持仓通道判不出")
        recheck: set[str] | None = None
        try:
            from src.fetch.research_window import prev_court_review_codes

            recheck = prev_court_review_codes(conn, court_d)
            if recheck is None:
                caveats.append(
                    "交易日历读不到 ⇒ 昨庭复核格通道判不出(复核行若无 parent 会落「越出」)"
                )
        except Exception as e:  # noqa: BLE001 · 读不到只少这条通道
            caveats.append(f"昨庭复核名单读取失败 {type(e).__name__} ⇒ 复核格通道判不出")
        falsified: set[str] | None = None
        try:
            falsified = {
                str(r["code"]) for r in _query(conn, _SQL_VERDICT_FALSIFIED, {"d": court_d})
            }
        except Exception as e:  # noqa: BLE001 · 读不到只少这条通道
            caveats.append(f"证伪待裁名单读取失败 {type(e).__name__} ⇒ 该通道判不出")
        verdict = judge(
            list(sources.values()),
            decisions,
            holdings=holdings,
            texts=texts,
            texts_complete=not texts_why,
            recheck=recheck,
            falsified=falsified,
            strongest=strongest,
            cards=cards,
        )
        red_codes = sorted(set(verdict["subset"]["out"]) | set(verdict["coverage"]["missing"]))
        if red_codes:
            try:
                names = {
                    str(r["code"]): str(r.get("name") or "")
                    for r in _query(conn, _SQL_NAMES, {"codes": red_codes})
                }
            except Exception as e:  # noqa: BLE001 · 名字读不到只印码,不猜名
                logger.warning(f"court_face_check · 名字读取失败 · {type(e).__name__}: {e}")
    if texts_why:
        caveats.append(f"{texts_why} ⇒ 无票卡无决策又没找到答复行的必答票判不出(不判红)")
    blk, ft = sources["suggest_block"].codes, sources["suggest_ft"].codes
    if blk is not None and ft is not None and blk != ft:
        caveats.append(
            "研判场建议两形态不一致:"
            + (f"块有而未 fast_track {sorted(blk - ft)}" if blk - ft else "")
            + (" · " if blk - ft and ft - blk else "")
            + (f"fast_track 有而块无 {sorted(ft - blk)}" if ft - blk else "")
            + "(后者常是前一庭日标到同一执行日的票 · 庭 spec「命中今日」仍把它算进候选面)"
        )
    return {
        **verdict,
        "sources": list(sources.values()),
        "decisions_n": len(decisions),
        "cutoff": cutoff.astimezone(_CN).isoformat(timespec="seconds"),
        "names": names,
        "caveats": caveats,
        "texts_why": texts_why,
    }


__all__ = [
    "ANSWER_CLASSES",
    "postflight_coverage",
    "BUY_ACTIONS",
    "FaceSource",
    "LEADER_ROLE",
    "QUEUE_KINDS",
    "REJECT_MARKERS",
    "as_of_queue_sql",
    "attribute_court_rows",
    "heading_sections",
    "judge",
    "key_court_day",
    "load_court_cards",
    "load_line_leaders",
    "parse_board",
    "parse_seats",
    "parse_suggest_block",
    "reject_line_hits",
    "render_lines",
    "shadow_anchor_ok",
]
