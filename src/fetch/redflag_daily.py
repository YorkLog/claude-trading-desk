"""v6 机械红旗门 · 全市场每日 0-LLM(2026-08-27 · v6-construction 组A)

实现规格 = AUDIT-2026-08-27 §2 逐项裁定;表契约 = INTERFACES §2(migration 0163)。

## 三态铁规(RM2 疫苗)

每旗每票一行,state ∈ pass/flag/no_data(+rr_geometry 独占 uncomputable):
- **no_data 折叠成 pass = RM2 自我复刻**——每个旗函数必须显式写出「表内无行」的语义
  (absent=pass 还是 absent=no_data),detail 里给依据;
- hard 项 no_data = 不可下注(C 组闸门 18 读 severity+state);
- advisory 项 no_data = 上卡如实标缺维;
- severity 是行级列:同一旗因分档不同票不同(商誉降档/质押 30-50)。

## 错杀防线(AUDIT §2 量化证据,实现时的判据校准)

- 中报季 OCF<0 占 35.8% = 行业常态 ⇒ OCF 三角带金融/项目制/扩张三豁免,advisory 不 hard;
- 近 20 日主力净额为负占 68% ⇒ 资金腿 z/相对化,绝对符号禁当旗(swing_gate 非排雷,拍板 #7);
- 自家反证标杆 600276:四旗全命中而庭正确判 eligible RR 4.13 ⇒ OCF 挂持仓 kill 腿非资格硬闸;
- 方向外绝不可当雷(0823X);t20 基率 n<30 禁出旗;增收不增利绝不可 hard(周期底部=core 左侧买点)。

## 阈值

AUDIT §2 钦定值(50/30-50 等)直接引用;自定值全部登 constant_registry
(scripts/seed_constant_registry.py 同批 seed,const_key = 本文件同名常量)。

排序禁读旗扣分(DEC-198 排序只读 RR;advisory 禁进 F0 排序)。
"""

from __future__ import annotations

import contextlib
import json
from collections.abc import Callable
from datetime import date, timedelta
from typing import Any

from src.core.board_rules import is_risk_warning_name
from src.core.capital_flow import (  # PLAN 1.13 · 主力口径单一真相 · DEC-254 断供日补位
    FLOW_READ_VENDORS_SQL,
    MAIN_NET_INFLOW_SQL,
    dc_fill_note,
)
from src.core.const_probe import probe_gate, probe_value
from src.core.controller_status import derive_controller_status  # PLAN 1.14 · 三态派生单一真相
from src.core.logging import get_logger
from src.core.reading_calibers import CHIP_READ_LOOKBACK_DAYS, holders_trend, holders_trend_sql
from src.core.time_utils import today_cn
from src.db.pool import db_session
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")


REDFLAG_PLEDGE_HARD_PCT = 50.0  # audit:总股本质押 >50 = hard
REDFLAG_PLEDGE_ADV_PCT = 30.0  # audit:30-50 = advisory
REDFLAG_PLEDGE_CTRL_ADV_PCT = 80.0
REDFLAG_GOODWILL_HARD_RATIO = 1.0  # audit:商誉 ≥ 净资产 = hard
REDFLAG_GOODWILL_UPPER_RATIO = 0.5  # audit:50-100% 档默认 hard 带降档通道
REDFLAG_GOODWILL_ADV_RATIO = 0.3  # audit:30-50% = advisory
REDFLAG_GOODWILL_DOWNGRADE_DEBT_PCT = 50.0  # audit:降档条件 负债率 <50%
REDFLAG_OCF_RATIO_FLOOR = 0.30  # audit(600276 反证):OCF/归母 < 0.30 出 advisory 旗
REDFLAG_EXPANSION_REV_YOY_PCT = 30.0  # audit:扩张豁免 营收 yoy ≥ +30
REDFLAG_ONE_OFF_RATIO = 0.5  # seed:一次性损益占净利比 >50% 出旗
REDFLAG_REDUCTION_WINDOW_D = 90  # seed:减持观察窗
REDFLAG_REDUCTION_MAJOR_PCT = 1.0  # audit:大股东(实控人代理)累计减持 ≥1% 重旗
REDFLAG_REDUCTION_EXEC_MIN_PCT = 0.3  # seed:高管累计 <0.3% 小额不出旗
# 🆕 2026-08-30:实控人**本人/一致行动人**减持累计 ≥0.5 pct ⇒ 重旗。
#   为什么比 C 类(公司股东 1.0)低一半:C 类持股基数通常大得多(控股平台动辄 30-60 pct),
#   同样 1 个百分点对一个自然人是**大得多的相对减持**;而实控人亲自卖是内部人信号里最强的一种。
#   ⚠️ 这个数是拍的,**实测影响面 11 只重旗**(近 90 日窗口)· 要调看 detail 里的
#   `controller_self_reduce_pct` 分布,别凭感觉动。
REDFLAG_REDUCTION_CTRL_SELF_PCT = 0.5
REDFLAG_UNLOCK_WINDOW_D = 90  # seed:解禁前瞻窗
REDFLAG_UNLOCK_RATIO_FLAG_PCT = 10.0  # seed:窗内累计解禁 ≥10% 总股本出旗
REDFLAG_HOLDER_NUM_STALE_D = 120  # audit:户数快照龄 >120 天禁出旗(no_data)
REDFLAG_CONSENSUS_STALE_D = 60  # seed:共识快照龄 >60 天标陈旧
REDFLAG_T20_MIN_N = 30  # audit:t20 基率 n<30 禁出旗
REDFLAG_UNLOCK_HIST_READY_ROWS = 500  # seed:换源完成判据 = 过去180天 float_date 行数(旧 ann_date 增量 job 结构上拉不到历史段,只有回补能产生;2026-08-27 回补后实测 ~25 万行)
REDFLAG_AUDIT_SOURCE_READY_CODES = 3000  # seed:fina_audit 回补完成判据(完成前 ST 代理)
# #489(2026-09-08)· 非标审计意见**分两档**,不是一档 ——
#   此前判据 `bad_words = ("否定","无法表示")` 只认最严重的两类 ⇒ 全库 5,212 只里只 19 只命中,
#   而**另外 185 只带非标意见的票一个旗都不响**(保留意见 84 + 带强调事项段 101)。
#   「保留意见」在审计准则里是**明确的负面意见**(注册会计师认为财报某方面存在重大错报或范围受限),
#   与「标准无保留意见」同等对待 = 系统在暗雷面上只看得见最极端那一档。
REDFLAG_AUDIT_HARD_WORDS = ("否定", "无法表示")  # 不可下注档(原判据 · 不动)
REDFLAG_AUDIT_ADVISORY_WORDS = ("强调事项", "持续经营", "其他事项")  # 放行带标注档
REDFLAG_STOP_ATR_FLOOR_MULT = 1.0  # audit(DEC-198):止损宽度 ≥ 1×ATR20 波动率地板
# 🔴 **删除 `REDFLAG_FUND_Z_BASELINE_D = 60`(2026-08-29 · pending_work#265)**
#
# 那行写着「audit(08-19 拍板 z 榜同源):资金 z 基线 60 交易日」,而现查三件事全对不上:
#   ① 它是**死常量** —— 全仓 grep 只有定义那一行,资金腿的 SQL(现为 `_SQL_SWING_FUND_MKT`)
#      (`avg(win20) mu, stddev_samp(win20) sd ... GROUP BY code`)**无任何日期截断**,
#      基线用的是**全历史**,那个 60 从来没被实现过。
#   ② 台账条目写「constant_registry 登记 60 日基线 = 人机两套口径」**也是错的** ——
#      40 条常量里根本没有这个键(`redflag.*` 有 5 条,无 fund-z)。真实的病是
#      「代码常量 vs SQL 口径」+ 漏登,不是人机分裂。
#   ③ 它想达成的「z 榜同源」**早就达成了**:`sector_state._z_today`(板块轮动雷达)
#      用的同样是「20 日窗和相对自身**全历史**分布」(该函数 docstring 原文),
#      与本处逐字同构。**截到 60 日反而会打破同源**,而且会改变买入闸放行面
#      (条目自己实测:加截断后 pass 322→273,49 只稀疏票被筛掉)——
#      那是拍一个新参数,不是修 bug(`SAME_INDUSTRY_CAP` 先例:定值需分布证据)。
#
# ⇒ 删常量 + 把真实口径写在这里,并登记进 `constant_registry`(`redflag.FUND_Z_BASELINE`)。
#   **本处口径 = 全历史**(iFinD 个股资金流序列 · 2026-09-17 现查 06-09 起),
#   与 `sector_state` 同源。要改成滚动窗必须先有「被截掉那批票的 t20 表现」的分布证据。
# 资金窗行数:窗是 **ROWS 按行**不是按日历 ⇒ 缺失交易日不当 0 参与(不进聚合),
# 而是自动往前多取一天补足行数 ⇒ 样本数恒定、日历跨度会漂(detail 自报跨度)。
RADAR_FUND_WIN_ROWS = 20

FlagRow = dict[str, Any]  # state/severity/detail/report_period/data_as_of


@contextlib.contextmanager
def _session(conn: Any = None) -> Any:
    """有连接就用传进来的(票卡构建 · 证据包读方 · 调用方保证 dict_row)· 没给才自己取(旧调用方 · 手跑)."""
    if conn is not None:
        yield conn
        return
    with db_session() as c:
        yield c


# ────────────────────────────────────────────────────────────
# 基础设施
# ────────────────────────────────────────────────────────────


def _universe() -> dict[str, dict[str, Any]]:
    """未退市全 A = 红旗宇宙(退市票不进旗面)。"""
    with db_session() as conn:
        rows = conn.execute(
            "SELECT code, name, industry, market FROM stocks WHERE delist_date IS NULL"
        ).fetchall()
    return {r["code"]: dict(r) for r in rows}


def _upsert_flag(as_of: date, flag_id: str, rows: dict[str, FlagRow]) -> int:
    """单旗独立落盘(断流纪律:一旗挂不拖其他旗)。"""
    if not rows:
        return 0
    payload = [
        (
            as_of,
            code,
            flag_id,
            r["state"],
            r["severity"],
            json.dumps(r.get("detail"), ensure_ascii=False, default=str)
            if r.get("detail") is not None
            else None,
            r.get("report_period"),
            r.get("data_as_of"),
        )
        for code, r in rows.items()
    ]
    with db_session() as conn:
        cur = conn.cursor()
        cur.executemany(
            "INSERT INTO redflag_daily"
            " (as_of, code, flag_id, state, severity, detail, report_period, data_as_of)"
            " VALUES (%s,%s,%s,%s,%s,%s::jsonb,%s,%s)"
            " ON CONFLICT (as_of, code, flag_id) DO UPDATE SET"
            " state=EXCLUDED.state, severity=EXCLUDED.severity,"
            " detail=EXCLUDED.detail, report_period=EXCLUDED.report_period,"
            " data_as_of=EXCLUDED.data_as_of, computed_at=now()",
            payload,
        )
    return len(payload)


def _fill(
    uni: dict[str, dict],
    hits: dict[str, FlagRow],
    default_state: str,
    default_severity: str,
    default_detail: dict | None = None,
    report_period: str | None = None,
    data_as_of: date | None = None,
) -> dict[str, FlagRow]:
    """宇宙内未命中票补默认行(三态铁规:absent 语义显式化,谁调谁声明)。"""
    out = dict(hits)
    for code in uni:
        if code not in out:
            out[code] = {
                "state": default_state,
                "severity": default_severity,
                "detail": default_detail,
                "report_period": report_period,
                "data_as_of": data_as_of,
            }
    return out


#: 🔴 W1a(2026-11-23 · B2 §10):六处字面报告期('2024Q4' / '2025Q1' / '2025Q4' / 三年年报 / 分部三期)改成按 as_of 推。
#: 定期报告法定披露截止(交易所规则):年报 4-30(次年)· 一季报 4-30 · 半年报 8-31 · 三季报 10-31。
#: 「某期已可得」= as_of ≥ 该期截止日;口径不变:2026-11-23 推出来的期与改前字面值逐个相同(测试钉修前修后并排)。
REPORT_DEADLINES: dict[str, tuple[int, int]] = {
    "Q1": (4, 30),
    "Q2": (8, 31),
    "Q3": (10, 31),
    "Q4": (4, 30),
}


def _published(period: str, as_of: date) -> bool:
    """报告期 `YYYYQn` 截至 as_of 是否已过法定披露截止(Q4 的截止在次年)."""
    y, q = int(period[:4]), period[4:]
    m, d = REPORT_DEADLINES[q]
    return as_of >= date(y + 1 if q == "Q4" else y, m, d)


def report_periods_asof(as_of: date) -> dict[str, Any]:
    """六处报告期按 as_of 推(纯函数)· la = 已可得的最近年报年度.

    fs_floor(最新截面下界 · 原 '2024Q4')= la−1 年报 · ttm_floor(TTM 最新期下界 · 原 '2025Q1')= la 一季报 ·
    annual_floor(最新期下界 · 原 '2025Q4')= la 年报 · annual3(三年年报 · 原 2023~2025Q4)· segment3(最近三个已可得的厚期 Q2 / Q4 ·
    原 '2025Q2','2025Q4','2026Q2')。
    """
    la = as_of.year - 1 if _published(f"{as_of.year - 1}Q4", as_of) else as_of.year - 2
    thick = [
        f"{y}{q}"
        for y in range(la - 2, as_of.year + 1)
        for q in ("Q2", "Q4")
        if _published(f"{y}{q}", as_of)
    ]
    return {
        "fs_floor": f"{la - 1}Q4",
        "ttm_floor": f"{la}Q1",
        "annual_floor": f"{la}Q4",
        "annual3": (f"{la - 2}Q4", f"{la - 1}Q4", f"{la}Q4"),
        "segment3": tuple(thick[-3:]),
    }


def _latest_fs_map(
    cols: str, extra_where: str = "", *, as_of: date | None = None
) -> dict[str, dict]:
    """每票最新可得财报期截面(DISTINCT ON code,期字符串序 = 时间序)· 下界按 as_of 推(`report_periods_asof`)。"""
    sql = (
        "SELECT DISTINCT ON (code) code, report_period, announcement_date, "
        + cols
        + " FROM financial_statements WHERE report_period >= %(floor)s "
        + extra_where
        + " ORDER BY code, report_period DESC"
    )
    floor = report_periods_asof(as_of or today_cn())["fs_floor"]
    with db_session() as conn:
        rows = conn.execute(sql, {"floor": floor}).fetchall()
    return {r["code"]: dict(r) for r in rows}


