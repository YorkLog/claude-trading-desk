"""DEC-121 · 工业级 OSINT 产业验证数据层 supplement(2026-06-07 ship ·用户钦定四 Tier)

接北极星「吃透产业链 · 发现早期机会」+ DEC-116 卡点透镜一手验证面(起因:用户自评
DEC-116「我们只从机构研报和数据角度出发」= 缺一手 OSINT 产业 scuttlebutt)。

## 三个采集面(真测 2026-06-07 · 零号铁律不凭印象)

- **Tier1 投资者互动问答 investor_qa**(per-symbol over universe · candidate_pool ∪ holdings)
  - 深市(000/001/002/003/300/301)· ak.stock_irm_cninfo · 真测 5/5 通 · JSON robust · 回答内联
  - 沪市(600/601/603/605/688/689)· 自建 sns.sseinfo type=11 爬虫(akshare wrapper 真测 4/4 空
    =`len<300 break` bug · 底层源对活跃股可取:601127=193KB 真测)· HTML robust 自建
- **Tier3 机构调研 institution_survey**(full-market-by-date · ak.stock_jgdy_detail_em)
  · 真测 267 行/日 · 替 DEC-117 真测坏掉的 tushare stk_surv

## 复用框架(红线 5 · 不造新范式 · 任务钦定(略))

偏序 upsert 走 tushare_supplement._upsert_rows(conflict_mode do_update/do_nothing · 逐行 savepoint ·
类型归一化 · 表自省 · numeric guard)· 本模块只加 akshare per-symbol 取数 + 沪市自建爬虫。

## 关键铁律

- 红线 7/8 · Python cron · 不调 Claude API(本模块 OK)· 0 新依赖(akshare/requests/bs4 已装)
- 铁律 32 · 单股 fetch fail logger.warning · 不阻塞整批 · 不推后
- 铁律 12 · 真实数据 · 0 写死 stock_code
"""

from __future__ import annotations

import contextlib
import hashlib
import math
import time
from datetime import date as date_type
from datetime import datetime
from functools import lru_cache
from typing import Any

from src.core.logging import get_logger
from src.core.time_utils import today_cn
from src.db.pool import db_session

from src.fetch.tushare_supplement import _upsert_rows
from src.scheduler.registry import scheduled_job

logger = get_logger("fetch")

# 深市代码前缀(深交所互动易 cninfo 覆盖)· 沪市前缀(上证e互动 sns.sseinfo 覆盖)
_SZSE_PREFIXES = ("000", "001", "002", "003", "300", "301")
_SSE_PREFIXES = ("600", "601", "603", "605", "688", "689")

# 沪市爬虫:单股拉几页(type=11 pageSize=100 · 近期问答验证 2 页=200 条足够 · 防失控)
_SSE_MAX_PAGES = 2
# 互动易逐股请求间隔(秒 · 防反爬 · 数十股 universe nightly 跑可接受)
_PER_STOCK_SLEEP = 0.4
# universe 安全上限(防 candidate_pool 异常膨胀致采集失控 · 北极星 targeted 非全市场)
_UNIVERSE_CAP = 450  # DEC-252:+方向图 key_stocks(~70 只)· 每码约 1.4 s ⇒ 约 10 分钟
# 连接类错误(重置 / 超时)的重试次数与退避(台账 #1120 · 2026-11-11):维护会 11-08 现查每晚 5~7 只
# (约 433 只的 1.6% · 每次不同票)是 irm.cninfo.com.cn 连接重置 / 超时,次晚重拉就好 = 瞬断形状 ⇒ 当场重试 2 次。
# 退避 1s / 3s:最坏每只多 4s × 每晚 ~7 只 ≈ 30s(整批平时 787~904s · 不碰部署等待线)。
_CONN_RETRIES = 2
_RETRY_BACKOFF_S = (1.0, 3.0)
# 熔断(评审 2026-11-11 中 3):同一平台**连续**这么多只(重试后)仍是连接错 ⇒ 判整站不可达,本批该平台余下的票不再请求、
# 逐只记「熔断跳过」(否则沪市每只 3 × 15s 超时 × ~450 只 ⇒ 22:30 的批跑成数小时)· 瞬断形状(每晚 5~7 只、散在各处)碰不到这条线
_BREAKER_TRIP = 5
# 平台 → 失败账接口名(供应商归因:深市走 akshare 封装 cninfo · 沪市是本模块自建爬虫)
_IFACE_SZSE = "akshare.stock_irm_cninfo"
_IFACE_SSE = "sse_einteraction(自建爬虫)"


def _is_conn_error(e: BaseException) -> bool:
    """连接重置 / 超时 / 断流 ⇒ 值得重试;其余(解析错 / 键错 / 4xx)重试也没用."""
    try:
        import requests

        req_types: tuple[type[BaseException], ...] = (
            requests.exceptions.ConnectionError,
            requests.exceptions.Timeout,
            requests.exceptions.ChunkedEncodingError,
        )
    except ImportError:  # pragma: no cover · requests 已装
        req_types = ()
    return isinstance(e, (ConnectionError, TimeoutError, *req_types))


