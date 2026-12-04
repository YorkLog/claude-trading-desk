"""本票读数 vs 群体基率的判法 —— 单一真相(DEC-316 · 2026-10-29).

🪦 **否决类标记已退役**(DEC-327 A-3 · 2026-11-05用户拍板(略)):原本模块还是庭「【否决类:…】」闭集与解析的
单一真相(DEC-300 A-1 · DEC-301 A7 · DEC-308 ②),写口格式闸 `_gate_veto_class`、看板否决类列、自评页按类分组三处读它;
DEC-327 撤掉三处后闭集与解析无读方,随同一批删除。

🔴 **DEC-316(2026-10-29用户拍板 · 撤逐票挑战 · 群体基率不作单票依据)**:本模块是(略)判法的**单一真相** ——
群体基率(同形 / 同类 / 同组的历史统计:样本量 · 胜率 · 中位 · 回测 · 校准徽章)对买卖两侧都**只作背景**(进仓位 / 止损 / 印读数),
不单独构成买、不买、卖、不卖的理由;只有**硬事实**与**这只票自己的日尺度读数**(筹码 / 资金意图 · 价量 · 板)能改变买不买。
写口同一把尺:反向证据门与庭的反向最强证据(`has_own_or_hard_reading` · `checked_none_found`)· 段 A 卖出理由(`base_rate_only`);
判法只核格式(子句里有没有那类读数的写法),不核对错。
"""

from __future__ import annotations

import re
from typing import Any

INTENT_SOURCE_TAGS: tuple[str, ...] = (
    "stock_game_state_daily",
    "query_game_state",
    "stock_consensus_daily",
    "chip_distribution",
    "individual_capital_flow",
    "get_main_capital_flow",
    "get_large_order",
    "query_intraday_readings",
    "get_order_book",
    "lhb",
    "hot_money",
    "block_trade",
    "holder_trade",
)
INTENT_TERMS: tuple[str, ...] = (
    "强手成本",
    "买方",
    "卖方",
    "主力",
    "大单",
    "龙虎榜",
    "席位",
    "筹码",
    "抛压",
    "一致看多",
    "弱手",
    "获利盘",
    "套牢",
    "接盘",
    "融资",
    "游资",
    "外资",
    "机构专用",
    # DEC-316(2026-10-29)回放补:资金净额的常见写法(「机构 20 日净卖」「三席净买 0.76 亿」)
    "净卖",
    "净买",
)


# ── DEC-316 · 群体基率子句 ────────────────────────────────────────────────────────────
#: 证据包 / 基率工具 / 校准徽章印群体基率时的行首标注(单一真相 · 用处登在 `reading.base_rate_background_only` 的执行点)。
#: 读数照印(DEC-227 证据一律摆全),标注只告诉读的人:它进仓位 / 止损,不单独构成买、不买、卖、不卖的理由。
BASE_RATE_BACKGROUND_TAG = "〔背景 · 不作单票买卖理由〕"
#: 判据五件(铁律 50 · 词表类判据 · 本段不进 constant_registry,变更写在这段注释):
#:   ① 定义:子句在说「这一类票历史上怎么走」(同形 / 同类 / 同组的统计),不是这只票自己的读数 ⇒ 群体基率,只作背景;
#:      基率 = 群体词(恒是基率)∪ 统计形状(样本量 / 平均收益 / 概率 / 胜率 / T+N 收益 / 历史 X)∪ 同形类词 × 弱统计词;
#:   ② 口径:`split_clauses` 在括号外按 换行 / 分号 / 句号 / 中文逗号 / 顿号 / 圈码 ①~⑳ / 带空白的 `·` / 连接用的 `+` /
#:      ASCII 逗号(千分位 `\d,\d{3}` 除外)切子句,逐条判,不跨子句;分类前先摘「已查 X」表头与「未见 / 未发现 Y」片段(没查到不是读数);
#:   ③ 初值来源:总控 10-07~10-28 庭挑战明细主理由摘录 87 条(人工标「群体基率」24 · 「本票读数」26 · 「硬事实」5)回放 +
#:      生产库庭候选裁决 `disconfirming_evidence` 1,087 行 + 段 A 卖出类 `reasons` 22 行只读回放(查全 / 查准两张表在 DEC-316 §0);
#:   ④ 修正触发:周会念「达标却缩手」观察组(`source_chain.buy_case` 非空)的 t5 与判买组并排 + 回执点名的「被当成基率」例句;
#:      出现误拒(本票读数被当基率)或漏拒(基率写法不在表里)即改表;
#:   ⑤ 变更日志:v1 2026-10-29 DEC-316 初版(回放后补:深度切分 · 自标尺度〔d〕/(d)· 「本票」历史统计不算群体基率 · 机械事实词);
#:      v2 2026-10-29 晚 独立评审 10 条(触发读数 = 评审原句,逐句钉在 `tests/unit/test_dec316_counter_case.py`):
#:      「已查 … 无正边际」后门(先摘基率子句再认已查 · 只认未见 / 未发现)· 「已查 X · 见 减持 / 未见立案」整段被摘(只摘未见片段)·
#:      ASCII 逗号只保护千分位 · 硬事实补红旗类(质押 / 商誉 / 审计非标 / 违规担保 / 冻结 / 诉讼 · query_redflags)·
#:      回测 / 信号日 / 同类 须配统计形状才算基率 · 「该股 / 该票」算本票 · 「n=3 次」是本票计数 · 补 平均溢价 / 概率 / 这类形态 / 小写 t5 收益 ·
#:      卖出侧改判「有没有非基率读数」(结论句 / 动作词不算读数 · 止损 / 兑现 / 派发 / kill / 一致看多失效 / 窗口到期 是读数)。
#: 🔴 判据无法区分的情况(铁律 42.2):① 没写统计形状的基率(「这类晚封二板通常次日低开」)判不出是基率,按普通子句处理
#:    —— 它若也不含本票读数,两侧都不算数(买侧不当反方 · 卖侧不当理由);② 本票读数没写「本票 / 该股」又写了样本量记号
#:    (「近 20 日 n=263」)会被当基率 —— 写「本票」,或计数写成「n=3 次」;③ 同一子句里硬事实与基率混写整句当基率,硬事实单独成句;
#:    ④ 庭自己标了日尺度(〔d〕/(d)/ d ·)的非基率子句按日尺度读数收 —— 写口不核标签对错,线状态 / 市场环境读数也按日尺度收
#:    (DEC-312 线状态本是日读数;「它够不够当理由」仍是庭的判断);⑤「已查 X」表头里直接接查到的东西而不用冒号 / 「见」/ 逗号隔开
#:    (「已查公告控股股东减持」)会连发现一起摘掉 —— 写成「已查公告:控股股东减持 2.96%」。
#: 群体词:出现就是基率(「本票」在场也一样 —— 「本票所在同组 n=300」仍是群体)
BASE_RATE_COHORT_TERMS: tuple[str, ...] = (
    "基率",
    "全样本",
    "全市场样本",
    "同组",
    "同信号",
    "form_base_rate",
    "forward_calibration",
    "校准表",
    "校准徽章",
    BASE_RATE_BACKGROUND_TAG.strip("〔〕"),
)
#: 同形类词:只有和统计形状(`_STAT_SHAPE_RE`)或弱统计词(`_WEAK_STAT_RE`)同句才算基率 ——
#: 「技术回测 12.30 平台」「跌破点火信号日低点」「同类题材股普跌」是这只票 / 这条线的读数,不是历史统计
BASE_RATE_STAT_TERMS: tuple[str, ...] = (
    "同形",
    "同型",
    "同类",
    "回测",
    "信号日",
    "这类",
    "此类",
    "该类",
    "这种形态",
    "此形态",
)
BASE_RATE_TERMS: tuple[str, ...] = (*BASE_RATE_COHORT_TERMS, *BASE_RATE_STAT_TERMS)
#: 统计形状(单独出现即基率 · 除非点名本票):样本量记号(`n=263` · `n 1,234` · 「n=3 次 / 家 / 板」是计数不算)·
#: 「历史上 / 历史均 …」· T+N(大小写 · 带不带 +)接收益词或带符号百分数 · 平均溢价 / 收益 · 概率 / 胜率 / 正收益 / 右尾 接百分数 ·
#: 「独立 145 日」(校准徽章的样本量)· 校正 t
_N_UNIT = "次家只板天日个条档笔支"
_STAT_SHAPE_RE = re.compile(
    r"(?<![A-Za-z])n\s*[=\uff1d:\uff1a]\s*\d[\d,]*(?![\d,]*\s*[" + _N_UNIT + r"])"
    r"|(?<![A-Za-z])n\s+\d[\d,]{2,}"
    r"|历史\s*(?:上|同|样本|均|中位|胜率|回测|超额)"
    r"|(?<![A-Za-z])[tT]\s*\+?\s*\d{1,2}\s*(?:日\s*)?(?:中位|均值?|超额|胜率|正收益|收益)"
    r"|(?<![A-Za-z])[tT]\s*\+?\s*\d{1,2}\s*[:=\uff1a]?\s*[\u2212\-+]\s*\d+(?:\.\d+)?\s*%"
    r"|平均\s*(?:溢价|收益|涨幅|跌幅|超额|回报|涨跌)"
    r"|(?:概率|胜率|正收益|右尾|收益率)\s*[\u2212\-+]?\s*\d+(?:\.\d+)?\s*%"
    r"|独立\s*[\d,]+\s*日"
    r"|校正\s*t"
    # R3(2026-11-12)回放补:分桶晋级 / 反包 / 次日跌停这类成功率写法(「1→2 晋级 16.2%」「T+1 反包率 7.2%」)
    r"|晋级\s*(?:率\s*)?[\d.]+\s*%"
    r"|反包率\s*[\d.]+\s*%"
    r"|(?<![A-Za-z])[tT]\s*\+?\s*\d{1,2}\s*(?:跌停|涨停|反包|晋级|连板|封板)率"
)
#: 弱统计词:单独不算(「换手高于 20 日中位」是本票读数),与同形类词同句才算(「同类历史 T+5 超额为负」)
_WEAK_STAT_RE = re.compile(
    r"中位|均值|平均|胜率|概率|样本|正收益|超额|右尾|(?<![A-Za-z])[tT]\s*\+\s*\d"
)
_OWN_STOCK_TERMS: tuple[str, ...] = ("本票", "本股", "该股", "该票")
_DIGIT_RE = re.compile(r"\d")
#: 庭自标的日尺度标签:〔d〕 [d] [d·价量] (d) (d · …) d 尺度 / 开头的「d ·」「d:」
_D_LABEL_RE = re.compile(
    r"[\u3014\[\u3010(\uff08]\s*d\s*(?:\u5c3a\u5ea6)?\s*[\u3015\]\u3011)\uff09\u00b7:\uff1a]"
    r"|(?<![A-Za-z0-9])d\s*\u5c3a\u5ea6|^\s*d\s*[\u00b7:\uff1a]"
)
HARD_FACT_EVENT_TERMS: tuple[str, ...] = (
    # 股东 / 股权
    "减持",
    "解禁",
    "质押",
    "征集转让",
    "协议转让",
    "股权转让",
    "控制权变更",
    "要约收购",
    "定增",
    # 财务 / 审计
    "商誉",
    "审计意见",
    "非标",
    "保留意见",
    "无法表示意见",
    "违规担保",
    "差错更正",
    "减值",
    "预亏",
    "预减",
    "首亏",
    # 监管 / 司法
    "问询函",
    "监管函",
    "工作函",
    "警示函",
    "关注函",
    "处罚",
    "监管警示",
    "监管措施",
    "纪律处分",
    "通报批评",
    "公开谴责",
    "责令改正",
    "冻结",
    "诉讼",
    "仲裁",
    "司法拍卖",
    "留置",
    "失信",
    # 退市 / 重整 / 违约(评审必改 4 补词)
    "ST",
    "退市",
    "终止上市",
    "摘牌",
    "退市整理",
    "重整",
    "破产",
    "逾期",
    "违约",
    "资产重组",
    "重大重组",
    "重组预案",
    "重组草案",
    "重组问询",
    "重组复牌",
    "重组停牌",
    "终止重组",
    "终止重大资产重组",
    "辞职",
    # 「否定即事实」的固定说法整词认(没按期披露 / 没如期履行本身是一件发生了的事)
    "逾期未披露",
    "未能按期披露",
    "无法按期披露",
    "未按期披露",
    "未能如期",
    "没有如期",
    "未如期",
)
#: 文书(出处 · R3 v2):公司发的文书本身是出处,写了什么要看后面 —— 「11-05 公告:拟回购 1~2 亿」词表没认出事件也按「拿不准 · 收」;
#: 文书后面紧跟「无 / 没有 / 0 条 / 只有 / 全是 / 均为 / 平淡 …」= 文书说没有(清楚的否定)
HARD_FACT_DOC_TERMS: tuple[str, ...] = (
    "公告",
    "业绩预告",
    "业绩快报",
    "财报",
    "季报",
    "年报",
    "半年报",
    "正式报",
    "季度报告",
    "年度报告",
)
#: 监管函族 —— 显式列表(回修 2 · 2026-11-23:原先按「事件词里以函结尾」取,将来加个「承诺函」会自动变成监管函)·
#: `src/fetch/kill_materialize.py` 风险侧盯词与 `src/db/hard_facts.py` 监管函规则从这里 import(测试钉 ⊂ 事件词)
REGULATORY_LETTER_TERMS: tuple[str, ...] = ("问询函", "监管函", "工作函", "警示函", "关注函")
#: 监管 / 交易所硬事件子集(回修 2):`src/db/reject_reason_gate.HARD_FACT_TERMS` 只认这些(庭以质地为由的 reject 理由 ——
#: 「在手订单充足」「计提减值」「成交额略增」「拟收购」—— 正是那道软核要标缺的,业务类词一个不进);
#: 原平行八词里的六个事件词(澄清 / 立案 / 退市 / ST / 停牌 / 问询函)全在内 · 测试钉 ⊂ hard_fact_event_vocabulary()
REGULATORY_HARD_EVENT_TERMS: tuple[str, ...] = (
    "澄清",
    "立案",
    "退市",
    "ST",
    "停牌",
    *REGULATORY_LETTER_TERMS,
    "风险警示",
    "终止上市",
    "处罚",
    "调查通知书",
    "纪律处分",
    "公开谴责",
    "重大违法",
)
#: 🔴 W1a(2026-11-23 · W0-SPEC §1.10「识别公告标题的词表只留一份」):公告标题认硬事实时,事件词 · 文书词 · 闭集
#: (`config/evidence_scale.yaml` `hard_fact_keywords`)之外补的词 —— 硬催化(重大合同 / 中标 / 订单 · 收购 · 业绩预增 / 扭亏)
#: 与几类事件的整词写法(调查通知书 · 暂停上市 · 实际控制人 / 控股股东变更 · 控制权)。
#: **只给公告标题分类与平行词表 import,不进 `fact_status`**(那里认的是「这句是不是讲发生了的事」,往里加词会改写口行为 · 归 W4)。
HARD_FACT_TITLE_EXTRA_TERMS: tuple[str, ...] = (
    "澄清",
    "调查通知书",
    "暂停上市",
    "实际控制人变更",
    "控股股东变更",
    "控制权",
    "重大合同",
    "中标",
    "落标",
    "订单",
    "收购",
    "预增",
    "扭亏",
    "略增",
)


