"""飞书三档路由(DEC-287 G-1 · 2026-10-13 用户拍板)—— 每张卡推到哪:手机 / 面板 + 作战台事件流 / 只进文件与日报.

⚠️ DEC-287 G-1 钦定(2026-10-13)· 重大变更需用户当场拍板 · 详见 docs/decisions/DEC-287-*.md §1 G
🔴 **换载体,不砍数量**(红线 9 · v7.1 #3):三档里**每一张卡都照旧落 `alert_history`**,
   变的只是「推不推飞书单聊 / 群」。面板档的行照样被作战台事件流(`scripts/desk/desk_events.py`)
   按 `alert_history` 新行唤醒执行官(它不看 `delivery_status`);文件档的行照样进 18:20 日报的投递账。

三档(G-1 原文):
① **phone** 推手机 = 早上「今日作战面」+「研判场结论首屏」· 执行官指令卡 · 保护腿 / 止损 / 到期执行卡 · P0
   (L-5 追加:「收盘一页」15:10 也进手机;🔴 用户 12-04 00:47(略):两场作战台终稿〔上午场 `-am-final` · 下午场〕
    各一张摘要卡进手机,卡上「看全文」= 云盘网页 · 云盘没放成 ⇒ 摘要卡照发 + 网页附件跟发 + 运维卡 · 全盘复盘 12-03 路 D)
② **panel** 只进面板 + 作战台会话 = 盘中事实卡 · 到价待判 · 裁定卡 · 战术事件 · 行动面刷新 · 研究锚位到价 · 影子做T
③ **file** 只进文件 / 日报(Claude 自读)= 运维日报 · 遥测 · 对账 · 夜链状态 · IPO 日历 · 庭终稿全文
   (庭终稿手机上保一张「庭结论」卡 = `## 结论` 十秒摘要 + 一行作战计划 · D.12 M6 W0 定;
    研判场 / 哨兵终稿全文进文件,手机上由「研判场结论首屏」「今日作战面」两张新卡取代)

判据只认 `alert_key` 前缀(与 `alerts._digest_route` 同一把尺 · 一个事实一个口径);
🔴 **未登记的键一律 phone**(fail-open:宁多勿漏 · 新卡不会因为没登记而被收进面板)。
cowork 终稿卡的键是 `card:<模板>:<标题骨架>`(按标题猜档会漂)⇒ 推送器按 task_id 显式传 `tier=`,不靠前缀。
"""

from __future__ import annotations

from typing import Literal

Tier = Literal["phone", "panel", "file"]

PHONE: Tier = "phone"
PANEL: Tier = "panel"
FILE: Tier = "file"

#: 非手机档在 `alert_history.delivery_status` 里的结局词(0301 放宽 CHECK)· 与 `sent` 同侧 = **不是失败**
TIER_STATUS: dict[str, str] = {PANEL: "routed_panel", FILE: "routed_file"}
ROUTED_STATUSES: frozenset[str] = frozenset(TIER_STATUS.values())