def _f(v: Any) -> float | None:
    try:
        if v is None:
            return None
        f = float(v)
        return None if f != f else f
    except (TypeError, ValueError):
        return None


# ────────────────────────────────────────────────────────────
# A 类旗(hard 白名单五种客观状态)
# ────────────────────────────────────────────────────────────


def _flag_st_delist(as_of: date, uni: dict[str, dict]) -> dict[str, FlagRow]:
    """hard① ST/*ST/退市整理。源 = stocks.name 前缀(交易所风险警示改名制度 = 机械可判)。
    absent 语义:name 无前缀 = pass(名字就是状态本身,无缺位形态)。"""
    hits: dict[str, FlagRow] = {}
    for code, info in uni.items():
        if is_risk_warning_name(info.get("name")):
            hits[code] = {
                "state": "flag",
                "severity": "hard",
                "detail": {"name": info.get("name"), "basis": "exchange_risk_warning_prefix"},
                "report_period": None,
                "data_as_of": as_of,
            }
    return _fill(uni, hits, "pass", "hard", data_as_of=as_of)


def classify_audit_opinion(audit_result: str | None) -> tuple[str | None, str]:
    """审计意见字符串 → (severity, tier_label)· `#489` 治本(2026-09-08)。

    返回 `severity` ∈ {None(标准无保留 · 不出旗), "hard", "advisory"} 与一个可读档名。

    🔴 **判据必须锚定,不能用子串**(这条是本函数存在的全部理由):
    「**标准无保留意见**」这个字符串里**含有「保留意见」四个字**
    (「无**保留意见**」),「带强调事项段的无保留意见」同理。
    天真的 `"保留意见" in s` 会把全库 **5,008 只干净票一次性打成非标** ——
    而那个错法跟对的写法长得几乎一样。⇒ 「保留意见」必须写成
    「含『保留意见』**且不含**『无保留意见』」。

    2026-09-08 全库五种取值实测(`audit_opinion_annual` 每票最新期):

    | 取值 | 行数 | 本函数判 |
    |---|---:|---|
    | 标准无保留意见 | 5,008 | None(不出旗) |
    | 带强调事项段的无保留意见 | 101 | advisory |
    | 保留意见 | 84 | advisory |
    | 无法表示意见 | 18 | hard |
    | 否定意见 | 1 | hard |

    ⚠️ **认不出的取值判 advisory,不判「干净」** —— 把没见过的意见类型折叠成「标准无保留」
    正是本轮全域在治的机器①(缺失/未知被渲染成一个确定的好消息)。detail 里带
    `unrecognized` 标记,让它在日报上可见而不是消失。
    """
    if not audit_result:
        return None, "no_row"
    s = str(audit_result).strip()
    if any(w in s for w in REDFLAG_AUDIT_HARD_WORDS):
        return "hard", s
    # 🔴 锚定:含「保留意见」且**不含**「无保留意见」才是真·保留意见
    if "保留意见" in s and "无保留意见" not in s:
        return "advisory", s
    if any(w in s for w in REDFLAG_AUDIT_ADVISORY_WORDS):
        return "advisory", s
    if "无保留意见" in s:
        return None, s  # 标准无保留(或未带强调事项的无保留)= 干净
    return "advisory", f"unrecognized:{s}"  # 认不出 ⇒ 可见,不折叠成干净


#: 立案腿亮旗时写进明细的一句(台账 #1294 · 读方靠它分清这面旗的两条腿)· 两条腿各写各认的词(与下面两条 SQL 的 LIKE 词同序 ·
#: 用例 `test_filing_note_names_each_legs_own_words` 钉 · 第二轮 R10:原先一句写三个词,而快讯腿只认前两个)
FILING_NOTE = (
    "这面旗因立案腿亮(近 365 天 · 快讯标题含 立案调查 / 立案告知 · 公告标题含 立案告知 / 立案调查 / 调查通知书)"
    "· 与审计意见那一格无关 · 结案与否这里不判"
)


def _flag_audit_opinion(as_of: date, uni: dict[str, dict]) -> dict[str, FlagRow]:
    """② 财务类立案未结案 / **非标审计意见分两档**(媒体质疑类不在此旗)。

    🔴 **2026-09-08 `#489` 治本 —— 这道旗此前只看得见最极端那一档**:
    判据是 `bad_words = ("否定","无法表示")`,全库 5,212 只里只 **19** 只命中,
    而带非标意见的另外 **185** 只(保留意见 84 + 带强调事项段 101)**一个旗都不响**。

    现在分档(`classify_audit_opinion` · 判据锚定见那里,子串匹配会误伤 5,008 只):
    * **hard**(不可下注)= 否定意见 / 无法表示意见 —— **原判据一个字没放宽**
    * **advisory**(放行带标注 · 上桌必答 · 庭可举证推翻)= 保留意见 / 带强调事项段 / 认不出的取值

    ⚠️ **为什么不直接扩 hard 档**:hard 命中 = 不可下注(闸门 18),把 185 只票一次性
    打成 hard 是**误伤不是修复**。`redflag_gate` 对 advisory 的语义是「放行带标注」,
    这正是「让它可见」与「不许它替用户做决定」之间的那一档。

    🔑 **如果这道闸是错的会长什么样**(§0.2 新闸三件之三):
    若 advisory 档方向反了,则**被标注的那批票 t20 平均跑赢没被标注的那批** ——
    审计非标本该是负面信号,跑赢即证伪。校准载体 = 18:20 运维日报的非标意见行
    (今天几只 / 分别哪一档)+ `redflag_daily` 表的历史行(可回溯复算)。


    腿1 审计意见:audit_opinion_annual(tushare fina_audit 逐票回补)。
    覆盖 < REDFLAG_AUDIT_SOURCE_READY_CODES 期间用 ST 状态代理(审计否定/无法表示
    → 交易所强制 ST 是上市规则),detail 标 proxy;回补完成自动切真值(合法分期:
    真阻塞=接口逐票权限 · 真子集=同一判据的弱形态 · 解药自产=回补脚本在跑)。
    腿2 立案调查:cls_telegraph 近 365 天关键词「立案调查|立案告知」匹配票名。
    absent 语义(真值模式):表无行且 list_date ≤ 上年末 = 真缺(no_data);
    list_date > 上年末 = 次新股结构性无年报意见 = pass + not_applicable 标
    (hard-no_data 挡「拿不到坏意见记录」的老票,不挡「本就不该有记录」的新票);
    代理模式:非 ST ∧ 无立案快讯 = pass(detail 标 proxy 依据)。"""
    with db_session() as conn:
        cov = conn.execute("SELECT count(DISTINCT code) c FROM audit_opinion_annual").fetchone()
        audit_ready = (cov["c"] if cov else 0) >= REDFLAG_AUDIT_SOURCE_READY_CODES
        opinions: dict[str, dict] = {}
        list_dates: dict[str, Any] = {}
        if audit_ready:
            rows = conn.execute(
                "SELECT DISTINCT ON (code) code, report_period, audit_result"
                " FROM audit_opinion_annual ORDER BY code, report_period DESC"
            ).fetchall()
            opinions = {r["code"]: dict(r) for r in rows}
            ld_rows = conn.execute(
                "SELECT code, list_date FROM stocks WHERE delist_date IS NULL"
            ).fetchall()
            list_dates = {r["code"]: r["list_date"] for r in ld_rows}
        # 立案关键词腿(快讯弱源,如实标;matched_codes 为采集侧已匹配票码数组)
        # 台账 #1294(2026-11-24):每只票带回**最近那一条**的日期与标题(原先只取票码)—— 明细里只有 `filing_leg` 与
        #   审计腿的「标准无保留意见」并排,读方(研判场压测席 11-23 夜 · 000603)读成「把快讯里的审计词当成了非标意见 = 误报」
        cls = conn.execute(
            "SELECT DISTINCT ON (c.code) c.code,"
            " (t.publish_ts AT TIME ZONE 'Asia/Shanghai')::date AS on_date, t.title"
            " FROM cls_telegraph t CROSS JOIN LATERAL unnest(t.matched_codes) AS c(code)"
            " WHERE t.publish_ts >= %s AND t.matched_codes IS NOT NULL"
            " AND (t.title LIKE %s OR t.title LIKE %s)"
            " ORDER BY c.code, t.publish_ts DESC",
            (as_of - timedelta(days=365), "%立案调查%", "%立案告知%"),
        ).fetchall()
        # `#747` ①(2026-09-23):**公司公告腿**(`company_announcement` · iFinD 17:15 公司公告 job 的宇宙)——
        #   证监会《立案告知书》是公告不是快讯,603636 南威软件 07-10 那份快讯腿结构上看不见。
        #   ⚠️ 本表 2026-08-24 起才有行且只覆盖公告 job 的宇宙 ⇒ 更早的立案本腿也看不见,如实标 `filing_legs`。
        ann = conn.execute(
            "SELECT DISTINCT ON (code) code, ann_date AS on_date, title FROM company_announcement"
            " WHERE ann_date >= %s AND (title LIKE %s OR title LIKE %s OR title LIKE %s)"
            " ORDER BY code, ann_date DESC",
            (as_of - timedelta(days=365), "%立案告知%", "%立案调查%", "%调查通知书%"),
        ).fetchall()
    filed_cls = {r["code"]: r for r in cls}
    filed_ann = {r["code"]: r for r in ann}
    filed = set(filed_cls) | set(filed_ann)

    hits: dict[str, FlagRow] = {}
    for code, info in uni.items():
        det: dict[str, Any] = {}
        state = "pass"
        # 默认 hard:立案腿与 no_data 都是 hard 语义(三态铁规 · no_data 折叠成 pass = RM2 自我复刻)
        sev = "hard"
        if code in filed:
            state = "flag"
            det["filing_leg"] = (
                "company_announcement_title_365d"
                if code in filed_ann
                else "cls_telegraph_keyword_365d"
            )
            # 台账 #1294:命中的那一条原样带上(公告腿优先 · 与 `filing_leg` 同一条)—— 这面旗有两条腿(立案 / 审计意见),
            #   因立案腿亮旗时读方要看得出是立案、是哪一条,而不是去对审计意见那一格
            _src = filed_ann.get(code) or filed_cls.get(code) or {}
            det["filing_date"] = str(_src.get("on_date") or "")[:10] or None
            det["filing_title"] = str(_src.get("title") or "")[:120] or None
            det["filing_note"] = FILING_NOTE
        if audit_ready:
            op = opinions.get(code)
            if op is None:
                ld_val: date | None = list_dates.get(code)
                prior_year_end = date(as_of.year - 1, 12, 31)
                if ld_val is not None and ld_val > prior_year_end:
                    det["audit_leg"] = "not_applicable_new_listing"
                    det["list_date"] = str(ld_val)
                elif state != "flag":
                    state = "no_data"
                    det["audit_leg"] = "no_annual_opinion_row"
            else:
                det["audit_result"] = op["audit_result"]
                det["report_period"] = op["report_period"]
                # #489 · 非标意见分两档(hard = 否定/无法表示 · advisory = 保留/强调事项)
                op_sev, op_label = classify_audit_opinion(op["audit_result"])
                if op_sev is not None:
                    state = "flag"
                    det["audit_opinion_tier"] = op_sev
                    det["audit_opinion_label"] = op_label
                    # 立案腿已 hard 时不因审计腿是 advisory 而降档
                    if op_sev == "advisory" and code not in filed:
                        sev = "advisory"
        else:
            # ST 代理期:审计腿借 st 前缀(上市规则机械映射),如实标 proxy
            det["audit_leg"] = "proxy_st_status_backfilling"
            name = (info.get("name") or "").upper()
            if name.startswith(("ST", "*ST")):
                det["proxy_hit"] = info.get("name")
        if state != "pass" or det.get("proxy_hit") or "not_applicable" in str(det.get("audit_leg")):
            hits[code] = {
                "state": "flag" if (state == "flag" or det.get("proxy_hit")) else state,
                # #489 · proxy_hit(ST 代理)与 no_data 一律 hard;只有纯审计 advisory 档降级
                "severity": "hard" if det.get("proxy_hit") else sev,
                "detail": det,
                "report_period": det.get("report_period"),
                "data_as_of": as_of,
            }
    return _fill(
        uni,
        hits,
        "pass",
        "hard",
        default_detail={"audit_leg": "clear_or_proxy", "audit_ready": audit_ready},
        data_as_of=as_of,
    )