def hard_fact_event_vocabulary() -> tuple[str, ...]:
    """认硬事实**事件**的唯一词表(不含文书词):事件词 + 闭集(evidence_scale yaml)+ 补词 · 去重保序.

    读方:`src/db/reject_reason_gate.HARD_FACT_TERMS`(庭 reject 理由的板面软核)· `src/db/hard_facts` 公告标题规则(规则只许用这里的词 · 测试钉)。
    """
    from src.core.evidence_scale import load_config

    closed = tuple(str(t) for t in load_config().get("hard_fact_keywords") or [])
    return tuple(dict.fromkeys((*HARD_FACT_EVENT_TERMS, *closed, *HARD_FACT_TITLE_EXTRA_TERMS)))


def hard_fact_title_terms() -> tuple[str, ...]:
    """公告标题认硬事实的唯一词表 = 事件词表(`hard_fact_event_vocabulary`)+ 文书词(业绩预告 / 业绩快报 …)· 去重保序."""
    return tuple(dict.fromkeys((*hard_fact_event_vocabulary(), *HARD_FACT_DOC_TERMS)))


#: 只用来认「说没有」的信息源词(快讯 / 研报 / 新闻不是这只票自己的文书 —— 「快讯 / 公告 / 研报 0」是否定;「研报上调」不是硬事实)
_NEWS_TERMS: tuple[str, ...] = ("快讯", "研报", "新闻", "披露", "互动易", "龙虎榜")
#: 红旗 / 公告的来源标签(工具名 · 表名)—— 是出处,不是事件(R3 · 2026-11-12 从事件词里移出)
HARD_FACT_SOURCE_TOKENS: tuple[str, ...] = (
    "query_redflags",
    "redflag_daily",
    "search_announcement",
    "get_announcement_body",
    "company_announcement",
    "get_cls_telegraph",
)
#: 机械事实(`court.burden_of_proof` 里由机器判出的否决类:程序底线 · 派发确认 / 线待分流 · 证伪已命中 · 数据缺位)
#: + 段 A 持仓侧的机械事实(止损到价 · 兑现腿 · kill 命中 · 一致看多失效 · 兑现窗到期 —— 卖出理由的读数,不是动作词)
MECHANICAL_FACT_TERMS: tuple[str, ...] = (
    "程序底线",
    "同线 ≤2",
    "同一线 ≤2",
    "名额已满",
    "线待分流",
    "待分流",
    "派发确认",
    "证伪命中",
    "证伪已命中",
    "证伪线",
    "解判线",
    "数据缺位",
    "止损",
    "兑现腿",
    "兑现窗",
    "realize_target",
    "目标价",
    "kill",
    "论点失效",
    "一致看多失效",
    "窗口到期",
)
#: 「已查 X … 未见 / 未发现 Y」—— 买入侧最强反方 / 观察侧最强加强「找不到」时的合法写法(反向证据门的缩手反证不收:没查到不是缩手理由)。
#: 只认「未见 / 未发现」(裸「无 / 没有」太宽:「无正边际」是在复述基率结论);判之前先摘掉基率子句(`checked_none_found`)
_CHECKED_NONE_RE = re.compile(r"已查[^;\uff1b\u3002\n]{0,80}?(?:未见|未发现)")
#: 「已查 X」表头(查了哪些源 —— 说的是查了什么,不是查到什么):到冒号 / 「见 · 发现」/ 未见 / 逗号句号 / ` · ` 为止,分类前摘掉
_CHECKED_HEAD_RE = re.compile(
    r"已查(?:(?!未见|未发现)[^,\uff0c:\uff1a;\uff1b\u3002\n])*?"
    r"(?=[:\uff1a]|(?<!未)见|(?<!未)发现|未见|未发现|[,\uff0c;\uff1b\u3002\n]|\s\u00b7\s|$)"
)
#: 「未见 / 未发现 Y」片段(到逗号 / 分号 / 句号 / `·` 为止):没查到的东西不是读数,分类前摘掉 —— 只摘这一段,
#: 同句查到的硬事实留着(「见 控股股东减持预披露 2.96% / 未见立案」⇒ 留「减持预披露 2.96%」)
_NONE_FOUND_RE = re.compile(r"(?:未见|未发现)[^,\uff0c;\uff1b\u3002\n\u00b7]*")
_OPEN = "(([「『【“‘〔"
_CLOSE = "))]」』】”’〕"
_HARD_SEP = "\n;\uff1b\u3002\uff0c\u3001"
_SENTENCE_SEP = "\n;\uff1b\u3002"
_CIRCLED = "".join(chr(c) for c in range(0x2460, 0x2474))  # ①~⑳


