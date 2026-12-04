"""催化 / 利空词表健康检查(DEC-223 · 0-LLM · 纯读).

## 它存在的理由

这套词表安静地跑了两个多月、每天误冻结 1~2 只票,**没有任何检查器看着它** ——
`docs/SYSTEM_SELF_CHECKS.md` 现搜(2026-09-09)零覆盖。事故本体:
内蒙一机 600967 当日 +4.76%(盘中最高 15.22 / 涨停 15.26)被一条午评冻了一整天,
而它在那条午评里是「涨幅居前」。全量重放 54 张历史冻结卡,**51 张(94%)是误报**。

## 它答四个问题

1. **feed 噪声档在吃掉多少催化** —— `exclude` 丢弃率,以及被丢的条里有多少同时含 high 词
2. **哪个 high 词正在被自己的 exclude 吃掉** —— 逐词存活率
   (2026-09-09 · `--days 14`:「扭亏」**15%**,high 词库里最低 ——
   任何说「同比扭亏为盈」的业绩利好,正文必写「上年同期亏损 X 万」)
3. **强利空档判得准不准** —— 新旧判据的命中差,以及差在哪一类
4. **综述阈值还对不对** —— `--threshold-sweep` 重算 `ROUNDUP_MIN_CODES`
   (铁律 38:它是动态数字,行情结构变了要重算)

## 怎么跑

    uv run python scripts/check_catalyst_keyword_health.py            # 近 14 天报告
    uv run python scripts/check_catalyst_keyword_health.py --days 30
    uv run python scripts/check_catalyst_keyword_health.py --threshold-sweep
    uv run python scripts/check_catalyst_keyword_health.py --json     # 机器读

⚠️ **只读 · 不写库 · 不推卡 · 不产判断**(红线 8:0-LLM 纯规则本地核对)。
"""

from __future__ import annotations

import argparse
import json
import statistics as st
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.db.pool import db_session  # noqa: E402
from src.fetch.news_attribution import ROUNDUP_MIN_CODES, attribute_negative  # noqa: E402

#: 标题里出现这些词 = 盘面综述(用于阈值敏感性的对照组 · 不是判据)
_ROUNDUP_TITLE_MARKERS = (
    "午评",
    "收评",
    "早评",
    "复盘",
    "一览",
    "三大指数",
    "沪指",
    "创业板指",
    "板块涨幅",
)
#: high 词存活率低于此值 ⇒ 报警(它正在被自己的 exclude 吃掉)
_SURVIVAL_WARN = 0.35


def _load_kw() -> dict[str, Any]:
    import yaml

    return yaml.safe_load(
        Path("config/intraday_catalyst_keywords.yaml").read_text(encoding="utf-8")
    )


def _fetch(days: int) -> tuple[list[dict[str, Any]], dict[str, str]]:
    with db_session() as conn:
        with conn.execute(
            "SELECT title, content, matched_codes FROM cls_telegraph "
            "WHERE publish_ts >= now() - make_interval(days => %s) "
            "  AND matched_codes IS NOT NULL AND array_length(matched_codes, 1) > 0",
            (days,),
        ) as cur:
            rows = [dict(r) for r in cur.fetchall()]
        with conn.execute("SELECT code, name FROM stocks") as cur:
            names = {str(r["code"]): r["name"] for r in (dict(x) for x in cur.fetchall())}
    return rows, names


def _text(r: dict[str, Any]) -> str:
    return f"{r.get('title') or ''} {r.get('content') or ''}"


def build_report(days: int) -> dict[str, Any]:
    kw = _load_kw()
    high = list(kw["tiers"]["high"])
    exclude = list(kw["exclude"])
    hard_neg = list(kw["hard_negative"])
    exemptions = dict(kw.get("hard_negative_exemptions") or {})
    rows, names = _fetch(days)
    total = len(rows)

    # ① feed 噪声档:丢弃率 + 连带丢掉的催化
    killed = killed_with_high = 0
    lost_code_days = 0
    ex_counter: dict[str, int] = {}
    for r in rows:
        t = _text(r)
        hit = next((w for w in exclude if w in t), None)
        if hit is None:
            continue
        killed += 1
        ex_counter[hit] = ex_counter.get(hit, 0) + 1
        if any(k in t for k in high):
            killed_with_high += 1
            lost_code_days += len(r["matched_codes"])

    # ② high 词逐词存活率
    survival: dict[str, dict[str, Any]] = {}
    for w in high:
        hit_n = kill_n = 0
        for r in rows:
            t = _text(r)
            if w not in t:
                continue
            hit_n += 1
            if any(x in t for x in exclude):
                kill_n += 1
        if hit_n:
            survival[w] = {
                "hit": hit_n,
                "killed": kill_n,
                "rate": round((hit_n - kill_n) / hit_n, 4),
            }
    starved = sorted(
        (w for w, v in survival.items() if v["rate"] < _SURVIVAL_WARN),
        key=lambda w: survival[w]["rate"],
    )

    # ③ 强利空档:新判据 vs 旧判据(旧 = exclude 整条 + 全员连坐)
    new_hits: set[tuple[str, str]] = set()
    old_hits: set[tuple[str, str]] = set()
    for i, r in enumerate(rows):
        t = _text(r)
        mc = r["matched_codes"] or []
        old_word = next((w for w in exclude if w in t), None)
        for c in mc:
            c = str(c)
            if old_word:
                old_hits.add((str(i), c))
            if attribute_negative(t, c, names.get(c), len(mc), hard_neg, exemptions):
                new_hits.add((str(i), c))
    return {
        "days": days,
        "rows": total,
        "feed_noise": {
            "killed": killed,
            "killed_pct": round(killed / total, 4) if total else 0.0,
            "killed_with_high": killed_with_high,
            "lost_code_days": lost_code_days,
            "by_word": dict(sorted(ex_counter.items(), key=lambda x: -x[1])),
        },
        "high_survival": survival,
        "starved_high_words": starved,
        "hard_negative": {
            "new_code_hits": len(new_hits),
            "old_code_hits": len(old_hits),
            "suppressed": len(old_hits - new_hits),
            "added": len(new_hits - old_hits),
        },
        "roundup_min_codes": ROUNDUP_MIN_CODES,
    }


