"""tushare 接口能力真调探针(2026-09-24 · 账号升 15000 积分后逐接口核实 · 只读 · 不写 PG).

## 它回答什么
对 tushare 目录里与本系统可能相关的接口逐个真调,记录:
1. **权限**:能调 / 没权限(积分不够或单独权限)/ 其他错误(原文前 90 字);
2. **返回形状**:最近交易日样本行数、列数、前 12 列名;
3. **历史深度**:对按日期取数的接口,从 2010 / 2015 / 2018 / 2020 / 2023 五个探针日里找最早有数的那个;
4. 每次调用耗时。

## 为什么要真调而不读文档
上一轮逐页读文档,门槛与权限中心表互相不一致(游资明细文档写 10000、权限中心写 15000),
文档的「限量 / 起始时间」也常缺。**能力结论只认真调**(MAP-DATA §5「拿不到有保质期」同款纪律)。

## 用法
    uv run python scripts/tushare_capability_probe.py [--out docs/audits/evidence/<日期>-tushare-capability-probe.md] [--no-depth]
产物:markdown 矩阵 + 同名 .json(逐接口原始结果)。每季重跑一次即可核「能力有没有变」。
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

RECENT = "20260923"
RECENT_TS = "600519.SH"
DEPTH_DATES = ("20100108", "20150108", "20180108", "20200108", "20230109")
SLEEP = 0.12

# (api, 最近样本参数, 深度探针的日期参数名 · None = 不探深度, 分组)
CATALOG: list[tuple[str, dict[str, Any], str | None, str]] = [
    # ── 基础 ──
    ("stock_basic", {"list_status": "L"}, None, "基础"),
    ("trade_cal", {"start_date": "20260901", "end_date": "20260930"}, None, "基础"),
    ("namechange", {"ts_code": RECENT_TS}, None, "基础"),
    ("stock_company", {"exchange": "SSE"}, None, "基础"),
    ("stk_managers", {"ts_code": RECENT_TS}, None, "基础"),
    ("stk_rewards", {"ts_code": RECENT_TS}, None, "基础"),
    ("new_share", {"start_date": "20260801", "end_date": "20260924"}, None, "基础"),
    ("bak_basic", {"trade_date": RECENT}, "trade_date", "基础"),
    ("stk_premarket", {"trade_date": "20260924"}, None, "基础"),
    ("st", {"trade_date": RECENT}, None, "基础"),
    ("stock_hsgt", {"trade_date": RECENT}, None, "基础"),
    ("hs_const", {"hs_type": "SH"}, None, "基础"),
    # ── 行情 ──
    ("daily", {"trade_date": RECENT}, "trade_date", "行情"),
    ("weekly", {"trade_date": "20260919"}, None, "行情"),
    ("adj_factor", {"trade_date": RECENT}, "trade_date", "行情"),
    ("daily_basic", {"trade_date": RECENT}, "trade_date", "行情"),
    ("stk_limit", {"trade_date": RECENT}, "trade_date", "行情"),
    ("suspend_d", {"trade_date": RECENT}, "trade_date", "行情"),
    ("bak_daily", {"trade_date": RECENT}, "trade_date", "行情"),
    ("stk_weekly_monthly", {"trade_date": "20260919", "freq": "week"}, None, "行情"),
    ("rt_k", {"ts_code": RECENT_TS}, None, "行情·实时(单独权限)"),
    ("rt_min", {"ts_code": RECENT_TS, "freq": "1MIN"}, None, "行情·实时(单独权限)"),
    (
        "stk_mins",
        {
            "ts_code": RECENT_TS,
            "freq": "60min",
            "start_date": "2026-09-23 09:00:00",
            "end_date": "2026-09-23 15:00:00",
        },
        None,
        "行情·分钟",
    ),
    ("stk_auction", {"trade_date": "20260924"}, None, "竞价(单独权限)"),
    ("stk_auction_o", {"trade_date": RECENT}, "trade_date", "竞价(单独权限)"),
    ("stk_auction_c", {"trade_date": RECENT}, "trade_date", "竞价(单独权限)"),
    # ── 财务 ──
    ("income_vip", {"period": "20260630"}, None, "财务"),
    ("balancesheet_vip", {"period": "20260630"}, None, "财务"),
    ("cashflow_vip", {"period": "20260630"}, None, "财务"),
    ("forecast_vip", {"period": "20260630"}, None, "财务"),
    ("express_vip", {"period": "20260630"}, None, "财务"),
    ("fina_indicator_vip", {"period": "20260630"}, None, "财务"),
    ("fina_mainbz_vip", {"period": "20251231"}, None, "财务"),
    ("fina_audit", {"ts_code": RECENT_TS}, None, "财务"),
    ("dividend", {"ex_date": RECENT}, None, "财务"),
    ("disclosure_date", {"end_date": "20260930"}, None, "财务"),
    # ── 参考 ──
    ("top10_holders", {"ts_code": RECENT_TS, "period": "20260630"}, None, "参考"),
    ("top10_floatholders", {"ts_code": RECENT_TS, "period": "20260630"}, None, "参考"),
    ("pledge_stat", {"end_date": "20260919"}, None, "参考"),
    ("pledge_detail", {"ts_code": RECENT_TS}, None, "参考"),
    ("repurchase", {"ann_date": RECENT}, None, "参考"),
    ("share_float", {"float_date": RECENT}, None, "参考"),
    ("block_trade", {"trade_date": RECENT}, "trade_date", "参考"),
    ("stk_holdernumber", {"enddate": "20260630"}, None, "参考"),
    ("stk_holdertrade", {"ann_date": RECENT}, None, "参考"),
    ("stk_seasoned", {"ann_date": RECENT}, None, "参考"),
    ("stk_shock", {"trade_date": RECENT}, "trade_date", "参考·监管"),
    ("stk_high_shock", {"trade_date": RECENT}, "trade_date", "参考·监管"),
    ("stk_alert", {"trade_date": RECENT}, None, "参考·监管"),
    # ── 特色 ──
    ("report_rc", {"report_date": RECENT}, "report_date", "特色"),
    ("cyq_perf", {"trade_date": RECENT}, "trade_date", "特色"),
    ("cyq_chips", {"ts_code": RECENT_TS, "trade_date": RECENT}, None, "特色"),
    ("stk_factor", {"ts_code": RECENT_TS, "trade_date": RECENT}, None, "特色"),
    ("stk_factor_pro", {"trade_date": RECENT}, "trade_date", "特色"),
    ("stk_nineturn", {"trade_date": RECENT, "freq": "daily"}, "trade_date", "特色"),
    ("stk_ah_comparison", {"trade_date": RECENT}, "trade_date", "特色"),
    ("stk_surv", {"trade_date": RECENT}, "trade_date", "特色"),
    ("broker_recommend", {"month": "202609"}, None, "特色"),
    # ── 两融 ──
    ("margin", {"trade_date": RECENT}, "trade_date", "两融"),
    ("margin_detail", {"trade_date": RECENT}, "trade_date", "两融"),
    ("margin_secs", {"trade_date": RECENT}, None, "两融"),
    ("slb_len", {"trade_date": RECENT}, None, "两融"),
    # ── 资金流 ──
    ("moneyflow", {"trade_date": RECENT}, "trade_date", "资金流"),
    ("moneyflow_ths", {"trade_date": RECENT}, "trade_date", "资金流"),
    ("moneyflow_dc", {"trade_date": RECENT}, "trade_date", "资金流"),
    ("moneyflow_cnt_ths", {"trade_date": RECENT}, "trade_date", "资金流"),
    ("moneyflow_ind_ths", {"trade_date": RECENT}, "trade_date", "资金流"),
    ("moneyflow_ind_dc", {"trade_date": RECENT}, "trade_date", "资金流"),
    ("moneyflow_mkt_dc", {"trade_date": RECENT}, "trade_date", "资金流"),
    ("hsgt_top10", {"trade_date": RECENT}, "trade_date", "资金流"),
    ("ggt_top10", {"trade_date": RECENT}, "trade_date", "资金流"),
    # ── 打板专题 ──
    ("top_list", {"trade_date": RECENT}, "trade_date", "打板"),
    ("top_inst", {"trade_date": RECENT}, "trade_date", "打板"),
    ("limit_list_ths", {"trade_date": RECENT}, "trade_date", "打板"),
    ("limit_list_d", {"trade_date": RECENT}, "trade_date", "打板"),
    ("limit_step", {"trade_date": RECENT}, "trade_date", "打板"),
    ("limit_cpt_list", {"trade_date": RECENT}, "trade_date", "打板"),
    ("ths_index", {"exchange": "A", "type": "N"}, None, "打板·板块"),
    ("ths_daily", {"trade_date": RECENT}, "trade_date", "打板·板块"),
    ("ths_member", {"ts_code": "885728.TI"}, None, "打板·板块"),
    ("dc_index", {"trade_date": RECENT}, "trade_date", "打板·板块"),
    ("dc_member", {"trade_date": RECENT}, "trade_date", "打板·板块"),
    ("dc_daily", {"trade_date": RECENT}, "trade_date", "打板·板块"),
    ("tdx_index", {"trade_date": RECENT}, "trade_date", "打板·板块"),
    ("tdx_member", {"trade_date": RECENT}, "trade_date", "打板·板块"),
    ("tdx_daily", {"trade_date": RECENT}, "trade_date", "打板·板块"),
    ("kpl_list", {"trade_date": RECENT}, "trade_date", "打板"),
    ("kpl_concept", {"trade_date": RECENT}, "trade_date", "打板"),
    ("kpl_concept_cons", {"trade_date": RECENT}, "trade_date", "打板"),
    ("hm_list", {}, None, "打板·游资"),
    ("hm_detail", {"trade_date": RECENT}, "trade_date", "打板·游资"),
    ("ths_hot", {"trade_date": RECENT}, "trade_date", "打板·热榜"),
    ("dc_hot", {"trade_date": RECENT}, "trade_date", "打板·热榜"),
    # ── ETF ──
    ("etf_basic", {"list_status": "L"}, None, "ETF"),
    ("etf_index", {}, None, "ETF"),
    ("fund_daily", {"trade_date": RECENT}, "trade_date", "ETF"),
    ("fund_adj", {"trade_date": RECENT}, None, "ETF"),
    ("fund_share", {"trade_date": RECENT}, "trade_date", "ETF"),
    ("etf_share_size", {"trade_date": RECENT}, "trade_date", "ETF"),
    ("etf_sh_cons", {"trade_date": RECENT, "ts_code": "510300.SH"}, None, "ETF"),
    ("etf_sz_cons", {"trade_date": RECENT, "ts_code": "159915.SZ"}, None, "ETF"),
    ("etf_auction", {"trade_date": "20260924"}, None, "ETF(单独权限)"),
    ("rt_etf_sz_iopv", {}, None, "ETF(单独权限)"),
    ("fund_nav", {"nav_date": RECENT}, None, "公募"),
    ("fund_portfolio", {"ann_date": "20260828"}, None, "公募"),
    ("fund_manager", {"ts_code": "510300.SH"}, None, "公募"),
    ("mkt_idx_bmk", {}, None, "公募"),
    # ── 指数 ──
    (
        "index_daily",
        {"ts_code": "000300.SH", "start_date": "20260901", "end_date": "20260924"},
        None,
        "指数",
    ),
    (
        "index_weight",
        {"index_code": "000300.SH", "start_date": "20260901", "end_date": "20260930"},
        None,
        "指数",
    ),
    ("index_dailybasic", {"trade_date": RECENT}, "trade_date", "指数"),
    ("index_classify", {"src": "SW2021", "level": "L1"}, None, "指数"),
    ("index_member_all", {"l1_code": "801010.SI"}, None, "指数"),
    ("sw_daily", {"trade_date": RECENT}, "trade_date", "指数"),
    ("ci_index_member", {"l1_code": "CI005001.CI"}, None, "指数"),
    ("ci_daily", {"trade_date": RECENT}, "trade_date", "指数"),
    ("index_global", {"trade_date": RECENT}, "trade_date", "指数"),
    ("daily_info", {"trade_date": RECENT}, "trade_date", "指数"),
    ("sz_daily_info", {"trade_date": RECENT}, "trade_date", "指数"),
    ("idx_factor_pro", {"ts_code": "000300.SH", "trade_date": RECENT}, None, "指数"),
    ("rt_idx_k", {"ts_code": "000300.SH"}, None, "指数(单独权限)"),
    ("rt_sw_k", {"ts_code": "801010.SI"}, None, "指数(单独权限)"),
    # ── 期货 / 现货 / 期权 ──
    ("fut_basic", {"exchange": "SHFE"}, None, "期货"),
    ("fut_daily", {"trade_date": RECENT}, "trade_date", "期货"),
    ("fut_holding", {"trade_date": RECENT}, "trade_date", "期货"),
    ("fut_wsr", {"trade_date": RECENT}, "trade_date", "期货"),
    ("fut_settle", {"trade_date": RECENT}, None, "期货"),
    ("fut_mapping", {"trade_date": RECENT}, None, "期货"),
    ("fut_weekly_detail", {"week": "202638"}, None, "期货"),
    ("fut_index_daily", {"trade_date": RECENT}, "trade_date", "期货"),
    ("fut_inv_weekly", {"trade_date": "20260919"}, None, "期货"),
    ("fut_trade_param", {"trade_date": RECENT}, None, "期货"),
    ("sge_daily", {"trade_date": RECENT}, "trade_date", "现货"),
    ("opt_basic", {"exchange": "SSE"}, None, "期权"),
    ("opt_daily", {"trade_date": RECENT}, "trade_date", "期权"),
    # ── 债券 / 转债 ──
    ("cb_basic", {}, None, "转债"),
    ("cb_daily", {"trade_date": RECENT}, "trade_date", "转债"),
    ("cb_call", {"ann_date": RECENT}, None, "转债"),
    ("cb_share", {"ts_code": "113050.SH"}, None, "转债"),
    ("cb_price_chg", {"ts_code": "113050.SH"}, None, "转债"),
    ("cb_rating", {"ts_code": "113050.SH"}, None, "转债"),
    ("top10_cb_holders", {"ts_code": "113050.SH"}, None, "转债"),
    ("repo_daily", {"trade_date": RECENT}, "trade_date", "债券"),
    ("yc_cb", {"trade_date": RECENT}, None, "债券"),
    ("eco_cal", {"date": RECENT}, None, "宏观"),
    # ── 港美股 ──
    ("hk_basic", {"list_status": "L"}, None, "港股"),
    ("hk_daily", {"trade_date": RECENT}, "trade_date", "港股"),
    (
        "hk_mins",
        {
            "ts_code": "00700.HK",
            "freq": "60min",
            "start_date": "2026-09-23 09:00:00",
            "end_date": "2026-09-23 16:00:00",
        },
        None,
        "港股",
    ),
    ("rt_hk_k", {"ts_code": "00700.HK"}, None, "港股(单独权限)"),
    ("hk_fina_indicator", {"ts_code": "00700.HK"}, None, "港股"),
    ("us_basic", {}, None, "美股"),
    ("us_daily", {"trade_date": "20260922"}, "trade_date", "美股"),
    ("us_fina_indicator", {"ts_code": "AAPL"}, None, "美股"),
    # ── 宏观 ──
    ("shibor", {"start_date": "20260901", "end_date": "20260924"}, None, "宏观"),
    ("shibor_lpr", {"start_date": "20260101", "end_date": "20260924"}, None, "宏观"),
    ("cn_gdp", {}, None, "宏观"),
    ("cn_cpi", {}, None, "宏观"),
    ("cn_ppi", {}, None, "宏观"),
    ("cn_m", {}, None, "宏观"),
    ("sf_month", {}, None, "宏观"),
    ("cn_pmi", {}, None, "宏观"),
    ("cn_schedule", {}, None, "宏观"),
    ("us_tycr", {"start_date": "20260901", "end_date": "20260924"}, None, "宏观"),
    ("wz_index", {}, None, "宏观"),
    ("gz_index", {}, None, "宏观"),
    ("fx_daily", {"trade_date": RECENT}, None, "外汇"),
    # ── 语料 ──
    (
        "news",
        {"start_date": "2026-09-23 09:00:00", "end_date": "2026-09-23 10:00:00", "src": "cls"},
        None,
        "语料(单独权限)",
    ),
    (
        "major_news",
        {"start_date": "2026-09-23 00:00:00", "end_date": "2026-09-23 23:59:59"},
        None,
        "语料(单独权限)",
    ),
    ("cctv_news", {"date": RECENT}, None, "语料(单独权限)"),
    ("anns_d", {"ann_date": RECENT}, None, "语料(单独权限)"),
    ("irm_qa_sh", {"trade_date": RECENT}, None, "语料(单独权限)"),
    ("irm_qa_sz", {"trade_date": RECENT}, None, "语料(单独权限)"),
    ("npr", {"start_date": "20260901", "end_date": "20260924"}, None, "语料(单独权限)"),
    ("research_report", {"trade_date": RECENT}, None, "语料(单独权限)"),
    ("monetary_policy", {}, None, "语料(单独权限)"),
    # ── 因子库 ──
    ("factor_list", {}, None, "因子库"),
    ("factor_value", {"ts_code": RECENT_TS, "trade_date": RECENT}, None, "因子库"),
]


def _classify(err: str) -> str:
    if "没有接口" in err or "权限" in err:
        return "无权限"
    if "频" in err or "限" in err and "次" in err:
        return "限频"
    return "错误"


def call(pro: Any, api: str, kw: dict[str, Any]) -> dict[str, Any]:
    t0 = time.time()
    try:
        df = pro.query(api, **kw)
        return {
            "ok": True,
            "rows": int(len(df)),
            "cols": list(df.columns),
            "secs": round(time.time() - t0, 2),
        }
    except Exception as e:  # noqa: BLE001
        msg = str(e).replace("\n", " ")[:120]
        return {"ok": False, "err": msg, "kind": _classify(msg), "secs": round(time.time() - t0, 2)}


def probe(no_depth: bool) -> list[dict[str, Any]]:
    import tushare as ts

    from src.core.secrets import get_secret

    ts.set_token(get_secret("tushare_token"))
    pro = ts.pro_api()
    out: list[dict[str, Any]] = []
    for i, (api, kw, date_param, group) in enumerate(CATALOG, 1):
        rec: dict[str, Any] = {"api": api, "group": group, "params": kw}
        rec["recent"] = call(pro, api, kw)
        time.sleep(SLEEP)
        rec["earliest"] = None
        if not no_depth and date_param and rec["recent"].get("ok"):
            for d in DEPTH_DATES:
                r = call(pro, api, {**kw, date_param: d})
                time.sleep(SLEEP)
                if r.get("ok") and r["rows"] > 0:
                    rec["earliest"] = {"date": d, "rows": r["rows"]}
                    break
                if not r.get("ok"):
                    rec["earliest"] = {"date": None, "err": r.get("err")}
                    break
        out.append(rec)
        print(
            f"  {i:3d}/{len(CATALOG)} {api:20s} {'OK' if rec['recent'].get('ok') else rec['recent'].get('kind')}",
            flush=True,
        )
    return out


def render(recs: list[dict[str, Any]]) -> str:
    out_lines = ["# tushare 接口能力真调矩阵 · 账号 15000 积分 · 2026-09-24\n"]
    out_lines.append(
        f"> 生成 {_dt.datetime.now().isoformat(timespec='seconds')} · 脚本 `scripts/tushare_capability_probe.py`(判据见文件头)· 样本日 {RECENT} · 深度探针日 {' / '.join(DEPTH_DATES)}。\n"
    )
    out_lines.append(
        "> 「无权限」= 本账号积分档之外的**单独权限**;「最早有数」= 五个探针日里最早返回行的那个,不是真正的起点(真正起点在它与前一个探针日之间)。\n"
    )
    ok = sum(1 for r in recs if r["recent"].get("ok"))
    noperm = [r["api"] for r in recs if r["recent"].get("kind") == "无权限"]
    other = [
        r["api"] for r in recs if not r["recent"].get("ok") and r["recent"].get("kind") != "无权限"
    ]
    out_lines.append(
        f"**汇总**:探 {len(recs)} 个接口 · 可调 {ok} · 无权限 {len(noperm)}({' / '.join(noperm)})· 其他错误 {len(other)}({' / '.join(other) or '无'})。\n"
    )
    out_lines.append(
        "| 组 | 接口 | 权限 | 最近样本行数 | 列数 | 最早有数(探针) | 前 12 列 | 备注 |"
    )
    out_lines.append("|---|---|---|---:|---:|---|---|---|")
    for r in recs:
        rc = r["recent"]
        if rc.get("ok"):
            e = r.get("earliest")
            es = (
                "—"
                if e is None
                else (
                    f"{e['date']}({e['rows']} 行)"
                    if e.get("date")
                    else f"探针报错:{(e.get('err') or '')[:40]}"
                )
            )
            out_lines.append(
                f"| {r['group']} | `{r['api']}` | ✅ | {rc['rows']} | {len(rc['cols'])} | {es} | {', '.join(rc['cols'][:12])} | {rc['secs']}s |"
            )
        else:
            out_lines.append(
                f"| {r['group']} | `{r['api']}` | ❌ {rc.get('kind')} | — | — | — | — | {rc.get('err', '')[:60]} |"
            )
    return "\n".join(out_lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--out",
        type=Path,
        default=ROOT
        / "docs"
        / "audits"
        / "evidence"
        / "2026-09-24-tushare-15000-capability-probe.md",
    )
    ap.add_argument("--no-depth", action="store_true")
    a = ap.parse_args()
    recs = probe(a.no_depth)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(render(recs), encoding="utf-8")
    a.out.with_suffix(".json").write_text(
        json.dumps(recs, ensure_ascii=False, indent=1, default=str), encoding="utf-8"
    )
    print(f"written {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