def _is_thousands_comma(p: str, i: int) -> bool:
    """`p[i]` 是千分位逗号(前一位是数字 · 后面恰好三位数字)—— 只有这种 ASCII 逗号不切(「n=4,590」);
    「n=547,20 日净买方」的逗号是分句."""
    if i == 0 or not p[i - 1].isdigit():
        return False
    grp = p[i + 1 : i + 4]
    return len(grp) == 3 and grp.isdigit() and not (i + 4 < len(p) and p[i + 4].isdigit())


def _matched_openers(p: str) -> set[int]:
    """有配对右括号的左括号下标(没闭合的左括号 —— 理由被截断成「[PG:cou …」—— 当普通字符,不吞掉后面整段)."""
    stack: list[int] = []
    ok: set[int] = set()
    for i, ch in enumerate(p):
        if ch in _OPEN:
            stack.append(i)
        elif ch in _CLOSE and stack:
            ok.add(stack.pop())
    return ok


def _split_one(p: str, *, sentence: bool = False) -> list[str]:
    """括号外切子句;`sentence=True` 只在换行 / 分号 / 句号切(句 ⊇ 子句 · 同一把括号深度 ⇒ 先切句再切子句与直接切子句结果相同)."""
    out: list[str] = []
    buf: list[str] = []
    depth = 0
    n = len(p)
    opened = _matched_openers(p)
    for i, ch in enumerate(p):
        if ch in _OPEN and i in opened:
            depth += 1
        elif ch in _CLOSE and depth > 0:
            depth -= 1
        cut = False
        if depth == 0 and sentence:
            cut = ch in _SENTENCE_SEP
        elif depth == 0:
            prev_ws = i > 0 and p[i - 1].isspace()
            next_ws = i + 1 < n and p[i + 1].isspace()
            nxt = p[i + 1] if i + 1 < n else ""
            if (
                ch in _HARD_SEP
                or ch in _CIRCLED
                or ch == "\u00b7"
                and (prev_ws or next_ws)
                or ch == ","
                and not _is_thousands_comma(p, i)
                or ch == "+"
                and (next_ws or (prev_ws and not nxt.isdigit()))
            ):
                cut = True
        if cut:
            out.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    out.append("".join(buf))
    return [c.strip() for c in out if c and c.strip()]


def split_clauses(text: str | list[str] | tuple[str, ...] | None) -> list[str]:
    """一段散文或一组理由 → 子句(纯函数 · 去空 · 括号里的分隔符不切)."""
    if text is None:
        return []
    parts = [text] if isinstance(text, str) else [str(x or "") for x in text]
    out: list[str] = []
    for p in parts:
        out.extend(_split_one(p))
    return out


def is_base_rate_clause(clause: str | None) -> bool:
    """纯函数:这条子句是不是群体基率(同形 / 同类 / 同组的历史统计 · DEC-316).

    群体词 ⇒ 是;点名本票(本票 / 本股 / 该股 / 该票)⇒ 不是;统计形状 ⇒ 是;同形类词 × 弱统计词 ⇒ 是;其余不是。
    """
    s = str(clause or "")
    if any(t in s for t in BASE_RATE_COHORT_TERMS):
        return True
    if any(t in s for t in _OWN_STOCK_TERMS):
        return False
    if _STAT_SHAPE_RE.search(s):
        return True
    return any(t in s for t in BASE_RATE_STAT_TERMS) and bool(_WEAK_STAT_RE.search(s))


#: 「未见 / 未发现 Y」片段摘掉后留的记号 —— 让「近 7 日公告未见立案」剩下的「近 7 日公告」读得出后面是没查到(R3 · 不再像一句有公告的话)
_NONE_FOUND_MARK = " 〈未见〉 "


def _strip_checked(text: str) -> str:
    """摘掉「已查 X」表头与「未见 / 未发现 Y」片段(查了什么、没查到什么都不是读数 · 查到的留着)。
    引号里的原文不动(R3:「异动公告「未发现热点概念」」是文书写的话,不是庭没查到)."""
    quotes: list[str] = []

    def _keep(m: re.Match[str]) -> str:
        quotes.append(m.group(0))
        return f"\x00{len(quotes) - 1}\x00"

    def _back(m: re.Match[str]) -> str:
        return quotes[int(m.group(1))]

    t = _QUOTED_RE.sub(_keep, text)
    t = _NONE_FOUND_RE.sub(_NONE_FOUND_MARK, _CHECKED_HEAD_RE.sub(" ", t))
    return re.sub("\x00(\\d+)\x00", _back, t)