def _with_conn_retry(fn: Any, what: str) -> Any:
    """跑 `fn()`;连接类错误按 `_RETRY_BACKOFF_S` 退避重试 `_CONN_RETRIES` 次,仍失败 ⇒ 抛最后一次(调用方记失败)."""
    for attempt in range(_CONN_RETRIES + 1):
        try:
            return fn()
        except Exception as e:
            if attempt >= _CONN_RETRIES or not _is_conn_error(e):
                raise
            wait = _RETRY_BACKOFF_S[min(attempt, len(_RETRY_BACKOFF_S) - 1)]
            logger.info(
                f"{what} · 连接错第 {attempt + 1} 次 · {type(e).__name__} · {wait:.0f}s 后重试"
            )
            time.sleep(wait)
    raise AssertionError("unreachable")  # pragma: no cover


# ────────────────────────────────────────────────────────────
# universe(candidate_pool active ∪ holdings active · 复用 early_footprint idiom)
# ────────────────────────────────────────────────────────────


def _universe() -> list[str]:
    """采集 universe = holdings ∪ 方向图 key_stocks(active ∪ parked)∪ candidate_pool · **按这个优先序截 cap**.

    北极星 targeted 采集(沿链/持仓/候选才需一手验证)· 非全市场 5000(2h + 反爬)。
    🔴 DEC-252(2026-09-27):原 universe 只有 candidate_pool ∪ holdings,**方向图 key_stocks 不在里面**
    ⇒ 周日产业链正研要做「一手投关验证」的恰恰是链上关键标的,而 09-27 5 只风电 / 4 只染料 180 天全空
    (现查 key_stocks 125 只里 68 只不在旧 universe)。且旧截断是 `sorted(codes)[:cap]` = 按代码字母序砍,
    超 cap 时砍掉的永远是 6xxxxx / 688 段 —— 与重要性无关。现按「持仓 > 方向图 > 候选池」优先序截。
    """
    sqls = (
        "SELECT code FROM holdings WHERE closed_at IS NULL",
        "SELECT DISTINCT k->>'code' AS code FROM active_directions a, "
        "jsonb_array_elements(a.key_stocks) k WHERE a.status IN ('active', 'parked')",
        "SELECT code FROM candidate_pool WHERE removed_at IS NULL",
    )
    seen: dict[str, None] = {}
    with db_session() as conn:
        for sql in sqls:
            for r in conn.execute(sql).fetchall():
                c = str(r["code"] or "").strip()
                if len(c) == 6 and c.isdigit():
                    seen.setdefault(c, None)
    return list(seen)[:_UNIVERSE_CAP]


# ────────────────────────────────────────────────────────────
# 时间解析(深市 ISO / 沪市中文)· numpy NaN → None
# ────────────────────────────────────────────────────────────


def _na(v: Any) -> Any:
    """NaN / 'nan' / 空串 → None(akshare 返 numpy NaN / 字符串 'nan')"""
    if v is None:
        return None
    if isinstance(v, float) and math.isnan(v):
        return None
    s = str(v).strip()
    if s == "" or s.lower() in ("nan", "none", "null", "--"):
        return None
    return v


def _parse_iso_dt(s: Any) -> datetime | None:
    """'2026-06-04 14:02:24' / '2026-06-04' → datetime(深市 cninfo)"""
    s = _na(s)
    if s is None:
        return None
    txt = str(s).strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        with contextlib.suppress(ValueError):
            return datetime.strptime(txt, fmt)
    return None


def _parse_cn_dt(s: Any) -> datetime | None:
    """'2026年06月03日 11:30' / '2026年06月03日' → datetime(沪市 sns)"""
    s = _na(s)
    if s is None:
        return None
    txt = str(s).strip().replace("年", "-").replace("月", "-").replace("日", "")
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        with contextlib.suppress(ValueError):
            return datetime.strptime(txt.strip(), fmt)
    return None


# ────────────────────────────────────────────────────────────
# Tier1-A · 深市互动易(ak.stock_irm_cninfo · JSON robust)
# ────────────────────────────────────────────────────────────