#: 前缀 → 档 · 理由(回执 / 测试 / 生成件读这张表 · 一处真相)
#: ⚠️ 顺序无关(前缀互不包含时)· 有包含关系的把长的写前面(`_resolve` 取最长匹配)
TIER_RULES: tuple[tuple[str, Tier, str], ...] = (
    # ── ① 手机(显式登记 · 防将来有人把它们误收进面板)──────────────────────────
    ("desk_directive", PHONE, "G-1①:执行官指令卡"),
    ("desk_resting_fill", PHONE, "台账 #1304:挂着的指令后来成交的卡(账上多了一笔 · 与指令卡同档)"),
    # DEC-288 ③(2026-10-14):做T 指令只进作战台会话与本地面板(用户盯作战台界面)· 最长前缀压过 `desk_directive`
    ("desk_directive_t", PANEL, "DEC-288 ③:执行官做T 指令(不推手机)"),
    ("desk_gear", PHONE, "执行官改档(改的是今天的顺势账预算 · 人要知道)"),
    (
        "loss_gate_lock",
        PHONE,
        "2026-11-16 R1:市场亏钱闸锁上(改的是今天能不能新开仓与加仓 · 人要知道)",
    ),
    (
        "loss_gate_release",
        PHONE,
        "2026-11-16 R1:市场亏钱闸放开(改的是今天能不能新开仓与加仓 · 人要知道)",
    ),
    ("trigger_exec", PHONE, "G-1①:保护腿 / 止损 / 到期执行卡(含到价超时直推原卡 · 执行官缺席兜底)"),
    (
        "desk_unruled_sell",
        PHONE,
        "DEC-334:卖出腿到价执行官窗内没裁 ⇒ 机器照腿办(止损类代卖 · 复核点兜底卖三分之一)· 卡叫人看一眼",
    ),
    (
        "desk_unfilled_summary",
        PANEL,
        "DEC-332 §5.5:当日挂单未成交汇总(给执行官尾盘必答 · 不催用户)",
    ),
    # W7b B7:09:26 卡二原先没登记(按 fail-open 落手机)⇒ 补登 · 档不变(与卡三同档 · 到价腿含止损先交执行官裁)
    (
        "trigger_card2",
        PHONE,
        "卡二:09:26 竞价扳机激活 / 放弃行(含卖出激活 · 到价腿含止损先交执行官裁 · DEC-332)",
    ),
    ("trigger_card3", PHONE, "卡三:含「卖出激活」行(L3 §3.1)"),
    (
        "trigger_advisory_sell",
        PHONE,
        "G-1①:卖侧「保护位 / 兑现位到价」= 保护腿 / 止损语义(D.12 H1)",
    ),
    (
        "battle_face",
        PHONE,
        "L-5:晨间底图卡(早上 · 哨兵收工后 / 09:00 机械兜底 · W7b 换对象 · 键沿用)",
    ),
    ("holder_transfer", PHONE, "审计 D-4:持仓实控人 / 控股股东转让结果阶段(即时 · 每事件一张)"),
    ("mainline_headline", PHONE, "L-5:研判场线卡首屏(W7b 换对象 · 键沿用)"),
    (
        "council_headline",
        PHONE,
        "G-1③ W0 定(D.12 M6):庭终稿十秒摘要 + 环境档 · 持仓剧本 · 恐慌半仓(W7b 换对象)· 全文进文件",
    ),
    ("close_page", PHONE, "L-5:收盘一页(15:10 · 用户拍进手机)"),
    (
        "drive_upload",
        PHONE,
        "全盘复盘 12-03 路 D:终稿网页没放进飞书云盘 / 权限读回不对 ⇒ 改发网页附件 · 运维卡叫人看一眼(不静默)",
    ),
    # ── ② 面板 + 作战台事件流 ───────────────────────────────────────────
    ("intraday_fact", PANEL, "G-1②:盘中事实卡"),
    ("limit_watch", PANEL, "盘中事实卡同族(DEC-245 已并入宿主 · 旧前缀留作同族)"),
    ("volume_surge", PANEL, "盘中事实卡同族(同上)"),
    ("anomaly_intraday", PANEL, "盘中事实卡同族(同上)"),
    ("desk_arrival", PANEL, "G-1②:到价待判(本就 deferred_ai 不推 · 登记防误推)"),
    ("desk_verdict", PANEL, "G-1②:执行官裁定卡(看 / 放弃 · `wait` 已退役)"),
    (
        "auto_sell_withdrew",
        PANEL,
        "低项 M2b:机器代卖撤了挂单、余量现在没有挂单 ⇒ 叫醒执行官决定重挂(本就 deferred_ai 不推 · 余量已印在代卖 P0 卡 · 登记防误推)",
    ),
    ("board_refresh", PANEL, "G-1②:行动面状态刷新"),
    ("trigger_advisory", PANEL, "G-1②:研究锚位到价(含 trigger_advisory_batch)"),
    ("shadow_t", PANEL, "G-1②:影子做T(含 shadow_t_regime 市场势)"),
    ("tactic_event", PANEL, "G-1②:战术事件(现无卡 · 只走事件流 · 将来出卡也在面板)"),
    # ── ③ 文件 / 日报 ──────────────────────────────────────────────────
    ("ops_digest", FILE, "G-1③:运维日报(HTML 附件照落盘 · Claude 每周读 · B-2)"),
    ("skills_transcript_audit", FILE, "G-1③:遥测"),
    ("opportunity_audit", FILE, "G-1③:对账(机会捕获对账卡)"),
    ("night_chain_status", FILE, "G-1③:夜链状态卡"),
    ("ipo_calendar", FILE, "G-1③:IPO 日历"),
    ("cowork_final", FILE, "G-1③:终稿全文(推送器显式 tier · 键前缀仅作登记)"),
)