_QUOTED_RE = re.compile(r"「[^」]*」|『[^』]*』|“[^”]*”")
#: 来源标签(〔公告〕[MCP:…][PG:…]【证据包 …】(公告 10-26)(MCP:…))—— 判事件词 / 否定 / 假设时遮掉,只作出处与落点
_SOURCE_SPAN_RE = re.compile(
    r"[\u3014\[\u3010(\uff08]\s*(?:快讯|原因|涨停原因|公告|主驱动|走势|盘口|分时|龙虎榜|研报|MCP|KB|WebSearch|主线页|证据包|裁定|过窗|PG|HIST|FILE)"
    r"[^\u3015\]\u3011)\uff09]*[\u3015\]\u3011)\uff09]?"
)
_SOURCE_ANCHOR_RE = re.compile(
    r"[\u3014\[\u3010(\uff08]\s*(?:快讯|原因|涨停原因|公告|主驱动|走势|盘口|分时|龙虎榜|研报|MCP|KB|WebSearch|主线页|证据包|裁定|过窗|PG|HIST|FILE)"
)
_ANCHOR_TOKEN_RE = re.compile(
    r"MCP\s*[::]|PG\s*[::]|HIST\s*[::]|query_redflags|redflag_daily|search_announcement|get_announcement_body|"
    r"company_announcement|get_cls_telegraph|证监会|证监局|监管局|交易所|上交所|深交所|北交所|法院|公安|仲裁委",
    re.I,
)
#: 工具 / 证据包类来源标签:里面 `@` 后的查询时刻与工具名 / 表名里的数字不是落点;〔公告 MM-DD〕〔快讯 MM-DD〕的日期是落点
_TOOL_TAG_RE = re.compile(
    r"[\u3014\[\u3010(\uff08]\s*(?:原因|涨停原因|主驱动|走势|盘口|分时|龙虎榜|研报|MCP|KB|WebSearch|主线页|证据包|裁定|过窗|PG|HIST|FILE)"
    r"[^\u3015\]\u3011)\uff09]*[\u3015\]\u3011)\uff09]?"
)
_TAG_IDENT_RE = re.compile(r"[A-Za-z_][\w.\-/]*|(?<!\d)\d{6}(?!\d)")
#: 出处(文书 / 监管 / 工具 · 只在子句里认,同条别处的标签不借):有它 + 落点 + 不是清楚的否定 / 假设 ⇒ 至少「拿不准 · 收」
_ORIGIN_RE = re.compile(
    r"[\u3014\[\u3010(\uff08]\s*公告"
    r"|search_announcement|get_announcement_body|company_announcement"
    r"|financial_statements?|get_financial_statement|earnings_forecast|earnings_express"
    r"|公告|问询函|监管函|工作函|警示函|关注函|告知书|决定书|证监会|证监局|监管局|交易所|上交所|深交所|北交所|法院|仲裁委|公安"
    r"|季报|年报|半年报|业绩预告|业绩快报|财报|正式报|季度报告|年度报告"
    r"|风险提示(?=公告|称|[「“])|(?:公司|发行人|发布|披露|收到|连发)[^,\uff0c;\uff1b\u3002\u00b7]{0,10}风险提示"
    r"|(?:公司|发行人)[^,\uff0c;\uff1b\u3002\u00b7]{0,16}澄清"
    r"|(?:异常波动|异动)(?=公告|暨)|(?:发布|披露)[^,\uff0c;\uff1b\u3002\u00b7]{0,6}(?:异常波动|异动)"
)
#: 判否定 / 假设时遮掉的(同长度占位):括号里的注释 · 书名号
_PAREN_RE = re.compile(r"[(\uff08][^()\uff08\uff09]*[)\uff09]")
_BOOK_RE = re.compile(r"\u300a[^\u300b]*\u300b")
#: 前置否定的边界:分句符 / 竖线 / 冒号 / 转折(但 · 却 · 而 · 另起一件事的「有」)
_WIN_BOUND_RE = re.compile(
    r"[,\uff0c;\uff1b\u3002\u3001|\u00b7\n:\uff1a]|但|却|而|并(?!无|未|非)|且|(?<![没未具所拥含])有"
)
_POST_BOUND_RE = re.compile(r"[,\uff0c;\uff1b\u3002\u3001|\u00b7\n]|但|却|而|并(?!无|未|非)|且")
_HYPO_BOUND_RE = re.compile(r"[,\uff0c;\uff1b\u3002|\n]|但|却")
#: 「否定即事实」与名称里的「无 / 未 / 非 / 零 / 有限」(先换成占位再找否定词)
_NEG_PROTECT_RE = re.compile(
    r"未能|无法|逾期未|未按|未如期|没有如期|未及时|未履行|未如实|未经|未来|未分配|未弥补|未结|非常|非公开|非经常|扣非|非流通|非理性|非标|"
    r"不能清偿|有限公司|有限责任|有限合伙|零部件|零售|零件|零食|无锡|无人|无线|无机|无纺|无形|无偿|无限|若干|否决|传闻澄清|澄清传闻|网传"
)
_PRE_NEG_RE = re.compile(
    r"无|没有|没|未见|未发现|暂无|暂未|不存在|并无|并未|均无|查无|尚无|零|未|尚未|从未|非|不是|不属|不涉及|不含|不会|不再|不构成|排除|\u3008未见\u3009"
    r"|(?<![\d.])0\s*(?:条|次|家|起)?\s*$"
)
_PRE_NEG_NEAR_RE = re.compile(r"不.{0,2}$")  # 「不减持」「不会触发」:紧挨着的「不」
#: 斜杠列表的列表头否定:否定词紧接第一个列表项(「近 7 日公告无立案 / 减持 / 解禁」)
_LIST_HEAD_NEG_RE = re.compile(
    r"(?:无|没有|未见|未发现|暂无|并无|均无|不存在|零|\u3008未见\u3009)[^/\u25a1,\uff0c;\uff1b]{0,10}$"
)
#: 事件词 / 文书词后跟「(: / : / 为 / 共 / 计 / 数)+ 0」= 计数为零(「监管函:0」「监管函为 0」「问询函数 0」)
_ZERO_COUNT_RE = re.compile(r"^\s*(?:[:=\uff1a]|为|共|计|数|合计|总数)?\s*(?:0|零)(?![\d.%])")
#: 事件词后紧挨着(≤2 个空白 / 冒号)的「没有 / 没发生」;「尚无结论 / 暂无处罚结果」说的是结果未出,事件照算
_EVENT_POST_NEG_RE = re.compile(
    r"^[\s=:\uff1a]{0,2}(?:(?<![\d.])0(?![\d.%])|零|(?:无|没有|暂无|尚无|并无)(?!结论|结果|进展|处罚|定论|答复|明确|下文)|不存在|"
    r"未发生|未实施|未见|未发现|未命中|未触及|未出|未披露|pass\b|clean\b|none\b|not_applicable|干净|\u2713)",
    re.I,
)
#: 文书词后写的是文书内容(「公告称 …」「公告:『…』」「公告写明 …」)
_DOC_CONTENT_RE = re.compile(
    r"^[\s\u25a1]*(?:\d{1,4}[-./]\d{1,2}(?:[-./]\d{1,2})?\s*)?(?:[::\uff1a]\s*)?(?:[「『“]|称|显示|写明|表示|提示|说明|原文|逐字|自称|指出|内容|载明)"
)
#: 文书 / 信息源词后说「没有」:紧跟(可隔「N 条」「窗 / 面」与斜杠列表)无 / 没有 / 0 / 只有 / 全是 / 均为 / 平淡 …
_DOC_NONE_RE = re.compile(
    r"^(?:\s*/\s*[\u4e00-\u9fffA-Za-z]{1,6})*\s*(?:[::\uff1a]\s*)?(?:\d+\s*(?:条|份|件|则|次|篇|小时|h|日|天)\s*)?"
    r"(?:窗口?|面|中|里|内|上|方面|端|侧|层面)?\s*"
    r"(?:查无|(?:无|没有|暂无|并无|均无|全无)(?!结论|结果|进展|处罚|定论|答复)|不存在|缺位|较少|偏少|不多|平淡|平静|正常|干净|仅|只有|"
    r"全是|全为|全部为|全部是|均为|均非|多为|都是|皆为|例行|未出|未披露|尚未|未见|未发现|\u3008未见\u3009|(?<![\d.])0(?![\d.%])|零|"
    r"total_matched\s*=\s*0|clean\b|pass\b|\u2713)",
    re.I,
)
_GEN_NEG_RE = re.compile(r"无(?!法|限|锡|偿|形|线|人)|没有|不存在|读不到|答不出|查不到|未见|暂无")
#: 没认出事件、只有出处时,整句说「什么都没有」
_NOTHING_RE = re.compile(
    r"^[\s\u25a1:\uff1a]*(?:无|没有|暂无|未见|未发现|并无|不存在|零|查无)|平稳|平静|无异常|无重大|无利空|无新增|无新公告|无事件|没有异常|零命中|\u3008未见\u3009|"
    r"total_matched\s*=\s*0"
)
_HYPO_RE = re.compile(
    r"(?<!若干)若(?!干)|如果|假如|假设|倘若|万一|一旦|如若|要是|是否|可能|或将|或许|也许|恐将|恐怕|担心|担忧|警惕|防范|潜在|"
    r"不排除|传闻|据传|传言|有望|猜测|或有|存疑|会不会|能否|大概率|预计|估计|料将|存在[^,\uff0c;\uff1b\u3002]{0,10}(?:压力|风险(?!警示|提示)|隐患)"
)
_POST_HYPO_RE = re.compile(
    r"^.{0,2}(?:可能|风险(?!警示|提示)|压力|隐患|预期|担忧|之忧|隐忧)|^.{0,8}(?:在即|即将)"
)
_COND_HEAD_RE = re.compile(r"^(?:若(?!干)|如果|假如|假设|倘若|万一|一旦|如若|要是)")
#: 只当推测、不当条件的词(不带数字的句子才不算读数 ——「担心 20 日游资净卖 1.2 亿」里 1.2 亿是读数)
_SPEC_RE = re.compile(r"可能|或将|或许|也许|恐将|恐怕|担心|担忧|猜测|传闻|据传|有望")
#: 红旗句(第二轮评审必改 2 · 主会话定):红旗在自由文本里一律不算事实(不分 hard / adv)——「红旗」二字 · 旗码 · adv / advisory;
#: 庭要用红旗跳过 ⇒ `hard_redflag`(机器核);要引红旗背后的事 ⇒ 写那件事本身(「审计意见非标〔redflag_daily MM-DD〕」)按普通事实判
_FLAG_MENTION_RE = re.compile(
    r"红旗|硬旗|(?<![A-Za-z])adv(?:isory)?(?![A-Za-z])|(?<![A-Za-z_])(?:st_delist|audit_opinion|pledge|goodwill|holder_reduction|unlock|major_asset_event|exchange_alert|"
    r"tech_chase|ocf_triangle|deduct_valuation|no_actual_controller|rr_geometry|consensus_gap|swing_fund_leg_mkt)(?![A-Za-z_])",
    re.I,
)
#: 财报数字词(续派 B):要文书出处(本句或同条)∧ 期别或日期
FIN_DATA_TERMS: tuple[str, ...] = (
    "净利润",
    "净利",
    "营业收入",
    "营收",
    "扣非",
    "亏损",
    "净亏",
    "盈利",
    "利润",
    "业绩",
    "归母",
    "单季",
)
_FIN_DOC_RE = re.compile(
    r"公告|季报|年报|半年报|业绩预告|业绩快报|快报|预告|预增|预减|预亏|扭亏|财报|报表|正式报|季度报告|年度报告|澄清|风险提示|自述|发行人"
    r"|get_announcement_body|search_announcement|company_announcement|financial_statements?|get_financial_statement|earnings_forecast|earnings_express"
)
#: 财报期别(本身就是出处 · 主会话 v2「财报期别」):Q3 · 26Q2 · H1 · 一季 / 三季 · 前三季 · 9M · 半年 / 年度
_FIN_STRICT_PERIOD_RE = re.compile(
    r"(?<![A-Za-z])(?:\d{2})?Q[1-4]|(?<![A-Za-z])H[12](?!\d)|[一二三四]季|前三季|9M|半年|年度"
)
#: 业绩数字说的是还没出的事(「Q3 扣非单季是否 >1.36 亿未知」「待出」)
_FIN_PENDING_RE = re.compile(r"是否|待出|待披露|待证|未知|等结果|二元|能否|会否|预计|预期|有望")
#: 整句说的是「下一份报告」(「唯一窗内推手 = 10-23 Q3 正式报单季归母」)
_FIN_FUTURE_RE = re.compile(r"推手\s*[=:：]|待出|待披露")
_FIN_RUN_RE = re.compile(r"^(?:\s*(?:" + "|".join(FIN_DATA_TERMS) + r"))+")
_FIN_PERIOD_RE = re.compile(
    r"(?<![A-Za-z])(?:Q[1-4]|H[12])|[一二三四]季|前三季|9M|半年|年度|20\d\d|\d{1,2}-\d{1,2}|\d{1,2}\s*月"
)
FACT = "fact"
UNSURE = "unsure"
NEGATED = "negated"
HYPOTHETICAL = "hypothetical"
NO_ANCHOR = "no_anchor"
REDFLAG = "redflag"
#: 算(收下)的两态
FACT_OK: frozenset[str] = frozenset({FACT, UNSURE})
_STATUS_RANK = {FACT: 0, UNSURE: 1, NO_ANCHOR: 2, REDFLAG: 3, HYPOTHETICAL: 4, NEGATED: 5}
#: 拒收回执里每种「不算」怎么说(写口文案单一真相 · 出路由各写口自己写 —— 跳过理由与反方的出路不一样)
NOT_FACT_WHY: dict[str, str] = {
    NEGATED: "是否定(说的是没有 / 没发生)",
    HYPOTHETICAL: "是假设 / 担忧(说的是还没发生的事)",
    NO_ANCHOR: "没有落点(既没有日期也没有数字 · 来源标签本身不算;业绩数字要带文书或财报期别)",
    REDFLAG: "是红旗句(红旗在自由文本里不算事实 —— 跳过走 `hard_redflag` 由机器核;要引红旗背后的事,写那件事本身与日期 / 数字)",
}
#: 「拿不准」两样都没有(正文里没有数字、没有引号 / 书名号原文)⇒ 归「没有落点」,回执换这一句
NO_EVENT_TERM = "\u3008未认出事件\u3009"
NO_EVENT_WHY = "机器没认出这是哪类事件:请引公告标题原文(加引号),或写出数字"
#: 拿不准而收下时回执那一句(事后抽核用)
UNSURE_NOTE = "机器没认出事件类别,按带出处与日期的事实收;原句:"
#: 庭照着写的占位形状(不给能照抄过门的完整例句 · 评审建议 1)
FACT_SHAPE = "〔出处〕日期 · 这只票发生了什么(数字)"