def fetch_szse_irm(code: str) -> list[dict[str, Any]]:
    """深市互动易单股 → investor_qa 行(platform=szse_irm)· 回答内联(NaN=未回答)。"""
    import akshare as ak

    try:
        df = _with_conn_retry(lambda: ak.stock_irm_cninfo(symbol=code), f"szse_irm {code}")
    except KeyError as e:
        # 该票互动易零条问答 ⇒ akshare 拿空表按中文列名取列抛 KeyError(11-05 真调:301632 / 003008
        # 抛、000001 正常 15 行)· 是「没有记录」不是取数失败 —— 此前每晚记 5~7 条 fail(10-28 起)
        if "None of [Index" in str(e):
            return []
        raise
    if df is None or not len(df):
        return []
    rows: list[dict[str, Any]] = []
    for rec in df.to_dict("records"):
        qid = _na(rec.get("问题编号"))
        if qid is None:
            continue  # 无稳定 id → 跳过(防 NULL PK)
        rows.append(
            {
                "code": code,
                "platform": "szse_irm",
                "qa_id": str(qid),
                "stock_name": _na(rec.get("公司简称")),
                "industry": _na(rec.get("行业")),
                "question": _na(rec.get("问题")),
                "answer": _na(rec.get("回答内容")),
                "asker": _na(rec.get("提问者")),
                "answerer": _na(rec.get("回答者")),
                "source": _na(rec.get("来源")),
                "question_time": _parse_iso_dt(rec.get("提问时间")),
                "answer_time": _parse_iso_dt(rec.get("更新时间")),
            }
        )
    return [r for r in rows if r.get("question")]


# ────────────────────────────────────────────────────────────
# Tier1-B · 沪市上证e互动(自建 sns.sseinfo type=11 爬虫 · akshare wrapper len<300 bug 治本)
# ⚠️ DEC-121 真测(2026-06-07)· akshare stock_sns_sseinfo 4/4 股返空(首页短 break)· 底层源
#    对活跃股可取(601127 type=11=193KB)· 自建 robust 爬虫:修 break 逻辑 + 限页 + 防御解析。
# ────────────────────────────────────────────────────────────

_SSE_FEED_URL = "https://sns.sseinfo.com/ajax/userfeeds.do"
_SSE_ALLCO_URL = "https://sns.sseinfo.com/allcompany.do"
_SSE_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
    "Referer": "https://sns.sseinfo.com/",
}


@lru_cache(maxsize=1)
def _sse_uid_map() -> dict[str, str]:
    """上证e互动 代码→uid 映射(allcompany.do 翻页爬 · lru_cache 每进程一次).

    ⚠️ 有意复制 akshare _fetch_stock_uid 逻辑(隔离防 akshare 私有 API 变更误伤本模块 ·
    coding-style 隔离生产关键路径)· 修(DEC-121 review):加 headers + 状态码检查(403/429
    反爬不静默全空)+ 自适应翻页(空页 break · 不 hardcode 72 防新股增页)+ 单页容错。
    ⚠️ lru_cache 进程级 → EOD job 起始 reset_sse_uid_cache() 重建(防长跑进程新股 uid 漏)。
    """
    import requests
    from bs4 import BeautifulSoup

    code_uid: dict[str, str] = {}
    data = {"code": "0", "order": "2", "areaId": "0", "page": "1"}
    for page in range(1, 201):  # 自适应安全上限(真测~72页 · 空页提前 break · 防失控)
        data["page"] = str(page)
        try:
            r = requests.post(_SSE_ALLCO_URL, data=data, headers=_SSE_HEADERS, timeout=15)
            if r.status_code != 200:
                # 403/429 = 反爬触发 · error 不静默(否则 code_uid 空 → 沪市全静默返 [] 误导)
                logger.error(f"sse uid map · page {page} status={r.status_code}(疑反爬)· 停止翻页")
                break
            content = r.json().get("content", "")
        except Exception as e:  # noqa: BLE001 · 单页 transient 失败不毁整图 · 续下一页
            logger.warning(f"sse uid map · page {page} fail · {type(e).__name__}: {e!s:.80}")
            continue
        soup = BeautifulSoup(content, features="lxml")
        tags = soup.find_all(name="a", attrs={"rel": "tag"})
        if not tags:
            break  # 空页 = 列表到底(自适应 · 不 hardcode 72)
        for item in tags:
            img = item.find("img")
            if not img or not img.get("src"):
                continue
            code = str(img["src"]).split("?")[0].split("/")[-1].split(".")[0]
            uid = item.get("uid")
            if code and uid:
                code_uid[code] = str(uid)
    return code_uid


def reset_sse_uid_cache() -> None:
    """清 uid map cache(测试 + EOD job 起始 nightly 重建 · DEC-121 review HIGH-3)"""
    _sse_uid_map.cache_clear()


def _sse_qa_id(question_time: datetime | None, question: str) -> str:
    """沪市无稳定 id → sha1(question_time + question[:100])[:16](确定性 · 同问重拉幂等)"""
    seed = f"{question_time.isoformat() if question_time else ''}|{(question or '')[:100]}"
    return hashlib.sha1(seed.encode("utf-8")).hexdigest()[:16]  # noqa: S324 · 非密码学 · 仅去重 id