#: 同一前缀里按标题分档的例外(键前缀相同、语义不同的卡)· (前缀, 标题含任一子串, 档, 理由)
#: 🔴 到价后执行官「买 / 卖」的指令卡与「等 / 放弃 / 暂不兑现」裁定卡共用 `desk_verdict:<arrival_id>` 键
#:    (`desk_act._finish_directive` / `arrival_verdict` 都走 `arrival_router.verdict_card`)⇒ 只按前缀分会把
#:    到价买入指令收进面板 —— 那正是 G-1①「执行官指令卡」。标题前缀是 `VERDICT_LABELS` 原文。
TITLE_OVERRIDES: tuple[tuple[str, tuple[str, ...], Tier, str], ...] = (
    ("desk_verdict", ("执行官:买", "执行官:卖"), PHONE, "G-1①:到价后的买 / 卖指令(与裁定卡同键)"),
    (
        "desk_verdict",
        ("(超时后补判)",),
        PHONE,
        "G-1①:兜底直推过买入执行卡的那张单,补判(放弃 / 暂不兑现)也要到手机 —— 否则手机上只有「买」没有「撤」(10-16 XXXXXX)",
    ),
    (
        "trigger_advisory",
        ("保护位 / 兑现位到价",),
        PHONE,
        "G-1①:卖侧保护位到价(旧键无 arm_side 时兜底 · D.12 H1)",
    ),
    (
        "night_chain_status",
        ("🔴 有断点",),
        PHONE,
        "G-1① P0:夜链断点 = 今天可能没有作战计划、要人续跑(11-04 这张只进文件,用户 09:00 才从作战面知道 · 审计 F4)",
    ),
)


def _title_override(alert_key: str, title: str) -> tuple[Tier, str] | None:
    k, t = str(alert_key or ""), str(title or "")
    for prefix, needles, tier, why in TITLE_OVERRIDES:
        if k.startswith(prefix) and any(n in t for n in needles):
            return tier, why
    return None


def _resolve(alert_key: str) -> tuple[Tier, str] | None:
    k = str(alert_key or "")
    best: tuple[int, Tier, str] | None = None
    for prefix, tier, why in TIER_RULES:
        if k.startswith(prefix) and (best is None or len(prefix) > best[0]):
            best = (len(prefix), tier, why)
    return (best[1], best[2]) if best else None


def tier_for(alert_key: str | None, title: str | None = None) -> Tier:
    """`alert_key`(+ 标题例外)→ 档 · 未登记 = phone(fail-open · 宁多勿漏)."""
    hit = _title_override(str(alert_key or ""), str(title or "")) or _resolve(str(alert_key or ""))
    return hit[0] if hit else PHONE


def explain(alert_key: str | None, title: str | None = None) -> str:
    """回执 / 日报用:这张卡为什么在这一档."""
    hit = _title_override(str(alert_key or ""), str(title or "")) or _resolve(str(alert_key or ""))
    return hit[1] if hit else "未登记 ⇒ 默认手机(fail-open)"


def routed_status(tier: Tier) -> str | None:
    """非手机档的台账结局词 · phone ⇒ None(照常推)."""
    return TIER_STATUS.get(tier)


def delivered_ok(status: str | None) -> bool:
    """「这张卡到了它该到的地方」:`sent` 与两档 routed 同侧 —— 调用方判成功别再写 `== "sent"`."""
    return str(status or "") in ("sent", *ROUTED_STATUSES)


#: 「到了该到的地方」的台账结局(与 `delivered_ok` 同侧 + 已入重试队列 = daemon 在接力)
DELIVERED_OR_QUEUED: tuple[str, ...] = (
    "sent",
    *sorted(ROUTED_STATUSES),
    "queued_transient",
    "queued_breaker_open",
)


def attempts_today(key_prefix: str) -> tuple[bool, int]:
    """北京当日 `alert_key LIKE <前缀>%` 的台账:(是否已有送达 / 在途行, 总尝试数)· 读失败 ⇒ (False, 0)(宁多勿漏).

    🔴 D.12 M2:兜底 / 重推的判据只认**送达**,不认「有过一行」—— 首推失败当天必须能重推;
       重推用 `:<后缀>` 新 key(否则 `_safe_send` 同 key 同日降频把它转成 digest_only)。
    """
    try:
        from src.db.pool import db_session

        with db_session() as conn:
            row = conn.execute(
                "SELECT count(*) FILTER (WHERE delivery_status = ANY(%(ok)s)) AS ok, count(*) AS n "
                "FROM alert_history WHERE alert_key LIKE %(k)s "
                "AND (created_at AT TIME ZONE 'Asia/Shanghai')::date = (now() AT TIME ZONE 'Asia/Shanghai')::date",
                {"ok": list(DELIVERED_OR_QUEUED), "k": f"{key_prefix}%"},
            ).fetchone()
        if row is None:
            return False, 0
        ok = row["ok"] if isinstance(row, dict) else row[0]
        n = row["n"] if isinstance(row, dict) else row[1]
        return bool(ok), int(n or 0)
    except Exception:  # noqa: BLE001
        return False, 0


__all__ = [
    "DELIVERED_OR_QUEUED",
    "attempts_today",
    "FILE",
    "PANEL",
    "PHONE",
    "ROUTED_STATUSES",
    "TIER_RULES",
    "TIER_STATUS",
    "TITLE_OVERRIDES",
    "Tier",
    "delivered_ok",
    "explain",
    "routed_status",
    "tier_for",
]