def _blank(m: re.Match[str]) -> str:
    return "\u25a1" * len(m.group(0))


def _mask_sources(s: str) -> str:
    """来源标签换成占位(同长度):「[PG:daily_quotes@10-15]」「[PG:evidence_pack 主线页]」里的字与数字不是读数."""
    return _SOURCE_SPAN_RE.sub(_blank, s)


def _mask(s: str) -> str:
    """判事件词 / 否定 / 假设用的文本(同长度):来源标签 · 括号注释 · 书名号换成占位(引号原文留着:
    「研判场称“有减持旗”」是事实,「评论称「可能被立案」」是假设 —— 引号里的话照样判)."""
    t = _mask_sources(s)
    for _ in range(2):  # 括号可能套一层
        t = _PAREN_RE.sub(_blank, t)
    return _BOOK_RE.sub(_blank, t)


def has_digit_outside_sources(s: str | None) -> bool:
    """纯函数:来源标签之外有没有数字 ——「[MCP:query_redflags@09-30]」「[HIST:decisions.3b93…]」里的数字不是读数的数(R3)."""
    return bool(_DIGIT_RE.search(_mask_sources(str(s or ""))))


#: 正文里的代码与簇号不是「这句说了一件事」的数字(拿不准的收紧 · 「簇 288 的赌注已由 002866 承接」)
_CODE_OR_CLUSTER_RE = re.compile(r"(?<!\d)\d{6}(?!\d)|#\s*\d+|簇\s*#?\s*\d+")


def _body_digit(s: str) -> bool:
    """来源标签之外、去掉 6 位代码与簇号后,正文里还有没有数字."""
    return bool(_DIGIT_RE.search(_CODE_OR_CLUSTER_RE.sub("", _mask_sources(s))))


def _tool_tag_keep(m: re.Match[str]) -> str:
    return _TAG_IDENT_RE.sub("", m.group(0))


#: 相对日期(以庭日为准 · 算落点):「当晚风险提示公告」「昨日收监管函」
_REL_DATE_RE = re.compile(
    r"当晚|当日|当天|今晚|今日|今天|昨晚|昨日|昨天|昨夜|今夜|盘后|盘前|周末|本周|上周"
)


def has_anchor(s: str | None) -> bool:
    """纯函数:有没有落点 = 日期或数字(含相对日期「当晚 / 昨日 / 盘后」· 工具标签里的工具名 / 表名 / 6 位代码 / 行号里的数字不算,
    标签里的日期算;来源标签本身不算 ——「〔证据包〕控股股东有减持」没有落点)."""
    t = str(s or "")
    return bool(_DIGIT_RE.search(_TOOL_TAG_RE.sub(_tool_tag_keep, t)) or _REL_DATE_RE.search(t))


_WORD_CH_RE = re.compile(r"[A-Za-z0-9_]")


def _term_hits(masked: str, terms: tuple[str, ...] | frozenset[str]) -> list[tuple[int, str]]:
    """词表命中(同一起点取最长 · 被更长的词盖住的短词不单列 · 英文词两侧不能是字母数字下划线)."""
    low = masked.lower()
    hits: dict[int, str] = {}
    for t in terms:
        tl = str(t).lower()
        if not tl:
            continue
        start = low.find(tl)
        while start >= 0:
            end = start + len(tl)
            ascii_ok = not tl.isascii() or (
                (start == 0 or not _WORD_CH_RE.match(low[start - 1]))
                and (end >= len(low) or not _WORD_CH_RE.match(low[end]))
            )
            if ascii_ok and len(tl) > len(hits.get(start, "")):
                hits[start] = str(t)
            start = low.find(tl, start + 1)
    out: list[tuple[int, str]] = []
    cover = -1
    for p, t in sorted(hits.items()):
        if p + len(t) <= cover:
            continue
        out.append((p, t))
        cover = max(cover, p + len(t))
    return out


def _pre_negated(masked: str, pos: int) -> bool:
    """事件词 / 文书词前面紧挨着(≤6 字 · 不越过分句符 / 冒号 / 转折)有否定词;斜杠列表的列表头否定管整串."""
    seg = masked[:pos]
    ends = [x.end() for x in _WIN_BOUND_RE.finditer(seg)]
    seg = seg[ends[-1] :] if ends else seg
    pieces = seg.split("/")
    pre = pieces[-1][-6:]
    if _PRE_NEG_RE.search(pre) or _PRE_NEG_NEAR_RE.search(pre):
        return True
    return len(pieces) > 1 and bool(_LIST_HEAD_NEG_RE.search(pieces[0].rstrip()))


def _hypo_before(masked: str, pos: int) -> bool:
    seg = masked[:pos]
    ends = [x.end() for x in _HYPO_BOUND_RE.finditer(seg)]
    seg = seg[ends[-1] :] if ends else seg
    return bool(_HYPO_RE.search(seg))


def _post(masked: str, end: int, width: int) -> str:
    post = masked[end : end + width]
    m = _POST_BOUND_RE.search(post)
    return post[: m.start()] if m else post


#: 文书类事件词(澄清公告 / 问询函 / 告知书 / 否认 …):后面的冒号引出的是文书内容(「澄清公告:无减速器订单」是事实)
_DOCLIKE_SUFFIX: tuple[str, ...] = ("公告", "函", "告知书", "决定书", "否认", "风险警示")


def _event_status(masked: str, pos: int, term: str) -> str:
    if _pre_negated(masked, pos):
        return NEGATED
    if _hypo_before(masked, pos):
        return HYPOTHETICAL
    post = _post(masked, pos + len(term), 12)
    if _ZERO_COUNT_RE.match(post):
        return NEGATED
    if term.endswith(_DOCLIKE_SUFFIX) and re.match(r"^\s*[:：]", post):
        return FACT
    if _EVENT_POST_NEG_RE.match(post):
        return NEGATED
    if _POST_HYPO_RE.search(post[:6]):
        return HYPOTHETICAL
    return FACT


def _doc_status(masked: str, pm: str, pos: int, term: str) -> str:
    """文书 / 信息源词:后面是「称 / 写明 / 引号」⇒ 文书写了什么(在);前置否定 · 后面紧跟说没有 ⇒ 否定."""
    end = pos + len(term)
    if _DOC_CONTENT_RE.match(masked[end : end + 12]):
        return FACT
    if (
        _pre_negated(pm, pos)
        or _DOC_NONE_RE.match(pm[end : end + 24])
        or _ZERO_COUNT_RE.match(pm[end : end + 12])
    ):
        return NEGATED
    if _hypo_before(pm, pos):
        return HYPOTHETICAL
    return FACT


def _content_after(masked: str, end: int) -> bool:
    """出处词后面紧跟的是文书内容(「称 / 写明 / 引号 …」)."""
    return bool(_DOC_CONTENT_RE.match(masked[end : end + 12]))