def fetch_sse_einteraction(code: str, max_pages: int = _SSE_MAX_PAGES) -> list[dict[str, Any]]:
    """沪市上证e互动单股 → investor_qa 行(platform=sse_einteraction)· type=11 问答.

    自建爬虫(akshare wrapper 真测坏)· feed_txt 偶问奇答 · feed_from 时间/来源 · 防御 zip。
    """
    import requests
    from bs4 import BeautifulSoup

    uid = _sse_uid_map().get(code)
    if not uid:
        return []
    rows: list[dict[str, Any]] = []
    for page in range(1, max_pages + 1):
        params = {
            "typeCode": "company",
            "type": "11",
            "pageSize": "100",
            "uid": uid,
            "page": str(page),
        }
        try:
            r = _with_conn_retry(
                lambda p=params: requests.post(
                    _SSE_FEED_URL, params=p, headers=_SSE_HEADERS, timeout=15
                ),
                f"sse {code} p{page}",
            )
        except Exception as e:
            # 第 1 页就失败 ⇒ 抛给整批记失败(此前吞掉返 [] = 长得像「这票没有问答」· #1120);
            # 后续页失败 ⇒ 停止翻页、已取页保留
            if page == 1:
                raise
            logger.warning(f"sse {code} · page {page} fail · {type(e).__name__}: {e!s:.80}")
            break
        # 治 akshare bug:仅当无 feed 内容才停(非裸 len<300 · 但短响应=近期无回复 → 停)
        if len(r.text) < 300:
            break
        soup = BeautifulSoup(r.text, features="lxml")
        txt = [i.get_text().strip() for i in soup.find_all("div", class_="m_feed_txt")]
        frm = [i.get_text().strip() for i in soup.find_all("div", class_="m_feed_from")]
        if not txt:
            break
        # 偶数=问 / 奇数=答(akshare 验证范式)· 防御:按对遍历 · 越界跳过
        n_pairs = len(txt) // 2
        for i in range(n_pairs):
            q_raw = txt[2 * i]
            a_raw = txt[2 * i + 1] if (2 * i + 1) < len(txt) else None
            # 问文格式 ':赛力斯(601127)请问...' → 去 'name(code)' 前缀(取 ')' 后)
            question = q_raw.split(")", 1)[1].strip() if ")" in q_raw else q_raw.strip(": ")
            stock_name = q_raw.split("(", 1)[0].strip(": ") if "(" in q_raw else None
            # 时间:feed_from 偶问奇答 · 首行=日期(其余行=来源)
            q_from = frm[2 * i].split("\n") if (2 * i) < len(frm) else []
            a_from = frm[2 * i + 1].split("\n") if (2 * i + 1) < len(frm) else []
            q_time = _parse_cn_dt(q_from[0]) if q_from else None
            a_time = _parse_cn_dt(a_from[0]) if a_from else None
            source = q_from[-1].strip() if len(q_from) >= 2 else None
            if not question:
                continue
            rows.append(
                {
                    "code": code,
                    "platform": "sse_einteraction",
                    "qa_id": _sse_qa_id(q_time, question),
                    "stock_name": stock_name,
                    "industry": None,
                    "question": question,
                    "answer": a_raw or None,
                    "asker": None,
                    "answerer": None,
                    "source": source,
                    "question_time": q_time,
                    "answer_time": a_time,
                }
            )
    return rows


# ────────────────────────────────────────────────────────────
# Tier1 投资者互动 supplement(per-symbol over universe · 深沪分流)
# ────────────────────────────────────────────────────────────