def threshold_sweep(days: int) -> dict[str, Any]:
    """重算综述阈值:误杀真利空 vs 拦住综述(铁律 38 · 动态数字半衰期)."""
    kw = _load_kw()
    hard_neg = list(kw["hard_negative"])
    rows, _ = _fetch(days)
    real_bad: list[int] = []
    roundup: list[int] = []
    for r in rows:
        title = r.get("title") or ""
        n = len(r["matched_codes"])
        if any(k in title for k in _ROUNDUP_TITLE_MARKERS):
            roundup.append(n)
        elif any(w in title for w in hard_neg):
            real_bad.append(n)

    def pct(xs: list[int], q: float) -> int:
        if not xs:
            return 0
        s = sorted(xs)
        return s[min(len(s) - 1, int(len(s) * q))]

    sweep = {
        k: {
            "kills_real_bad": sum(1 for n in real_bad if n >= k),
            "kills_real_bad_pct": round(sum(1 for n in real_bad if n >= k) / len(real_bad), 4)
            if real_bad
            else 0.0,
            "blocks_roundup": sum(1 for n in roundup if n >= k),
            "blocks_roundup_pct": round(sum(1 for n in roundup if n >= k) / len(roundup), 4)
            if roundup
            else 0.0,
        }
        for k in (5, 6, 7, 8, 9, 10, 12, 15)
    }
    return {
        "days": days,
        "current_threshold": ROUNDUP_MIN_CODES,
        "real_bad": {
            "n": len(real_bad),
            "median": st.median(real_bad) if real_bad else 0,
            "p95": pct(real_bad, 0.95),
            "p99": pct(real_bad, 0.99),
        },
        "roundup": {
            "n": len(roundup),
            "median": st.median(roundup) if roundup else 0,
            "p75": pct(roundup, 0.75),
            "p90": pct(roundup, 0.90),
        },
        "sweep": sweep,
    }


def _print_report(rep: dict[str, Any]) -> None:
    fn = rep["feed_noise"]
    print(f"\n{'=' * 74}")
    print(f"催化 / 利空词表健康 · 近 {rep['days']} 天 · 有码快讯 {rep['rows']:,} 条")
    print("=" * 74)
    print("\n① feed 噪声档(exclude · 只影响催化分级,不冻结)")
    print(f"   被丢弃            : {fn['killed']:,} 条({fn['killed_pct']:.1%})")
    print(
        f"   其中同条含 high 词: {fn['killed_with_high']:,} 条 ⇒ 连带 {fn['lost_code_days']:,} code-day"
    )
    print("   丢弃词排行        : ", end="")
    print(" · ".join(f"{w} {n}" for w, n in list(fn["by_word"].items())[:6]))
    print("\n② high 词存活率(命中该词的快讯里,有多少真进了 feed)")
    for w, v in sorted(rep["high_survival"].items(), key=lambda x: x[1]["rate"])[:8]:
        flag = "  🔴 被自己的 exclude 吃掉" if v["rate"] < _SURVIVAL_WARN else ""
        print(f"   {w:<8} {v['rate']:>6.0%}  (命中 {v['hit']:>5} · 被杀 {v['killed']:>5}){flag}")
    if rep["starved_high_words"]:
        print(f"   ⚠️ 存活率 <{_SURVIVAL_WARN:.0%}:{' / '.join(rep['starved_high_words'])}")
    hn = rep["hard_negative"]
    print("\n③ 强利空档(hard_negative · 句级归因 · 真的会拦执行/买单)")
    print(f"   新判据命中 code-行: {hn['new_code_hits']:,}")
    print(f"   旧判据(整条连坐) : {hn['old_code_hits']:,}")
    print(f"   ⇒ 消除的连坐误报  : {hn['suppressed']:,}   · 新增命中:{hn['added']:,}")
    print(f"\n   综述阈值 ROUNDUP_MIN_CODES = {rep['roundup_min_codes']}")
    print()