def _flag_pledge(as_of: date, uni: dict[str, dict]) -> dict[str, FlagRow]:
    """hard③ 总股本质押 >50 = hard;30-50 = advisory(AUDIT 分档)。

    源 = pledge_stat_weekly.pledge_ratio(BACKLOG-1241 实测裁定:share_pledge_history
    77.3% 票总股本反推离散 >5% 不自洽,弃用;周表 5 票抽核全部自洽到小数点后 3 位)。
    absent 语义:tushare pledge_stat 仅覆盖有质押公司 ⇒ 表无行 = 无质押 = pass。
    平仓公告腿:cls_telegraph 关键词「平仓」+票名,弱源如实标。"""
    with db_session() as conn:
        rows = conn.execute(
            "SELECT DISTINCT ON (code) code, end_date AS snapshot_date, pledge_ratio"
            " FROM pledge_stat_weekly ORDER BY code, end_date DESC"
        ).fetchall()
        cls = conn.execute(
            "SELECT DISTINCT unnest(matched_codes) AS code FROM cls_telegraph"
            " WHERE publish_ts >= %s AND matched_codes IS NOT NULL"
            " AND title LIKE %s AND title LIKE %s",
            (as_of - timedelta(days=180), "%质押%", "%平仓%"),
        ).fetchall()
    forced = {r["code"] for r in cls}
    hits: dict[str, FlagRow] = {}
    for r in rows:
        code = r["code"]
        if code not in uni:
            continue
        ratio = _f(r["pledge_ratio"])
        if ratio is None:
            continue
        det = {"pledge_ratio_pct": ratio, "source": "pledge_stat_weekly"}
        # `#747` ②(2026-09-23 · 603636 南威软件):表里**有行**(总股本质押 22.11%)却因低于 advisory 线不入 hits,
        #   `_fill` 给它贴了 `absent_in_pledge_stat_means_no_pledge` —— 「查到了、低于线」与「表里没有」两件事
        #   在 detail 上一模一样,读卡的人(与挑战 agent)据此判「数据源漏」。低于线的票如实写读数与线。
        #   ⚠️ 挑战 agent 引的「控股股东质押 79.50%」是**该股东持股口径**(质押股数 ÷ 其持股),本旗读的是
        #   **总股本口径**(pledge_stat_weekly.pledge_ratio),两个量不可混;股东口径的源在 DEC-230 §8.1 ② 换源(`#680`)。
        if ratio < REDFLAG_PLEDGE_ADV_PCT and code not in forced:
            hits[code] = {
                "state": "pass",
                "severity": "hard",
                "detail": {
                    **det,
                    "basis": "below_advisory_line",
                    "advisory_line_pct": REDFLAG_PLEDGE_ADV_PCT,
                    "hard_line_pct": REDFLAG_PLEDGE_HARD_PCT,
                    "caliber": "total_share(总股本口径 · 非控股股东持股口径)",
                },
                "report_period": None,
                "data_as_of": r["snapshot_date"],
            }
            continue
        if code in forced:
            det["forced_liquidation_news"] = True
        probe_gate(  # ISSUE-0817C 轨2
            "redflag.PLEDGE_HARD_PCT",
            value=ratio,
            threshold=REDFLAG_PLEDGE_HARD_PCT,
            hit=(ratio > REDFLAG_PLEDGE_HARD_PCT or code in forced),
            forced=(code in forced),
        )
        if ratio > REDFLAG_PLEDGE_HARD_PCT or code in forced:
            hits[code] = {
                "state": "flag",
                "severity": "hard",
                "detail": det,
                "report_period": None,
                "data_as_of": r["snapshot_date"],
            }
        elif ratio >= REDFLAG_PLEDGE_ADV_PCT:
            hits[code] = {
                "state": "flag",
                "severity": "advisory",
                "detail": det,
                "report_period": None,
                "data_as_of": r["snapshot_date"],
            }
    # 第二腿(2026-09-23 · `#747` ②):控股股东 / 实控人**持股口径** —— 源 `pledge_holder_latest`
    # (tushare pledge_detail 每只票每位股东**最新公告行**的 质押总数 ÷ 持股总数 · 17:35 `tushare_pledge_holder` 写 · 宇宙 = 研究面)。
    # 与总股本口径是两个量:603636 总股本 22.11% 低于线,实控人持股口径 66.27%。advisory 不进 hard(放行带标注 · 庭可举证推翻)。
    try:
        ctrl_rows = _controller_pledge_rows()
    except Exception as e:  # noqa: BLE001 · 第二腿读失败只少这一腿(留痕)
        logger.warning(f"redflag pledge · 控股股东口径腿读失败 · {type(e).__name__}: {e!s:.120}")
        ctrl_rows = []
    for row in ctrl_rows:
        code = str(row["code"])
        if code not in uni:
            continue
        pct = _f(row.get("pledge_pct_of_holder"))
        if pct is None or pct < REDFLAG_PLEDGE_CTRL_ADV_PCT:
            continue
        det_c = {
            "controller_pledge_pct": round(pct, 2),
            "controller_holder": row.get("holder_name"),
            "controller_pledge_ann_date": str(row.get("ann_date")),
            "controller_line_pct": REDFLAG_PLEDGE_CTRL_ADV_PCT,
            "controller_basis": "pledge_holder_latest(tushare pledge_detail 最新公告行 · 质押总数÷持股总数 · 持股口径)",
        }
        cur = hits.get(code)
        if cur is None or cur.get("state") == "pass":
            hits[code] = {
                "state": "flag",
                "severity": "advisory",
                "detail": {**((cur or {}).get("detail") or {}), **det_c},
                "report_period": None,
                "data_as_of": row.get("ann_date") or as_of,
            }
        else:
            cur["detail"] = {**(cur.get("detail") or {}), **det_c}
    return _fill(
        uni,
        hits,
        "pass",
        "hard",
        default_detail={"basis": "absent_in_pledge_stat_means_no_pledge"},
        data_as_of=as_of,
    )


def match_controller_pledge(
    holder_rows: list[dict[str, Any]], controller_names: dict[str, frozenset[str]]
) -> list[dict[str, Any]]:
    """`pledge_holder_latest` 行里 holder_name 整词命中该票实控人名的那些(纯函数 · `#747` ②)."""
    out: list[dict[str, Any]] = []
    for r in holder_rows:
        code = str(r.get("code") or "")
        names = controller_names.get(code)
        hn = str(r.get("holder_name") or "").strip()
        if names and hn and hn in names:
            out.append(r)
    return out


def _controller_pledge_rows() -> list[dict[str, Any]]:
    """读 `pledge_holder_latest` ⋈ 最新实控人名 ⇒ 实控人本人 / 一致行动人的持股口径质押比行."""
    with db_session() as conn:
        holders = [
            dict(r)
            for r in conn.execute(
                "SELECT code, holder_name, ann_date, holding_amount, pledged_amount, pledge_pct_of_holder "
                "FROM pledge_holder_latest WHERE pledge_pct_of_holder IS NOT NULL"
            ).fetchall()
        ]
        ctrl = {
            str(r["code"]): _controller_tokens(r["name"])
            for r in conn.execute(
                "SELECT DISTINCT ON (code) code, name FROM actual_controller_snapshot"
                " ORDER BY code, snapshot_date DESC"
            ).fetchall()
        }
    return match_controller_pledge(holders, ctrl)


def _flag_goodwill(as_of: date, uni: dict[str, dict]) -> dict[str, FlagRow]:
    """hard④ 商誉分档:≥净资产 或 资不抵债 = hard;50-100% 默认 hard 带降档通道
    (OCF>净利 ∧ 负债率<50% ∧ 三年无大额减值 → advisory,不设则爱尔眼科型 22 只错杀);
    30-50% = advisory;<30% = pass。

    降档第三条件「三年无大额减值」:goodwill 历史仅 2025Q4 起 ⇒ 数据不可得时不降档
    (降档是放松,放松要证据齐),detail 标 third_condition='insufficient_history'。
    absent 语义:同期 fs 行存在而 goodwill NULL = 报表无商誉科目 = pass;
    fs 行不存在 = no_data。"""
    fs = _latest_fs_map(
        "goodwill, shareholders_equity, net_profit, ocf, debt_to_asset_ratio_pct", as_of=as_of
    )
    # 三年减值核:每票 goodwill 历史极值(2025Q4 起可得窗)
    with db_session() as conn:
        gw_hist = conn.execute(
            "SELECT code, max(goodwill) mx, count(*) n FROM financial_statements"
            " WHERE goodwill IS NOT NULL GROUP BY code"
        ).fetchall()
    hist = {r["code"]: dict(r) for r in gw_hist}

    hits: dict[str, FlagRow] = {}
    for code in uni:
        row = fs.get(code)
        if row is None:
            hits[code] = {
                "state": "no_data",
                "severity": "hard",
                "detail": {"basis": "no_financial_statement_row"},
                "report_period": None,
                "data_as_of": None,
            }
            continue
        gw = _f(row.get("goodwill"))
        eq = _f(row.get("shareholders_equity"))
        rp, da = row["report_period"], row.get("announcement_date")
        if eq is not None and eq <= 0:
            hits[code] = {
                "state": "flag",
                "severity": "hard",
                "detail": {"basis": "insolvent", "equity_wan": eq},
                "report_period": rp,
                "data_as_of": da,
            }
            continue
        if gw is None or eq is None or eq == 0:
            continue  # 无商誉科目 = pass(默认行)
        ratio = gw / eq
        det: dict[str, Any] = {"goodwill_wan": gw, "equity_wan": eq, "ratio": round(ratio, 4)}
        probe_gate(  # ISSUE-0817C 轨2:三档只记 hard 一条线,adv 档随行(hit = 到 hard)
            "redflag.GOODWILL_TIERS",
            value=ratio,
            threshold=REDFLAG_GOODWILL_HARD_RATIO,
            hit=ratio >= REDFLAG_GOODWILL_HARD_RATIO,
            adv=ratio >= REDFLAG_GOODWILL_ADV_RATIO,
        )
        if ratio >= REDFLAG_GOODWILL_HARD_RATIO:
            hits[code] = {
                "state": "flag",
                "severity": "hard",
                "detail": det,
                "report_period": rp,
                "data_as_of": da,
            }
        elif ratio >= REDFLAG_GOODWILL_UPPER_RATIO:
            ocf, np_, debt = (
                _f(row.get("ocf")),
                _f(row.get("net_profit")),
                _f(row.get("debt_to_asset_ratio_pct")),
            )
            c1 = ocf is not None and np_ is not None and ocf > np_
            c2 = debt is not None and debt < REDFLAG_GOODWILL_DOWNGRADE_DEBT_PCT
            h = hist.get(code) or {}
            mx = _f(h.get("mx"))
            c3_known = (h.get("n") or 0) >= 8  # 三年 ≥8 期截面才可判减值史
            c3 = c3_known and mx is not None and gw >= mx * 0.8
            det["downgrade_check"] = {
                "ocf_gt_profit": c1,
                "debt_lt_50": c2,
                "no_major_impairment_3y": c3 if c3_known else "insufficient_history",
            }
            if c1 and c2 and c3:
                det["downgraded"] = True
                sev = "advisory"
            else:
                sev = "hard"
            hits[code] = {
                "state": "flag",
                "severity": sev,
                "detail": det,
                "report_period": rp,
                "data_as_of": da,
            }
        elif ratio >= REDFLAG_GOODWILL_ADV_RATIO:
            hits[code] = {
                "state": "flag",
                "severity": "advisory",
                "detail": det,
                "report_period": rp,
                "data_as_of": da,
            }
    return _fill(uni, hits, "pass", "hard", data_as_of=as_of)


def _flag_rr_geometry(as_of: date, uni: dict[str, dict], *, conn: Any = None) -> dict[str, FlagRow]:
    """交易几何 · 🔴 DEC-218 D7(2026-09-04)降 **informational**(原 hard⑤):RR 复算矛盾 / 止损 < 波动率地板
    = flag 只印卡面,**不进买入闸**(RR 不再是任何闸);状态机与 uncomputable 独立态照旧。原义:
    (**打回修正,非禁票**,
    detail 标 action='fix_required')。复算对象 = shortlist_daily 最新 trade_date 行
    (F0 三价:entry_ref/target_ref/stop_distance_pct/rr/atr20_pct)。

    缺三价 = uncomputable 独立态(≠no_data:全市场无预案票不能被 hard-no_data 挡下注;
    闸门 18 对提交三价现算 rr_computed 族,本旗表行不替代闸内现算)。
    一字板 ATR 失真:atr20_pct 异常低(<0.5%)标注不判。"""
    with _session(conn) as conn:
        # 🔴 重大修复 W3 回修 4:截至 as_of 最近一份名单(原取全表最新)
        latest = conn.execute(
            "SELECT max(trade_date) d FROM shortlist_daily WHERE trade_date <= %s", (as_of,)
        ).fetchone()
        rows = []
        if latest and latest["d"]:
            rows = conn.execute(
                # DEC-203:`track` 已停写(0178 DROP)· 本旗只复算三价几何,从不读轨
                "SELECT code, rr, entry_ref, target_ref, stop_distance_pct,"
                " atr20_pct, trade_date FROM shortlist_daily WHERE trade_date = %s",
                (latest["d"],),
            ).fetchall()
    hits: dict[str, FlagRow] = {}
    for r in rows:
        code = r["code"]
        if code not in uni:
            continue
        entry, target = _f(r["entry_ref"]), _f(r["target_ref"])
        stop_pct, rr_stored, atr = _f(r["stop_distance_pct"]), _f(r["rr"]), _f(r["atr20_pct"])
        det: dict[str, Any] = {
            "entry_ref": entry,
            "target_ref": target,
            "stop_distance_pct": stop_pct,
            "rr_stored": rr_stored,
            "atr20_pct": atr,
            "f0_trade_date": str(r["trade_date"]),
        }
        if entry is None or target is None or stop_pct is None or stop_pct <= 0:
            hits[code] = {
                "state": "uncomputable",
                "severity": "informational",
                "detail": {**det, "basis": "missing_three_prices"},
                "report_period": None,
                "data_as_of": r["trade_date"],
            }
            continue
        rr_recalc = (target - entry) / (entry * stop_pct / 100.0) if entry > 0 else None
        det["rr_recalc"] = round(rr_recalc, 3) if rr_recalc is not None else None
        problems = []
        if (
            rr_stored is not None
            and rr_recalc is not None
            and abs(rr_recalc - rr_stored) > max(0.15, 0.1 * abs(rr_stored))
        ):
            problems.append("rr_mismatch")
        if atr is not None and atr >= 0.5 and stop_pct < atr * REDFLAG_STOP_ATR_FLOOR_MULT:
            problems.append("stop_below_vol_floor")
        if atr is not None and atr < 0.5:
            det["atr_note"] = "one_word_board_distortion_flag_only"
        if problems:
            hits[code] = {
                "state": "flag",
                "severity": "informational",
                "detail": {**det, "problems": problems, "action": "fix_required_not_ban"},
                "report_period": None,
                "data_as_of": r["trade_date"],
            }
        else:
            hits[code] = {
                "state": "pass",
                "severity": "informational",
                "detail": det,
                "report_period": None,
                "data_as_of": r["trade_date"],
            }
    return _fill(
        uni,
        hits,
        "uncomputable",
        "informational",
        default_detail={"basis": "no_active_three_prices"},
        data_as_of=as_of,
    )


# ────────────────────────────────────────────────────────────
# B/C 类旗(advisory/informational/swing_gate)
# ────────────────────────────────────────────────────────────