def supplement_investor_qa(
    universe: list[str] | None = None,
) -> dict[str, Any]:
    """采集 universe 投资者互动问答 → investor_qa(深沪分流 · 偏序 do_update)。

    回答晚于提问到达 → do_update 重拉时已答问题补 answer + answer_time。
    Returns: {"szse_stocks","sse_stocks","upserted","failures","failed_codes"}

    🔴 失败归因(台账 #1120 · 2026-11-11):`failures` = 逐只失败明细
    `[{"interface", "code", "status": "fail", "error": "异常类型: 信息"}]`(接口名按平台 ⇒ 失败账按「供应商 × 接口」
    聚合、深市归 akshare;连接错已当场重试过 `_CONN_RETRIES` 次)· `failed_codes` = `{code: "异常类型: 信息"}` 给人读。
    此前只回 `failures: len(...)` ⇒ 票与原因丢了,失败账只能记「未归因 fail 计数」(#1107 / #1112)。
    """
    codes = universe if universe is not None else _universe()
    szse_rows: list[dict[str, Any]] = []
    sse_rows: list[dict[str, Any]] = []
    failures: list[dict[str, str]] = []
    # 熔断:平台 → 连续连接错只数 / 已熔断的平台(见 `_BREAKER_TRIP`)
    streak: dict[str, int] = {}
    tripped: dict[str, str] = {}

    for code in codes:
        if code.startswith(_SZSE_PREFIXES):
            iface, fetch = _IFACE_SZSE, fetch_szse_irm
            sink = szse_rows
        elif code.startswith(_SSE_PREFIXES):
            iface, fetch = _IFACE_SSE, fetch_sse_einteraction
            sink = sse_rows
        else:
            continue  # 北交所/其他 · 互动易不覆盖 · 跳过
        if iface in tripped:
            failures.append(
                {"interface": iface, "code": code, "status": "fail", "error": tripped[iface]}
            )
            continue
        try:
            sink.extend(fetch(code))
            streak[iface] = 0
        except Exception as e:  # noqa: BLE001 · 铁律32 单股失败不阻塞整批
            reason = f"{type(e).__name__}: {e!s:.160}"
            failures.append({"interface": iface, "code": code, "status": "fail", "error": reason})
            logger.warning(f"investor_qa {code} fail · {reason:.120}")
            streak[iface] = streak.get(iface, 0) + 1 if _is_conn_error(e) else 0
            if streak[iface] >= _BREAKER_TRIP:
                tripped[iface] = (
                    f"熔断跳过:{iface} 连续 {_BREAKER_TRIP} 只连接错(末次 {reason:.80})⇒ 判整站不可达,本批余下不再请求"
                )
                logger.warning(f"investor_qa · {tripped[iface]}")
        time.sleep(_PER_STOCK_SLEEP)

    # 偏序 do_update(深市 vendor=akshare · 沪市 vendor=sse_crawl · provenance 诚实)
    up_szse = _upsert_rows("investor_qa", szse_rows, "akshare", conflict_mode="do_update")
    up_sse = _upsert_rows("investor_qa", sse_rows, "sse_crawl", conflict_mode="do_update")
    n_szse = sum(1 for c in codes if c.startswith(_SZSE_PREFIXES))
    n_sse = sum(1 for c in codes if c.startswith(_SSE_PREFIXES))
    result = {
        "table": "investor_qa",
        "szse_stocks": n_szse,
        "sse_stocks": n_sse,
        "szse_qa": len(szse_rows),
        "sse_qa": len(sse_rows),
        "upserted": up_szse + up_sse,
        "failures": failures,
        "failed_codes": {f["code"]: f["error"] for f in failures},
        "breaker_tripped": sorted(tripped),
    }
    logger.info(f"investor_qa supplement · {result}")
    return result


# ────────────────────────────────────────────────────────────
# Tier3 机构调研 supplement(full-market-by-date · ak.stock_jgdy_detail_em)
# ────────────────────────────────────────────────────────────


def fetch_institution_survey(query_date: date_type) -> list[dict[str, Any]]:
    """单日全市场机构调研 → institution_survey 行(13 列映射)。"""
    import akshare as ak

    df = ak.stock_jgdy_detail_em(date=query_date.strftime("%Y%m%d"))
    if df is None or not len(df):
        return []
    rows: list[dict[str, Any]] = []
    for rec in df.to_dict("records"):
        code = _na(rec.get("代码"))
        sdate = _parse_iso_dt(rec.get("调研日期"))
        org = _na(rec.get("调研机构"))
        if code is None or sdate is None or org is None:
            continue  # PK 缺失 → 跳过
        adate = _parse_iso_dt(rec.get("公告日期"))
        rows.append(
            {
                "code": str(code),
                "survey_date": sdate.date(),
                "org_name": str(org),
                "stock_name": _na(rec.get("名称")),
                "org_type": _na(rec.get("机构类型")),
                "surveyors": _na(rec.get("调研人员")),
                "reception_way": _na(rec.get("接待方式")),
                "reception_staff": _na(rec.get("接待人员")),
                "reception_place": _na(rec.get("接待地点")),
                "announce_date": adate.date() if adate else None,
            }
        )
    return rows


#: 东财 datacenter 机构调研明细(与 akshare `stock_jgdy_detail_em` 同一接口 · 改按**公告日期**过滤)
_JGDY_URL = "https://datacenter-web.eastmoney.com/api/data/v1/get"
#: 每页行数:东财对 > 50 一律回 code 9701「服务器繁忙」、result=None(2026-10-08 实测 100 / 200 / 300 / 500 全拒)——
#: akshare 翻页遇到这一页就 `None["data"]` TypeError、整次调用丢光,即 09-25 ~ 09-30 大面积缺行的近因之一
_JGDY_PAGE_SIZE = 50
_JGDY_COLUMNS = (
    "SECUCODE,SECURITY_CODE,SECURITY_NAME_ABBR,NOTICE_DATE,RECEIVE_START_DATE,"
    "RECEIVE_OBJECT,RECEIVE_PLACE,RECEIVE_WAY_EXPLAIN,INVESTIGATORS,RECEPTIONIST,ORG_TYPE"
)


