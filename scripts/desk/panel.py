#!/usr/bin/env python
"""本地作战面板(DEC-283 D6-1 · 第二档 S3 · 0-LLM · 只读 · 不推飞书)· Streamlit 入口.

一块屏常开、自动刷新(交易时段 5 秒 · 其余 60 秒),内容 = MCP `query_battle_plan` 同一份快照 + 只读补充。
2026-11-12 版式重做(设计稿「五 · 本地作战面板」· 一句话状态条 → 现在要看的 → 线 → 票 → 账本 → 明细):

1. 顶条一行七格:环境档(夜 → 有效)· 顺势账预算 / 已用 / 还能装 · 当日盈亏对停手线 · 市场亏钱闸(只管顺势账)· 持仓只数上限 ·
   组合热度 · 数据新鲜度(灯 · 「明细」点开);
2. 现在要看的(不折叠):到价待判(倒计时 · 腿的类别 · 没裁会怎样)· 刚发生的机器代卖 · 暂不卖几点再交 · 到点没答的主动出手时点 ·
   刚成立的登记条件 · 告警;
3. 今天的叫醒(不折叠):B2 新三种(盘中硬催化 · 不创新低 / 止跌 · 观察腿到价 + 形态)· 登记条件成立 · 主动出手 · 恐慌格 · 持仓的事;
4. 今天的打法表一栏(不折叠 · 派工单 F2-2):打法表当前版 · 登记的条件 · 主动出手答了什么(用哪一档)· 用户提示 · 哨兵落对象 ·
   「这个数取错了」;
5. 线 → 票(不折叠 · DEC-341):两张榜(强度 · 容量)上的对象 ∪ 持仓所在对象,一对象一框(读数 · 状态 机器初判 ‖ 模型裁定),
   框内是核心池与成员表最新一拍的成员(角色 · 可买性 · 三个距离 · 形态 · 股数上限与生效止损 · 归属 机器 ‖ 模型);被拦的另列 · 跷跷板对;
6. 持仓 · 7. 指令账;8. 明细(折叠):原因词线成员表 · 盘中事件 · 竞价全景 · 持仓剧本原文 · 夜里底图 · 到价全账 · 环境档与底线八张卡。
顶条下面一行 = 市场卡(对象卡 `kind='market'` 此刻版);「线 → 票」每条线、每只票另印执行官最新结论(他最后一次怎么说、几点)。

数据层 = `src/desk_panel/`(纯函数 + 只读取数 ·「线 → 票」推导在 `lines.py`,与作战台终稿网页 B 块共用),本文件只摆放。
表格是固定列宽的 HTML(`view.html_table`)⇒ 5 秒刷新不跳;折叠块带 key ⇒ 刷新不会把点开的块收回去。

启动(三选一 · 端口固定 8765 · 监听全部网卡 · 局域网能否连由 Windows 防火墙规则管 · 见 `src/desk_panel/health.py`):
    uv run python scripts/desk/panel.py                                   # 自举成 streamlit run(带固定参数)
    powershell -File scripts/desk/start_panel.ps1                         # 同上(前台)
    pm2 start scripts/desk/panel.ecosystem.config.js && pm2 save          # 常驻(pm2 app china-invest-desk-panel)
浏览器开 http://127.0.0.1:8765 · 回看某天 http://127.0.0.1:8765/?day=2026-11-09(读数截到那天 14:57)·
存活探针 `uv run python scripts/desk/panel_health.py` ·
不起网页、把一屏按文本印出来(自测 / 回执摘录):`uv run python scripts/desk/panel.py --once [--day YYYY-MM-DD]`(同一份取数 · 只读)。

🔴 只读:本文件在建任何 PG 连接之前把 `PGOPTIONS=-c default_transaction_read_only=on` 写进进程环境
⇒ 本进程每条连接在服务端都是只读事务;取数前再核一次(`src/desk_panel/load.py::assert_read_only`),不是只读整页报错。

⚠️ DEC-283 钦定(2026-10-11)· 详见 docs/decisions/DEC-283-shortterm-desk-night-strategy-intraday-executor-2026-10-11.md D6-1 / §4 S3
"""

from __future__ import annotations

import html
import os
import sys
from collections.abc import Callable
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

# 🔴 只读保证 ①:必须在 import 任何会建连接池的模块之前(libpq 建连接时读 PGOPTIONS)
_RO = "default_transaction_read_only=on"
if _RO not in os.environ.get("PGOPTIONS", ""):
    os.environ["PGOPTIONS"] = (os.environ.get("PGOPTIONS", "") + f" -c {_RO}").strip()