def _ttm_map(col: str, *, as_of: date | None = None) -> dict[str, dict]:
    """累计口径 TTM:最新期累计 + 上年年报 − 上年同期累计(A 股报表累计制)。
    返回 {code: {ttm, latest_rp, prior_annual_rp}};任一腿缺 = 不入 map(调方按 no_data 处理)。"""
    sql = f"""
    WITH latest AS (
        SELECT DISTINCT ON (code) code, report_period, announcement_date, {col} AS v
        FROM financial_statements
        WHERE report_period >= %(ttm_floor)s AND {col} IS NOT NULL
        ORDER BY code, report_period DESC
    )
    SELECT l.code, l.report_period, l.announcement_date, l.v AS latest_v,
           fy.{col} AS fy_v, py.{col} AS py_v, fy.report_period AS fy_rp
    FROM latest l
    JOIN financial_statements fy
      ON fy.code = l.code
     AND fy.report_period = (substring(l.report_period, 1, 4)::int - 1)::text || 'Q4'
    LEFT JOIN financial_statements py
      ON py.code = l.code
     AND py.report_period = (substring(l.report_period, 1, 4)::int - 1)::text
         || substring(l.report_period, 5, 2)
    """  # noqa: S608 · col 为内部常量列名
    out: dict[str, dict] = {}
    floor = report_periods_asof(as_of or today_cn())["ttm_floor"]
    with db_session() as conn:
        for r in conn.execute(sql, {"ttm_floor": floor}).fetchall():
            latest_v, fy_v, py_v = _f(r["latest_v"]), _f(r["fy_v"]), _f(r["py_v"])
            if latest_v is None or fy_v is None:
                continue
            rp = r["report_period"]
            if rp.endswith("Q4"):
                ttm = latest_v  # 最新即年报
            elif py_v is None:
                continue  # 上年同期缺 = TTM 不可算
            else:
                ttm = latest_v + fy_v - py_v
            out[r["code"]] = {
                "ttm": ttm,
                "latest_rp": rp,
                "fy_rp": r["fy_rp"],
                "data_as_of": r["announcement_date"],
            }
    return out


_FINANCIAL_INDUSTRIES = ("银行", "证券", "保险", "多元金融", "券商")
_PROJECT_INDUSTRIES = ("建筑", "工程建设", "基础建设", "专业工程", "装修装饰", "园林工程", "船舶")


def _is_financial(industry: str | None) -> bool:
    return industry is not None and any(k in industry for k in _FINANCIAL_INDUSTRIES)


def _is_project_based(industry: str | None) -> bool:
    return industry is not None and any(k in industry for k in _PROJECT_INDUSTRIES)


def _flag_deduct_valuation(as_of: date, uni: dict[str, dict]) -> dict[str, FlagRow]:
    """B 剔非估值翻转 + 一次性损益占比(advisory)。
    - 扣非 TTM ≤0 而报表净利 TTM >0 = 剔非后由盈转亏 → flag;
    - 一次性损益 |net−dedt|/|net| TTM > REDFLAG_ONE_OFF_RATIO → flag;
    - 金融业换口径(非经常损益语义不同)→ pass + exempt 标;
    - 周期股白名单只出数:周期行业命中时降为出数(state=pass + detail 全量)。
    absent 语义:TTM 任一腿缺(扣非 2025Q1-Q3 已回补,缺 = 新股/停披)→ no_data。"""
    net = _ttm_map("net_profit", as_of=as_of)
    dedt = _ttm_map("deducted_net_profit", as_of=as_of)
    cyclical = ("钢铁", "煤炭", "有色", "化工", "航运", "养殖", "猪", "水泥", "玻璃")
    hits: dict[str, FlagRow] = {}
    for code in uni:
        n, d = net.get(code), dedt.get(code)
        if n is None or d is None:
            hits[code] = {
                "state": "no_data",
                "severity": "advisory",
                "detail": {"basis": "ttm_leg_missing", "net": n is not None, "dedt": d is not None},
                "report_period": (n or d or {}).get("latest_rp"),
                "data_as_of": None,
            }
            continue
        industry = uni[code].get("industry")
        nv, dv = n["ttm"], d["ttm"]
        det: dict[str, Any] = {"net_ttm_wan": round(nv, 1), "dedt_ttm_wan": round(dv, 1)}
        if _is_financial(industry):
            hits[code] = {
                "state": "pass",
                "severity": "advisory",
                "detail": {**det, "exempt": "financial_industry"},
                "report_period": n["latest_rp"],
                "data_as_of": n["data_as_of"],
            }
            continue
        one_off = abs(nv - dv) / abs(nv) if nv != 0 else None
        det["one_off_ratio"] = round(one_off, 3) if one_off is not None else None
        flip = dv <= 0 < nv
        heavy_one_off = one_off is not None and one_off > REDFLAG_ONE_OFF_RATIO and nv > 0
        state = "flag" if (flip or heavy_one_off) else "pass"
        if state == "flag":
            det["basis"] = "dedt_flip_negative" if flip else "one_off_dominant"
            if industry and any(k in industry for k in cyclical):
                # 周期股白名单只出数(AUDIT ②)
                state = "pass"
                det["cyclical_data_only"] = True
        hits[code] = {
            "state": state,
            "severity": "advisory",
            "detail": det,
            "report_period": n["latest_rp"],
            "data_as_of": n["data_as_of"],
        }
    return hits


def _flag_ocf_triangle(as_of: date, uni: dict[str, dict]) -> dict[str, FlagRow]:
    """B OCF/归母背离 + 存货/合同负债三角(advisory · 600276 反证:挂持仓 kill 腿非资格硬闸)。
    - OCF_TTM/net_TTM < 0.30(净利为正时)→ flag;
    - 金融豁免;项目制行业 3 年滚动(3 年 OCF 合计 / 3 年净利合计);
    - 扩张豁免:营收 yoy ≥ +30 ∧ 存货、合同负债同比同增(0163 新列)。
    absent 语义:OCF TTM 腿缺 → no_data(OCF 覆盖历史仅 33-96% 波动,如实标)。"""
    ocf = _ttm_map("ocf", as_of=as_of)
    net = _ttm_map("net_profit", as_of=as_of)
    rps = report_periods_asof(as_of)
    with db_session() as conn:
        # 扩张豁免与项目制:最新期 vs 上年同期(营收/存货/合同负债)
        grow = conn.execute(
            """
            WITH latest AS (
                SELECT DISTINCT ON (code) code, report_period, revenue_yoy_pct,
                       inventory, contract_liabilities
                FROM financial_statements WHERE report_period >= %(floor)s
                ORDER BY code, report_period DESC
            )
            SELECT l.code, l.report_period, l.revenue_yoy_pct,
                   l.inventory inv_now, l.contract_liabilities cl_now,
                   p.inventory inv_prior, p.contract_liabilities cl_prior
            FROM latest l
            LEFT JOIN financial_statements p
              ON p.code = l.code
             AND p.report_period = (substring(l.report_period,1,4)::int - 1)::text
                 || substring(l.report_period,5,2)
            """,
            {"floor": rps["annual_floor"]},
        ).fetchall()
        proj3y = conn.execute(
            "SELECT code, sum(ocf) ocf3, sum(net_profit) net3"
            " FROM financial_statements WHERE report_period = ANY(%(p)s)"
            " GROUP BY code",
            {"p": list(rps["annual3"])},
        ).fetchall()
    gmap = {r["code"]: dict(r) for r in grow}
    pmap = {r["code"]: dict(r) for r in proj3y}
    hits: dict[str, FlagRow] = {}
    for code in uni:
        o, n = ocf.get(code), net.get(code)
        industry = uni[code].get("industry")
        if _is_financial(industry):
            hits[code] = {
                "state": "pass",
                "severity": "advisory",
                "detail": {"exempt": "financial_industry"},
                "report_period": (n or {}).get("latest_rp"),
                "data_as_of": None,
            }
            continue
        if o is None or n is None:
            hits[code] = {
                "state": "no_data",
                "severity": "advisory",
                "detail": {"basis": "ocf_or_net_ttm_missing"},
                "report_period": (n or o or {}).get("latest_rp"),
                "data_as_of": None,
            }
            continue
        ov, nv = o["ttm"], n["ttm"]
        det: dict[str, Any] = {"ocf_ttm_wan": round(ov, 1), "net_ttm_wan": round(nv, 1)}
        if nv <= 0:
            hits[code] = {
                "state": "pass",
                "severity": "advisory",
                "detail": {**det, "basis": "net_nonpositive_ratio_na"},
                "report_period": n["latest_rp"],
                "data_as_of": n["data_as_of"],
            }
            continue
        ratio = ov / nv
        det["ocf_net_ratio"] = round(ratio, 3)
        state = "pass"
        probe_gate(  # ISSUE-0817C 轨2(hit = 低于地板出 advisory 旗)
            "redflag.OCF_RATIO_FLOOR",
            value=ratio,
            threshold=REDFLAG_OCF_RATIO_FLOOR,
            hit=ratio < REDFLAG_OCF_RATIO_FLOOR,
        )
        if ratio < REDFLAG_OCF_RATIO_FLOOR:
            state = "flag"
            det["basis"] = "ocf_net_divergence"
            if _is_project_based(industry):
                p3 = pmap.get(code)
                o3, n3 = _f((p3 or {}).get("ocf3")), _f((p3 or {}).get("net3"))
                if o3 is not None and n3 is not None and n3 > 0:
                    det["rolling_3y_ratio"] = round(o3 / n3, 3)
                    if o3 / n3 >= REDFLAG_OCF_RATIO_FLOOR:
                        state = "pass"
                        det["exempt"] = "project_industry_3y_rolling"
            g = gmap.get(code)
            if state == "flag" and g:
                rev_yoy = _f(g.get("revenue_yoy_pct"))
                inv_now, inv_prior = _f(g.get("inv_now")), _f(g.get("inv_prior"))
                cl_now, cl_prior = _f(g.get("cl_now")), _f(g.get("cl_prior"))
                inv_up = inv_now is not None and inv_prior is not None and inv_now > inv_prior
                cl_up = cl_now is not None and cl_prior is not None and cl_now > cl_prior
                det["expansion_check"] = {
                    "rev_yoy_pct": rev_yoy,
                    "inventory_up": inv_up,
                    "contract_liab_up": cl_up,
                }
                if (
                    rev_yoy is not None
                    and rev_yoy >= REDFLAG_EXPANSION_REV_YOY_PCT
                    and inv_up
                    and cl_up
                ):
                    state = "pass"
                    det["exempt"] = "expansion_triangle"
        hits[code] = {
            "state": state,
            "severity": "advisory",
            "detail": det,
            "report_period": n["latest_rp"],
            "data_as_of": n["data_as_of"],
        }
    return hits


def _controller_tokens(raw: Any) -> frozenset[str]:
    """实控人字段 → 姓名整词集合.

    🔴 **必须整词比对,不能用子串**:实控人字段常见形如 `陈新民,李希` / `曾毓群,李平`,
    而减持方姓名是单个人名。子串匹配会让「王」这种单字命中一大片,
    把「某个姓王的股东减持」误判成「实控人本人减持」并打重旗 —— 那是**反向的错误**
    (把普通减持说成内部人跑路),比漏报更坏。

    切分符按真实数据取:逗号(中英文)、顿号、分号、斜杠、空格。
    """
    if not raw:
        return frozenset()
    txt = str(raw)
    for sep in ("、", ";", "；", "/", "，", " "):
        txt = txt.replace(sep, ",")
    return frozenset(t.strip() for t in txt.split(",") if len(t.strip()) >= 2)