#: 深翻页上限(2026-10-08 实测约第 52 页起一律 9701)· 留两页余量:首页报的总页数超过它 ⇒ 不翻、交调用方切代码段
JGDY_MAX_PAGES = 50
#: 单日超上限时的首轮代码段(深 / 创 / 沪主板 / 科创 + 北交所)· 10-29 实测 1,963 / 2,257 / 345 / 930 行,合计 = 全天 5,495
JGDY_CODE_BUCKETS: tuple[tuple[str, str | None], ...] = (
    ("000000", "300000"),
    ("300000", "600000"),
    ("600000", "688000"),
    ("688000", None),
)


class JgdyTooDeepError(RuntimeError):
    """首页报的总页数超过 `JGDY_MAX_PAGES` ⇒ 这一段翻不完(接口深翻页上限),调用方切小代码段再取."""

    def __init__(self, pages: int) -> None:
        super().__init__(f"jgdy 共 {pages} 页 > 深翻页上限 {JGDY_MAX_PAGES}")
        self.pages = pages


def fetch_institution_survey_by_notice(
    start: date_type,
    end: date_type | None = None,
    *,
    max_retries: int = 4,
    pause_s: float = 0.3,
    empty_ok: bool = False,
    code_range: tuple[str, str | None] | None = None,
    max_pages: int | None = None,
) -> list[dict[str, Any]]:
    """公告日期 ∈ [start, end] 的全市场机构调研 → institution_survey 行(与 `fetch_institution_survey` 同 10 列映射).

    为什么按**公告日期**(2026-10-08 · `#842`):akshare 接口按**调研日期** > date 过滤,而投资者关系记录常在调研后
    5~11 天才披露(688028:9/7~11 的调研 9/18 披露、9/22~23 的 9/28 披露)⇒ 「T-1..T-4 按调研日期」的窗口
    结构上抓不到晚披露;10-08 实测公告日 ≥09-25 源有 2,583 行而库里同窗约 350 行。
    逐页取 · 某页无结果(9701)退避重试;重试用尽抛 RuntimeError。
    ⚠️ **深翻页上限**(2026-10-08 实测两次):约第 52 页(≈2,550 行)起一律回 9701 —— 不是偶发限频,是接口上限
    ⇒ 调用方按**单个公告日**取(一日最多七百来行 ≈ 15 页),别拿长窗口一次翻(akshare 版窗口一长就整次失败也是它)。
    """
    import time

    import requests

    flt = f"(IS_SOURCE=\"1\")(NOTICE_DATE>='{start.isoformat()}')"
    if end is not None:
        flt += f"(NOTICE_DATE<='{end.isoformat()}')"
    if code_range is not None:
        # 代码段 [lo, hi)(6 位码字典序 = 数值序 · hi=None 不设上界)· 2026-10-30 真调核过与全天合计相等
        lo, hi = code_range
        flt += f'(SECURITY_CODE>="{lo}")' + (f'(SECURITY_CODE<"{hi}")' if hi else "")
    params = {
        "sortColumns": "NOTICE_DATE,RECEIVE_START_DATE,SECURITY_CODE,NUMBERNEW",
        "sortTypes": "-1,-1,1,-1",
        "pageSize": str(_JGDY_PAGE_SIZE),
        "reportName": "RPT_ORG_SURVEY",
        "columns": _JGDY_COLUMNS,
        "source": "WEB",
        "client": "WEB",
        "filter": flt,
    }
    recs: list[dict[str, Any]] = []

    def _page(n: int) -> dict[str, Any]:
        last: dict[str, Any] = {}
        for attempt in range(max_retries):
            try:
                last = requests.get(
                    _JGDY_URL, params={**params, "pageNumber": str(n)}, timeout=20
                ).json()
            except Exception as e:  # noqa: BLE001 · 网络抖动同样退避重试
                last = {"message": f"{type(e).__name__}: {e!s:.80}"}
            res = last.get("result") if isinstance(last, dict) else None
            if isinstance(res, dict) and res.get("data") is not None:
                return res
            # 🔴 2026-10-08:9201「返回数据为空」在非交易日是真空(交易所不发公告)—— 调用方声明 `empty_ok` 时
            #    直接记 0 行;原先当失败重试 4 次 ⇒ 国庆后首日 10-02~07 六天各报一次 fail、白耗约 2 分钟,
            #    每个周一的窗口也带着周六周日两条假失败。交易日仍按原样重试 / 失败(那才是该叫的异常)。
            if empty_ok and n == 1 and str(last.get("code")) == "9201":
                return {"data": [], "pages": 0}
            time.sleep(min(8.0, 1.5 * 2**attempt))
        raise RuntimeError(
            f"jgdy 第 {n} 页连续 {max_retries} 次无结果(code {last.get('code')} · {last.get('message')})"
            f" · 已取 {len(recs)} 行"
        )

    first = _page(1)
    if max_pages is not None and int(first.get("pages") or 1) > max_pages:
        raise JgdyTooDeepError(int(first.get("pages") or 0))
    recs.extend(first.get("data") or [])
    for n in range(2, int(first.get("pages") or 1) + 1):
        time.sleep(pause_s)
        recs.extend(_page(n).get("data") or [])
    rows: list[dict[str, Any]] = []
    for rec in recs:
        code = _na(rec.get("SECURITY_CODE"))
        sdate = _parse_iso_dt(rec.get("RECEIVE_START_DATE"))
        org = _na(rec.get("RECEIVE_OBJECT"))
        if code is None or sdate is None or org is None:
            continue  # PK 缺失 → 跳过(与 akshare 版同规)
        adate = _parse_iso_dt(rec.get("NOTICE_DATE"))
        rows.append(
            {
                "code": str(code),
                "survey_date": sdate.date(),
                "org_name": str(org),
                "stock_name": _na(rec.get("SECURITY_NAME_ABBR")),
                "org_type": _na(rec.get("ORG_TYPE")),
                "surveyors": _na(rec.get("INVESTIGATORS")),
                "reception_way": _na(rec.get("RECEIVE_WAY_EXPLAIN")),
                "reception_staff": _na(rec.get("RECEPTIONIST")),
                "reception_place": _na(rec.get("RECEIVE_PLACE")),
                "announce_date": adate.date() if adate else None,
            }
        )
    return rows