def _print_sweep(sw: dict[str, Any]) -> None:
    print(f"\n{'=' * 74}")
    print(
        f"综述阈值敏感性 · 近 {sw['days']} 天 · 当前 ROUNDUP_MIN_CODES = {sw['current_threshold']}"
    )
    print("=" * 74)
    rb, ru = sw["real_bad"], sw["roundup"]
    print(
        f"\n真利空公告(标题含强利空词): n={rb['n']} 中位={rb['median']} p95={rb['p95']} p99={rb['p99']}"
    )
    print(
        f"盘面综述(标题含午评/一览) : n={ru['n']} 中位={ru['median']} p75={ru['p75']} p90={ru['p90']}"
    )
    print(f"\n{'阈值':>6}{'误杀真利空':>16}{'拦住综述':>16}")
    for k, v in sw["sweep"].items():
        mark = "  ← 当前" if k == sw["current_threshold"] else ""
        print(
            f"{k:>6}{v['kills_real_bad']:>8} ({v['kills_real_bad_pct']:>5.1%})"
            f"{v['blocks_roundup']:>8} ({v['blocks_roundup_pct']:>5.1%}){mark}"
        )
    print()


def selftest() -> int:
    """反向自测 —— **不连库**,只问「判据在已知坏输入上会不会报绿」.

    🔴 它存在的理由(DEC-222 那条教训的直接应用):
    「**这件事早就有判据,而判据本身是坏的**」。一个只会在真实数据上跑的检查器,
    没人知道它在该报红的时候会不会报红 —— `CHECKERS.md` 把这种绿标成「不可信」。

    每一条都是**先造一个必须被抓到的形态,再断言它真被抓到**;
    任何一条失败 ⇒ 退出码非 0,不是打印一句 warning 了事。
    """
    from src.fetch.news_attribution import attribute_negative

    kw = _load_kw()
    hn, ex = list(kw["hard_negative"]), list(kw["exclude"])
    exm = dict(kw.get("hard_negative_exemptions") or {})
    fails: list[str] = []

    def check(name: str, cond: bool) -> None:
        print(f"  {'✅' if cond else '❌'} {name}")
        if not cond:
            fails.append(name)

    print("反向自测(不连库):")
    # ① 词表分档不变式 —— 强利空档扩大 = 悄悄扩大拦截面
    check("hard_negative 是 exclude 的真子集", set(hn) < set(ex))
    check("三个实测污染源不在强利空档", not ({"跌停", "亏损", "终止"} & set(hn)))
    check("豁免表只引用强利空档里的词", all(w in set(hn) for w in exm))

    # ② 综述连坐 —— 事故本体必须被拦(内蒙一机原文)
    roundup = (
        "军工装备板块亦低开高走，亚星锚链涨停，国科军工、中科海讯、内蒙一机涨幅居前。"
        "文化传媒板块大幅回调，三人行、出版传媒跌停，中信出版、中国科传、读者传媒跌幅居前。"
    )
    check(
        "综述里「涨幅居前」的票不被归因",
        attribute_negative(roundup, "600967", "内蒙一机", 20, hn, exm) is None,
    )
    check(
        "绕过综述护栏后句级仍拦住",
        attribute_negative(roundup, "600967", "内蒙一机", 3, hn, exm) is None,
    )

    # ③ 真利空必须仍被抓到 —— 判据不能靠「什么都不报」来变绿
    real_bad = (
        "【某公司：2026年上半年营收同比降4.73%】公司计划不派发现金红利。"
        "报告期内，控股股东通过司法拍卖被动减持860万股限售股股份。"
    )
    check(
        "单股快讯里后续句的真利空仍被抓到",
        attribute_negative(real_bad, "002514", "某公司", 1, hn, exm) == "减持",
    )

    # ④ 语义反转豁免真的在起作用
    done = "某公司：股东减持计划届满，累计减持2.80%"
    check(
        "「减持计划届满」被豁免", attribute_negative(done, "300102", "某公司", 1, hn, exm) is None
    )

    # ⑤ 阈值常量没被顺手改成 0 / 1(那会让护栏恒真或恒假)
    check("综述阈值在合理区间 [3, 30]", 3 <= ROUNDUP_MIN_CODES <= 30)

    print(f"\n{'全部通过' if not fails else f'❌ {len(fails)} 条失败:' + ' / '.join(fails)}")
    return 0 if not fails else 1


def main() -> int:
    ap = argparse.ArgumentParser(description="催化/利空词表健康检查(DEC-223 · 只读)")
    ap.add_argument("--days", type=int, default=14, help="回看天数(默认 14)")
    ap.add_argument("--threshold-sweep", action="store_true", help="重算综述阈值敏感性")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    ap.add_argument("--selftest", action="store_true", help="反向自测(不连库 · 判据是否会假绿)")
    args = ap.parse_args()
    if args.selftest:
        return selftest()
    out = threshold_sweep(args.days) if args.threshold_sweep else build_report(args.days)
    if args.json:
        print(json.dumps(out, ensure_ascii=False, indent=2))
    elif args.threshold_sweep:
        _print_sweep(out)
    else:
        _print_report(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
