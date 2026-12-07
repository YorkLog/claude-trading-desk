"""概念分类派生列(2026-08-30 · 用户拍板(略))

## 病

`ths_concept_member` 的 `type='N'` 里混着**结构上不是产业题材**的板块,而三个读方
(t1 `theme_keys` / 证据包题材归因 / 雷达 `sector_state`)全按 `type='N'` 取题材。

**后果是假共振**:`融资融券` 覆盖全市场 **71.6%**(3,973 只)⇒ 几乎任意两只流动性好的票
都「共享一个题材」。现查宁德时代的题材列表里就有「融资融券」「深股通」。
题材共振是买入侧的判断输入 —— 这条污染直接改变买卖加减。

## 治法:派生列,不动 vendor 原值;判据是函数,不是黑名单

- **`theme_class`** —— 四类。题材共振只认 `industry`。
- **`specificity` = log(全市场只数 / 成员数)** —— 宽概念**不剔除,按它降权**。
  「国企改革」(1,494 只)是真题材,但两只票共享它提供的信息约等于零;
  而一个 11 只的环节板块(如 `TOF镜头`)共享度极高。这不是能靠名单表达的东西。

🔴 **为什么不是黑名单**:板块目录每天刷新、每月新增,黑名单靠人记 ⇒ 必漏(铁律 43.2)。
本模块的判据全部是**名字形态 + 覆盖率**,新板块进来当天自动归类。

🔴 **为什么不直接改 `type`**:① 每日刷新会把 UPDATE 冲掉;② `融资融券/深股通` 在**雷达
资金流**里是有用的流动性读数,改 `type` 会把那个用途一并切掉 —— 我们只要它**不当题材用**;
③ 改 vendor 原值 = 以后跟供应商对账对不上。

## 谁调用(DEC-230 D3 · 2026-09-17)

没有独立排班:板块目录与成分的唯一写方 `src/fetch/ifind_boards.py` 写完**当场调用** `run_concept_taxonomy()`
(每交易日 17:10 `.TI` 板块 · 周一 00:40 iFinD 独有概念板块),结果里的 `theme_class_nulls` 随写方任务回报。
原 19:50 独立排班与 `t1_gene_daily` 同刻起跑,新板块当晚可能按旧分类(NULL = 隐形)进题材 —— 写完即算就没有这个窗。
"""

from __future__ import annotations

import math
import re
from typing import Any

from src.core.logging import get_logger
from src.db.pool import db_session

logger = get_logger("fetch")

#: 指数成份 / 两融两通标的池 / 编制指数篮子 —— **成员资格不由产业逻辑决定**
#: (交易所、指数公司、或同花顺编辑部给的名单)
#: ⚠️ 首版只写了 `成份股|成分股`,当场漏掉三种合法写法(铁律 38⑤ 三问之二):
#:   ①「沪深300**样本股**」319 只 ②「**同花顺**中特估100 / 漂亮100 / 出海50」自编榜
#:   ③「中国AI 50」这种「空格 + 整数规模」结尾的篮子。
#: ⚠️ 而首版补的 `\d{2,3}$` 又**误伤了 `PA66`**(尼龙66 · 真材料 · 2 只)——
#:   宽正则必误伤(铁律 38④)⇒ 整数规模改成**枚举常见指数规模**,且要求前面不是字母。
#: ⚠️ 同一批我还加过一条 `指数$`(为了抓「同花顺果指数」),它**一口吞掉 397 个真指数**
#:   ——「保险业指数」(type='I' 行业分类本身)、「北京市指数」(type='TH' 地域)。
#:   已删除:那 6 个自编榜全部以「同花顺」开头,`^同花顺` 就够,**不需要那条宽的**。
#:   🔑 教训:为了抓 1 个而放宽正则,先数一下它会多抓多少。
_PAT_POOL = re.compile(
    r"(成份股|成分股|样本股|融资融券|股通|转融|标的股"
    r"|^同花顺"
    r"|(?:^|[\s一-鿿])(?:50|100|180|300|380|500|1000)$)"
)
#: 财务状态 / 公司事件 —— 是**财报或公告的状态**,不是产业题材
#: (它们对 `realize_basis='earnings_window'` 有用,但那要专门读,不该混进题材共振)
_PAT_FIN = re.compile(
    r"(预增|预减|预亏|扭亏|高股息|回购|增持|减持|并购重组|股权转让|摘帽|^ST板块$)"
)
#: 地域 / 政策宽概念 —— **是真题材,只是极宽**;分出来是为了让共振读方能分别对待
_PAT_MACRO = re.compile(
    r"(国企改革|专精特新|一带一路|大开发|大湾区|自贸|振兴|示范区|共同富裕|经济区|"
    r"(贬值|升值|加息|降息|通胀)受益)"
)