def _split_range(lo: str, hi: str | None) -> list[tuple[str, str | None]]:
    """代码段对半切(纯函数):[lo, hi) → [lo, mid) + [mid, hi);hi=None 按 1000000 算 · 切不动(相邻码)⇒ 原段."""
    a, b = int(lo), int(hi) if hi else 1_000_000
    if b - a < 2:
        return [(lo, hi)]
    mid = f"{(a + b) // 2:06d}"
    return [(lo, mid), (mid, hi)]


def fetch_institution_survey_day(
    d: date_type, *, empty_ok: bool = False, max_depth: int = 14
) -> tuple[list[dict[str, Any]], list[str]]:
    """单个公告日全市场机构调研 → (行, 缺口)· 超深翻页上限自动切代码段,某一段失败只丢那一段(2026-10-30).

    为什么(10-29 实测):三季报披露高峰一天 5,495 行 = 110 页,原「单日一次翻完」越过 ≈52 页上限 ⇒ 整天 RuntimeError、
    一行不入(期望集合 08:50 报「institution_survey 行类归零」)。先整天取;首页总页数 > `JGDY_MAX_PAGES` ⇒ 按
    `JGDY_CODE_BUCKETS` 四段取,哪段仍超就对半切(深度 ≤ max_depth)。缺口 = 没取到的段 + 原因(空列表 = 全取到)。
    🔴 深度 14 不是 6(独立评审 2026-10-30):代码是扎堆分布的 —— 创业板只在 300001~301999,对半切 6 层后叶子仍有
    约 4,700 宽、照样包住整个创业板 ⇒ 创业板一段越线就整段丢(模拟 2,600 行丢 2,600)。多切的每一层只多一次
    首页请求(超限即停 · 空段立返)。首轮四段 `empty_ok` 按交易日(交易日的假 9201 照旧重试后报缺口),
    对半切出来的子段才允许真空(302000~600000 这类本来就没有票的段)。
    """
    rows: list[dict[str, Any]] = []
    gaps: list[str] = []
    try:
        return fetch_institution_survey_by_notice(
            d, d, empty_ok=empty_ok, max_pages=JGDY_MAX_PAGES
        ), []
    except JgdyTooDeepError:
        todo: list[tuple[tuple[str, str | None], int]] = [(b, 1) for b in JGDY_CODE_BUCKETS]
    while todo:
        (lo, hi), depth = todo.pop(0)
        try:
            rows.extend(
                fetch_institution_survey_by_notice(
                    d,
                    d,
                    empty_ok=empty_ok if depth == 1 else True,
                    code_range=(lo, hi),
                    max_pages=JGDY_MAX_PAGES,
                )
            )
        except JgdyTooDeepError as e:
            parts = _split_range(lo, hi)
            if depth >= max_depth or len(parts) == 1:
                gaps.append(f"{lo}~{hi or '∞'}: 切到第 {depth} 层仍 {e.pages} 页")
                continue
            todo[:0] = [(x, depth + 1) for x in parts]
        except Exception as e:  # noqa: BLE001 · 一段失败只丢这一段(铁律 32 · 部分入库好过整天 0 行)
            gaps.append(f"{lo}~{hi or '∞'}: {type(e).__name__}: {e!s:.80}")
    return rows, gaps


def _non_trading_day(d: date_type) -> bool:
    """该日确定不是交易日 ⇒ True(日历读不出 ⇒ False = 按交易日对待 · 宁多报)"""
    try:
        from src.calendar import is_trading_day, load_calendar_into_memory

        try:
            return not is_trading_day(d)
        except Exception:  # noqa: BLE001 · 本进程未加载该年份 ⇒ 现加载
            load_calendar_into_memory([d.year])
            return not is_trading_day(d)
    except Exception:  # noqa: BLE001
        return False