#: 面板进程的连接池上限:每个浏览器会话一次刷新 = 外层一条(快照 + 补充读数都在这条上)+ 快照里 `account_equity`
#: 依次自开的一条 ⇒ 最多同时两条;三个浏览器同时刷新 = 6 条 ⇒ 8 留余量。🔴 2026-11-12 评审:原 3 条 + 实仓读数嵌套开会话
#: ⇒ 三个浏览器同时刷新就 `pool exhausted`(补充读数已改在外层连接上读 · 这里再把上限托到 8)。
#: pm2 条目(仓库根 ecosystem.config.js · panel.ecosystem.config.js)里写的 3 会被这里抬到 8(取大不取小)。
PANEL_POOL_MAX = 8
os.environ.setdefault("CHINA_INVEST_POOL_MIN", "1")
try:
    _pool_max = int(os.environ.get("CHINA_INVEST_POOL_MAX") or 0)
except ValueError:
    _pool_max = 0
os.environ["CHINA_INVEST_POOL_MAX"] = str(max(_pool_max, PANEL_POOL_MAX))

from src.desk_panel.health import PANEL_BIND_HOST, PANEL_PORT  # noqa: E402

#: 自举 `streamlit run` 时的固定参数(不收集使用统计 · 不监视文件 · 只绑回环)
STREAMLIT_FLAGS: tuple[str, ...] = (
    f"--server.port={PANEL_PORT}",
    f"--server.address={PANEL_BIND_HOST}",
    "--server.headless=true",
    "--server.fileWatcherType=none",
    "--server.runOnSave=false",
    "--browser.gatherUsageStats=false",
    "--client.toolbarMode=minimal",
)

#: 各表列宽(%)· 固定 ⇒ 5 秒刷新不跳
W_PENDING = (26, 14, 20, 14, 26)
W_AUTO_SELL = (10, 14, 30, 20, 26)
W_REHAND = (16, 30, 12, 42)
W_WITHDREW = (14, 40, 14, 10, 22)
W_POSITIONS = (8, 5, 5, 8, 5, 6, 7, 11, 8, 6, 9, 9, 7, 6)
#: 「今天的叫醒」常驻几条(新的在上)· 更早的进折叠(#1417 ③ · 不删)
WAKE_FIRST_N = 30
W_DIRECTIVES = (5, 8, 8, 7, 5, 8, 9, 9, 10, 18, 5, 8)
W_INITIATIVE = (12, 12, 76)
W_CONDITIONS = (7, 14, 20, 18, 14, 17, 10)
W_WAKES = (8, 16, 16, 8, 52)
W_FRESH = (5, 27, 30, 38)


def _bootstrap() -> int:
    """`python scripts/desk/panel.py` 直接跑 ⇒ 自举成 `streamlit run 本文件 <固定参数>`."""
    from streamlit.web import cli as stcli

    sys.argv = ["streamlit", "run", str(Path(__file__).resolve()), *STREAMLIT_FLAGS]
    return int(stcli.main() or 0)