def _flag_holder_reduction(as_of: date, uni: dict[str, dict]) -> dict[str, FlagRow]:
    """B 减持(advisory)。源钉死 holder_trade(五项前置之五:insider_trades_history
    三关键列全 NULL 弃用)。

    🔴 **2026-08-30 治本 ·用户当场点破的一个结构性盲区**

    旧实现只读 `C`(公司)与 `G`(高管)两类,理由写在原注释里:「实控人无机械标记
    (`actual_controller_snapshot` 106 票停更 3 个月)⇒ 用 `holder_type='C'` 做代理」。
    **那个前提当天已被推翻**:同日全量回填后实控人名/类型覆盖 **99.7 pct**(5,203/5,217)。

    而代理本身有个**从没被发现的漏洞**:`holder_type='P'`(个人)**一个字都没读**,
    可全市场 **63 pct 的票实控人就是自然人**,他本人减持走的正是 P 类。
    实测(近 90 日 · 实控人为自然人的票):C 类 315 笔 / G 类 201 笔 /
    **P 类 125 笔合计 131 个百分点 —— 全部不可见**。
    两条实锤:`002923` 润都股份实控人「陈新民,李希」而减持方正是**李希本人 3.2 pct** ·
    `603595` ST东尼实控人「沈新芳,沈晓宇」减持方**沈新芳本人 3.0 pct**。

    ⇒ 本函数现在读**三类**,并用真实控人名把「实控人本人/一致行动人减持」单独拎出来:

    - `C` 公司类近 90 天累计 ≥1 pct → flag(重旗 `major=true`)· 原样不动
    - `G` 高管累计 ≥0.3 pct → flag · 原样不动
    - 🆕 `P` 个人:**减持方姓名命中实控人名** ∧ 累计 ≥0.5 pct → flag(**重旗**)——
      内部人信号里最强的一种;**非实控人**的自然人累计 ≥1 pct → flag(与 C 类同线)
    影响面实测:+52 只(11 重旗 + 41 出旗),现行命中 350 只 ⇒ 覆盖 +15 pct。

    ⚠️ **姓名匹配按逗号/顿号切分后做整词比对**,不用子串 —— 子串会让「王」命中一片。
    实控人字段常见形如 `陈新民,李希` / `曾毓群,李平`。

    absent 语义:holder_trade 是公告事件表,无行 = 窗口内无披露减持 = pass。"""
    since = as_of - timedelta(days=REDFLAG_REDUCTION_WINDOW_D)
    with db_session() as conn:
        rows = conn.execute(
            "SELECT code, holder_type, holder_name, sum(change_ratio) total_pct, count(*) n,"
            " max(ann_date) last_ann FROM holder_trade"
            " WHERE in_de = 'DE' AND ann_date >= %s AND change_ratio IS NOT NULL"
            # 🔴 2026-10-31 · 持有人名「机构专用」= 大宗成交的机构席位(`holder_type='P'`),不是股东减持 ⇒ 不进减持旗
            #    (否则一次机构席位大宗成交会被当成「个人股东累计减持 ≥1 个百分点」亮重旗 · 写方不动,只在读方滤)
            " AND COALESCE(holder_name, '') !~ '^机构专用$|营业部$'"
            " GROUP BY code, holder_type, holder_name",
            (since,),
        ).fetchall()
        probe_value(
            "redflag.REDUCTION_WINDOW_MAJOR_EXEC",
            value=float(len(rows)),
            window_days=REDFLAG_REDUCTION_WINDOW_D,
        )  # ISSUE-0817C 轨2
        # 实控人名 —— 取每只票最新快照(读方口径与 l1_facts / query_actual_controller 一致)
        ctrl = {
            str(r["code"]): _controller_tokens(r["name"])
            for r in conn.execute(
                "SELECT DISTINCT ON (code) code, name FROM actual_controller_snapshot"
                " ORDER BY code, snapshot_date DESC"
            ).fetchall()
        }
        # `#747` ③(2026-09-23 · 002757 南兴股份 控股股东 ≤3% 减持计划):`holder_trade` 记的是**已发生**的减持,
        #   减持**计划**是前瞻公告,本旗此前结构上看不见 ⇒ 加公告标题腿(近 90 日 · advisory · 不进 hard)。
        plans = {
            str(r["code"]): (r["ann_date"], str(r["title"] or "")[:80])
            for r in conn.execute(
                "SELECT DISTINCT ON (code) code, ann_date, title FROM company_announcement"
                " WHERE ann_date >= %s AND title LIKE %s"
                " AND (title LIKE %s OR title LIKE %s OR title LIKE %s)"
                " AND title NOT LIKE %s AND title NOT LIKE %s"
                " ORDER BY code, ann_date DESC",
                (since, "%减持%", "%计划%", "%预披露%", "%意向%", "%完成%", "%期满%"),
            ).fetchall()
        }
    agg: dict[str, dict[str, float]] = {}
    last_by_code: dict[str, Any] = {}
    #: 🆕 P 类按「是不是实控人本人」分两桶(同一只票可能两桶都有)
    p_ctrl: dict[str, float] = {}
    p_other: dict[str, float] = {}
    p_names: dict[str, list[str]] = {}
    for r in rows:
        code = str(r["code"])
        ht = str(r["holder_type"] or "?")
        pct = _f(r["total_pct"]) or 0.0
        agg.setdefault(code, {})[ht] = agg.setdefault(code, {}).get(ht, 0.0) + pct
        if r.get("last_ann"):
            prev = last_by_code.get(code)
            last_by_code[code] = max(prev, r["last_ann"]) if prev else r["last_ann"]
        if ht == "P":
            hn = str(r["holder_name"] or "").strip()
            if hn and hn in ctrl.get(code, frozenset()):
                p_ctrl[code] = p_ctrl.get(code, 0.0) + pct
                p_names.setdefault(code, []).append(hn)
            else:
                p_other[code] = p_other.get(code, 0.0) + pct
    hits: dict[str, FlagRow] = {}
    for code, (p_ann, p_title) in plans.items():
        if code not in uni:
            continue
        hits[code] = {
            "state": "flag",
            "severity": "advisory",
            "detail": {
                "window_days": REDFLAG_REDUCTION_WINDOW_D,
                "reduction_plan_announced": p_title,
                "reduction_plan_ann_date": str(p_ann),
                "leg": "company_announcement_title_90d",
            },
            "report_period": None,
            "data_as_of": p_ann,
        }
    for code, by_type in agg.items():
        if code not in uni:
            continue
        c_pct = by_type.get("C", 0.0)
        g_pct = by_type.get("G", 0.0)
        pc_pct = p_ctrl.get(code, 0.0)
        po_pct = p_other.get(code, 0.0)
        last_ann = last_by_code.get(code)
        det: dict[str, Any] = {
            "window_days": REDFLAG_REDUCTION_WINDOW_D,
            **(
                {
                    "reduction_plan_announced": plans[code][1],
                    "reduction_plan_ann_date": str(plans[code][0]),
                }
                if code in plans
                else {}
            ),
            "company_holder_reduce_pct": round(c_pct, 3),
            "exec_reduce_pct": round(g_pct, 3),
            # 🆕 实控人本人/一致行动人减持 —— 用真实控人名匹配,不再是代理
            "controller_self_reduce_pct": round(pc_pct, 3),
            "other_individual_reduce_pct": round(po_pct, 3),
            "controller_basis": (
                f"actual_controller_snapshot:{','.join(p_names[code])}"
                if code in p_names
                else "actual_controller_snapshot(no_self_reduction)"
            ),
        }
        if pc_pct >= REDFLAG_REDUCTION_CTRL_SELF_PCT:
            det["major"] = True
            det["major_reason"] = "controller_self_reduction"
            hits[code] = {
                "state": "flag",
                "severity": "advisory",
                "detail": det,
                "report_period": None,
                "data_as_of": last_ann,
            }
            continue
        if c_pct >= REDFLAG_REDUCTION_MAJOR_PCT:
            det["major"] = True
            hits[code] = {
                "state": "flag",
                "severity": "advisory",
                "detail": det,
                "report_period": None,
                "data_as_of": last_ann,
            }
        elif g_pct >= REDFLAG_REDUCTION_EXEC_MIN_PCT or po_pct >= REDFLAG_REDUCTION_MAJOR_PCT:
            hits[code] = {
                "state": "flag",
                "severity": "advisory",
                "detail": det,
                "report_period": None,
                "data_as_of": last_ann,
            }
    return _fill(
        uni,
        hits,
        "pass",
        "advisory",
        default_detail={"basis": "no_disclosed_reduction_in_window"},
        data_as_of=as_of,
    )


def _flag_unlock(as_of: date, uni: dict[str, dict]) -> dict[str, FlagRow]:
    """C 解禁(advisory · 出旗归庭)。换源完成前整列 no_data(拍板 #8),完成判据 =
    历史段行数(只有 float_date 窗口回补能产生历史行,旧 ann_date 增量 job 结构上拉不到)。
    未来 90 天累计解禁占总股本 ≥10% → flag。
    absent 语义(换源后):窗口内无行 = 无解禁 = pass。"""
    with db_session() as conn:
        hist = conn.execute(
            "SELECT count(*) n FROM share_float_unlock WHERE float_date BETWEEN %s AND %s",
            (as_of - timedelta(days=180), as_of - timedelta(days=30)),
        ).fetchone()
        ready = (hist["n"] if hist else 0) >= REDFLAG_UNLOCK_HIST_READY_ROWS
        if not ready:
            return _fill(
                uni,
                {},
                "no_data",
                "advisory",
                default_detail={"basis": "unlock_source_migration_incomplete"},
                data_as_of=as_of,
            )
        rows = conn.execute(
            "SELECT code, sum(float_ratio) total_ratio, min(float_date) next_date,"
            " count(*) n FROM share_float_unlock"
            " WHERE float_date > %s AND float_date <= %s AND float_ratio IS NOT NULL"
            # 2026-10-31 · NaN 不是占比(PG 里 NaN 的 sum 整组 NaN ⇒ `total >= 门` 判不出,该票的真解禁被静默漏标)
            " AND float_ratio <> 'NaN'"
            " GROUP BY code",
            (as_of, as_of + timedelta(days=REDFLAG_UNLOCK_WINDOW_D)),
        ).fetchall()
    probe_value(
        "redflag.UNLOCK_WINDOW_FLAG_READY",
        value=float(len(rows)),
        window_days=REDFLAG_UNLOCK_WINDOW_D,
    )  # ISSUE-0817C 轨2
    hits: dict[str, FlagRow] = {}
    for r in rows:
        code = r["code"]
        if code not in uni:
            continue
        total = _f(r["total_ratio"]) or 0.0
        det = {
            "window_days": REDFLAG_UNLOCK_WINDOW_D,
            "total_unlock_pct_of_shares": round(total, 3),
            "next_unlock_date": str(r["next_date"]),
            "events": r["n"],
        }
        hits[code] = {
            "state": "flag" if total >= REDFLAG_UNLOCK_RATIO_FLAG_PCT else "pass",
            "severity": "advisory",
            "detail": det,
            "report_period": None,
            "data_as_of": as_of,
        }
    return _fill(
        uni,
        hits,
        "pass",
        "advisory",
        default_detail={"basis": "no_unlock_in_window"},
        data_as_of=as_of,
    )


def _flag_chips(as_of: date, uni: dict[str, dict], *, conn: Any = None) -> dict[str, FlagRow]:
    """B 筹码/融资/户数(informational · **只出数不判**——筹码峰贴价属 price 型证据,
    判了就与「只排雷不判贵贱」自相矛盾,AUDIT ⑥)。
    户数快照龄 >120 天 → no_data(AUDIT 钦定禁出旗)。
    state 恒 pass(informational),detail 装数供庭。"""
    with _session(conn) as conn:
        # 2026-11-06 筹码换源(用户11-06 拍板):tushare `chip_cost_tushare_daily` 单写 · 窗口 = `CHIP_READ_LOOKBACK_DAYS`
        #   (那张表 2019 起 900 万行 · 无窗口的 DISTINCT ON 是整表排序)· 超窗 ⇒ 该票无筹码行(如实缺)
        chip = conn.execute(
            "SELECT DISTINCT ON (code) code, trade_date, winner_rate, cost_15pct, cost_50pct,"
            " cost_85pct, weight_avg FROM chip_cost_tushare_daily"
            f" WHERE trade_date <= %(d)s AND trade_date >= %(d)s::date - {CHIP_READ_LOOKBACK_DAYS}"
            " ORDER BY code, trade_date DESC",
            {"d": as_of},
        ).fetchall()
        # 户数趋势(A4 · `#585` · 2026-09-17):基档 = 间隔 ≥30 天里离 60 天最近的一档,不是 LAG 单步差
        holders = conn.execute(
            holders_trend_sql(date_param="d", codes_param=None), {"d": as_of}
        ).fetchall()
        # 🔴 重大修复 W3 回修 1 / 4:融资原无日期条件(读到 as_of 之后的行 · 也读到几个月前停牌票的旧余额却不带日期)⇒
        #   截至 as_of + 与筹码同一个回看窗 + 日期带进 detail(票卡那一格的数据日 = 它)
        margin = conn.execute(
            "SELECT DISTINCT ON (code) code, trade_date, rzye FROM margin_detail_daily"
            f" WHERE trade_date <= %(d)s AND trade_date >= %(d)s::date - {CHIP_READ_LOOKBACK_DAYS}"
            " ORDER BY code, trade_date DESC",
            {"d": as_of},
        ).fetchall()
    cmap = {r["code"]: dict(r) for r in chip}
    hmap = {r["code"]: dict(r) for r in holders}
    mmap = {r["code"]: dict(r) for r in margin}
    hits: dict[str, FlagRow] = {}
    stale_line = as_of - timedelta(days=REDFLAG_HOLDER_NUM_STALE_D)
    for code in uni:
        c, h, m = cmap.get(code), hmap.get(code), mmap.get(code)
        det: dict[str, Any] = {}
        state = "pass"
        if c:
            det["chip"] = {
                "winner_rate": _f(c.get("winner_rate")),
                # tushare cyq_perf(2026-11-06 换源):平均成本 + 中位成本 + 15 / 85 分位
                "weight_avg": _f(c.get("weight_avg")),
                "cost_50pct": _f(c.get("cost_50pct")),
                "cost_15pct": _f(c.get("cost_15pct")),
                "cost_85pct": _f(c.get("cost_85pct")),
                "as_of": str(c.get("trade_date")),
            }
        if h:
            if h["cur_date"] and h["cur_date"] < stale_line:
                det["holder_num"] = {"stale": True, "as_of": str(h["cur_date"])}
            else:
                ht = holders_trend(h)
                # 🔴 键名 `trend_pct`(不是旧的 `chg_pct`):口径从单步差换成长窗趋势,换键不留用
                det["holder_num"] = {
                    "value": h.get("cur_count"),
                    "trend_pct": round(ht["chg_pct"], 2) if ht["chg_pct"] is not None else None,
                    "as_of": str(h["cur_date"]),
                    "base_as_of": str(h["base_date"]) if h.get("base_date") else None,
                    "span_days": ht["span_days"],
                }
        if m:
            det["margin_balance_yuan"] = _f(m.get("rzye"))
            det["margin_as_of"] = str(m.get("trade_date"))
        if not det:
            state = "no_data"
            det = {"basis": "no_chip_holder_margin_rows"}
        hits[code] = {
            "state": state,
            "severity": "informational",
            "detail": det,
            "report_period": None,
            "data_as_of": (c or {}).get("trade_date") or (h or {}).get("cur_date"),
        }
    return hits


def _flag_consensus_gap(as_of: date, uni: dict[str, dict]) -> dict[str, FlagRow]:
    """C 共识-预告脱节(advisory 降格数据面提示 · AUDIT ⑧:覆盖 = consensus_history 有快照的票(现数写进
    detail.coverage_n · W1a 前这里写死「~356 只研究子集」· DEC-230 起问财全市场),多数命中是共识陈旧非公司恶化,如实标)。覆盖外 = no_data。
    读相对年列 base_year / eps_fy1(迁移 0340 · W1a · 不再读写死年份的 year_2026)。
    判据:业绩预告/快报净利同比为大负(< -30%)而共识快照未更新(龄 > 60 天)→ flag
    (detail 主判 stale_consensus)。"""
    with db_session() as conn:
        cons = conn.execute(
            "SELECT DISTINCT ON (code) code, snapshot_date, base_year, eps_fy1"
            " FROM consensus_history ORDER BY code, snapshot_date DESC"
        ).fetchall()
        fc = conn.execute(
            "SELECT DISTINCT ON (code) code, ann_date, p_change_min, p_change_max"
            " FROM earnings_forecast ORDER BY code, ann_date DESC"
        ).fetchall()
    cmap = {r["code"]: dict(r) for r in cons}
    fmap = {r["code"]: dict(r) for r in fc}
    hits: dict[str, FlagRow] = {}
    for code in uni:
        c = cmap.get(code)
        if c is None:
            hits[code] = {
                "state": "no_data",
                "severity": "advisory",
                "detail": {"basis": "outside_consensus_coverage", "coverage_n": len(cmap)},
                "report_period": None,
                "data_as_of": None,
            }
            continue
        det: dict[str, Any] = {
            "consensus_base_year": c.get("base_year"),
            "consensus_eps_fy1": _f(c.get("eps_fy1")),
            "consensus_as_of": str(c.get("snapshot_date")),
        }
        stale = (
            c["snapshot_date"] is not None
            and (as_of - c["snapshot_date"]).days > REDFLAG_CONSENSUS_STALE_D
        )
        det["consensus_stale"] = stale
        f = fmap.get(code)
        state = "pass"
        if f:
            pmin = _f(f.get("p_change_min"))
            det["forecast_p_change_min"] = pmin
            det["forecast_ann_date"] = str(f.get("ann_date"))
            if pmin is not None and pmin < -30 and stale:
                state = "flag"
                det["basis"] = "stale_consensus_vs_negative_forecast"
        hits[code] = {
            "state": state,
            "severity": "advisory",
            "detail": det,
            "report_period": None,
            "data_as_of": c.get("snapshot_date"),
        }
    return hits


