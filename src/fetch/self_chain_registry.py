"""仍调免费源 akshare 的 job(`intel_jobs._safe_akshare_call` 那一类)的处置登记 · `pending_work #539` 后半(2026-09-10).

## 它是什么

`_safe_akshare_call(...)` 的调用点写在函数体里,此前**没有任何地方**记它们该不该切、为什么
(DEC-230 前另有 `fallback._CHAINS` 七个 operation · 已随链路由删除)。`docs/generated/DATA_SOURCES.md`
第 2 节只答链序,不答处置 ⇒ 每个新会话都得重查一遍。
本模块 = 那一半的登记面:**每个自建链 job 一条,处置 + 一次真调证据(带日期)**,
生成器读它印「处置」列,`gen_data_sources.py --selftest` 与 `tests/unit/fetch/test_self_chain_registry.py`
钉两件事:① 判据面扫到的 job 必须都在这里(没登记 = 🔴)② 这里的 key 不许指向不存在的 job(过期条目)。
判据面本身 = 本模块 `akshare_call_names`(纯 AST · 生成器与测试共用一份,不各写各的)。
🔴 DEC-230(2026-09-17)起 `_safe_akshare_call` 是**单源**包装(备用后端参数已删)⇒ 凡调它 = 取数源是免费源。

## 处置五值(与 `DEC-216 ①`「iFinD 第一 / tushare 第二 / 免费源降应急」对照)

- `switchable_pending`  真调已证明付费源等价,切换是施工活,挂在 `pending_work`(编号写在 evidence)
- `partial_paid_available`  付费源只覆盖一部分口径,切了要接受缺列或双源拼接
- `keep_by_ruling`  有拍板依据不切(写 DEC 号)
- `blocked_by_quota`  付费源有等价口径,但按当前配额桶用量切了会打穿
- `orphan_feed`  这条产物无读方,切换无意义,是退役候选(走铁律 31 功能迁移清单)
- `switched_paid_head`  **已换头**(2026-09-10 起):付费源 helper 先于 `_safe_akshare_call` 被调,免费链只剩应急;
  evidence 写换头日 + 头源 + 还没接的那一半(如果有)

⚠️ 证据是**一次真调的数字**,不是「应该可以」;数字有半衰期(铁律 38②),复核时带新日期改写,不留补丁。
"""

from __future__ import annotations

import ast

DISPOSITIONS: frozenset[str] = frozenset(
    {
        "switchable_pending",
        "partial_paid_available",
        "keep_by_ruling",
        "blocked_by_quota",
        "orphan_feed",
        "switched_paid_head",
    }
)