def classify_concept(name: str, vendor_type: str | None = None) -> str:
    """(名字形态 + vendor 原类) → 四类之一。**纯函数,反向自测钉在 tests 里。**

    🔴 **先看 vendor 原类再看名字** —— 只看名字会在两处系统性判错:
    - `type='I'` **本身就是行业分类**(「保险业指数」「采矿业指数」· 雷达 `sector_state`
      的 90/90 行业维就是它)⇒ 恒 `industry`,任何名字规则都不该动它;
    - `type='TH'` 是**地域**(「北京市指数」「安阳市指数」)⇒ 与「西部大开发」同族,
      归 `macro_policy`,不是产业题材也不是标的池。

    名字规则只对 `type='N'`(概念)与其余小类生效 —— 而 `'N'` 正是三个题材读方唯一读的那类。
    顺序有意义:`ST板块` 同时像财务状态也像别的,先判池再判财务。
    """
    vt = (vendor_type or "").strip().upper()
    if vt == "I":
        return "industry"
    if vt == "TH":
        return "macro_policy"
    n = (name or "").strip()
    if _PAT_POOL.search(n):
        return "pool"
    if _PAT_FIN.search(n):
        return "financial_state"
    if _PAT_MACRO.search(n):
        return "macro_policy"
    return "industry"


def compute_specificity(n_members: int, market_n: int) -> float | None:
    """log(全市场 / 成员数) —— 共振信息量。成员数 ≥ 全市场时返 0(不是负数)。"""
    if not n_members or not market_n or n_members <= 0:
        return None
    return round(max(0.0, math.log(market_n / n_members)), 3)


_SQL_COUNTS = """
SELECT i.ts_code, i.name, i.type, count(m.code) AS n
FROM ths_concept_index i
LEFT JOIN ths_concept_member m ON m.concept_code = i.ts_code
GROUP BY i.ts_code, i.name, i.type
"""

#: ⚠️ 真列名是 `delist_date` 不是 `delisted_at` —— 首版写错并配了个 try/except 兜底,
#: 而那个兜底是**假安全网**:psycopg 在事务内一旦报错,后续语句一律 `InFailedSqlTransaction`,
#: except 分支必然二次崩。⇒ 不留猜列名的兜底,写对那一个。
_SQL_MARKET_N = "SELECT count(*) AS n FROM stocks WHERE delist_date IS NULL"


def run_concept_taxonomy() -> dict[str, Any]:
    """每日重算全表 `theme_class` + `specificity`。0-LLM · 幂等 · 只写这两列。"""
    with db_session() as conn:
        _mrow = conn.execute(_SQL_MARKET_N).fetchone()
        if _mrow is None:  # count(*) 不可能返空 —— 真返空说明连接/表出了别的问题,不许静默当 0
            raise RuntimeError("concept_taxonomy · 全市场只数查询返空,拒绝用 0 当分母")
        market_n = int(_mrow["n"])
        rows = conn.execute(_SQL_COUNTS).fetchall()
        stats: dict[str, int] = {}
        payload = []
        for r in rows:
            cls = classify_concept(str(r["name"] or ""), str(r["type"] or ""))
            spec = compute_specificity(int(r["n"] or 0), market_n)
            stats[cls] = stats.get(cls, 0) + 1
            payload.append((cls, spec, str(r["ts_code"])))
        cur = conn.cursor()
        cur.executemany(
            "UPDATE ths_concept_index SET theme_class=%s, specificity=%s WHERE ts_code=%s",
            payload,
        )
        conn.commit()
        # 🔴 「断了会不会有人知道」(铁律 43.1 第三问):读方是**严格**过滤
        #   `theme_class='industry'` ⇒ 本列为 NULL 的概念在题材里**隐形且不报错**。
        #   每次板块写方写完都全表重算,NULL 只可能来自这一步没跑成 ⇒ 在这里自报。
        _nrow = conn.execute(
            "SELECT count(*) AS n FROM ths_concept_index WHERE theme_class IS NULL"
        ).fetchone()
        nulls = int(_nrow["n"]) if _nrow else -1  # -1 = 没查成,与「真的 0」区分开
    out = {
        "market_n": market_n,
        "concepts": len(rows),
        "by_class": stats,
        "theme_class_nulls": nulls,
    }
    if nulls:
        logger.warning(
            f"concept_taxonomy · {nulls} 个概念 theme_class 仍为 NULL —— "
            "它们在 t1 题材与证据包题材归因里是**隐形的**(严格过滤,不报错)"
        )
    logger.info(f"concept_taxonomy: {out}")
    return out