def _flag_segment(as_of: date, uni: dict[str, dict]) -> dict[str, FlagRow]:
    """B/C 分部三腿(advisory · 出数归庭)。main_business_segment 实质半年报/年报口径
    (Q1/Q3 仅 ~100 票),用每票最新厚期。
    - 增收不增利:**绝不可 hard**(周期底部恰是 core 左侧买点,AUDIT ⑨)→ 只出数;
    - 分部集中度 + 最大分部毛利率同比:出数;题材绑定度腿:概念命名滞后 → 本版 no_data 腿如实标。
    absent 语义:表无行(未披露分部)→ no_data。"""
    rps = report_periods_asof(as_of)
    with db_session() as conn:
        seg = conn.execute(
            """
            WITH latest AS (
                SELECT code, max(report_period) rp FROM main_business_segment
                WHERE report_period = ANY(%(seg)s)
                GROUP BY code
            )
            SELECT m.code, m.report_period, m.bz_item, m.bz_sales, m.bz_profit
            FROM main_business_segment m
            JOIN latest l ON l.code = m.code AND l.rp = m.report_period
            WHERE m.bz_sales IS NOT NULL
            """,
            {"seg": list(rps["segment3"])},
        ).fetchall()
        fs = conn.execute(
            "SELECT DISTINCT ON (code) code, report_period, revenue_yoy_pct,"
            " net_profit_yoy_pct FROM financial_statements"
            " WHERE report_period >= %(floor)s ORDER BY code, report_period DESC",
            {"floor": rps["annual_floor"]},
        ).fetchall()
    fsmap = {r["code"]: dict(r) for r in fs}
    by_code: dict[str, list[dict]] = {}
    for r in seg:
        by_code.setdefault(r["code"], []).append(dict(r))
    hits: dict[str, FlagRow] = {}
    for code, segs in by_code.items():
        if code not in uni:
            continue
        total_sales = sum(_f(s["bz_sales"]) or 0 for s in segs)
        top = max(segs, key=lambda s: _f(s["bz_sales"]) or 0)
        top_share = (_f(top["bz_sales"]) or 0) / total_sales if total_sales > 0 else None
        det: dict[str, Any] = {
            "segments": len(segs),
            "top_segment": str(top["bz_item"])[:40],
            "top_share": round(top_share, 3) if top_share is not None else None,
            "theme_binding_leg": "no_data_concept_naming_lag",
        }
        f = fsmap.get(code)
        if f:
            rev_yoy, np_yoy = _f(f.get("revenue_yoy_pct")), _f(f.get("net_profit_yoy_pct"))
            det["rev_yoy_pct"], det["np_yoy_pct"] = rev_yoy, np_yoy
            if rev_yoy is not None and np_yoy is not None and rev_yoy > 0 > np_yoy:
                det["grow_rev_shrink_profit"] = True  # 只出数绝不 hard(AUDIT ⑨)
        hits[code] = {
            "state": "pass",
            "severity": "advisory",
            "detail": det,
            "report_period": segs[0]["report_period"],
            "data_as_of": as_of,
        }
    return _fill(
        uni,
        hits,
        "no_data",
        "advisory",
        default_detail={"basis": "no_segment_disclosure"},
        data_as_of=as_of,
    )


# rule:face.research_surface
def research_face_membership(
    conn: Any,
) -> tuple[dict[str, dict[str, Any]], dict[str, list[str]], str]:
    """「方向内」判定 · 返 `(in_dir{code: {directions:[{key, role, via}]}}, concept_only{code: [key]}, basis)`.

    🔴 `#636`(2026-09-17)· 「方向内」= 研究面 key_stocks ∪ 链图(`direction_ignition` 单一真相),
    与就绪包⑤ / pm §4 方向闸同一判据;此前只看 key_stocks ⇒ 链图节点票在这里判方向外,
    而就绪包按宽映射判方向内 —— 两页对同一只票答案相反(09-15 603186)。链图读失败 ⇒ 回退
    key_stocks 并把 basis 标出来(降级可见,不静默)。
    🔴 `#687`:20:05 旗表写方与 `query_redflags` 读口**共用本函数** —— 读口按 `active_directions` 现值再算一次,
    因为研判场凌晨 02:30~03:00 才改名单,20:05 的快照对当日新纳成员恒为 false。
    """
    dirs = conn.execute(
        "SELECT direction_key, direction_name, key_stocks FROM active_directions"
        " WHERE status = 'active' AND retired_at IS NULL"
    ).fetchall()
    try:
        from src.fetch.direction_ignition import RESEARCH_FACE_SRCS, load_direction_members

        _members = load_direction_members(conn)
    except Exception as e:  # noqa: BLE001 · 回退 key_stocks(标 basis),不把整张旗表带崩
        logger.warning(
            f"direction_context · 研究面读取失败,回退 key_stocks · {type(e).__name__}: {e}"
        )
        _members = None
    roles: dict[tuple[str, str], Any] = {}
    for d in dirs:
        for ks in d["key_stocks"] or []:
            if isinstance(ks, dict) and ks.get("code"):
                roles[(str(d["direction_key"]), str(ks["code"]))] = ks.get("link_role")
    in_dir: dict[str, dict[str, Any]] = {}
    concept_only: dict[str, list[str]] = {}
    if _members is not None:
        basis = "research_face(key_stocks ∪ chain · #636)"
        for m in _members:
            for c, srcs in m.members.items():
                via = sorted(set(srcs) & RESEARCH_FACE_SRCS)
                if not via:
                    concept_only.setdefault(c, []).append(m.key)  # 概念映射 ≠ 方向内(只作反向验证)
                    continue
                in_dir.setdefault(c, {"directions": []})["directions"].append(
                    {"key": m.key, "role": roles.get((m.key, c)), "via": via}
                )
    else:
        basis = "key_stocks_only(fallback · 链图读取失败)"
        for (dk, c), role in roles.items():
            in_dir.setdefault(c, {"directions": []})["directions"].append(
                {"key": dk, "role": role, "via": ["key_stocks"]}
            )
    return in_dir, concept_only, basis


def direction_context_detail(
    code: str,
    in_dir: dict[str, dict[str, Any]],
    concept_only: dict[str, list[str]],
    basis: str,
) -> dict[str, Any]:
    """一只票的「方向内」detail 片段(写方与读口同形 · `#687`)."""
    det: dict[str, Any] = {"in_direction": bool(in_dir.get(code)), "basis": basis}
    d = in_dir.get(code)
    if d:
        det["directions"] = d["directions"]
    else:
        det["note"] = "outside_direction_is_NOT_a_flag(0823X)"
        if code in concept_only:
            det["concept_mapped_only"] = concept_only[code]  # `#636`:概念映射命中 ≠ 方向内
    return det


_DIRECTION_DETAIL_KEYS = ("in_direction", "basis", "directions", "note", "concept_mapped_only")


def overlay_live_direction_context(
    code: str,
    rows: list[dict[str, Any]],
    live: tuple[dict[str, dict[str, Any]], dict[str, list[str]], str] | None,
) -> dict[str, Any]:
    """`#687` · 读口把旗表快照里 `direction_context` 行的「方向内」换成**读时现值**,快照值留作对照 · 返顶层字段.

    病:旗表 20:05 生成,研判场次日凌晨 02:30~03:00 才改名单 ⇒ 当晚新纳 key_stocks / 新建链图的成员
    在快照里恒为 false。09-17 am 槽实证:601208(09-16 夜新纳 ai_compute_chain · 庭当晚下了甜点腿)
    与 002281(domestic_compute_chain key_stock)`in_direction` 双双为 false,pm §4 若严格按它取交集就把
    当日真点火的方向内新成员结构性排除。`live=None`(现值读取失败)⇒ 顶层退回快照值并在 basis 说破。
    """
    snap_row = next((r for r in rows if r.get("flag_id") == "direction_context"), None)
    snap_det = snap_row.get("detail") if snap_row is not None else None
    snap_val = bool(snap_det.get("in_direction")) if isinstance(snap_det, dict) else None
    if live is None:
        return {
            "in_direction": snap_val,
            "in_direction_basis": "snapshot(20:05 旗表 · 现值读取失败 · 当日新纳成员可能漏)",
            "in_direction_snapshot": snap_val,
            "in_direction_changed": None,
        }
    in_dir, concept_only, basis = live
    live_det = direction_context_detail(code, in_dir, concept_only, basis)
    if snap_row is not None:
        kept = {
            k: v
            for k, v in (snap_det if isinstance(snap_det, dict) else {}).items()
            if k not in _DIRECTION_DETAIL_KEYS
        }
        snap_row["detail"] = {**kept, **live_det, "in_direction_snapshot": snap_val}
    out: dict[str, Any] = {
        "in_direction": live_det["in_direction"],
        "in_direction_basis": f"live · {basis} · 读时按 active_directions 现值现算(#687)",
        "in_direction_snapshot": snap_val,
        "in_direction_changed": snap_val is not None and snap_val != live_det["in_direction"],
    }
    if "directions" in live_det:
        out["in_direction_directions"] = live_det["directions"]
    return out


def _flag_direction_context(
    as_of: date, uni: dict[str, dict], *, conn: Any = None
) -> dict[str, FlagRow]:
    """informational 方向资格 + 情绪相位 + t20 基率。
    **方向外绝不可当雷**(0823X:本周真命中全在方向外)⇒ state 恒 pass,detail 装上下文;
    🔴 相位 = **显示标签**(DEC-212 §1.5 / DEC-210 E-5 · 2026-09-02用户拍板):
    本函数只把它装进 `detail.sentiment` 供人读,**不调任何档位、不否决任何东西**
    (原文写的「全局调制器 · climax 禁上浮 / 兑现窗开」是 DEC-163 批 3 的语义,已整套退役);
    t20 基率 n < 30 禁出旗(不写数)。"""
    with _session(conn) as conn:
        phase = conn.execute(
            "SELECT phase, date AS trade_date FROM sentiment_phase_daily"
            " WHERE phase IS NOT NULL AND date <= %(d)s ORDER BY date DESC, computed_at DESC LIMIT 1",
            {"d": as_of},  # 🔴 重大修复 W3 回修 4:截至 as_of
        ).fetchone()
        in_dir, concept_only, basis = research_face_membership(conn)
    phase_det = {
        "phase": phase["phase"] if phase else None,
        "phase_as_of": str(phase["trade_date"]) if phase else None,
        # 🔴 语义随 DEC-212 §1.5 / E-5 改:原 "modulate_only_never_gate(DEC-163)"
        #    —— 现在连 modulate 都没有了,只剩 display。
        "semantics": "display_label_only(DEC-212 E-5 · 不调仓位/窗口/腿型/兑现窗 · 总仓上限归环境档 DEC-283 R1)",
    }
    hits: dict[str, FlagRow] = {}
    for code in uni:
        det: dict[str, Any] = {
            "sentiment": phase_det,
            **direction_context_detail(code, in_dir, concept_only, basis),
        }
        hits[code] = {
            "state": "pass",
            "severity": "informational",
            "detail": det,
            "report_period": None,
            "data_as_of": as_of,
        }
    return hits


# 🔴 `swing_fund_leg`(em/akshare 观察面资金腿)已随 PLAN 1.13 / DEC-210 **整条删除**
#   (2026-09-03 · 审计 L5 F-02)。**不是标记退役,是删除**(DEC-183 疫苗:留着注释掉的
#   实现会被下一个会话重新接回去)。
#
#   为什么删而不是修:它的 20 日窗 z 建在**中途换过定义的序列**上 ——
#   `individual_capital_flow_daily.main_net_inflow` 07-07 前是 em 主力、之后 71% 是
#   同花顺净额兜底值(08-17 起 ≈100%)⇒ μ/σ 混两种定义,而**最近 20 行全是第二种**。
#   `gap_selfheal.REPORT_ONLY_TABLES` 自己早写着「混写会污染 20 日 z」,只是它不是通过
#   补数发生的,是通过兜底写口**每天**发生。实测后果:两腿同码同日 z **符号相反 50%**
#   (168/337),而 em 腿单独贡献 F0 资金候选的 31%;它的 pass 行里 53% 数据龄 >5 天。
#   「两腿并集」的论证前提是「两条腿各自口径内自洽」—— 这个前提在它身上不成立。
#
#   它的职责由 `_flag_swing_fund_leg_mkt` 完整承接(全市场 · DEC-230 D2 起 iFinD 序列 · 覆盖 5,528 只 vs
#   本腿 325 只 · 同样的 20 行窗 / 自身基线 z / n>=20 判据),且口径已收成
#   `src.core.capital_flow.MAIN_NET_INFLOW_SQL` 单一定义。
#   历史行留在 `redflag_daily` 表里不删(可回溯),只是不再产新行。


#: 一条快讯关联的码不超过这么多只 ⇒ 标题没点名也算本票事件(1~2 只的快讯多半就是在说它)
ASSET_EVENT_MAX_UNNAMED_CODES = 2


def asset_event_is_own(code: str, name: str | None, title: Any, n_codes: Any) -> bool:
    """这条盯词快讯算不算**这只票自己**的资产事件(纯函数 · 2026-11-12).

    标题含本票 6 位码或简称 ⇒ 算;否则只在这条快讯关联码 ≤ `ASSET_EVENT_MAX_UNNAMED_CODES` 只时算。
    病(研判场 11-05 夜 · 压测 #12):08-27「湖南黄金43.34亿元资产注入复牌涨停!黄金股ETF…」`matched_codes` 带 10 只黄金股,
    原写法给 10 只全标「有资产注入事件」(000506 / 002155 …)。
    """
    t = str(title or "")
    if str(code) in t:
        return True
    nm = str(name or "").strip()
    if nm and nm in t:
        return True
    try:
        return int(n_codes) <= ASSET_EVENT_MAX_UNNAMED_CODES
    except (TypeError, ValueError):
        return False