#: key = `src/fetch/intel_jobs.py` 里 job 函数名 · value = {"disposition", "evidence"}
SELF_CHAIN_DISPOSITION: dict[str, dict[str, str]] = {
    # ── A · 化石链序(付费源在同一函数里兜底) ──
    # ── B · 免费源单写 ──
    "job_fetch_share_pledge_weekly": {
        "disposition": "keep_by_ruling",
        "evidence": (
            "DEC-230 §9 补记(2026-09-23 用户拍板):质押 / 增减持 / 南向等交易所与公司披露的事实各源一致,不为口径统一换 iFinD ⇒ 现源保留(原「周一 09-21 真调后整表换 iFinD」作废)。"
            "akshare 东财单源 `stock_gpzy_pledge_ratio_detail_em` 经 `_run_share_pledge_fetch` 写 share_pledge_history 周快照"
            "(控股股东持股口径另由 17:35 `tushare_pledge_holder` 写 `pledge_holder_latest`)。2026-09-17 判据面补认经 helper 的间接调用后才进登记面,此前漏网"
        ),
    },
    "job_fetch_share_pledge_retry": {
        "disposition": "keep_by_ruling",
        "evidence": (
            "DEC-230 §9 补记(2026-09-23 用户拍板):质押 / 增减持 / 南向等交易所与公司披露的事实各源一致,不为口径统一换 iFinD ⇒ 现源保留(原「周一 09-21 真调后整表换 iFinD」作废)。"
            "周六主任务失败后的每日 20:45 新鲜度兜底,重跑同一个 `_run_share_pledge_fetch`(akshare 东财单源)· 单源下它只是「同源再试一次」"
        ),
    },
    "job_fetch_insider_trades_eod": {
        "disposition": "keep_by_ruling",
        "evidence": (
            "DEC-230 §9 补记(2026-09-23 用户拍板):质押 / 增减持 / 南向等交易所与公司披露的事实各源一致,不为口径统一换 iFinD ⇒ 现源保留(原「周一 09-21 真调后整表换 iFinD」作废)。"
            "现状(2026-11-23 · DEC-339 · 用户(略))= tushare 头源写全部列(含职务 / 均价 / 金额)+ akshare 只补行与名字"
            "(东财源没有职务 / 变动金额 / 成交均价三列 · 这一路三列整列不写 · 插入留 NULL · 冲突不改)。"
            "此前记录:"
            "2026-09-10 真调 tushare stk_holdertrade(09-08~10)返 314 行:holder_name / holder_type / in_de /"
            " change_vol / change_ratio / avg_price / after_share;缺 holder_position(董监高职务 · 表列由 akshare"
            "「董监高职务」填)与 change_amount ⇒ 2026-09-10 换头(#550 ② · `_insider_from_tushare`):真跑 09-07~10"
            " 写 347 行,holder_type 映射成职务位(高管 / 个人股东 / 公司股东),名字从 stocks 表取,akshare 段继续补列"
        ),
    },
    "job_fetch_southbound_flow_eod": {
        "disposition": "keep_by_ruling",
        "evidence": (
            "DEC-230 §9 补记(2026-09-23 用户拍板):质押 / 增减持 / 南向等交易所与公司披露的事实各源一致,不为口径统一换 iFinD ⇒ 现源保留(原「周一 09-21 真调后整表换 iFinD」作废)。"
            "现状(2026-11-23 · DEC-339 · 用户(略))= tushare 写净额 / 累计 · akshare 只作这两列的备源(16:35 / 21:35 COALESCE 补空格 ·"
            " 06:30 表过期时晨间回补整段重写);akshare 原先补的买入 / 卖出成交额(无读方)与恒指两列(近 60 日 14.3% 有值 ·"
            " 恒指另有 benchmark_quotes HSI 全量)停写 · 列与历史值不动。"
            "此前记录:"
            "2026-09-10 真调 tushare moneyflow_hsgt:south_money = 累计净买(亿)与 PG cumulative_net_buy_yi"
            " 09-08 / 09-09 逐位一致(54895.53 / 54932.73),相邻差 = PG daily_net_buy_yi(09-09 37.20)逐位一致;"
            "但 tushare 不给买入/卖出成交额与恒指两列 ⇒ 2026-09-10 换头(#550 ① · `_southbound_from_tushare`):"
            "净额 / 累计 tushare 作头(真跑写 10 行 · 09-10 = 45.51 / 54978.24),akshare 段 COALESCE 只补其余四列"
        ),
    },
}


def disposition_of(job_name: str) -> dict[str, str] | None:
    """按 job 函数名取处置 · 没登记返 None(生成器印 🔴)."""
    return SELF_CHAIN_DISPOSITION.get(job_name)


def akshare_call_names(src_text: str) -> frozenset[str]:
    """`_safe_akshare_call` ∪ 模块内**传递地**调到它的函数名(纯 AST · 不 import 被扫模块 · 不连 PG).

    🔴 2026-09-17 补:判据面此前只认 job 函数体里**直接**写的 `_safe_akshare_call(...)`,
    而质押两个 job(`job_fetch_share_pledge_weekly` / `_retry`)都经 `_run_share_pledge_fetch` 间接调用
    ⇒ 一个每周真跑的免费源写方不在 `DATA_SOURCES.md` §2 里(假绿 · 铁律 38⑤ 第 1 问「它扫哪些」)。
    """
    tree = ast.parse(src_text)
    funcs = [n for n in tree.body if isinstance(n, ast.FunctionDef)]
    names = {"_safe_akshare_call"}
    changed = True
    while changed:
        changed = False
        for fn in funcs:
            if fn.name in names:
                continue
            for node in ast.walk(fn):
                if (
                    isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Name)
                    and node.func.id in names
                ):
                    names.add(fn.name)
                    changed = True
                    break
    return frozenset(names)