def supplement_institution_survey(
    target_date: date_type | None = None, lookback_days: int = 7
) -> dict[str, Any]:
    """按**公告日期**逐日回看 `lookback_days` 天(含当天)的全市场机构调研 → institution_survey(do_nothing 幂等累积).

    🔴 2026-10-08 改(`#842`):原「T-1..T-4 · 按调研日期逐日调 akshare」有两个结构缺口 ——
    ① akshare 按调研日期 > date 过滤,晚披露(调研后 5~11 天才出投关记录很常见)永远落在窗外;
    ② 每次调用都从 date 翻到最新,窗口稍长就越过接口深翻页上限(≈第 52 页 · 9701)整次 TypeError 丢光。
    实测 09-25 / 09-28 / 09-29 / 09-30 四个交易日只入 4 / 79 / 156 / 107 行(平常 400~700 行 / 日)。
    现在每个公告日单独取(单日 ≈15 页 · 在上限内);单日失败记 per_day=-1、不拖累其它日(铁律32)。
    🔴 2026-10-30:披露高峰单日也会超上限(10-29 5,495 行 = 110 页 ⇒ 整天 0 行)⇒ 单日走 `fetch_institution_survey_day`
    (超限按代码段切 · 某段失败只丢那段 · 缺口进 errors 不记 -1)。
    DEC-122 批5-4 的用意(补晚披露)不变,只是窗口换到了对的字段上。
    """
    from datetime import timedelta

    if target_date is None:
        # TZ3-2(2026-07-19):default 北京口径(手动晚间补数窗防跨日 · DEC-047)
        target_date = today_cn()
    start = target_date - timedelta(days=lookback_days)
    all_rows: list[dict[str, Any]] = []
    per_day: dict[str, int] = {}
    errors: dict[str, str] = {}
    d = start
    while d <= target_date:
        try:
            rows, gaps = fetch_institution_survey_day(d, empty_ok=_non_trading_day(d))
            all_rows.extend(rows)
            # 部分段没取到:行照入、记实际行数,缺口进回执;一行都没取到又有缺口 = 整天没取到 ⇒ 记 -1(不是「那天真没有」)
            per_day[d.isoformat()] = -1 if (gaps and not rows) else len(rows)
            if gaps:
                errors[d.isoformat()] = (
                    "代码段全缺 · " if not rows else "部分代码段缺 · "
                ) + " ‖ ".join(gaps)
                logger.warning(f"institution_survey 公告日 {d} 部分缺 · {errors[d.isoformat()]}")
        except Exception as e:  # noqa: BLE001 · 铁律32 单日失败不阻塞,但回执留痕
            per_day[d.isoformat()] = -1
            errors[d.isoformat()] = f"{type(e).__name__}: {e!s:.120}"
            logger.warning(f"institution_survey 公告日 {d} fail · {errors[d.isoformat()]}")
        d += timedelta(days=1)
    upserted = _upsert_rows("institution_survey", all_rows, "akshare", conflict_mode="do_nothing")
    result: dict[str, Any] = {
        "table": "institution_survey",
        "window_notice_date": [start.isoformat(), target_date.isoformat()],
        "fetched_rows": len(all_rows),
        "upserted": upserted,
        "per_day": per_day,
    }
    if errors:
        result["errors"] = errors
    logger.info(f"institution_survey supplement · {result}")
    return result


# ────────────────────────────────────────────────────────────
# Scheduled jobs(EOD · Python cron · 红线 7/8)
# ────────────────────────────────────────────────────────────


@scheduled_job(
    trigger="cron",
    operation="osint_investor_qa_eod",
    trading_day_only=True,
    hour=22,
    minute=30,
    day_of_week="mon-fri",
)
def job_osint_investor_qa_eod() -> dict[str, Any]:
    """每日 22:30 mon-fri · 互动易/上证e互动采集(读方 = 22:50 增量包段2 · 原 r1 19:30 已退役 · 北极星 targeted)"""
    reset_sse_uid_cache()  # DEC-121 review HIGH-3 · nightly 重建沪市 uid map(防长跑进程新股漏)
    return supplement_investor_qa()


@scheduled_job(
    trigger="cron",
    operation="osint_institution_survey_eod",
    trading_day_only=True,
    hour=18,
    minute=30,
    day_of_week="mon-fri",
)
def job_osint_institution_survey_eod() -> dict[str, Any]:
    """每日 18:30 mon-fri · 机构调研全市场采集(晚披露窗口补漏 · 替坏掉的 tushare stk_surv)"""
    return supplement_institution_survey()


__all__ = [
    "fetch_institution_survey",
    "fetch_institution_survey_by_notice",
    "fetch_sse_einteraction",
    "fetch_szse_irm",
    "job_osint_institution_survey_eod",
    "job_osint_investor_qa_eod",
    "reset_sse_uid_cache",
    "supplement_institution_survey",
    "supplement_investor_qa",
]
