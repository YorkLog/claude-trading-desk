"""承诺总账 45 条逐条定类(migration 0181 的存量回填 · 用户 2026-08-29 拍板)

## 为什么这是一次「逐条裁定」而不是数据搬运

用户要的是(略),而**照字面全消是错的** —— 里面有 4 条日历条目,
其中 `#39` 是 **DEC-165 钦定的 2027-01-31 激进期回滚**:删了就没人回滚。
真正的病不是条数,是**这张表把五种性质完全不同的东西混装**(见 migration 0181 文档)。

⇒ 本脚本给每条一个 `category` **和一句裁定理由**。理由留在这里(而不是只留在对话里)
是因为下一轮读这张表的人要能看懂「当初为什么判它是 research 不是 defect」。

## 分类判准(五类互斥 · 判不准就往「不许清零」那边靠)

| category | 判准 | 「清零」对它意味着什么 |
|---|---|---|
| `defect` | 系统**当前行为是错的**,且修法已知或可查明 | ✅ **必须清零** —— 带着它下单是错的 |
| `calendar` | 到某个日期/阈值才办;没到期**不是问题** | 🔴 **不能清零** —— 清零 = 删掉到期提醒本身 |
| `research` | 「我们还不知道的事」/ 等样本 / 预注册检验 | ⚠️ 永远清不完 —— 要求它清零 = 永远不能下单 |
| `conclusion` | 已裁定的**结论**,不是欠账 | ✅ 搬进地图留指针后销 |
| `project` | 真工作量,需要独立批次/独立对话 | ⚠️ 消 = **做掉**,不是删掉 |

🔑 边界情形的判法:**看「什么能让它结束」**。
能靠一次修改结束 = defect;靠一个日期结束 = calendar;靠一次专项工时结束 = project;
靠攒够样本/跑完检验结束 = research;**已经结束了只是没销** = conclusion。

幂等:只写 `category`(不动 status / item / due_date),重跑结果相同。
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.db.pool import get_pool  # noqa: E402

#: (id, category, 裁定理由) —— 45 条逐条,**不批量猜**
#  理由写「什么能让它结束」,那正是分类判准本身。
RULINGS: list[tuple[int, str, str]] = [
    # ── calendar 4 条 · 🔴 一条都不能清零 ───────────────────────────────
    (
        38,
        "calendar",
        "DST 2026-10-04 海外夏令时切换,cron 北京时间漂 +1h。到那天才办,没到不是问题。",
    ),
    (
        39,
        "calendar",
        "DEC-071/165 钦定 2027-01-31 激进期期满回滚平时阈值。🔴 删了就没人回滚 —— 这是本表存在的全部理由的活体标本。",
    ),
    (
        88,
        "calendar",
        "share_pledge_history >1GB 才复议(现 398MB · 约 30MB 周增)。阈值型日历,靠表长大结束。",
    ),
    (242, "calendar", "R5-8 财报季战备:10 月三季报预告窗提前两周排。靠 2026-09-27 那个日期结束。"),
    # ── defect 11 条 · 必须清零 ───────────────────────────────────────
    (
        95,
        "defect",
        "seat_tags 仅 6 行且全 quant 标签,而它喂 chip_persona 打分与证据包 seg2 lhb_mix。判断链上的覆盖缺口 —— 先量化漏认面,再定修法。",
    ),
    (
        112,
        "defect",
        "「不得两轨同时下注」曾只有卡面文字无机器闸。DEC-203 三轨解除后主语换成 realize_basis,机器闸已由 _check_dual_bet_conflict 建上 ⇒ 本条已可销。",
    ),
    (
        147,
        "defect",
        "falsification 自由文本机器无从判定 ⇒ 可证伪回路的判定端是空的。与 #150 同一条病的两端。",
    ),
    (
        150,
        "defect",
        "verifiable_claims 停在 2026-08-17 共 12 行 ⇒ 可证伪声明回路**结构上没有供给端**。判断链缺陷,不是观察项。",
    ),
    (
        155,
        "defect",
        "ISSUE-39 flaky 真因未知。⚠️ 与 #279(挂钟依赖测试)同型嫌疑 —— 先按 #279 的镜头复查,不要再当独立 flaky 处理。",
    ),
    (
        209,
        "defect",
        "KB 三落点现查仍零文件(monthly-attribution / quarterly-attribution 只有 README · competence_circle 停在种子标题)⇒ 靠 spec 文本防漏派已失败两次,按条目自己的裁定改走机械层。",
    ),
    (
        239,
        "defect",
        "t1 资格单分布复核。真因已查明是 kpl 断供不是门宽窄 ⇒ 判据本身写错了,要改写成「先排除供给故障再谈门」。判据错 = 缺陷。",
    ),
    (
        248,
        "defect",
        "ICR postflight manifest 收口。判据第二档(08-27 周四)随 v6 周中档退役**结构上不会再发生** ⇒ 这是一条永远等不到的判据 = 死判据。",
    ),
    (
        265,
        "defect",
        "死常量 REDFLAG_FUND_Z_BASELINE_D=60 人机两套口径。现查:常量已删、真实口径(全历史)已写进代码、constant_registry 已登记 redflag.FUND_Z_BASELINE ⇒ 已修完只差销账。",
    ),
    (
        279,
        "defect",
        "挂钟依赖测试普查。被测函数第一件事就是挂钟分支而测试不冻时钟 ⇒ 按时段可复现地红。治法是改 `n = now or now_cn()` 可注入范式,不是「记得在三个时段各跑一次」。",
    ),
    (
        280,
        "defect",
        "leader_channel 血缘/放行标准。unknown 37% 的血缘管道漏 + 该源统计上可分辨为负却仍能经红旗门入场 ⇒ 呈用户裁 advisory 质询位。",
    ),
    # ── conclusion 6 条 · 搬进地图留指针后销 ─────────────────────────
    (
        72,
        "conclusion",
        "期货 archive 5 件裁定「保留 + 登记封存资产」。是结论不是欠账;期货整体已由用户 2026-08-21 拍板封存(见 #254)。",
    ),
    (
        102,
        "conclusion",
        "consensus_rc drip 潜在死循环,条目自写「1 年回补窗内基本不会发生,登记不改」⇒ 已裁定不改。",
    ),
    (
        121,
        "conclusion",
        "shortlist_daily 整日覆盖写是**有意取舍**,条目自写「登记不做」并给了将来真需要时的正解(append-only build 事件表)。",
    ),
    (
        123,
        "conclusion",
        "ISSUE-46 编号重复维持不改(改编号会让既有引用全失效)。是结论 + 一条引用纪律,该进地图。",
    ),
    (
        132,
        "conclusion",
        "skill-58 废止判定自曝。v6 已由 F 组 rewrite,复核归 #94/#221 skill 内容专项 ⇒ **已转交**,本条不再是独立欠账。",
    ),
    (
        200,
        "conclusion",
        "南向资金 southbound_flow_daily 已跑完独立性预检并裁定「有独立性、缺前瞻力 ⇒ 本轮不接」。结论 + 复查触发条件,该进 MAP-DATA。",
    ),
    # ── research 13 条 · 永远清不完,不该要求清零 ─────────────────────
    (
        106,
        "research",
        "INTRADAY_BAND_ATR=0.5 要按 intraday_t_card_log 的 hypo_pnl_bp 分布重定 —— 靠攒够样本结束(与 #216 是同一批样本的不同问法)。",
    ),
    (
        124,
        "research",
        "plan_sweep stuck_triggered 回收当前 0 命中。判据是「触发面有没有长出来」⇒ 靠真滞留发生结束。",
    ),
    (154, "research", "7 组权重的置零测试探针 + 调值。靠跑完 ablation 读数结束。"),
    (
        180,
        "research",
        "原始前提已被现查推翻并订正;**剩下的真欠账是等 shortlist_daily 攒够样本后跑条件面复验** ⇒ 活的那半是等样本。",
    ),
    (
        184,
        "research",
        "链F F-3 组合增量检验,做T 卡 2026-08-15 才上线样本不够。明确标「等样本」不是「不做」。",
    ),
    (
        214,
        "research",
        "中证500 10:30 相对强度 informational 期满复核 + 🔴 必须重新预注册一个更强的一致性判据(原 A2 太弱已自曝)。",
    ),
    (
        216,
        "research",
        "intraday_t_card_log 是否孤儿:触发条件 hypo_pnl_bp 非空行 ≥200,现查远未到。靠攒样本结束。",
    ),
    (222, "research", "资金流窗口 3/5/10 日预注册检验。靠跑完预注册结束。"),
    (
        237,
        "research",
        "DEC-198 观察项:自报 base_case 低报可规避反向证据门。首月先看有没有这个行为再谈闸。",
    ),
    (244, "research", "R-1 题材内选择实证(PLAN §7.5 周末研究档 · 走 PREREG 模板)。"),
    (245, "research", "R-5 相位→轨道资金配置检验(动轨道信封 = 用户拍板面,只检验不直接建)。"),
    (
        246,
        "research",
        "R-6 方向地图战绩审计 —— 产业链研究是系统最大研究投入而产出从未量化。需 point-in-time 快照口径防前视。",
    ),
    (
        258,
        "research",
        "v6 首周对账:观察哨兵 provisional 未激活率是否随 deep_memo_batch 口径变化而升高。观察项。",
    ),
    # ── project 11 条 · 消 = 做掉,不是删掉 ──────────────────────────
    (
        94,
        "project",
        "L3 打包 skill **内容层**审计(48 plugin · 约 414 万字符)。与 #221 是同一专项的两个入口,需独立对话。",
    ),
    (
        96,
        "project",
        "iFinD 全接口盘点(只测过 4 个通道)。⭐ 本轮数据源单一主源治理正在做这件事的主体部分。",
    ),
    (
        167,
        "project",
        "SYSTEM_NOW 元文件七面审计(铁律 40.4 触发线 = 开审计不是开删除)。一次专项工时结束。",
    ),
    (220, "project", "规则执行单剩余同型合并 + 铁律31 演化史外迁。归元文件批同批做。"),
    (
        221,
        "project",
        "L3 打包 skill 全审专项(414 万字符 · 29 包 · 分包分周)。用户 08-19 点名,需独立对话。",
    ),
    (
        224,
        "project",
        "XXXXXX 打新记录卖价 N 需向用户确认是否含费净额。靠用户一句话结束 —— 但那句话得有人去问。",
    ),
    (
        254,
        "project",
        "期货数据链修复三件(DCE WAF / 所级完整性告警 / 两 MCP 工具)。已由用户 2026-08-21 拍板**封存**,恢复期货交易前必修。条件型专项。",
    ),
    (
        255,
        "project",
        "铁律 40.5 存量补丁清理搭车单(SELF_CHECKS / MAP-DATA / MAP-CARRIER)。归元文件批。",
    ),
    (
        260,
        "project",
        "零读方 MCP 工具退役名单 11 个(股票族 7 + 期货族 4)。需 v6 稳定 2 周后按真实调用面复核再执行。",
    ),
    (
        261,
        "project",
        "检查器对象集数据化第二段(常量级对象集迁数据行)。铁律 41.2 真分期:第一段已落且自产第二段的对象清单。",
    ),
    (
        278,
        "project",
        "DEC-203 第 4 步条目本身(①台账 ②元文件审计 ③TABLES.md ④冻结基线)。④ 已完成,其余本轮在做。",
    ),
]


def main() -> int:
    ids = [r[0] for r in RULINGS]
    if len(set(ids)) != len(ids):
        print("[FAIL] RULINGS 里有重复 id")
        return 2
    with get_pool().connection() as conn, conn.cursor() as cur:
        cur.execute("SELECT id FROM pending_work WHERE status = 'confirmed'")
        live = {r["id"] if isinstance(r, dict) else r[0] for r in cur.fetchall()}
        missing = live - set(ids)
        extra = set(ids) - live
        if missing:
            # 🔴 不静默:有新的 confirmed 条目没被裁定 ⇒ 本脚本已经过期,必须有人补裁
            print(f"[FAIL] 有 confirmed 条目未在 RULINGS 里逐条裁定:{sorted(missing)}")
            return 1
        if extra:
            print(f"[warn] RULINGS 里有已不在 confirmed 的 id(已销账,跳过):{sorted(extra)}")
        n = 0
        for pid, cat, why in RULINGS:
            if pid not in live:
                continue
            cur.execute(
                "UPDATE pending_work SET category = %(c)s WHERE id = %(i)s "
                "AND (category IS DISTINCT FROM %(c)s)",
                {"c": cat, "i": pid},
            )
            n += cur.rowcount
            _ = why  # 理由留在源码里(逐条裁定的产出),不写进表:表里那一格是给机器读的
        # 存量定完类,才把 0181 建的 NOT VALID 约束转成已验证 ——
        # 顺序反过来会有一个无约束窗口(先立规矩压住新写入,再补存量,最后验证)。
        cur.execute("ALTER TABLE pending_work VALIDATE CONSTRAINT ck_pw_confirmed_needs_category")
        conn.commit()
    print(f"[ok] 定类完成 · 本次改写 {n} 行 / 共 {len(RULINGS)} 条裁定 · 约束已 VALIDATE")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