def _flag_major_asset_event(as_of: date, uni: dict[str, dict]) -> dict[str, FlagRow]:
    """advisory 重组/关联注入公告(主持 08-27 裁定 (b) · 实验③ 002155 型缺口)。
    cls_telegraph 近 180 天盯词(G-1 解禁盯词同型)。三态语义:公告类「没查到公告」
    = pass(源活着没事件),不是 no_data;detail 如实标盯词覆盖弱(快讯非全量公告)。
    🔴 2026-11-12:多码快讯只挂到标题点名的那只(或关联码 ≤2 只的快讯)—— `asset_event_is_own`。"""
    words = ("重大资产重组", "资产注入", "吸收合并", "借壳", "评估增值", "关联交易")
    with db_session() as conn:
        rows = conn.execute(
            "SELECT unnest(matched_codes) AS code, title, publish_ts,"
            " array_length(matched_codes, 1) AS n_codes FROM cls_telegraph"
            " WHERE publish_ts >= %s AND matched_codes IS NOT NULL"
            " AND (" + " OR ".join(["title LIKE %s"] * len(words)) + ")",
            (as_of - timedelta(days=180), *[f"%{w}%" for w in words]),
        ).fetchall()
    by_code: dict[str, list] = {}
    for r in rows:
        c = str(r["code"])
        if not asset_event_is_own(c, (uni.get(c) or {}).get("name"), r["title"], r["n_codes"]):
            continue
        by_code.setdefault(c, []).append(r)
    hits: dict[str, FlagRow] = {}
    for code, evts in by_code.items():
        if code not in uni:
            continue
        latest = max(evts, key=lambda e: e["publish_ts"])
        hits[code] = {
            "state": "flag",
            "severity": "advisory",
            "detail": {
                "events": len(evts),
                "latest_title": str(latest["title"])[:100],
                "latest_ts": str(latest["publish_ts"]),
                "watchword_coverage": "weak_newsflash_only",
            },
            "report_period": None,
            "data_as_of": latest["publish_ts"].date() if latest["publish_ts"] else as_of,
        }
    return _fill(
        uni,
        hits,
        "pass",
        "advisory",
        default_detail={"basis": "no_event_in_watchwords_180d(source_alive)"},
        data_as_of=as_of,
    )


def _flag_exchange_alert(as_of: date, uni: dict[str, dict]) -> dict[str, FlagRow]:
    """advisory 交易所异常波动 / 严重异常波动 / 重点监控(W3-2 · DEC-246 · 2026-09-26 · 首版只印 · 20 庭日后再议 hard)。

    监管介入是派发段最硬的官方事实(RESEARCH-2026-09-24 §3 A 级 · 603636 在庭当周在榜),此前系统无源。
    判据(与证据包 `_SQL_EXCH_ALERT` / 日报校准段同一把尺):近 `EXCHANGE_ALERT_LOOKBACK_TD` 个交易日内有
    异动 / 严重异动公告,或 as_of 落在重点监控在榜窗 [trade_date, period_end] 内 ⇒ flag。
    三态:没命中 = pass(源活着无事件 · 与 `major_asset_event` 同型);表未建 ⇒ 整旗缺行(不当 pass)。
    **不设 hard**:异动公告本身是价格已动的事实,当 hard 等于把高位票一票否决 —— 方向由庭判(持仓法庭派发证据 / 庭上桌必答)。
    """
    from src.fetch.tushare_dimensions import EXCHANGE_ALERT_LOOKBACK_TD

    with db_session() as conn:
        exists = conn.execute("SELECT to_regclass('public.exchange_alert_daily') AS t").fetchone()
        if not exists or not exists["t"]:
            raise RuntimeError("exchange_alert_daily 未建(0271 未跑)· 整旗缺行")
        rows = conn.execute(
            f"""
            WITH win AS (
                SELECT min(trade_date) AS d0 FROM (
                    SELECT trade_date FROM trade_calendar WHERE is_trading_day AND trade_date <= %(d)s
                    ORDER BY trade_date DESC LIMIT {EXCHANGE_ALERT_LOOKBACK_TD}) x
            )
            SELECT e.code,
                   count(*) FILTER (WHERE e.kind = 'shock' AND e.trade_date >= win.d0) AS shock_n,
                   count(*) FILTER (WHERE e.kind = 'high_shock' AND e.trade_date >= win.d0) AS high_shock_n,
                   bool_or(e.kind = 'alert' AND e.trade_date <= %(d)s AND COALESCE(e.period_end, %(d)s) >= %(d)s) AS on_alert,
                   max(e.trade_date) AS last_date,
                   max(e.reason) FILTER (WHERE e.kind IN ('shock', 'high_shock') AND e.trade_date >= win.d0) AS reason,
                   max(e.alert_type) FILTER (WHERE e.kind = 'alert') AS alert_type
            FROM exchange_alert_daily e, win
            WHERE e.trade_date <= %(d)s AND e.trade_date >= %(d)s::date - INTERVAL '120 days'
            GROUP BY e.code
            """,
            {"d": as_of},
        ).fetchall()
    hits: dict[str, FlagRow] = {}
    for r in rows:
        code = str(r["code"])
        if code not in uni:
            continue
        shock_n, high_n, on_alert = (
            int(r["shock_n"] or 0),
            int(r["high_shock_n"] or 0),
            bool(r["on_alert"]),
        )
        if not (shock_n or high_n or on_alert):
            continue
        hits[code] = {
            "state": "flag",
            "severity": "advisory",
            "detail": {
                "shock_n": shock_n,
                "high_shock_n": high_n,
                "on_alert": on_alert,
                "alert_type": r.get("alert_type"),
                "reason": (str(r.get("reason") or "")[:60] or None),
                "last_date": str(r.get("last_date") or ""),
                "window_td": EXCHANGE_ALERT_LOOKBACK_TD,
                "court_must_answer": "交易所已介入(异动 / 严重异动 / 重点监控)—— 这是派发段的官方事实还是主升期的形状?附读数答",
            },
            "report_period": None,
            "data_as_of": r.get("last_date") or as_of,
        }
    return _fill(
        uni,
        hits,
        "pass",
        "advisory",
        default_detail={
            "basis": f"no_exchange_alert_in_{EXCHANGE_ALERT_LOOKBACK_TD}td(source_alive)"
        },
        data_as_of=as_of,
    )


def _flag_tech_chase(as_of: date, uni: dict[str, dict]) -> dict[str, FlagRow]:
    """advisory 技术因子过热读数(W7 · 拍板 9 · DEC-248 · 2026-09-26 · 只印不闸 · 不减分 · 不设 hard · DEC-289 P6).

    RESULT-2026-09-24-tushare-factor-ic-tech.md:23 个月末截面过线 11 个因子 IC 全负 ——
    RSI24 −0.085 · MTM −0.095 · BRAR-AR −0.099(值越高、未来 20 日越弱)。
    判据(与证据包 `SQL_TECH_PR` / 预裁 `risk_penalty` 同一把尺):三因子**当日截面**分位 ≥ `TECH_CHASE_PCTILE`
    的个数 ≥ `TECH_CHASE_MIN_HITS` ⇒ flag;三态:算得出但没命中 = pass;表未建 ⇒ 整旗缺行(不当 pass)。
    **不设 hard**:高分位是主升期票的常态形状(DEC-233「连板高位不单独构成派发」同源),方向由庭判。
    """
    from src.fetch.tushare_dimensions import (
        TECH_CHASE_MIN_HITS,
        TECH_CHASE_PCTILE,
        tech_chase_hits,
        tech_date_cte,
    )

    with db_session() as conn:
        exists = conn.execute("SELECT to_regclass('public.tech_factor_daily') AS t").fetchone()
        if not exists or not exists["t"]:
            raise RuntimeError("tech_factor_daily 未建(0273 未跑)· 整旗缺行")
        rows = conn.execute(
            f"""
            WITH {tech_date_cte("%(d)s")}
            SELECT code, trade_date, rsi_24, mtm, brar_ar,
                   PERCENT_RANK() OVER (ORDER BY rsi_24) AS rsi24_pr,
                   PERCENT_RANK() OVER (ORDER BY mtm) AS mtm_pr,
                   PERCENT_RANK() OVER (ORDER BY brar_ar) AS brar_pr
            FROM tech_factor_daily, dd
            WHERE trade_date = dd.d AND rsi_24 IS NOT NULL AND mtm IS NOT NULL AND brar_ar IS NOT NULL
            """,
            {"d": as_of},
        ).fetchall()
    if not rows:
        # 20 个自然日内没有截面齐全的因子日(F10′ 新口径)⇒ 全体照旧落 pass,但必须有人知道(合入评审 2026-11-05)
        logger.warning(
            "redflag tech_chase · 20 日内没有截面齐全的技术因子日 ⇒ 本旗全体按 pass(源头断供)"
        )
    hits: dict[str, FlagRow] = {}
    for r in rows:
        code = str(r["code"])
        if code not in uni:
            continue
        n = tech_chase_hits(dict(r))
        if n is None or n < TECH_CHASE_MIN_HITS:
            continue
        hits[code] = {
            "state": "flag",
            "severity": "advisory",
            "detail": {
                "chase_hits": n,
                "rsi24_pr": round(float(r["rsi24_pr"]), 3),
                "mtm_pr": round(float(r["mtm_pr"]), 3),
                "brar_pr": round(float(r["brar_pr"]), 3),
                "pctile_line": TECH_CHASE_PCTILE,
                "court_must_answer": "三因子截面高分位 = 全市场里最像追高的那一档(IC 全负)—— 这是主升期形状还是派发段?附读数答",
            },
            "report_period": None,
            "data_as_of": r["trade_date"],
        }
    return _fill(
        uni,
        hits,
        "pass",
        "advisory",
        default_detail={
            "basis": f"tech_chase_hits<{TECH_CHASE_MIN_HITS}_or_no_factor_row(source_alive)"
        },
        data_as_of=as_of,
    )


# ────────────────────────────────────────────────────────────
# 主流程 + job
# ────────────────────────────────────────────────────────────

#: `swing_fund_leg_mkt` 的数据源 —— 全市场 iFinD p02026 个股资金流(沪深 A 每日约 5,270 只 · DEC-230 D2)。
#: 🔴 2026-09-17 由 tushare `moneyflow_dc` 序列切到 iFinD 序列(单一来源):20 行窗 z 的 μ/σ 只在 iFinD 行内算,
#:   DEC-254(2026-09-27)起含 iFinD 断供日的东财补位行(同一批票 · detail 报窗里几天 `dc_fill_days_in_window`),
#:   iFinD 历史 06-09 起连续(09-17 按日回补),更早段下周配额清零后续补;窗口不足的票按 `minn` 判据如实不出。
#: 🔴 主力口径 **超大+大**(`src.core.capital_flow`):iFinD「大单净额」与两档和逐行相等(差 ≤1 元)。
#: ⚠️ 北交所 / 老三板 iFinD 五档恒空 ⇒ 这些票没有资金腿读数(不落空行 · 不拿别家补)。
_SQL_SWING_FUND_MKT = f"""
WITH win AS (
    SELECT code, trade_date,
           sum({MAIN_NET_INFLOW_SQL}) OVER (
               PARTITION BY code ORDER BY trade_date
               ROWS BETWEEN %(w)s PRECEDING AND CURRENT ROW
           ) win20,
           count(*) OVER (
               PARTITION BY code ORDER BY trade_date
               ROWS BETWEEN %(w)s PRECEDING AND CURRENT ROW
           ) win_rows,
           first_value(trade_date) OVER (
               PARTITION BY code ORDER BY trade_date
               ROWS BETWEEN %(w)s PRECEDING AND CURRENT ROW
           ) win_from,
           count(*) FILTER (WHERE source_vendor IN ('dc_fill', 'dc_bj')) OVER (
               PARTITION BY code ORDER BY trade_date
               ROWS BETWEEN %(w)s PRECEDING AND CURRENT ROW
           ) win_dc
    FROM ifind_individual_capital_flow_daily
    WHERE {FLOW_READ_VENDORS_SQL}
      AND super_large_net_inflow IS NOT NULL AND large_net_inflow IS NOT NULL
      AND trade_date <= %(d)s
), stats AS (
    SELECT code,
           (array_agg(win20 ORDER BY trade_date DESC))[1] latest_win20,
           (array_agg(win_rows ORDER BY trade_date DESC))[1] latest_win_rows,
           (array_agg(win_from ORDER BY trade_date DESC))[1] latest_win_from,
           (array_agg(win_dc ORDER BY trade_date DESC))[1] latest_win_dc,
           max(trade_date) latest_date,
           min(trade_date) baseline_from,
           avg(win20) mu, stddev_samp(win20) sd, count(*) n
    FROM win GROUP BY code
)
SELECT s.*,
       (SELECT count(*) FROM trade_calendar c
         WHERE c.is_trading_day
           AND c.trade_date BETWEEN s.latest_win_from AND s.latest_date
       ) AS latest_win_span_td
  FROM stats s WHERE s.n >= %(minn)s
"""