def _origin_text(s: str) -> str:
    """认出处用的文本:引号原文与括号注释(来源标签除外)里的「公告」不算这句的出处(「复活条件(… TC 公告)〈未见〉」)."""
    t = _QUOTED_RE.sub(_blank, s)
    return _PAREN_RE.sub(
        lambda m: m.group(0) if _SOURCE_ANCHOR_RE.match(m.group(0)) else _blank(m), t
    )


def _hard_fact_terms() -> tuple[str, ...]:
    from src.core.evidence_scale import load_config

    return (
        *HARD_FACT_EVENT_TERMS,
        *FIN_DATA_TERMS,
        *(str(t) for t in load_config().get("hard_fact_keywords") or []),
    )


#: 机械事实词后同一分句里说「没到 / 没破」(「证伪线 4.88 未破」「止损 10.5 未触发」)
_MECH_POST_NEG_RE = re.compile(
    r"未破|未达|未触发|未触及|未命中|未到|未跌破|未成立|未生效|未失效|不成立|不触发"
)


def _mechanical_status(masked: str, conditional: bool) -> tuple[str | None, str | None]:
    hits = _term_hits(masked, MECHANICAL_FACT_TERMS)
    masked = _NEG_PROTECT_RE.sub(_blank, masked)
    if not hits:
        return None, None
    if conditional:
        return HYPOTHETICAL, hits[0][1]
    sts: list[tuple[str, str]] = []
    for p, t in hits:
        if _pre_negated(masked, p):
            st = NEGATED
        elif _hypo_before(masked, p):
            st = HYPOTHETICAL
        else:  # 紧贴的「未 / 无 / 没有 / 不」或同一分句里的「未破 / 未触发 …」才算否定;括号里的已遮掉不看(「论点失效(无新确认)」)
            post = _post(masked, p + len(t), 12)
            st = (
                NEGATED
                if re.match(r"^\s?(?:未|无|没有|不)", post) or _MECH_POST_NEG_RE.search(post)
                else FACT
            )
        sts.append((st, t))
    return min(sts, key=lambda x: _STATUS_RANK[x[0]])


# rule:reading.fact_must_have_happened
def fact_status(
    clause: str | None,
    *,
    terms: tuple[str, ...] | None = None,
    mechanical: bool = False,
    parent_anchor: bool | str = False,
    conditional: bool = False,
) -> tuple[str | None, str | None]:
    """纯函数(R3 v2 · 2026-11-12):这一子句说的是不是「这只票身上确实发生了的事」⇒ (状态, 认出的词或 None).

    状态 ∈ `fact` 算 · `unsure` 拿不准(有出处有落点、词表没认出事件 ⇒ 收并注明)· `negated` 清楚的否定 · `hypothetical` 清楚的假设 ·
    `no_anchor` 没有日期也没有数字 · `redflag` 红旗句(自由文本里的红旗一律不算);这句不是在讲事实(没有事件词、没有出处)⇒ (None, None)。
    `terms` 给了(证据尺度硬事实闭集)⇒ 只认那些词、没有「拿不准」;`mechanical=True` 只认机械事实词(不要求落点 · 否定只认紧贴的)。
    `parent_anchor` = 同条理由的来源(值 "doc" = 文书类出处,只给财报数字用);`conditional` = 整句以 若 / 如果 / 一旦 … 开头。
    """
    s = str(clause or "")
    masked = _mask(s)
    if mechanical:
        return _mechanical_status(masked, conditional)
    pm = _NEG_PROTECT_RE.sub(
        _blank, masked
    )  # 判否定 / 假设的窗口在这上面切(「否定即事实」与名称先遮掉)
    if terms is None:
        # 红旗句一律不算事实(括号里写的也算:「90 日减持 0.56%(adv holder_reduction)」)
        fm = _FLAG_MENTION_RE.search(_mask_sources(s))
        if fm:
            return REDFLAG, fm.group(0)
    vocab = terms if terms is not None else _hard_fact_terms()
    events = _term_hits(masked, vocab)
    pa = str(parent_anchor) if isinstance(parent_anchor, str) else ""
    # 落点:本子句有日期 / 数字,或同一分句里(逗号 / 顿号隔开)别的子句有(「公告明说产品未涉及固态电池、2025 净亏 1.32 亿」)
    anchor = has_anchor(s) or "seg" in pa
    if events:
        if conditional:
            return HYPOTHETICAL, events[0][1]
        fin_doc = bool(_FIN_DOC_RE.search(_QUOTED_RE.sub(" ", s))) or "doc" in pa
        sts: list[tuple[str, str]] = []
        for p, t in events:
            st = _event_status(pm, p, t)
            if st == FACT and t in FIN_DATA_TERMS:
                # 业绩数字:要出处(文书 · 本句或同条)或财报期别,再加数字;说的是还没出的(是否 / 待出 / 未知)⇒ 假设
                tail = _FIN_RUN_RE.sub("", pm[p + len(t) :])
                if _EVENT_POST_NEG_RE.match(tail):
                    st = NEGATED
                elif _FIN_PENDING_RE.search(tail) or _FIN_FUTURE_RE.search(pm):
                    st = HYPOTHETICAL
                elif not ((fin_doc or _FIN_STRICT_PERIOD_RE.search(s)) and has_anchor(s)):
                    st = NO_ANCHOR
            elif st == FACT and not anchor:
                st = NO_ANCHOR
            sts.append((st, t))
        best = min(sts, key=lambda x: _STATUS_RANK[x[0]])
        if (
            best[0] == NO_ANCHOR
            and terms is None
            and has_anchor(s)
            and all(t in FIN_DATA_TERMS for _p, t in events)
            and _ORIGIN_RE.search(_origin_text(s))
        ):
            return UNSURE, best[1]
        if best[0] == HYPOTHETICAL and anchor and terms is None:
            # 文书写的话(「公司 11-05 公告可能再停牌核查」「10-10 公告「可能申请停牌核查」」):停牌没发生,公告发生了 ⇒ 拿不准 · 收
            hypo_at = [
                p
                for (p, t), (st, _t2) in zip(events, sts, strict=True)
                # 业绩数字「待出 / 是否」说的是还没出的那份报告,不升「拿不准」
                if st == HYPOTHETICAL and t not in FIN_DATA_TERMS
            ]
            for p, t in _term_hits(masked, HARD_FACT_DOC_TERMS):
                if any(p < q for q in hypo_at) and _doc_status(masked, pm, p, t) == FACT:
                    return UNSURE, t
        return best
    if terms is not None:
        return None, None
    # 括号外没认出事件:括号里的话单独判(「票级 unknown(… Q3 单季归母环比 −8% 已预告)」)—— 括号里认出了事实就算
    outer_no = (
        "\u3008未见\u3009" in s or _NOTHING_RE.search(pm) or _HYPO_RE.search(pm) or "条件" in s
    )
    for m in [] if outer_no else _PAREN_RE.finditer(_mask_sources(s)):
        inner = m.group(0)[1:-1]
        if inner.strip():
            ist, it = fact_status(inner, parent_anchor=parent_anchor)
            if ist in FACT_OK:
                return ist, it
    # 没认出事件:看文书 / 信息源词与出处
    docs = _term_hits(masked, (*HARD_FACT_DOC_TERMS, *_NEWS_TERMS))
    if conditional and (docs or _ORIGIN_RE.search(masked)):
        return HYPOTHETICAL, (docs[0][1] if docs else None)
    doc_sts = [(_doc_status(masked, pm, p, t), p, t) for p, t in docs]
    origin_ok = [x for x in doc_sts if x[2] in HARD_FACT_DOC_TERMS and x[0] == FACT]
    bad = [x for x in doc_sts if x[0] != FACT]
    if (
        bad and not origin_ok
    ):  # 文书 / 信息源说没有(「快讯 / 公告 / 研报 0」「公告 10 条全是 …」「公告窗查无」)
        st, _p, t = min(bad, key=lambda x: _STATUS_RANK[x[0]])
        return st, t
    # 文书写了什么(「公告称 …」「风险提示称 …」「异动公告「…」」)⇒ 后面的否定 / 假设是文书内容
    content = any(
        _DOC_CONTENT_RE.match(masked[p + len(t) : p + len(t) + 12]) for _st, p, t in origin_ok
    ) or any(_content_after(masked, m.end()) for m in _ORIGIN_RE.finditer(_origin_text(s)))
    if not (origin_ok or _ORIGIN_RE.search(_origin_text(s))):
        return None, None
    if not content:
        # 冒号前是小标题(「谁来推答不出:10-09 预增公告 …」),否定只看冒号后那段
        tail = re.split(r"[:：]", _QUOTED_RE.sub(_blank, pm))[-1]
        if _NOTHING_RE.search(pm) or _GEN_NEG_RE.search(tail):
            return NEGATED, None
        if _HYPO_RE.search(pm):
            return HYPOTHETICAL, None
    # 事件写在来源标签里(「[公告 11-05 收到监管函]」「(公告 11-05:收到证监会立案告知书)」)⇒ 词表认得出就算
    for m in _SOURCE_SPAN_RE.finditer(s) if anchor else []:
        inner = m.group(0)[1:-1]
        tag_hits = _term_hits(inner, vocab)
        if tag_hits and not _GEN_NEG_RE.search(inner) and not _HYPO_RE.search(inner):
            return FACT, tag_hits[0][1]
    if not anchor:
        return NO_ANCHOR, (origin_ok[0][2] if origin_ok else None)
    # 拿不准:标签之外的正文里要有数字,或有引号 / 书名号引的原文 —— 标签里的日期只证明出处,不证明这句说了一件事
    if _body_digit(s) or "body" in pa or _QUOTED_RE.search(s) or _BOOK_RE.search(s):
        return UNSURE, (origin_ok[0][2] if origin_ok else None)
    return NO_ANCHOR, NO_EVENT_TERM