def _render() -> None:
    import streamlit as st

    from src.core.logging import get_logger
    from src.core.time_utils import now_cn
    from src.db.pool import db_session
    from src.desk_panel.load import load_panel
    from src.desk_panel.newsys import UNRULED_LEG_RULE
    from src.desk_panel.view import (
        BLOCK_FAILED,
        PANEL_CSS,
        REFRESH_IDLE_S,
        REFRESH_SESSION_S,
        build_view,
        failure_view,
        group_html,
        html_table,
        md_escape,
        object_html,
        parse_review_day,
        refresh_seconds,
        top_bar_html,
    )

    logger = get_logger("db")
    st.set_page_config(page_title="作战面板", page_icon="🗺", layout="wide")
    review_day = parse_review_day(st.query_params.get("day"))
    interval = int(st.session_state.get("refresh_s", REFRESH_SESSION_S))

    def caption(asks: str, source: str, asof: str) -> None:
        """区块标题下一行灰字:回答什么 · 数据来自哪 · 截到哪一刻."""
        st.caption(md_escape(f"{asks} —— {source} · 截到 {asof}"))

    def foot(text: str | None) -> None:
        if text:
            st.caption(md_escape(text))

    @st.fragment(run_every=interval)
    def body() -> None:
        now = now_cn()
        is_trading: bool | None = None
        asof = now
        review = False
        try:
            with db_session() as conn:
                data = load_panel(conn, now, review_day=review_day)
            is_trading = data.is_trading_today
            asof = data.asof or now
            review = data.review
            v = build_view(data.snap, data.extras, asof)
            if (data.extras or {}).get("errors"):
                v["alerts"].append(
                    (
                        "unknown",
                        "部分补充读数失败(只影响对应格 · 印「—」):"
                        + " · ".join(data.extras["errors"]),
                    )
                )
        except Exception as e:  # noqa: BLE001 · 取数失败整页照样出(写明失败 · 不空白)
            logger.warning(f"desk_panel · 取数失败 · {type(e).__name__}: {e!s:.200}")
            v = failure_view(review_day, f"{type(e).__name__}: {e!s:.160}", now)

        want = REFRESH_IDLE_S if review else refresh_seconds(now, is_trading)
        at = f"{asof:%m-%d %H:%M:%S}" if review else f"{asof:%H:%M:%S}"
        failed = v.get("block_failed") or {}
        errs = v.get("block_errors") or {}

        def block(name: str, draw: Callable[[], object]) -> None:
            """一块一圈:数据层已判这块坏了 ⇒ 醒目印原因;排版时再抛 ⇒ 只这块印失败,其余块照出(2026-11-12 评审)."""
            if failed.get(name):
                st.error(md_escape(failed[name]))
            try:
                draw()
            except Exception as e:  # noqa: BLE001 · 一块排版坏不连累别的块
                logger.warning(f"desk_panel · 块 {name} 排版失败 · {type(e).__name__}: {e!s:.200}")
                st.error(md_escape(f"{BLOCK_FAILED}:{type(e).__name__}: {e!s:.120}"))
            foot(errs.get(name))

        st.html(PANEL_CSS)
        st.markdown(
            md_escape(
                f"### 🗺 作战面板 · 计划日 {v['plan_date']} · 北京 {now:%H:%M:%S} 刷新 · 每 {interval} 秒 · 只读"
            )
        )
        if review:
            st.warning(
                md_escape(
                    f"回看 {v['plan_date']}:读数截到那天 {asof:%H:%M}(不是此刻)· 持仓与现价仍是此刻的(持仓块不算当日盈亏)· "
                    "去掉网址里的 ?day= 回到当天"
                )
            )

        # ── 1 · 顶条(一行五格)──
        def draw_top() -> None:
            st.html(top_bar_html(v["top_bar"]))
            st.html(f'<p class="dp-one">{html.escape(str(v.get("market_line") or "—"))}</p>')
            for _l3 in v.get("market3_lines") or []:
                st.html(f'<p class="dp-one">{html.escape(str(_l3))}</p>')
            _sp, pop = st.columns([6, 1])
            with pop, st.popover("🔎 新鲜度明细", key="fresh_pop", width="stretch"):
                st.html(html_table(v["freshness_rows"], W_FRESH))

        block("top", draw_top)

        # ── 2 · 现在要看的(不折叠 · 别的块坏了也照出)──
        with st.container(border=True):
            st.markdown("#### 现在要看的")
            caption(
                "到价待判 · 刚发生的机器代卖 · 暂不卖几点再交 · 到点没答的主动出手时点 · 刚成立的登记条件 · 告警",
                "desk_arrival_pending · desk_directives · desk_initiative_answers · desk_conditions · 底线读数",
                at,
            )

            def draw_now() -> None:
                if failed.get("now"):
                    # 这一块坏了:红字失败(`block` 已印)就够了 —— 不再画空表、不说「现在没有待裁的到价」
                    # (90 秒内要裁的块,坏了还说没有 = 误导 · 2026-11-12 复评)
                    return
                if v.get("initiative_due_rows"):
                    st.markdown("**到点没答的主动出手时点(三本账各答一只 · 没有就写缺哪条读数)**")
                    st.html(html_table(v["initiative_due_rows"], W_INITIATIVE))
                if v.get("met_condition_rows"):
                    st.markdown("**刚成立的登记条件(新的在上 · 必答 · 带回当时那句话)**")
                    st.html(html_table(v["met_condition_rows"], W_CONDITIONS))
                quiet = not (
                    v["pending_rows"]
                    or v["auto_sell_rows"]
                    or v.get("withdrew_rows")
                    or v["rehand_rows"]
                )
                if quiet:
                    st.html(
                        '<p class="dp-one">现在没有待裁的到价 · 今天没有机器代卖 · 没有「暂不卖」待再交</p>'
                    )
                    return
                st.markdown(
                    md_escape(
                        "到价待判 · 卖出侧到价腿(结构止损 / 灾难止损 / 复核点 · 保护位)先交执行官裁 —— "
                        + UNRULED_LEG_RULE
                    )
                )
                st.html(html_table(v["pending_rows"], W_PENDING, empty="现在没有待裁的到价"))
                if v["auto_sell_rows"]:
                    st.markdown(
                        "**刚发生的机器代卖(卖出腿到价执行官没裁 ⇒ 机器照腿办 · 新的在上)**"
                    )
                    st.html(html_table(v["auto_sell_rows"], W_AUTO_SELL))
                if v.get("withdrew_rows"):
                    st.markdown(
                        "**机器代卖撤了挂单让路 · 余下的股数现在没有任何挂单(机器不重挂 · 等执行官重挂 · 列到重挂或收盘)**"
                    )
                    st.html(html_table(v["withdrew_rows"], W_WITHDREW))
                if v["rehand_rows"]:
                    st.markdown("**保护腿「暂不卖」· 仍在线下将再交执行官**")
                    st.html(html_table(v["rehand_rows"], W_REHAND))

            block("now", draw_now)

            def draw_alerts() -> None:
                for level, text in v["alerts"]:
                    (st.error if level == "stop" else st.warning)(md_escape(text))

            block("alerts", draw_alerts)

        st.markdown("### 持仓")
        caption(
            "每仓:成本 · 现价 · 当日与累计浮盈 · 两种止损(口径 · 生效日 · 次一交易日才生效标出)· 复核点 · 在途卖单 · 持有期读数 · "
            "次日预期表三支此刻判到哪 · 恐慌半仓",
            "holdings · intraday_readings_5min · trigger_ledger(卖出侧活腿 · 生效日)· holding_readings_tick · "
            "holding_next_day_expect / 剧本 expect · holding_expect_settlement · 此刻版账户卡",
            at,
        )
        block(
            "positions",
            lambda: st.html(
                html_table(v["position_rows"], W_POSITIONS, empty=v["positions_empty"])
            ),
        )

        # ── 4 · 指令账 ──
        st.markdown("### 指令账")
        caption(
            "今天每条指令:成交状态(已成交 / 挂单中 / 当日未成交 / 撤回 / 用户坚持 / 机器代卖)· 依据类 · 快核 · "
            "哪本账(写的 / 实际)· 谁在推 · 把握档 · 止损锚与倍数 · 结构止损口径 · 四个上限数与哪个在起作用 · 靠什么扛到收盘 · 次日三支",
            "desk_directives(book · book_effective · stop_basis · 五行 · price_trace · 快核回执)⋈ decisions · v_desk_directive_ledger",
            at,
        )
        block(
            "directives",
            lambda: st.html(
                html_table(v["directive_rows"], W_DIRECTIVES, empty=v["directives_empty"])
            ),
        )

        # ── 5 · 今天的叫醒(不折叠 · B2 新三种 · 条件成立 · 主动出手 · 恐慌格 · 持仓的事)──
        st.markdown("### 今天的叫醒")
        caption(
            "盘中硬催化 · 回落守住 · 观察腿到价 · 登记条件成立 · 主动出手时点 · 恐慌格 · 持仓的事(新的在上 · 写方还没有的写明未建)",
            "intraday_analysis(事件行 · analysis_layer.wake)",
            at,
        )

        def draw_wakes() -> None:
            # 🔴 台账 #1417 ③:全天叫醒一页全展开(普涨日上千条 · innerText 75 万字 · 浏览器重算慢)⇒ 最新 WAKE_FIRST_N 条常驻,
            #    更早的进折叠(一条不删 · 一点就开)
            wr = v.get("wake_rows") or []
            st.html(html_table(wr[:WAKE_FIRST_N], W_WAKES, empty="今天还没有这几类叫醒"))
            if len(wr) > WAKE_FIRST_N:
                with st.expander(
                    f"更早的 {len(wr) - WAKE_FIRST_N} 条叫醒(一条不删)", key="exp_wakes_old"
                ):
                    st.html(html_table(wr[WAKE_FIRST_N:], W_WAKES))
            if v.get("wake_notes"):
                foot(" · ".join(v["wake_notes"]))

        block("newsys", draw_wakes)

        # ── 6 · 今天的打法表一栏(不折叠 · 打法表 · 登记的条件 · 主动出手 · 用户提示 · 哨兵落对象 · 这个数取错了)──
        st.markdown("### 今天的打法表 · 登记的条件 · 主动出手 · 用户提示 · 哨兵落对象")
        caption(
            "打法表当前版(三本账开关 · 路径预案 · 候选池 · 各版改了哪几行)· 登记的条件 · 主动出手答了什么(用哪一档)· 用户提示 · "
            "哨兵落对象(正负面 机器标 ‖ 哨兵裁 · 执行官改写)· 这个数取错了",
            "query_battle_plan:playbook · conditions · initiative · user_hints · catalyst_disposals · fact_disputes",
            at,
        )

        def draw_playbook() -> None:
            st.html(html_table(v.get("playbook_rows") or [], (16, 84), empty="打法表读不到"))
            for title, key, w, empty in (
                ("登记的条件", "condition_rows", W_CONDITIONS, "今天没有登记条件"),
                (
                    "主动出手答了什么",
                    "answer_rows",
                    (16, 8, 10, 10, 10, 46),
                    "今天还没有主动出手的答法",
                ),
                ("用户提示", "hint_rows", (8, 18, 50, 24), "今天没有用户提示"),
                ("哨兵落对象", "disposal_rows", (24, 12, 24, 24, 16), "今天没有落对象"),
                ("这个数取错了", "dispute_rows", (8, 20, 20, 32, 20), "今天没有登记取错的数"),
            ):
                st.markdown(f"**{title}**")
                st.html(html_table(v.get(key) or [], w, empty=empty))

        block("playbook", draw_playbook)

        # ── 7 · 线 → 票(不折叠 · 两张榜上的对象 ∪ 持仓所在对象 → 核心池与成员)──
        st.markdown("### 线 → 票")
        caption(
            "两张榜(强度 · 容量)上的对象 ∪ 持仓所在对象:题材簇 · 板块 · 没入簇的原因词线 · 状态 机器初判 ‖ 模型裁定(谁判的 · 几点 · 依据几条);"
            "框内核心池与成员(角色 · 可买性 · 三个距离 · 形态 · 股数上限与生效止损 · 归属 机器 ‖ 模型);被拦的另列 · 跷跷板对",
            "line_facts.strength_board / capacity_board · desk_floors.object_state · line_state_ruling · theme_cluster_pool · "
            "line_member_tick(最新一拍)· seesaw_pairs",
            at,
        )

        def draw_groups() -> None:
            if v.get("object_frames"):
                st.html("".join(object_html(g) for g in v["object_frames"]))
                foot(
                    "对象的先后 = 两张榜的名次(强度榜在前)· 持仓所在对象不在榜上的排后 · 格里写「没采到 / 不适用 / 没发生 / 判不出」"
                    "= 那一格这一拍没有数(不是 0)"
                )
            elif not failed.get("groups"):
                st.info(md_escape(str(v.get("objects_why") or "两张榜上没有对象")))
            if v.get("object_blocked"):
                st.markdown("**被拦的对象(此刻买入会被硬拦 · 不占榜上名额)**")
                st.html("".join(object_html(g) for g in v["object_blocked"]))
            sw = v.get("seesaw_rows")
            st.html(
                '<p class="dp-one">跷跷板:'
                + html.escape(
                    " ∣ ".join(sw) if sw else ("跷跷板读不到" if sw is None else "今天没有跷跷板对")
                )
                + "</p>"
            )
            notes = [*(v.get("objects_notes") or []), *(v.get("groups_notes") or [])]
            if notes:
                st.warning(
                    md_escape("线 → 票有几段没读成(那几格按缺位印 · 不是没有):" + ";".join(notes))
                )

        block("groups", draw_groups)

        # ── 8 · 明细(折叠 · 带 key ⇒ 5 秒刷新不收回)──
        st.markdown("### 明细")
        with st.expander(
            f"原因词线成员表(最强原因词线 ∪ 持仓所在线 · {len(v.get('groups') or [])} 条 · 与作战台终稿网页 B 块同一个推导)",
            key="exp_reason_lines",
        ):

            def draw_reason_lines() -> None:
                if v["groups"]:
                    st.html("".join(group_html(g) for g in v["groups"]))
                else:
                    st.info(md_escape(v["groups_empty"]))

            block("groups", draw_reason_lines)
        with st.expander(
            f"盘中事件(面板档卡 · 最新在上 · {len(v.get('panel_card_rows') or [])} 条)",
            key="exp_events",
        ):
            block(
                "events",
                lambda: st.html(
                    html_table(
                        v.get("panel_card_rows") or [], (8, 18, 74), empty="今日还没有面板档卡"
                    )
                ),
            )
        with st.expander(
            "竞价全景(09:25:40 · 市场 · 各线三个数 · 持仓 / 点名 / 恐慌半仓逐票)", key="exp_auction"
        ):

            def draw_auction() -> None:
                st.html(f'<p class="dp-one">竞价全景:{html.escape(str(v["auction_market"]))}</p>')
                st.html(
                    html_table(
                        v.get("auction_line_rows") or [],
                        (40, 12, 16, 16, 16),
                        empty="竞价全景里没有各线竞价行(09:25:40 落 · 线表竞价那一拍没出)",
                    )
                )
                st.html(
                    html_table(
                        v.get("auction_code_rows") or [],
                        (10, 20, 70),
                        empty="竞价全景里没有持仓 / 点名 / 恐慌半仓的逐票行",
                    )
                )

            block("auction", draw_auction)
        with st.expander("持仓明日剧本(夜里原文)", key="exp_hold_script"):
            block(
                "hold_script",
                lambda: st.html(
                    html_table(
                        v["holding_rows"],
                        (6, 7, 13, 10, 6, 6, 18, 12, 9, 6, 7),
                        empty="无持仓 · 也无持仓剧本",
                    )
                ),
            )
        with st.expander(
            f"夜里底图(形态 · 计划行 · 机器底图 · 线卡 / 票卡判断栏 · 持仓剧本日期 · 恐慌半仓 · {len(v.get('night_base_rows') or [])} 行)",
            key="exp_night_base",
        ):
            block(
                "night_base",
                lambda: st.html(
                    html_table(v.get("night_base_rows") or [], (22, 78), empty="夜里底图读不到")
                ),
            )
        with st.expander(
            f"到价全账(今日每次到价 · 含已裁 · {len(v['arrival_rows'])} 条)", key="exp_arrivals"
        ):
            block(
                "arrivals",
                lambda: st.html(
                    html_table(
                        v["arrival_rows"], (8, 7, 9, 12, 7, 8, 49), empty=v["arrivals_empty"]
                    )
                ),
            )
        with st.expander("环境档与底线八张卡(全文)", key="exp_cards"):
            block(
                "cards",
                lambda: st.html(
                    html_table(
                        [
                            {"项": c["label"], "值": c["value"], "说明": c["note"], "_tone": ""}
                            for c in [*v["gear_cards"], *v["floor_cards"]]
                        ],
                        (12, 16, 72),
                    )
                ),
            )

        # 交易时段 / 非交易时段切换 ⇒ 整页重跑一次,让 run_every 换成新节奏
        if want != st.session_state.get("refresh_s"):
            st.session_state["refresh_s"] = want
            st.rerun(scope="app")

    body()