def _flag_swing_fund_leg_mkt(
    as_of: date, uni: dict[str, dict], *, conn: Any = None
) -> dict[str, FlagRow]:
    """**全系统唯一**的资金确认腿(全市场 · 2026-08-30 建 · PLAN 1.13 起独立承担 · DEC-230 D2 起读 iFinD 序列)。

    ## 它现在为什么是唯一一条

    出生时它是**第二条腿**(与 em/akshare 观察面腿并集),理由是覆盖:
    em 腿只覆盖 `holdings ∪ candidate_pool` 的 **325 / 5,570 = 5.8%**,
    ⇒ `f0_nomination` 的资金那一路在结构上发现不了观察面以外的票,而全市场数据一直在库里零读方。

    PLAN 1.13(DEC-210 · 2026-09-03)把 em 腿整条删掉后,本腿独立承担资金证据:
    并集的前提是「两条腿各自口径内自洽」,而 em 腿的序列**内部就换过定义**
    (07-07 前 em 主力 / 之后 71% 同花顺净额),两腿同码同日 z **符号相反 50%**。
    删的理由与覆盖无关,与**它那条序列不能求 z** 有关(详见上方删除处的疫苗注释)。

    ## 判据

    20 **行**窗(不是日历窗)、对自身基线求 z、`n >= 20` 才出行;
    主力口径 = **超大+大**(`src.core.capital_flow` 单一真相)。

    ⚠️ **不设 flag 态**:资金**方向本身不是风险**
    (68% 的票日常净流出是常态,`abs_sign_forbidden_as_flag`)⇒ 只有 pass / no_data 两态,
    z 值放 detail 里给 swing 轨资格逻辑读。
    """
    with _session(conn) as conn:
        rows = conn.execute(
            _SQL_SWING_FUND_MKT,
            # 🔴 重大修复 W3 回修 4:截至 as_of(只读那天及以前的行 · 票卡 / 证据包重渲都是点时刻值)
            {"w": RADAR_FUND_WIN_ROWS - 1, "minn": RADAR_FUND_WIN_ROWS, "d": as_of},
        ).fetchall()
    hits: dict[str, FlagRow] = {}
    for r in rows:
        code = r["code"]
        if code not in uni:
            continue
        lw, mu, sd = _f(r["latest_win20"]), _f(r["mu"]), _f(r["sd"])
        z = (lw - mu) / sd if (lw is not None and mu is not None and sd and sd > 0) else None
        hits[code] = {
            "state": "pass",
            "severity": "informational",
            "detail": {
                "main_net_20d_yuan": lw,
                "z_vs_self_baseline": round(z, 3) if z is not None else None,
                "baseline_n": r["n"],
                "window_rows": r["latest_win_rows"],
                "window_span_trading_days": r["latest_win_span_td"],
                "baseline_from": str(r["baseline_from"]),
                # 🔴 口径自报 —— 这个 z 与任何按 `main_net_inflow` 源值算的读数**不可比**
                "vendor": "ifind_p02026" + ("+dc_fill" if r.get("latest_win_dc") else ""),
                # DEC-254:窗里 iFinD 断供日的东财补位天数(同一批票 · 回补后自动换回)
                "dc_fill_days_in_window": int(r.get("latest_win_dc") or 0),
                "dc_fill_note": dc_fill_note(r.get("latest_win_dc")) or None,
                "main_flow_caliber": "super_large+large(PLAN 1.13 全系统唯一定义)",
                "window_semantics": (
                    "rows_not_calendar: 缺失交易日不当 0 参与(该行不存在,不进聚合),"
                    "自动往前多取一天补足 20 行 ⇒ 样本数恒定、日历跨度可能多于 20 天"
                ),
                "note": "abs_sign_forbidden_as_flag(68pct_negative_is_normal)",
            },
            "report_period": None,
            "data_as_of": r["latest_date"],
        }
    return _fill(
        uni,
        hits,
        "no_data",
        "informational",
        default_detail={"basis": "ifind_capflow_history_lt_20_rows"},
        data_as_of=as_of,
    )


def _flag_no_actual_controller(as_of: date, uni: dict[str, dict]) -> dict[str, FlagRow]:
    """无实际控制人(DEC-204 · advisory · **双向信号,不是排雷旗**)。

    ## 它此前为什么完全不可见

    A 股有一批公司**真的没有实际控制人**(平安银行 / 万科A / 中兴 / 南玻A / 中国宝安 …),
    iFinD 对它们真调成功且**明确返空**;而 `ifind_supplement._upsert_rows` 的
    「全空内容行不写」守卫会把整行丢掉(那条守卫本身是对的:写空行会盖掉旧行的股东事实)
    ⇒ **「没有实际控制人」和「我们没取到实控人」在库里长得一模一样**。
    实测 2026-08-30:红旗门宇宙 5,570 只里 **348 只(6.2 pct)** 处于这个状态。

    ## 为什么是 advisory 而不是 hard

    它在 A 股是**双向**的:
    - **正面** —— 控制权可争夺 ⇒ 举牌 / 重组 / 混改预期的结构性土壤;
    - **负面** —— 治理真空,没有人对长期负责;定增、关联交易、战略摇摆缺制衡。
    ⇒ 方向由庭判,机器只负责**让它上桌必答**(advisory 语义:庭可举证推翻但必附反证)。
    **绝不设成 hard** —— 那等于把一批优质公司(平安银行/万科)一票拒,是新造一道怯懦闸。

    三态直读 `actual_controller_snapshot.controller_status`(0191):
    `none` → flag · `known` → pass · `unknown`/缺行 → **no_data**(如实标缺维,不当 pass 蒙混)。

    ## 🔴 PLAN 1.14(DEC-210 · L5 F-05)· 它上线两天就失明了

    现查 2026-09-01:**5,131 / 5,572 = 92% 返 no_data**。根因不在本函数,在写口:
    `controller_status` 的 `known` 只在 migration 0191 里按 `name` 非空回填过一次,
    yaml 的 `indicator_map` 里没有任何东西写它 ⇒ 每次月初 slot3 全量重写快照行,
    `name` 有值而状态落 NULL,上个月的 known 被洗掉(09-01 有 5,109 行是这个形状,
    其中 5,101 个 code「最新行 NULL 但历史行 known」)。

    两处一起改才治得住:
    - **写口**(`ifind_supplement._upsert_rows` 派生)治将来;
    - **读口**(这里)治现在 —— 只改写口的话,这面旗要等到下个月初才恢复视力。
    读口两步:① 取该 code **任一非 NULL 状态**的最新行(而不是绝对最新行);
    ② 仍为空时按同一条规则(`name` 非空 ⇒ known)派生,规则本体在
    `src.core.controller_status`(与写口同一个函数,不许各写一遍)。
    """
    with db_session() as conn:
        rows = conn.execute(
            # DISTINCT ON 的排序键把「有状态的行」排在前面:
            # 一个**旧的** known 比一个**新的** NULL 更有信息量(后者是重写留下的洞,不是新事实)
            "SELECT DISTINCT ON (code) code, controller_status, name,"
            " controller_verified_at, snapshot_date"
            " FROM actual_controller_snapshot"
            " ORDER BY code, (controller_status IS NOT NULL) DESC, snapshot_date DESC"
        ).fetchall()
        # `name` 兜底取**绝对最新行**(名字是内容不是状态,新的更准)
        name_rows = conn.execute(
            "SELECT DISTINCT ON (code) code, name FROM actual_controller_snapshot"
            " WHERE name IS NOT NULL AND btrim(name) <> ''"
            " ORDER BY code, snapshot_date DESC"
        ).fetchall()
    by_code = {str(r["code"]): dict(r) for r in rows}
    latest_name = {str(r["code"]): str(r["name"]) for r in name_rows}
    hits: dict[str, FlagRow] = {}
    for code in uni:
        r = by_code.get(code)
        st = derive_controller_status(
            (r or {}).get("controller_status"), latest_name.get(code) or (r or {}).get("name")
        )
        if st == "none":
            state, det = (
                "flag",
                {
                    "controller_status": "none",
                    "meaning": "vendor_confirmed_no_actual_controller(NOT missing_data)",
                    "verified_at": str((r or {}).get("controller_verified_at") or ""),
                    "direction": "two_sided: takeover/restructuring_optionality vs governance_vacuum",
                    "court_must_answer": "这只票没有实际控制人 —— 你是把它当可争夺的期权,还是当治理真空?",
                },
            )
        elif st == "known":
            _nm = latest_name.get(code) or str((r or {}).get("name") or "")
            state, det = (
                "pass",
                {
                    "controller_status": "known",
                    "controller": _nm,
                    # 状态列为空、靠 name 派生出来的行如实标 —— 结论一样,来源不一样
                    "status_source": (
                        "stored"
                        if str((r or {}).get("controller_status") or "").strip()
                        else "derived_from_name"
                    ),
                },
            )
        else:
            state, det = (
                "no_data",
                {
                    "controller_status": st or "(no_row)",
                    "note": "未核验 —— 这既不是「有实控人」也不是「无实控人」",
                },
            )
        hits[code] = {
            "state": state,
            "severity": "advisory",
            "detail": det,
            "report_period": None,
            "data_as_of": (r or {}).get("snapshot_date") or as_of,
        }
    return hits


#: 🔴 重大修复 W3(2026-11-23 · W0-SPEC §1.5 末条 · DEC-338):旗表只留真正的旗 ——
#:   寄存在旗表里只出数不判的三栏 `chips` · `direction_context` · `rr_geometry` 迁进票卡(`src/fetch/object_cards.py` ·
#:   同一组计算函数 `_flag_chips` / `_flag_direction_context` / `_flag_rr_geometry` · 换落点),
#:   资金 z(`_flag_swing_fund_leg_mkt` · 原 `severity='swing_gate'` · 三轨尾巴的名字退)同样迁进票卡与证据包读方
#:   (`evidence_pack_render._fund_z_facts`)—— 四面都不再进 `redflag_daily` 新批次(历史行留着 · 读口按最新一批读)。
FLAG_FUNCS: list[tuple[str, Callable[[date, dict], dict[str, FlagRow]]]] = [
    ("st_delist", _flag_st_delist),
    ("audit_opinion", _flag_audit_opinion),
    ("pledge", _flag_pledge),
    ("goodwill", _flag_goodwill),
    ("deduct_valuation", _flag_deduct_valuation),
    ("ocf_triangle", _flag_ocf_triangle),
    ("holder_reduction", _flag_holder_reduction),
    ("unlock", _flag_unlock),
    ("consensus_gap", _flag_consensus_gap),
    ("segment", _flag_segment),
    ("major_asset_event", _flag_major_asset_event),
    # DEC-204 · 无实际控制人(advisory 双向 · 此前 348 只被表达成「没有数据」全系统不可见)
    ("no_actual_controller", _flag_no_actual_controller),
    # W3-2 · DEC-246(2026-09-26)· 交易所异动 / 严重异动 / 重点监控(advisory 只印 · 20 庭日后再议 hard)
    ("exchange_alert", _flag_exchange_alert),
    # W7 · DEC-248(2026-09-26)· 技术因子过热读数(advisory 只印 · 不减分 · DEC-289 P6 · IC 全负的三因子截面高分位)
    ("tech_chase", _flag_tech_chase),
]


def run_flags(as_of: date, flag_ids: list[str]) -> dict[str, Any]:
    """只重算点名的几面旗(逐旗独立落盘 · 与 20:05 整批同一条路径)· 不跑 F0 提名尾步.

    用处:上游表当晚补齐后重算依赖它的旗(2026-09-28 · 技术因子 19:40 只到半个市场 ⇒ 21:40 补齐班重拉后
    `tech_chase` 按全市场截面重算;20:05 那班算的是半个市场的分位)。未知旗名忽略并在返回值里点名。
    """
    uni = _universe()
    stats: dict[str, Any] = {"as_of": str(as_of), "universe": len(uni)}
    known = {fid for fid, _fn in FLAG_FUNCS}
    stats["unknown"] = sorted(set(flag_ids) - known)
    _run_flag_funcs(as_of, uni, [(f, fn) for f, fn in FLAG_FUNCS if f in set(flag_ids)], stats)
    return stats


def _run_flag_funcs(
    as_of: date,
    uni: dict,
    funcs: list[tuple[str, Callable[[date, dict], dict[str, FlagRow]]]],
    stats: dict[str, Any],
) -> None:
    for flag_id, fn in funcs:
        try:
            rows = fn(as_of, uni)
            n = _upsert_flag(as_of, flag_id, rows)
            n_flag = sum(1 for r in rows.values() if r["state"] == "flag")
            n_nd = sum(1 for r in rows.values() if r["state"] == "no_data")
            stats[flag_id] = {"rows": n, "flag": n_flag, "no_data": n_nd}
            logger.info(f"redflag {flag_id}: rows={n} flag={n_flag} no_data={n_nd}")
        except Exception as e:  # noqa: BLE001 · 单旗独立落盘,崩溃缺行由覆盖面板暴露
            logger.error(f"redflag {flag_id} FAILED: {type(e).__name__}: {e}")
            stats[flag_id] = {"error": f"{type(e).__name__}: {e}"}


def run_redflag_daily(as_of: date | None = None) -> dict[str, Any]:
    """逐旗计算、逐旗独立落盘;单旗崩溃缺行(诚实缺位,面板暴露),不拖全局。"""
    as_of = as_of or today_cn()
    uni = _universe()
    stats: dict[str, Any] = {"as_of": str(as_of), "universe": len(uni)}
    _run_flag_funcs(as_of, uni, list(FLAG_FUNCS), stats)
    # 🔴 2026-09-28(DEC-256):单旗失败此前只进嵌套 `stats[flag]['error']`(逐旗落盘不拖全局是对的)⇒ 调度器软失败检测
    #    看不见 ⇒ W3 / W7 两面新旗被闭集拒写一整晚,没有卡、日报也漏。提到顶层让 registry 软失败告警接住(旗照样逐旗落盘)。
    failed = {f: v["error"] for f, v in stats.items() if isinstance(v, dict) and v.get("error")}
    if failed:
        stats["flags_failed"] = True
        stats["error"] = " · ".join(f"{f}: {e}" for f, e in failed.items())[:400]
    # F0 提名尾步(拍板 #11 · 串行保证 20:08 证据包渲染读到当日提名行,零时序竞态)
    try:
        # 🔴 2026-08-30 起 `run_f0_nomination` **不再写 shortlist_daily**(拆掉 F0 的闸)·
        #   它现在只返回机械面漏斗读数 = 数据供应。发现面迁到 `ignition_cluster_leads`
        #   (点火池−研究池 差集 → 环节级簇 → 研判场新簇立项位)。别把这行当成「还在提名」。
        from src.fetch.f0_nomination import run_f0_nomination

        stats["f0_nomination"] = run_f0_nomination(as_of)
    except Exception as e:  # noqa: BLE001 · 提名失败不拖红旗落库(旗表已写完)
        logger.error(f"f0_nomination FAILED: {type(e).__name__}: {e}")
        stats["f0_nomination"] = {"error": f"{type(e).__name__}: {e}"}
    return stats


@scheduled_job(
    trigger="cron",
    operation="redflag_daily_job",
    trading_day_only=True,
    hour=20,
    minute=5,
    day_of_week="mon-fri",
)
def job_redflag_daily() -> dict[str, Any]:
    """20:05 全市场红旗计算(20:03 筹码落库后 · 20:20 night_readiness 就绪守卫前)。

    cat=redflag · scope=global · source_type=local_compute · 0-LLM
    消费方:闸门 18(C 组 record_decision)/ F0 渲染红旗列 / 夜链就绪守卫 / 覆盖面板。
    """
    return run_redflag_daily()
