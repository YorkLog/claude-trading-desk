"""硬事实表 `hard_facts` —— 「这只票有哪些发生了的事」(重大修复 W1a · W0-SPEC §1.10 · 迁移 0340 · 2026-11-23).

## 它治什么

硬事实此前靠对公告标题与散文做关键词匹配,词表散在三处(`veto_class` · `reject_reason_gate:64` · `kill_materialize:83-86`),
没有一张「这只票有什么事」的表(`inventory/B2` §7)⇒ 票卡、首封硬催化核、写口硬事实门、红旗公告腿各自现查各自认。

## 口径

- **一行一件事**:`code` · `fact_kind`(17 类闭集 `FACT_KINDS` · 补 1 加减值 / 诉讼仲裁 / 冻结)· `polarity` · `event_date`(公开那天)· `announced_at` · `title` · `excerpt` ·
  `source`(来源表)· `source_ref`(那张表里的行键)· `valid_until` · `detected_by`(哪条规则);唯一键 `(code, fact_kind, event_date, source_ref)`
  ⇒ 重跑不重复写(`upsert` 只在内容变了时才改那一行)。
- **原料只用库里现成的表**(B2 §7):公告标题 `company_announcement` · 交易所异动 `exchange_alert_daily` · 解禁 `share_float_unlock` ·
  披露日 `disclosure_date` · 质押 `pledge_stat_weekly` / `pledge_holder_latest` · 控股权转让 `holder_transfer_events` · 审计意见 `audit_opinion_annual`。
- **公告标题词表只留一份**:规则里的触发词只许取自 `src/core/veto_class.hard_fact_title_terms()`(测试钉 · 新词先加进那里);
  限定词(计划 / 预披露 · 回复 · 撤销 · 终止 …)是规则条件,不是事件词。标题先去掉「简称:」前缀(`*ST 某某:…` 的 ST 是名字不是事件)。
- **质押平仓线库里没有**(三张质押表都没这一列)⇒ `pledge_high` 只按质押比例出行(线 = 红旗同一把尺
  `redflag_daily.REDFLAG_PLEDGE_ADV_PCT` 总股本口径 · `REDFLAG_PLEDGE_CTRL_ADV_PCT` 该股东持股口径),excerpt 写平仓线 `not_collected`,不编。
- **截至 `as_of` 的纯函数**(W0-SPEC §0.2):只读入库时刻 ≤ as_of 的行(公告 `fetched_at` · 其余表 `created_at` / `first_seen_at` / `updated_at`)。
- `build(conn, day, as_of)` = `day` 那天**公开**的事 + 排期落在 `[day, day + SCHEDULE_AHEAD_DAYS]` 的解禁 / 财报披露日(提前知道才有用);
  `earnings_date` 源里没有公告日 ⇒ `event_date` = 预约披露日。
- 极性是给读方的标签,不是闸:`restructuring` / `major_contract` / `earnings_preannounce` / `control_transfer` 的 `positive` 行 = 硬催化。
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from psycopg.rows import dict_row

from src.core.time_utils import _CN_TZ, today_cn
from src.core.veto_class import REGULATORY_LETTER_TERMS

#: 排期类(解禁 · 财报披露日)提前多少天进表 —— 与事件日历「已知日程最远写到几天后」同一个数(不另立判据)
from src.db.event_calendar import MAX_AHEAD_DAYS as SCHEDULE_AHEAD_DAYS

FACT_KINDS: tuple[str, ...] = (
    "regulatory_letter",
    "investigation",
    "reduction_plan",
    "unlock",
    "earnings_date",
    "exchange_alert",
    "audit_opinion",
    "pledge_high",
    "st_risk",
    "suspension",
    "restructuring",
    "major_contract",
    "earnings_preannounce",
    "control_transfer",
    # W1a 补 1(2026-11-23 · 主会话拍板):全史命中清单里闭集外的高频三类(减值 307 · 诉讼 83 + 仲裁 30 · 冻结 38)· 都是负面
    "impairment",
    "litigation",
    "asset_freeze",
)
POLARITIES: tuple[str, ...] = ("negative", "positive", "neutral")
#: 硬催化 = 这几类的 positive 行(W0-SPEC §1.10)
CATALYST_KINDS: tuple[str, ...] = (
    "restructuring",
    "major_contract",
    "earnings_preannounce",
    "control_transfer",
)


#: 中介机构文书 / 编号附件 / 随附披露 —— 同一件事公司自己的公告已出一行,这些再出就是重复(全史命中清单 @2026-11-23:
#: 「资产重组」130 次只 28 只票 · 多是「3-2 本次重大资产重组涉及的…评估报告」;「重大合同」里有律所法律意见书;
#: 「要约收购」全是券商核查意见;「停牌」里有「停牌前一个交易日前十大股东持股情况」)
_COMPANION_TERMS: tuple[str, ...] = (
    "律师事务所",
    "会计师事务所",
    "资产评估",
    "法律意见书",
    "核查意见",
    "核查报告",
    "独立财务顾问",
    "评估报告",
    "评估说明",
    "证券股份有限公司关于",
    "证券有限责任公司关于",
    "承销保荐有限公司关于",
    "停牌前一个交易日",
    # 重组配套的董事会说明(「董事会关于本次交易符合《重组管理办法》…的说明」一笔交易出十几份)
    "董事会关于本次交易",
)
_NUMBERED_ATTACHMENT = re.compile(r"^\d+(?:-\d+)+")


def is_companion_doc(body: str) -> bool:
    """中介机构文书 / 编号附件 / 随附披露(纯函数)."""
    return bool(_NUMBERED_ATTACHMENT.match(body)) or any(t in body for t in _COMPANION_TERMS)


@dataclass(frozen=True)
class TitleRule:
    """一条公告标题识别规则:触发词(取自唯一词表)任一命中 ∧ 限定词(若有)任一命中 ∧ 排除词都不命中 ⇒ 出一行."""

    name: str
    kind: str
    triggers: tuple[str, ...]
    require_any: tuple[str, ...] = ()
    exclude_any: tuple[str, ...] = ()
    neutral_if: tuple[str, ...] = ()
    positive_if: tuple[str, ...] = ()
    negative_if: tuple[str, ...] = ()
    default: str = "negative"
    #: 否定词与正面词同时命中时否定词赢(回修 1 · 重组 / 合同 / 控制权:「未获核准」「未中标」不许读成正面)
    negative_wins: bool = False
    #: 本类的事由中介机构出具才算数(审计意见:会计师事务所的非标意见专项说明)⇒ 全局「中介文书」排除让路
    companion_ok: bool = False
    #: 额外判据(纯函数 · body → 是否成立)· 审计意见复用 redflag_daily 的同一口径
    check: Callable[[str], bool] | None = None

    def polarity(self, body: str) -> str:
        if any(w in body for w in self.neutral_if):
            return "neutral"
        pos = any(w in body for w in self.positive_if)
        neg = any(w in body for w in self.negative_if)
        if neg and (self.negative_wins or not pos):
            return "negative"
        if pos and not neg:
            return "positive"
        if pos and neg:
            return "neutral"
        return self.default

    def hits(self, body: str) -> list[str]:
        trig = [w for w in self.triggers if w in body]
        if not trig or (is_companion_doc(body) and not self.companion_ok):
            return []
        if self.check is not None and not self.check(body):
            return []
        if self.require_any and not any(w in body for w in self.require_any):
            return []
        if any(w in body for w in self.exclude_any):
            return []
        return trig


def _audit_title_hit(body: str) -> bool:
    """标题里的审计意见是不是非标(回修 1):先要有「审计」二字(「签订非标自动化设备合同」不算);
    再走 `redflag_daily.classify_audit_opinion` 同一口径(「保留意见」是「无保留意见」的子串 —— 那里踩过的坑不另立一套);
    标题写「非标准审计意见 / 非标意见」照算;认不出的写法不算(标题不是意见原文)."""
    if "审计" not in body:
        return False
    if "非标" in body:
        return True
    from src.fetch.redflag_daily import classify_audit_opinion

    sev, label = classify_audit_opinion(body)
    return sev is not None and not label.startswith("unrecognized")


#: 公告标题规则(顺序无关:一条标题可以出多类 · 各类各一行)· 触发词只许取自 `veto_class.hard_fact_title_terms()`(测试钉)
TITLE_RULES: tuple[TitleRule, ...] = (
    TitleRule(
        "regulatory_letter",
        "regulatory_letter",
        (
            *REGULATORY_LETTER_TERMS,
            "监管警示",
            "监管措施",
            "纪律处分",
            "通报批评",
            "公开谴责",
            "责令改正",
            "处罚",
        ),
        # 再融资 / IPO 的「审核问询函」是审核流程文书,不是监管措施(全史 176 次「问询函」里的大头)
        exclude_any=("审核问询",),
        # 「收到不予行政处罚决定书」是处罚程序的终点(回修 1)
        neutral_if=("回复", "回函", "不予"),
    ),
    TitleRule(
        "investigation",
        "investigation",
        ("立案", "调查通知书"),
        # 回修 1:只认监管 / 公安 / 监察 / 检察的立案;「子公司诉讼案件法院立案受理」「法院民事诉讼立案通知书」是诉讼(归 litigation)
        require_any=("证监会", "证券监督管理委员会", "证监局", "公安", "监察", "检察", "纪委"),
        exclude_any=("诉讼", "法院", "仲裁"),
        neutral_if=("结案", "撤销立案", "终止调查"),
    ),
    TitleRule(
        "reduction_plan",
        "reduction_plan",
        ("减持",),
        require_any=("计划", "预披露", "意向"),
        # 「自本次重组预案披露之日起至实施完毕期间的股份减持计划」是重组配套的减持说明(多为没有计划)
        exclude_any=("不减持", "承诺不", "不存在减持", "暂不减持", "实施完毕期间"),
        neutral_if=("结果", "完毕", "完成", "实施情况", "届满", "终止", "提前结束"),
    ),
    TitleRule(
        "st_risk",
        "st_risk",
        # 「重整 / 破产」不单独触发:清单里是参与别家重整投资 · 子公司破产 · 重整投资人限售股上市(都不是本公司 ST 风险);
        # 本公司重整带退市风险时标题会写「退市风险」(XXXXXX)
        ("风险警示", "退市", "终止上市", "摘牌", "退市整理", "暂停上市"),
        # 「以公开摘牌方式受让」是产权交易所竞得 · 「转债…摘牌」是可转债到期
        exclude_any=("不触及", "不存在", "公开摘牌", "转债"),
        positive_if=("撤销",),
    ),
    TitleRule("suspension", "suspension", ("停牌",), default="neutral"),
    TitleRule(
        "restructuring",
        "restructuring",
        (
            "资产重组",
            "重大重组",
            "重组预案",
            "重组草案",
            "重组问询",
            "重组复牌",
            "重组停牌",
            "终止重组",
            "终止重大资产重组",
            "要约收购",
            "收购",
        ),
        # 回修 1:缺省中性(进展 / 提示性公告);预案 / 草案 / 报告书 · 获批 / 核准 / 审核通过 / 注册生效 · 实施完成 / 过户完成 ⇒ 正面;
        # 中止 / 撤销 / 不再推进 / 取消 / 暂缓 / 终止 … ⇒ 负面,且与正面词同时命中时负面赢(「重组草案未获审核通过」)
        positive_if=(
            "预案",
            "草案",
            "报告书",
            "批复",
            "核准",
            "审核通过",
            "注册生效",
            "实施完成",
            "实施完毕",
            "过户完成",
        ),
        negative_if=(
            "终止",
            "中止",
            "撤销",
            "不再推进",
            "取消",
            "暂缓",
            "失败",
            "撤回",
            "否决",
            "未获",
            "不予",
        ),
        default="neutral",
        negative_wins=True,
    ),
    TitleRule(
        "major_contract",
        "major_contract",
        ("重大合同", "中标", "订单", "落标"),
        # 「关联方中标全资子公司工程」是关联交易 · 「订单数据的自愿性披露」是经营数据
        exclude_any=("关联方中标", "订单数据"),
        # 回修 1:缺省中性(只说进展);签订 / 签署 · 收到中标通知书 · 项目中标 / 预中标 ⇒ 正面;
        # 未中标 / 未能中标 / 落标(「中标」是「未中标」的子串)· 暂缓履行 / 终止 / 解除 ⇒ 负面且负面赢
        positive_if=("签订", "签署", "中标通知书", "项目中标", "预中标", "拟中标", "中标候选"),
        negative_if=("未中标", "未能中标", "落标", "流标", "暂缓履行", "终止", "解除", "取消"),
        default="neutral",
        negative_wins=True,
    ),
    TitleRule(
        "earnings_preannounce",
        "earnings_preannounce",
        ("业绩预告", "业绩快报", "预增", "预减", "预亏", "首亏", "扭亏", "略增"),
        positive_if=("预增", "扭亏", "略增", "增长", "盈利"),
        negative_if=("预减", "预亏", "首亏", "亏损", "下降", "略减", "续亏"),
        default="neutral",
    ),
    TitleRule(
        "control_transfer",
        "control_transfer",
        ("控制权变更", "实际控制人变更", "控股股东变更", "控制权"),
        require_any=("变更", "转让"),
        # 「收购…暨取得控制权」是本公司收购别家 · 「控股股东变更名称」是工商信息 · 「…变更相关承诺」是承诺变更
        # 回修 1:「股份转让不导致 / 未导致 / 不会使公司控制权变更」不出行
        exclude_any=(
            "不会导致",
            "不导致",
            "未导致",
            "不会使",
            "不涉及",
            "不发生",
            "未发生",
            "不存在",
            "不会发生",
            "取得控制权",
            "变更名称",
            "相关承诺",
        ),
        # 回修 1:缺省中性(进展);控制权拟发生变更 · 签署控制权转让协议 ⇒ 正面;终止 / 中止 / 撤销 / 取消 / 失败 ⇒ 负面且负面赢
        positive_if=(
            "拟发生变更",
            "发生变更",
            "控制权转让协议",
            "签署",
            "签订",
            "变更完成",
            "过户完成",
        ),
        negative_if=("终止", "中止", "撤销", "取消", "失败"),
        default="neutral",
        negative_wins=True,
    ),
    TitleRule(
        "audit_opinion",
        "audit_opinion",
        ("非标", "保留意见", "无法表示意见", "审计意见"),
        exclude_any=("标准无保留",),
        companion_ok=True,
        check=_audit_title_hit,
    ),
    # ── W1a 补 1 · 三类(都是负面 · 全史命中清单 @2026-11-23 见 receipts/W1a-hard-fact-hits.md)──
    TitleRule(
        "impairment",
        "impairment",
        ("减值",),
        exclude_any=("不存在",),
    ),
    TitleRule(
        "litigation",
        "litigation",
        ("诉讼", "仲裁"),
        # 「不存在重大诉讼 / 仲裁」的承诺 / 说明不是事
        exclude_any=("不存在",),
    ),
    TitleRule(
        "asset_freeze",
        "asset_freeze",
        ("冻结",),
        exclude_any=("不存在",),
        # 「解除冻结」是这件事的终点,不是又一次冻结(全史 38 条里 5 条)⇒ 中性
        neutral_if=("解除冻结", "解冻"),
    ),
)

PLEDGE_LIQUIDATION_LINE = "平仓线:not_collected(pledge_stat_weekly / pledge_holder_latest / share_pledge_history 三表都没有平仓线列 · 不编)"


def strip_name_prefix(title: str, sec_name: str | None) -> str:
    """去掉「简称:」前缀(`*ST 某某:…` 的 ST 是名字 · 不是事件)· 全角 / 半角冒号都认."""
    t = str(title or "").strip()
    name = str(sec_name or "").strip()
    if name and t.startswith(name):
        rest = t[len(name) :]
        if rest[:1] in ("：", ":"):
            return rest[1:].strip()
    # 简称对不上(改过名)时:冒号前不超过 10 字、且不像标题正文(没有「关于 / 公告」)才当前缀
    for sep in ("：", ":"):
        i = t.find(sep)
        if 0 < i <= 10 and "关于" not in t[:i] and "公告" not in t[:i]:
            return t[i + 1 :].strip()
    return t


def classify_title(title: str, sec_name: str | None = None) -> list[dict[str, Any]]:
    """一条公告标题 → 命中的 (类 · 极性 · 命中词 · 规则名) 清单(纯函数 · 一条标题可出多类)."""
    body = strip_name_prefix(title, sec_name)
    out: list[dict[str, Any]] = []
    for r in TITLE_RULES:
        hit = r.hits(body)
        if hit:
            out.append({"kind": r.kind, "polarity": r.polarity(body), "hits": hit, "rule": r.name})
    return out


def _cn(as_of: datetime) -> datetime:
    return as_of.replace(tzinfo=_CN_TZ) if as_of.tzinfo is None else as_of


def _asof_pair(as_of: date | datetime) -> tuple[date, datetime]:
    """as_of → (北京日期, 北京时刻);给日期 ⇒ 当天 23:59:59."""
    if isinstance(as_of, datetime):
        ts = _cn(as_of).astimezone(_CN_TZ)
        return ts.date(), ts
    return as_of, datetime.combine(as_of, datetime.max.time(), tzinfo=_CN_TZ)


def _row(
    code: str,
    kind: str,
    polarity: str,
    event_date: date,
    title: str,
    source: str,
    source_ref: str,
    detected_by: str,
    *,
    announced_at: datetime | None = None,
    excerpt: str | None = None,
    valid_until: date | None = None,
) -> dict[str, Any]:
    assert kind in FACT_KINDS and polarity in POLARITIES
    return {
        "code": code,
        "fact_kind": kind,
        "polarity": polarity,
        "event_date": event_date,
        "announced_at": announced_at,
        "title": str(title)[:300],
        "excerpt": (str(excerpt)[:500] if excerpt else None),
        "source": source,
        "source_ref": str(source_ref),
        "valid_until": valid_until,
        "detected_by": detected_by,
    }


def _titles(cur: Any, day: date, as_of: datetime, codes: list[str] | None) -> list[dict[str, Any]]:
    sql = (
        "SELECT seq, code, ann_date, published_at, fetched_at, title, sec_name FROM company_announcement "
        "WHERE ann_date = %(d)s AND COALESCE(fetched_at, published_at) <= %(a)s"
    )
    p: dict[str, Any] = {"d": day, "a": as_of}
    if codes is not None:
        sql += " AND code = ANY(%(c)s)"
        p["c"] = codes
    cur.execute(sql, p)
    out: list[dict[str, Any]] = []
    for r in cur.fetchall():
        for h in classify_title(r["title"], r["sec_name"]):
            out.append(
                _row(
                    r["code"],
                    h["kind"],
                    h["polarity"],
                    r["ann_date"],
                    strip_name_prefix(r["title"], r["sec_name"]),
                    "company_announcement",
                    r["seq"],
                    f"title:{h['rule']}",
                    announced_at=r["published_at"] or r["fetched_at"],
                    excerpt="命中词:" + " / ".join(h["hits"]),
                )
            )
    return out


_ALERT_LABEL = {"shock": "交易所异动", "high_shock": "严重异常波动", "alert": "交易所重点监控"}


def _exchange_alerts(
    cur: Any, day: date, as_of: datetime, codes: list[str] | None
) -> list[dict[str, Any]]:
    sql = (
        "SELECT trade_date, code, kind, reason, period, period_end, alert_type, created_at FROM exchange_alert_daily "
        "WHERE trade_date = %(d)s AND COALESCE(created_at, %(a)s) <= %(a)s "
        "AND position('可转债' in COALESCE(alert_type, '')) = 0"
    )
    p: dict[str, Any] = {"d": day, "a": as_of}
    if codes is not None:
        sql += " AND code = ANY(%(c)s)"
        p["c"] = codes
    cur.execute(sql, p)
    out = []
    for r in cur.fetchall():
        label = _ALERT_LABEL.get(r["kind"], str(r["kind"]))
        what = r["reason"] or r["alert_type"] or ""
        out.append(
            _row(
                r["code"],
                "exchange_alert",
                # 常规异动是信息披露(中性);严重异常波动 / 重点监控是监管降温措施(利空)
                "neutral" if r["kind"] == "shock" else "negative",
                r["trade_date"],
                f"{label}:{what}" if what else label,
                "exchange_alert_daily",
                f"{r['trade_date']}|{r['code']}|{r['kind']}",
                f"exchange_alert_daily:{r['kind']}",
                announced_at=r["created_at"],
                excerpt=(f"监控期 {r['period']}" if r.get("period") else None),
                valid_until=r["period_end"],
            )
        )
    return out


def _unlocks(cur: Any, day: date, as_of: datetime, codes: list[str] | None) -> list[dict[str, Any]]:
    sql = (
        "SELECT code, float_date, COALESCE(ann_date, created_at::date) AS ann, sum(float_share) AS shares, "
        "sum(float_ratio) AS ratio, count(*) AS n_holders, array_agg(DISTINCT share_type) AS types, max(created_at) AS seen "
        "FROM share_float_unlock WHERE created_at <= %(a)s AND ("
        "COALESCE(ann_date, created_at::date) = %(d)s "
        "OR (float_date BETWEEN %(d)s AND %(e)s AND COALESCE(ann_date, created_at::date) <= %(d)s))"
    )
    p: dict[str, Any] = {"d": day, "a": as_of, "e": day + timedelta(days=SCHEDULE_AHEAD_DAYS)}
    if codes is not None:
        sql += " AND code = ANY(%(c)s)"
        p["c"] = codes
    cur.execute(sql + " GROUP BY code, float_date, COALESCE(ann_date, created_at::date)", p)
    out = []
    for r in cur.fetchall():
        types = [t for t in (r["types"] or []) if t]
        out.append(
            _row(
                r["code"],
                "unlock",
                "negative",
                r["ann"],
                f"限售股解禁 {r['float_date']}",
                "share_float_unlock",
                f"{r['code']}|{r['float_date']}|{r['ann']}",
                "share_float_unlock:float_date",
                announced_at=r["seen"],
                excerpt=(
                    f"解禁 {float(r['shares'] or 0):,.0f} 股 · float_ratio 合计 {float(r['ratio'] or 0):g}(源口径)· "
                    f"股东 {r['n_holders']} 名" + (f" · 类型 {' / '.join(types)}" if types else "")
                ),
                valid_until=r["float_date"],
            )
        )
    return out


def _earnings_dates(
    cur: Any, day: date, as_of: datetime, codes: list[str] | None
) -> list[dict[str, Any]]:
    sql = (
        "SELECT code, end_date, pre_date, actual_date, created_at FROM disclosure_date "
        "WHERE pre_date BETWEEN %(d)s AND %(e)s AND COALESCE(created_at, %(a)s) <= %(a)s"
    )
    p: dict[str, Any] = {"d": day, "a": as_of, "e": day + timedelta(days=SCHEDULE_AHEAD_DAYS)}
    if codes is not None:
        sql += " AND code = ANY(%(c)s)"
        p["c"] = codes
    cur.execute(sql, p)
    out = []
    for r in cur.fetchall():
        act = r["actual_date"]
        out.append(
            _row(
                str(r["code"]),
                "earnings_date",
                "neutral",
                r["pre_date"],
                f"财报预约披露 {r['pre_date']}(报告期 {r['end_date']})",
                "disclosure_date",
                f"{r['code']}|{r['end_date']}",
                "disclosure_date:pre_date",
                announced_at=r["created_at"],
                excerpt=(
                    f"实际披露 {act}"
                    if act
                    else "公告日:not_collected(源里没有 · event_date = 预约日)"
                ),
                valid_until=act or r["pre_date"],
            )
        )
    return out


def _pledges(cur: Any, day: date, as_of: datetime, codes: list[str] | None) -> list[dict[str, Any]]:
    from src.fetch.redflag_daily import REDFLAG_PLEDGE_ADV_PCT, REDFLAG_PLEDGE_CTRL_ADV_PCT

    out = []
    sql = (
        "SELECT end_date, code, pledge_ratio, pledge_count, created_at FROM pledge_stat_weekly "
        "WHERE end_date = %(d)s AND pledge_ratio >= %(t)s AND COALESCE(created_at, %(a)s) <= %(a)s"
    )
    p: dict[str, Any] = {"d": day, "a": as_of, "t": REDFLAG_PLEDGE_ADV_PCT}
    if codes is not None:
        sql += " AND code = ANY(%(c)s)"
        p["c"] = codes
    cur.execute(sql, p)
    for r in cur.fetchall():
        out.append(
            _row(
                str(r["code"]),
                "pledge_high",
                "negative",
                r["end_date"],
                f"总股本质押 {float(r['pledge_ratio']):g}%(≥{REDFLAG_PLEDGE_ADV_PCT:g} 线 · 总股本口径)",
                "pledge_stat_weekly",
                f"{r['end_date']}|{r['code']}",
                "pledge_stat_weekly:pledge_ratio",
                announced_at=r["created_at"],
                excerpt=f"质押笔数 {r['pledge_count']} · {PLEDGE_LIQUIDATION_LINE}",
            )
        )
    sql = (
        "SELECT code, holder_name, ann_date, pledge_pct_of_holder, holder_total_ratio, updated_at FROM pledge_holder_latest "
        "WHERE ann_date = %(d)s AND pledge_pct_of_holder >= %(t)s AND COALESCE(updated_at, %(a)s) <= %(a)s"
    )
    p = {"d": day, "a": as_of, "t": REDFLAG_PLEDGE_CTRL_ADV_PCT}
    if codes is not None:
        sql += " AND code = ANY(%(c)s)"
        p["c"] = codes
    cur.execute(sql, p)
    for r in cur.fetchall():
        out.append(
            _row(
                str(r["code"]),
                "pledge_high",
                "negative",
                r["ann_date"],
                f"{r['holder_name']} 持股质押 {float(r['pledge_pct_of_holder']):g}%(≥{REDFLAG_PLEDGE_CTRL_ADV_PCT:g} 线 · 该股东持股口径)",
                "pledge_holder_latest",
                f"{r['code']}|{r['holder_name']}",
                "pledge_holder_latest:pledge_pct_of_holder",
                announced_at=r["updated_at"],
                excerpt=(
                    f"该股东占总股本 {float(r['holder_total_ratio']):g}% · "
                    if r["holder_total_ratio"] is not None
                    else ""
                )
                + PLEDGE_LIQUIDATION_LINE,
            )
        )
    return out


def _control_transfers(
    cur: Any, day: date, as_of: datetime, codes: list[str] | None
) -> list[dict[str, Any]]:
    sql = (
        "SELECT code, ann_date, title, transfer_type, stage, change_shares, transfer_price, holder_name, first_seen_at "
        "FROM holder_transfer_events WHERE ann_date = %(d)s AND is_controller AND transfer_type = '协议转让' "
        "AND COALESCE(first_seen_at, %(a)s) <= %(a)s"
    )
    p: dict[str, Any] = {"d": day, "a": as_of}
    if codes is not None:
        sql += " AND code = ANY(%(c)s)"
        p["c"] = codes
    cur.execute(sql, p)
    rule = next(r for r in TITLE_RULES if r.kind == "control_transfer")
    out = []
    for r in cur.fetchall():
        body = strip_name_prefix(r["title"], None)
        # 控股股东协议转让:标题说到控制权变更 ⇒ 照标题规则定极性;只是部分转让 ⇒ 中性
        pol = rule.polarity(body) if rule.hits(body) else "neutral"
        out.append(
            _row(
                r["code"],
                "control_transfer",
                pol,
                r["ann_date"],
                body,
                "holder_transfer_events",
                f"{r['code']}|{r['ann_date']}|{r['title']}",
                "holder_transfer_events:controller_agreement",
                announced_at=r["first_seen_at"],
                excerpt=" · ".join(
                    x
                    for x in (
                        f"阶段 {r['stage']}" if r["stage"] else "",
                        f"转让方 {r['holder_name']}" if r["holder_name"] else "",
                        f"股数 {r['change_shares']:,}" if r["change_shares"] else "",
                        f"价 {float(r['transfer_price']):g}" if r["transfer_price"] else "",
                    )
                    if x
                )
                or None,
            )
        )
    return out


def _audit_opinions(
    cur: Any, day: date, as_of: datetime, codes: list[str] | None
) -> list[dict[str, Any]]:
    sql = (
        "SELECT a.code, a.report_period, a.audit_result, a.audit_agency, a.audit_sign_date, a.created_at, "
        "f.announcement_date FROM audit_opinion_annual a LEFT JOIN financial_statements f "
        "ON f.code = a.code AND f.report_period = left(a.report_period, 4) || 'Q4' "
        "WHERE a.audit_result IS NOT NULL "
        "AND COALESCE(a.audit_sign_date, f.announcement_date, a.created_at::date) = %(d)s "
        "AND COALESCE(a.created_at, %(a)s) <= %(a)s"
    )
    p: dict[str, Any] = {"d": day, "a": as_of}
    if codes is not None:
        sql += " AND a.code = ANY(%(c)s)"
        p["c"] = codes
    cur.execute(sql, p)
    from src.fetch.redflag_daily import classify_audit_opinion

    out = []
    for r in cur.fetchall():
        # 回修 1:非标判法与红旗同一口径(`redflag_daily.classify_audit_opinion` · 「保留意见」⊂「无保留意见」的坑在那里处理)
        if classify_audit_opinion(r["audit_result"])[0] is None:
            continue
        basis = (
            "审计签字日"
            if r["audit_sign_date"]
            else (
                "年报公告日 financial_statements"
                if r["announcement_date"]
                else "入库日(签字日与年报公告日都缺)"
            )
        )
        out.append(
            _row(
                r["code"],
                "audit_opinion",
                "negative",
                day,
                f"{str(r['report_period'])[:4]} 年报审计意见:{r['audit_result']}",
                "audit_opinion_annual",
                f"{r['code']}|{r['report_period']}",
                "audit_opinion_annual:non_standard",
                announced_at=r["created_at"],
                excerpt=f"event_date 依据 {basis}"
                + (f" · 事务所 {r['audit_agency']}" if r["audit_agency"] else ""),
            )
        )
    return out


_SOURCES = (
    _titles,
    _exchange_alerts,
    _unlocks,
    _earnings_dates,
    _pledges,
    _control_transfers,
    _audit_opinions,
)


def build(
    conn: Any, day: date, as_of: datetime, *, codes: Iterable[str] | None = None
) -> list[dict[str, Any]]:
    """截至 `as_of` 的 `day` 那天的硬事实行(纯读 · 不落库)· 同键只留一行."""
    a = _cn(as_of)
    cl = list(codes) if codes is not None else None
    rows: dict[tuple[str, str, date, str], dict[str, Any]] = {}
    with conn.cursor(row_factory=dict_row) as cur:
        for src in _SOURCES:
            for r in src(cur, day, a, cl):
                rows[(r["code"], r["fact_kind"], r["event_date"], r["source_ref"])] = r
    return list(rows.values())


_COLS = (
    "code",
    "fact_kind",
    "polarity",
    "event_date",
    "announced_at",
    "title",
    "excerpt",
    "source",
    "source_ref",
    "valid_until",
    "detected_by",
)
_MUTABLE = ("polarity", "announced_at", "title", "excerpt", "valid_until", "detected_by", "source")


def upsert(conn: Any, rows: list[dict[str, Any]]) -> int:
    """落表 · 返新增 + 内容有变的行数(同键同内容 = 0 · 重跑不重复写)· 调用方提交."""
    if not rows:
        return 0
    cols = ", ".join(_COLS)
    vals = ", ".join(f"%({c})s" for c in _COLS)
    upd = ", ".join(f"{c} = EXCLUDED.{c}" for c in _MUTABLE)
    old = ", ".join(f"hard_facts.{c}" for c in _MUTABLE)
    new = ", ".join(f"EXCLUDED.{c}" for c in _MUTABLE)
    sql = (
        f"INSERT INTO hard_facts ({cols}) VALUES ({vals}) "
        f"ON CONFLICT (code, fact_kind, event_date, source_ref) DO UPDATE SET {upd} "
        f"WHERE ({old}) IS DISTINCT FROM ({new})"
    )
    n = 0
    with conn.cursor() as cur:
        for r in rows:
            cur.execute(sql, r)
            n += cur.rowcount or 0
        # 回修 6:改期 / 修订留下的旧行 —— 全部写完再收(同一次里旧组若也被重建,先恢复、再收,不漏)
        for r in rows:
            n += _shrink_superseded(cur, r)
    return n


#: 排期类:「这件事排在哪一天」在 valid_until(解禁日 · 实际 / 预约披露日)· latest_facts 取最近要到的那一次
SCHEDULED_KINDS: tuple[str, ...] = ("unlock", "earnings_date")


def _shrink_superseded(cur: Any, r: dict[str, Any]) -> int:
    """同一票同一报告期的预约披露日改期 / 同一解禁日的解禁公告修订 ⇒ 旧行 valid_until 收到新行公开那天的前一天(不删行 · 回放读得到当时的状态).

    earnings_date:同 code + source_ref(= code|报告期)而 event_date(预约日)不同的旧行;公开那天 = 新行 announced_at 的北京日期(缺 ⇒ 今天)。
    unlock:同 code + 同解禁日(valid_until)而 source_ref 不同、公告日更早的旧行;公开那天 = 新行 event_date(公告日)。
    """
    kind = r["fact_kind"]
    if kind == "earnings_date":
        at = r.get("announced_at")
        pub = (
            _cn(at).astimezone(_CN_TZ).date() if isinstance(at, datetime) else None
        ) or today_cn()
        cut = pub - timedelta(days=1)
        cur.execute(
            "UPDATE hard_facts SET valid_until = %(cut)s WHERE code = %(c)s AND fact_kind = 'earnings_date' "
            "AND source_ref = %(ref)s AND event_date <> %(ev)s AND (valid_until IS NULL OR valid_until > %(cut)s) "
            "AND (announced_at IS NULL OR %(at)s::timestamptz IS NULL OR announced_at <= %(at)s::timestamptz)",
            {"cut": cut, "c": r["code"], "ref": r["source_ref"], "ev": r["event_date"], "at": at},
        )
        return cur.rowcount or 0
    if kind == "unlock" and r.get("valid_until") is not None:
        cut = r["event_date"] - timedelta(days=1)
        cur.execute(
            "UPDATE hard_facts SET valid_until = %(cut)s WHERE code = %(c)s AND fact_kind = 'unlock' "
            "AND valid_until = %(vu)s AND source_ref <> %(ref)s AND event_date < %(ev)s",
            {
                "cut": cut,
                "c": r["code"],
                "vu": r["valid_until"],
                "ref": r["source_ref"],
                "ev": r["event_date"],
            },
        )
        return cur.rowcount or 0
    return 0


def read_facts(
    conn: Any,
    code: str,
    *,
    as_of: date | datetime,
    lookback_days: int,
    kinds: Iterable[str] | None = None,
) -> list[dict[str, Any]]:
    """某票截至 `as_of` 的硬事实(event_date ∈ [as_of − lookback, as_of] 或排期类 valid_until ≥ as_of)· 新的在前.

    回修 6:只认截至 as_of 已公开的(`announced_at` ≤ as_of;没有公开时刻的按 event_date ≤ as_of 那天)—— 回放不读到 as_of 之后才公开的行
    (W0-SPEC §0.2);as_of 给日期 ⇒ 当天北京 23:59:59 为止。
    """
    day, ts = _asof_pair(as_of)
    sql = (
        "SELECT id, code, fact_kind, polarity, event_date, announced_at, title, excerpt, source, source_ref, "
        "valid_until, detected_by FROM hard_facts WHERE code = %(c)s AND "
        "((event_date BETWEEN %(s)s AND %(a)s) OR (valid_until >= %(a)s AND event_date <= %(a)s + %(ahead)s)) "
        "AND (announced_at <= %(ts)s OR (announced_at IS NULL AND event_date <= %(a)s))"
    )
    p: dict[str, Any] = {
        "c": code,
        "a": day,
        "ts": ts,
        "s": day - timedelta(days=lookback_days),
        "ahead": SCHEDULE_AHEAD_DAYS,
    }
    if kinds is not None:
        ks = list(kinds)
        bad = [k for k in ks if k not in FACT_KINDS]
        if bad:
            raise ValueError(f"fact_kind 未知 {bad}")
        sql += " AND fact_kind = ANY(%(k)s)"
        p["k"] = ks
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql + " ORDER BY event_date DESC, id DESC", p)
        return [dict(r) for r in cur.fetchall()]


def latest_facts(
    conn: Any,
    code: str,
    as_of: date | datetime,
    kinds: Iterable[str] | None = None,
) -> list[dict[str, Any]]:
    """某票截至 `as_of` 每类最新的一条硬事实(按「票 + 类」归并 · W1a 补 6)—— 票卡与买入写口都读它,不各自去重.

    - 只返回 `valid_until` 未过的(NULL = 源里没有终点 ⇒ 照返);只认截至 as_of 已公开的(`announced_at` ≤ as_of;
      没有公开时刻的按 `event_date` ≤ as_of 那天)。
    - 「最新」= `event_date` 最新,同日取公开时刻最新、再取行号大的;`merged_n` = 同类被归并掉的条数(一件事多条进程公告 /
      标题与控股权转让表两路各一行时 > 0)。
    - 回修 6:排期类(`SCHEDULED_KINDS` = unlock · earnings_date)取**最近要到的那一次**(valid_until ≥ as_of 里最早的),不是排得最晚的。
    - as_of 给日期 ⇒ 当天北京 23:59:59 为止。返回按 event_date 新的在前。
    """
    day, ts = _asof_pair(as_of)
    params: dict[str, Any] = {"c": code, "d": day, "ts": ts, "sched": list(SCHEDULED_KINDS)}
    kind_sql = ""
    if kinds is not None:
        ks = list(kinds)
        bad = [k for k in ks if k not in FACT_KINDS]
        if bad:
            raise ValueError(f"fact_kind 未知 {bad} · 合法 {list(FACT_KINDS)}")
        kind_sql = " AND fact_kind = ANY(%(k)s)"
        params["k"] = ks
    sql = (
        "WITH f AS (SELECT id, code, fact_kind, polarity, event_date, announced_at, title, excerpt, source, source_ref, "
        "valid_until, detected_by, "
        "row_number() OVER (PARTITION BY fact_kind ORDER BY "
        "CASE WHEN fact_kind = ANY(%(sched)s) THEN valid_until END ASC NULLS LAST, "
        "event_date DESC, announced_at DESC NULLS LAST, id DESC) AS rn, "
        "count(*) OVER (PARTITION BY fact_kind) AS n_kind "
        "FROM hard_facts WHERE code = %(c)s AND (valid_until IS NULL OR valid_until >= %(d)s) "
        "AND (announced_at <= %(ts)s OR (announced_at IS NULL AND event_date <= %(d)s))"
        + kind_sql
        + ") "
        "SELECT id, code, fact_kind, polarity, event_date, announced_at, title, excerpt, source, source_ref, valid_until, "
        "detected_by, n_kind - 1 AS merged_n FROM f WHERE rn = 1 ORDER BY event_date DESC, fact_kind"
    )
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute(sql, params)
        return [dict(r) for r in cur.fetchall()]


def hit_list_sql(word: str) -> str:
    """全史命中清单的那一句 SQL(只读 · 交 `adhoc_readonly_sql` 跑 · 去简称前缀后数原词)· 词里没有引号才拼."""
    if "'" in word or "%" in word:
        raise ValueError(f"词里不许有引号 / 百分号:{word!r}")
    body = (
        "CASE WHEN sec_name IS NOT NULL AND position(sec_name in title) = 1 "
        "THEN ltrim(substr(title, length(sec_name) + 1), '：:') ELSE title END"
    )
    return (
        f"SELECT '{word}' AS word, count(*) AS n, count(DISTINCT code) AS codes, "
        f"(array_agg(code || ' ' || ann_date || ' ' || left({body}, 60) ORDER BY ann_date DESC))[1:3] AS eg "
        f"FROM company_announcement WHERE position('{word}' in {body}) > 0"
    )


__all__ = [
    "CATALYST_KINDS",
    "FACT_KINDS",
    "POLARITIES",
    "SCHEDULED_KINDS",
    "SCHEDULE_AHEAD_DAYS",
    "TITLE_RULES",
    "TitleRule",
    "build",
    "classify_title",
    "hit_list_sql",
    "latest_facts",
    "read_facts",
    "strip_name_prefix",
    "upsert",
]