#: 同一分句的边界(「·」「+」圈码换一条读数;逗号 / 顿号还在同一分句里 —— 落点可以借)
_SEG_GAP_RE = re.compile(r"[\u00b7+\u2460-\u2473]")


def _seg_anchor_flags(sent: str, clauses: list[str]) -> list[str]:
    """每个子句:同一分句里(逗号 / 顿号隔开)别的子句有没有日期 / 数字(「seg」)· 有没有正文数字(「+body」 · 拿不准用)· 红旗子句不借."""
    seg_ids: list[int] = []
    pos, seg = 0, 0
    for c in clauses:
        i = sent.find(c, pos)
        if i < 0:
            i = pos
        if seg_ids and _SEG_GAP_RE.search(sent[pos:i]):
            seg += 1
        seg_ids.append(seg)
        pos = i + len(c)
    flag = [bool(_FLAG_MENTION_RE.search(_mask_sources(c))) for c in clauses]
    anch = [has_anchor(c) and not f for c, f in zip(clauses, flag, strict=True)]
    body = [_body_digit(c) and not f for c, f in zip(clauses, flag, strict=True)]
    out: list[str] = []
    for i in range(len(clauses)):
        sib = [j for j in range(len(clauses)) if j != i and seg_ids[j] == seg_ids[i]]
        tok = ("seg" if any(anch[j] for j in sib) else "") + (
            "+body" if any(body[j] for j in sib) else ""
        )
        out.append(tok)
    return out


# rule:reading.fact_must_have_happened
def is_hypothetical_reading(clause: str | None, *, conditional: bool = False) -> bool:
    """纯函数(R3):这句是不是条件 / 推测,不是读数 —— 整句或子句以 若 / 如果 / 一旦 … 开头;或带 可能 / 或将 / 担心 … 而不带数字。"""
    s = _mask_sources(str(clause or "")).lstrip(" \u25a1:\uff1a\u00b7-\u2014")
    if conditional or _COND_HEAD_RE.match(s):
        return True
    return bool(_SPEC_RE.search(s)) and not _DIGIT_RE.search(s)


#: 否定词领起的顿号列表(「无立案、减持、解禁」)—— 顿号换成斜杠再切子句,否定才管得到整串(切开后「减持」就成了没头的一句)
_NEG_LIST_RE = re.compile(
    "(无|没有|未见|未发现|不存在|暂无|并无|均无|\u3008未见\u3009)"
    "([^\\d,\uff0c;\uff1b\u3002\\n\u00b7\u3001]{1,8}(?:\u3001[^\\d,\uff0c;\uff1b\u3002\\n\u00b7\u3001\\s]{1,6})+)"
    "(?=\\s*(?:$|[,\uff0c;\uff1b\u3002\\n\u00b7\\[\u3014\u3010(\uff08]))"
)


def _join_neg_lists(sent: str) -> str:
    return _NEG_LIST_RE.sub(lambda m: m.group(1) + m.group(2).replace("\u3001", "/"), sent)


def _sentences(part: str) -> list[tuple[str, bool, bool]]:
    """一段 → [(句, 是否条件句, 句里有没有来源标签)](句 = 换行 / 分号 / 句号切 · 括号外)."""
    out: list[tuple[str, bool, bool]] = []
    for sent in _split_one(part, sentence=True):
        sent = _join_neg_lists(sent)
        lead = _mask_sources(sent).lstrip(" \u25a1:\uff1a\u00b7-\u2014")
        tag = bool(_SOURCE_ANCHOR_RE.search(sent) or _ANCHOR_TOKEN_RE.search(sent))
        out.append((sent, bool(_COND_HEAD_RE.match(lead)), tag))
    return out


def _iter_clauses(text: str | list[str] | tuple[str, ...] | None, *, strip: bool = True):
    """(子句, 是否条件句, 同一条理由里有没有来源标签) · 切法与 `split_clauses` 相同(来源标签按条借 · 条件句按句认)."""
    for c, cond, tag, _sent in _iter_clauses_ctx(text, strip=strip):
        yield c, cond, tag


def _iter_clauses_ctx(text: str | list[str] | tuple[str, ...] | None, *, strip: bool = True):
    """同 `_iter_clauses`,另带句号(第几句 · 跨条递增):给「主语沿用到句末」用."""
    parts = [text] if isinstance(text, str) else [str(x or "") for x in (text or ())]
    n = 0
    for p in parts:
        # 同条来源:文书类出处(公告 / 财报 / 公告工具)记 "doc" —— 业绩数字只认文书出处(续派 B)
        part_tag: bool | str = (
            "doc"
            if _FIN_DOC_RE.search(_QUOTED_RE.sub(" ", p))
            else bool(_SOURCE_ANCHOR_RE.search(p) or _ANCHOR_TOKEN_RE.search(p))
        )
        for sent, cond, tag in _sentences(_strip_checked(p) if strip else p):
            n += 1
            cs = [c.strip() for c in _split_one(sent) if c.strip()]
            for c, seg in zip(cs, _seg_anchor_flags(sent, cs), strict=True):
                base: bool | str = part_tag if part_tag == "doc" else (tag or part_tag)
                # 「doc」= 同条有文书类出处(只给业绩数字用)· 「seg」= 同一分句别的子句有日期 / 数字(落点可借)
                if seg:
                    base = f"doc+{seg}" if base == "doc" else seg
                yield c, cond, base, n


# rule:reading.fact_must_have_happened
def hard_fact_clause_status(
    clause: str, *, parent_anchor: bool | str = False, conditional: bool = False
) -> tuple[str | None, str | None]:
    """硬事实(不含机械事实)的状态 · `fact_status` 缺省词表的薄封装(原 battle_plan `pick_skips.hard_fact` 同一把尺 · 跳过名单已随 DEC-338 退役)."""
    return fact_status(clause, parent_anchor=parent_anchor, conditional=conditional)


# rule:reading.fact_must_have_happened
def factual_hard_fact_clauses(
    text: str | list[str] | tuple[str, ...] | None,
    *,
    terms: tuple[str, ...] | None = None,
) -> list[str]:
    """纯函数(R3 v2):算得上「这只票自己确实发生了的硬事实」的子句(算 ∪ 拿不准 · 机械事实不算 · 群体基率不算;
    「已查 X」表头摘掉、「未见 Y」片段留记号按否定判)。`terms` 给了 = 只认那个闭集(证据尺度闸 20d / 20g / 换人理由 · 没有拿不准)."""
    out: list[str] = []
    for c, cond, tag in _iter_clauses(text):
        if is_base_rate_clause(c):
            continue
        st, _t = fact_status(c, terms=terms, parent_anchor=tag, conditional=cond)
        if st in FACT_OK:
            out.append(c)
    return out


# rule:reading.fact_must_have_happened
def unsure_fact_clauses(text: str | list[str] | tuple[str, ...] | None) -> list[str]:
    """纯函数:拿不准而收下的子句(回执注明 · 事后抽核)."""
    return [
        c
        for c, cond, tag in _iter_clauses(text)
        if not is_base_rate_clause(c)
        and fact_status(c, parent_anchor=tag, conditional=cond)[0] == UNSURE
    ]


# rule:reading.fact_must_have_happened
def not_fact_clauses(text: str | list[str] | tuple[str, ...] | None) -> list[tuple[str, str, str]]:
    """纯函数(R3 v2):讲事实却被清楚地判为不算的子句 → [(子句, 状态, 认出的词)](拒收回执点名用 · 群体基率子句不列)."""
    out: list[tuple[str, str, str]] = []
    for c, cond, tag in _iter_clauses(text):
        if is_base_rate_clause(c):
            continue
        st, t = hard_fact_clause_status(c, parent_anchor=tag, conditional=cond)
        if st is None:
            st, t = fact_status(c, mechanical=True, conditional=cond)
        if st in NOT_FACT_WHY:
            out.append((c, st, t or ""))
    return out


def not_fact_hint(text: str | list[str] | tuple[str, ...] | None, *, limit: int = 3) -> str:
    """拒收回执的一句:哪几句讲事实却不算、属于哪一种(否定 / 假设 / 没落点 / 红旗句 · 没有就空串)."""
    rows = not_fact_clauses(text)[:limit]
    if not rows:
        return ""
    return " · ".join(
        f"「{c[:50]}」{NO_EVENT_WHY if t == NO_EVENT_TERM else NOT_FACT_WHY[st]}"
        for c, st, t in rows
    )


def _is_intent_clause(s: str) -> bool:
    return any(t in s for t in INTENT_SOURCE_TAGS) or any(t in s for t in INTENT_TERMS)