def _once(argv: list[str]) -> int:
    """不起 Streamlit:同一份取数(只读连接)→ 同一个 `build_view` → 一屏按文本印到 stdout(自测与回执摘录用)."""
    import argparse

    from src.core.time_utils import now_cn
    from src.db.pool import db_session
    from src.desk_panel.load import load_panel
    from src.desk_panel.view import build_view, parse_review_day, screen_text

    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="本地作战面板 · 一屏文本(只读 · 不起网页)")
    ap.add_argument("--once", action="store_true", help="印一屏就退")
    ap.add_argument("--day", default=None, help="回看那一天(YYYY-MM-DD · 读数截到那天 14:57)")
    a = ap.parse_args(argv)
    now = now_cn()
    with db_session() as conn:
        data = load_panel(conn, now, review_day=parse_review_day(a.day))
    print(screen_text(build_view(data.snap, data.extras, data.asof or now), now=now))
    return 0


if __name__ == "__main__":
    if "--once" in sys.argv[1:]:
        sys.exit(_once(sys.argv[1:]))
    try:
        from streamlit import runtime

        _in_streamlit = runtime.exists()
    except Exception:  # noqa: BLE001
        _in_streamlit = False
    if _in_streamlit:
        _render()
    else:
        sys.exit(_bootstrap())