# rule:reading.fact_must_have_happened
def _is_hard_fact_clause(
    s: str, *, parent_anchor: bool | str = False, conditional: bool = False
) -> tuple[bool, bool]:
    """(算硬事实 / 机械事实, 讲事实却清楚地不算) —— R3 v2:提到 ≠ 发生了,要过 `fact_status`(拿不准也收);
    红旗句不算硬事实,但它仍可能是这只票自己的读数(不进 `not_fact` 桶)."""
    st, _t = hard_fact_clause_status(s, parent_anchor=parent_anchor, conditional=conditional)
    ms, _m = fact_status(s, mechanical=True, conditional=conditional)
    touched = st in (NEGATED, HYPOTHETICAL, NO_ANCHOR) or ms is not None
    return (st in FACT_OK or ms == FACT), touched


def _is_daily_clause(s: str, *, own_fallback: bool = True) -> bool:
    """本票日尺度读数:庭自标 d · 证据尺度表推出 d(DEC-262 C2)∪ 板面读数词表(DEC-237 ① · `reject_reason_gate`)·
    点名「本票」且不是慢尺度(本票自己的历史价位 / 板面)—— 提到了事件词却不算事实的句子(「该股无减持计划」)不走「点名本票」这一条."""
    from src.core.evidence_scale import SLOW_LETTERS, scale_of
    from src.db.reject_reason_gate import _N_BOARD_RE, BOARD_READING_TERMS

    s = _mask_sources(
        s
    )  # R3:来源标签里的词与数字不算读数(「[PG:evidence_pack 主线页]」不是板面读数)
    if _D_LABEL_RE.search(s) and _DIGIT_RE.search(_D_LABEL_RE.sub("", s)):
        return True  # 自标 d 只认带数的读数(「错过的多是买不到的那段(d 尺度)」这类基率的续句不算)
    letter = scale_of(s)
    if letter == "d" or any(t in s for t in BOARD_READING_TERMS) or _N_BOARD_RE.search(s):
        return True
    return own_fallback and any(t in s for t in _OWN_STOCK_TERMS) and letter not in SLOW_LETTERS


# rule:reading.fact_must_have_happened
def is_daily_by_terms(clause: str | None) -> bool:
    """纯函数:这句靠读数用词 / 自标〔d〕/ 价位写法就认得出是日尺度读数(不走「点名本票」兜底 · 原调用方是庭的线级最强票跳过核 · DEC-338 已退役 · 现查零生产调用方)."""
    return _is_daily_clause(str(clause or ""), own_fallback=False)


def classify_clauses(text: str | list[str] | tuple[str, ...] | None) -> dict[str, list[str]]:
    """子句分类(纯函数 · DEC-316 · R3):`base_rate` 群体基率 · `hard_fact` 确实发生了的硬事实 / 机械事实 · `intent` 本票筹码 / 资金意图 ·
    `daily` 本票日尺度价量 / 板读数 · `not_fact` 提到了事件词却是否定 / 假设 / 没落点,或整句是条件 / 推测(不是读数)·
    `other` 其余(研究层 · 慢尺度 · 认不出)。

    先判基率(命中即只进 `base_rate` ——「同类历史 T+5 −2.15% n 1,234」是背景不是本票读数);非基率子句按
    确实发生了的事实 → 筹码资金 → 日尺度 的顺序归一类;条件 / 推测句不进读数;提到事件词却不算事实的句子只在另有筹码资金 /
    价量读数词时才进读数(不走「点名本票」兜底)。
    """
    out: dict[str, list[str]] = {
        k: [] for k in ("base_rate", "hard_fact", "intent", "daily", "not_fact", "other")
    }
    for row in clause_rows(text):
        out[row["bucket"]].append(row["clause"])
    return out


# rule:reading.fact_must_have_happened
def clause_rows(text: str | list[str] | tuple[str, ...] | None) -> list[dict[str, Any]]:
    """`classify_clauses` 的逐子句明细(纯函数 · 按原文顺序):{clause, bucket, cond(整句条件), tag(同条有来源标签), sent(第几句)}."""
    rows: list[dict[str, Any]] = []
    for c, cond, tag, sent in _iter_clauses_ctx(text):
        if is_base_rate_clause(c):
            bucket = "base_rate"
        else:
            is_fact, touched = _is_hard_fact_clause(c, parent_anchor=tag, conditional=cond)
            if is_fact:
                bucket = "hard_fact"
            elif is_hypothetical_reading(c, conditional=cond):
                bucket = "not_fact"
            elif _is_intent_clause(c):
                bucket = "intent"
            elif _is_daily_clause(c, own_fallback=not touched):
                bucket = "daily"
            elif touched:
                bucket = "not_fact"
            else:
                bucket = "other"
        rows.append({"clause": c, "bucket": bucket, "cond": cond, "tag": tag, "sent": sent})
    return rows


def is_intent_by_terms(clause: str | None) -> bool:
    """纯函数:这句有没有本票筹码 / 资金意图读数的用词或来源标签(与 `classify_clauses` 的 `intent` 同一把尺)."""
    return _is_intent_clause(str(clause or ""))


# rule:reading.base_rate_background_only
def has_own_or_hard_reading(text: str | list[str] | tuple[str, ...] | None) -> bool:
    """纯函数:有没有 ≥1 条确实发生了的硬事实或本票筹码 / 资金 / 价量读数(群体基率 · 否定 / 假设 / 没落点的事件句不算 ·
    DEC-316 · R3 · 只核格式)."""
    k = classify_clauses(text)
    return bool(k["hard_fact"] or k["intent"] or k["daily"])


# rule:reading.base_rate_background_only
def base_rate_only(text: str | list[str] | tuple[str, ...] | None) -> bool:
    """纯函数:非空且**没有一条**非基率读数 —— 段 A 卖出理由用(DEC-316)。

    读数 = 确实发生了的硬事实 · 机械事实(止损 / 兑现腿 / 派发确认 / kill / 一致看多失效 / 兑现窗到期)· 本票筹码资金 / 日尺度读数(与买入侧
    `has_own_or_hard_reading` 同一把尺)∪ **这只票自己的慢尺度读数**(估值 / 财报类 · 证据尺度推得出 w / m / q 的非基率子句 ——
    「估值过热 · PE_TTM 180 倍」是本票读数不是群体统计;买入侧不收它是闸门 20d 的事,卖出侧照收)。
    结论句与动作词(「减仓」「建议清仓」)推不出尺度、不是读数,不替基率撑腰:「同类历史 T+5 超额为负,减仓」= 只有基率。
    判不出的子句买卖两侧都不算读数;R3:否定 / 假设 / 没落点的事件句(「未解禁」「若商誉减值」)也不算慢尺度读数。
    """
    if not split_clauses(text):
        return False
    k = classify_clauses(text)
    if k["hard_fact"] or k["intent"] or k["daily"]:
        return False
    from src.core.evidence_scale import scale_of

    # R3 v2:红旗句不是硬事实,但仍是这只票自己的读数(卖出侧不当成「只有基率」)
    if any(hard_fact_clause_status(c)[0] == REDFLAG for c in k["other"]):
        return False
    return not any(scale_of(c) is not None for c in k["other"])


def checked_none_found(text: str | None) -> bool:
    """纯函数:「已查 X … 未见 / 未发现 Y」写法(反向最强证据找不到时的合法写法 · DEC-316)。

    先摘掉基率子句再认 ——「已查 query_form_base_rate:同形态 T+5 中位 −2.44%(n=4,590),无正边际」查的是基率、写的是基率结论,不算;
    只认「未见 / 未发现」,裸「无 / 没有」不算。
    """
    keep = [c for c in split_clauses(str(text or "")) if not is_base_rate_clause(c)]
    return bool(_CHECKED_NONE_RE.search("，".join(keep)))


__all__ = [
    "BASE_RATE_BACKGROUND_TAG",
    "BASE_RATE_COHORT_TERMS",
    "BASE_RATE_STAT_TERMS",
    "BASE_RATE_TERMS",
    "NO_EVENT_TERM",
    "NO_EVENT_WHY",
    "REDFLAG",
    "FACT",
    "FACT_OK",
    "FACT_SHAPE",
    "FIN_DATA_TERMS",
    "HARD_FACT_DOC_TERMS",
    "HARD_FACT_EVENT_TERMS",
    "HARD_FACT_SOURCE_TOKENS",
    "HARD_FACT_TITLE_EXTRA_TERMS",
    "REGULATORY_HARD_EVENT_TERMS",
    "REGULATORY_LETTER_TERMS",
    "hard_fact_event_vocabulary",
    "hard_fact_title_terms",
    "HYPOTHETICAL",
    "MECHANICAL_FACT_TERMS",
    "NEGATED",
    "NOT_FACT_WHY",
    "NO_ANCHOR",
    "UNSURE",
    "UNSURE_NOTE",
    "INTENT_SOURCE_TAGS",
    "INTENT_TERMS",
    "base_rate_only",
    "checked_none_found",
    "classify_clauses",
    "clause_rows",
    "fact_status",
    "factual_hard_fact_clauses",
    "hard_fact_clause_status",
    "has_anchor",
    "has_digit_outside_sources",
    "has_own_or_hard_reading",
    "is_base_rate_clause",
    "is_daily_by_terms",
    "is_intent_by_terms",
    "is_hypothetical_reading",
    "not_fact_clauses",
    "not_fact_hint",
    "split_clauses",
    "unsure_fact_clauses",
]
