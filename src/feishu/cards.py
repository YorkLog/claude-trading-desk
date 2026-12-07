"""飞书三层卡片渲染器(A-8.5 阶段 3 v3 · RFC 003 v0.3 决策 D2 + DEC-040 v3 + DEC-046 + B0-12+B0-13 R16+R17)

五模板(全部"完整三层"· 无强制中断短卡 · 无 no_silent_mode)·
RFC 002 钦定 · 红线 9 + 哲学 7(DEC-128 v3 期望值机器三轨)· 系统不做时段静默:
- A 异动类(股价/资金/龙虎榜) · header orange / red(随 urgency)
- B 信息类(公告/研报/新闻) · header blue
- C 机会类(新候选股/机会池) · header green
- D 系统类(运维/基础设施告警 · 原「情绪/Hook」— Hook 随 DEC-065 全砍后语义已死,
  2026-08-21 按真实用途正名[全仓调用 100% 运维零情绪]· DEC-200 §5.6)· 颜色随 urgency
- E 定时类(晨报/午盘/盘后/复盘) · header grey

⚠️ B0-12 R17 + B0-13 R16 钦定(2026-04-29 v7.1)· 重大变更需用户当场拍板
· 详见 docs/archive/master_plan_v2.md 附录 C R16+R17 + master_plan_v2 第 22 章
- 新增 `freshness_grade` 字段(R17 · 4 级时效标 ⚡🕐📅🏛️ · L1 实时 / L2-L3 近期 / L4-L5 滚动 / L6-L7 历史)
- 新增 `confidence_score` 字段(R16 · 1-10 · 4 档颜色 🟢🟡⚪⚫ · 全弹卡)
- 撤回 v7 错版本"低置信不弹卡"(R16 v7.1 钦定 · 顶级投资人就要看 1-2 极低置信度 · 可能错杀 / 不对称机会)
- schema 不做"<5 不发" 拦截 · 渲染层只标颜色 · 投资人自决

A-8.5 阶段 3 v3 钦定(RFC 003 v0.3 + DEC-040 v3 + DEC-046):
- 删除 `actions: list[str]` 字段(RFC line 326 "替换原 actions list[str] · 一个字段够"钦定)
- 新增 `project_action_block: str` 必填字段(markdown · 含 2 元素见 _PROJECT_ACTION_BLOCK_DOC · DEC-057 钦定瘦身 2026-05-06)
- 渲染顺序:数据质量 → 信息层 → 指引层 → project_action_block(替代原动作层)
- alerts.py 三告警的 project_action_block 退化版(只填"⚡ 直接命令"段 · 不带 NEW/EXISTING/Project URL ·
  系统告警不进 Project · D8.5 软约束承认 · 见 DEC-046 升级 C)

视觉差异化(对应红线 9 · 触发权平等但视觉清晰):
- D 模板用 emoji ⛔ + header red 突出 · 但永远三层(信息 + 指引 + project_action_block)
- 删除主方案 11B.5 强制中断短卡子模板(凭感觉错 · 见 L-A8-99)
- 删除 CardPayload.no_silent_mode 字段(凭感觉错)

反偷懒约束:
- CardPayload pydantic frozen · template/urgency 必须枚举 · info_lines/guidance/project_action_block 非空
- confidence_score 1-10 校验(超出抛 ValueError · 不强制必填 · 老调用方兼容)
- freshness_grade 枚举校验(超出抛 ValueError · 不强制必填 · 老调用方兼容)
- model_validator 强制:info_lines/guidance 内每行非空字符串
- project_action_block 内容约束(NEW/EXISTING + Project URL + prompt + 5 大提示)由测试断言层验证 ·
  schema 不耦合内容(避免内容约束膨胀 · 对齐 DEC-046 D8.5 软约束)
- idempotency_key 自动生成(template + info_hash + 60s 窗口) · 防同消息 60s 内重复入队

凭感觉区域(2026-04-25 RFC 002 防"凭感觉" 5 步验证 · 诚实标记):
- header.template 颜色具体可选值(red/blue/green/orange/turquoise/grey 视觉差异)·
  飞书 cardkit 文档没列完整 · 必须 smoke test 5 卡片真发后用户视觉对照确认
- 30KB 卡片上限(JSON 2.0 飞书硬限)对 D 模板三层 + project_action_block 最长内容的实际约束 ·
  必须 smoke test 边界测试
- B0-12+B0-13 凭感觉项立即落定(用户 2026-04-29 钦定):
  4 级时效标 emoji ⚡🕐📅🏛️ = R17 钦定原文 · 4 档置信度颜色 🟢🟡⚪⚫ = R16 钦定原文 ·
  emoji 渲染位置 = title 顶部前缀(凭感觉首版 · 月度审计用户视觉反馈触发 RFC 调位置)
"""

from __future__ import annotations

import hashlib
import json
import time
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

# Top-Tier-Audit v3 钦定(2026-05-05)· F + G 模板新增
# - F · Citadel 风险报告 · header red · 🛡️ 量化风险监控(IV / Greeks / 期指基差 / 杠杆)
# - G · Druckenmiller 反转备忘录 · header purple · 🔄 反共识机会(估值 / 共识反转 / 题材熄火)
CardTemplate = Literal["A", "B", "C", "D", "E", "F", "G", "H"]
CardUrgency = Literal["urgent", "normal", "low"]

# RFC 2026-05-05-task-architecture-v2 决策 D 钦定:Hook priority 字段(标的关系维度)
# - urgent:持仓股 Hook(holdings 表命中)· 飞书顶部置顶 + 红色边框 + 加 🔴 emoji
# - high:候选股 Hook(candidate_pool 表命中)· 飞书顶部 + 黄色边框 + 加 🟡 emoji
# - normal:普通股 Hook(扫盘信号)· 飞书正常推 · 无 emoji
# 跟 urgency 区别:urgency 是事件紧迫性(color)· priority 是用户注意力优先级(置顶/声音)
HookPriority = Literal["urgent", "high", "normal"]

# Top-Tier-Audit v3 钦定(2026-05-05)· HookEventTier 5 档(事件类型维度 · 跟 HookPriority 正交)
# - L1 黑天鹅 · 强制中断 · 任意时段(系统性风险 / 个股暴雷)
# - L2 涨停 · 高优先级(连板 / 一字板 / 反包板)
# - L3 公告 · 中优先级(财报 / 增减持 / 股权激励 / 分红 / 重组)
# - L4 大单 · 低优先级(机构大单 / 北向 / 大宗交易)
# - L5 题材 · 信息层(板块联动 / 题材轮动 / 政策催化)
# plan v1.0 第 X 节钦定(信息密度优化)
HookEventTier = Literal["L1", "L2", "L3", "L4", "L5"]

_EVENT_TIER_TO_EMOJI: dict[HookEventTier, str] = {
    "L1": "🦢",  # 黑天鹅
    "L2": "⚡",  # 涨停
    "L3": "📋",  # 公告
    "L4": "💰",  # 大单
    "L5": "🌊",  # 题材
}

_EVENT_TIER_TO_LABEL: dict[HookEventTier, str] = {
    "L1": "[黑天鹅]",
    "L2": "[涨停]",
    "L3": "[公告]",
    "L4": "[大单]",
    "L5": "[题材]",
}


# B0-12 R17 v7.1 · 数据时效性 4 级标(master_plan_v2 第 22 章 + 9 层时效栈映射):
# - realtime · L1 <1min · MCP stdio fresh fetch
# - recent · L2-L3 24h-7d · WebSearch / 用户侧 MCP
# - rolling · L4-L5 30d-1y · 知识库 / 月度归因
# - historical · L6-L7 3y / 训练数据 · 历史决策档案 / 训练数据(<10% 红线)
FreshnessGrade = Literal["realtime", "recent", "rolling", "historical"]

_FRESHNESS_TO_EMOJI: dict[FreshnessGrade, str] = {
    "realtime": "⚡",
    "recent": "🕐",
    "rolling": "📅",
    "historical": "🏛️",
}

# B0-13 R16 v7.1 · 4 档置信度颜色映射(全弹卡 · 撤回"低置信不弹卡"错版本)
# master_plan_v2 第 22 章钦定:
# - >=8 高 · 🟢 绿 · 顶级投资人快速过 · 1 键展开深度
# - 5-7 中 · 🟡 黄 · 进 Cowork 深度对话(可选)
# - 3-4 低 · ⚪ 灰 · "可能错杀 / 不对称机会 你判断"
# - 1-2 极低 · ⚫ 黑 · "原始信号 · 用户自决是否深挖"

# urgency → 飞书 header.template 颜色映射(对齐主方案 11B 视觉:急=红 · 一般=蓝 · 低=灰)

_TEMPLATE_TO_EMOJI: dict[CardTemplate, str] = {
    "A": "🚨",
    "B": "📰",
    "C": "💡",
    "D": "🔧",  # 系统/运维(原 ⛔ 情绪/Hook · 语义已死 · 2026-08-21 正名)
    "E": "📅",
    "F": "🛡️",  # Citadel 风险报告
    "G": "🔄",  # Druckenmiller 反转备忘录
    "H": "⚡",  # 执行(照做级 · 2026-08-21 新增 · DEC-200 §5.6b)
}

# template → 中文分类标签(卡片 header 第一段)
# Top-Tier-Audit v3 钦定(2026-05-05)· F + G 新增 · D 正名 2026-08-21(见上)
_TEMPLATE_TO_LABEL: dict[CardTemplate, str] = {
    "A": "异动",
    "B": "信息",
    "C": "机会",
    "D": "系统",  # 原「情绪/Hook」· v3 Hook 体系遗语义 · 实际用途 100% 运维告警
    "E": "定时",
    "F": "风险报告",  # Citadel 量化风险
    "G": "反转备忘录",  # Druckenmiller 反共识
    "H": "执行",
}

# idempotency 窗口:同 (template + info_hash) 在此窗口内视为同一条消息(防重复入队)
IDEMPOTENCY_WINDOW_SEC = 60

# 飞书卡片 JSON 2.0 硬上限 30KB(开发文档:request body 不超 30KB · 含模板数据)
# 来源 https://open.feishu.cn/document/server-docs/im-v1/message/create
CARD_CONTENT_MAX_BYTES = 30 * 1024

# project_action_block markdown 2 元素结构(DEC-057 钦定 2026-05-06 · 显式覆盖 RFC 003 v0.3 决策 D2 · 撤销 DEC-046 阶段 4 cards.py D8 5 行渲染未完成项)
# 实装层不强约束格式 · 调用方按需填(系统级告警可退化为"⚡ 直接命令"段)
_PROJECT_ACTION_BLOCK_DOC = """\
📌 **Project 操作**

**该新建 还是 打开已有**:[NEW / EXISTING]
**Project 名**:`<中文 · 跟 PROJECT_NAMING_AUTHORITY.md 7 类对齐 · 如 持仓-XXXXXX-*ST铖昌>`

⚡ **粘下面 prompt 进 Project 对话框**(可一键复制):

```
[完整 prompt 模板 · 含具体问题 + 调用 Skill 顺序 + 反偷懒四件套要求]
```

"""


class CardPayload(BaseModel):
    """飞书卡片输入 · 规则引擎 / 告警调用方填充 · 渲染器消费

    必填:
        template / urgency / title / info_lines / guidance / project_action_block
    可选:
        data_quality_tag(RFC 1-v2 数据质量等级 · None=不显示)

    A-8.5 阶段 3 v3 钦定(RFC 003 v0.3 决策 D2 + DEC-040 v3 + DEC-046):
    - 删除 `actions: list[str]` 字段(替换为 project_action_block markdown)
    - 新增 `project_action_block: str` 必填非空 · 含 4 元素(NEW/EXISTING + Project + URL + prompt + 5 大提示)
    - 内容约束(关键词包含)由测试断言层验证 · schema 不耦合内容
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    template: CardTemplate
    urgency: CardUrgency
    title: str = Field(min_length=1, max_length=200)
    info_lines: list[str] = Field(min_length=1)
    guidance: list[str] = Field(min_length=1)
    project_action_block: str = Field(min_length=1)
    data_quality_tag: str | None = None  # 例:"🟢 绿等级 / 🟡 黄等级 / 🔴 红等级"

    # B0-12 R17 · 4 级时效标(可选 · None 不显示 · 老调用方兼容)
    freshness_grade: FreshnessGrade | None = None
    # B0-13 R16 · 1-10 置信度(可选 · None 不显示 · 4 档颜色映射 · 全弹卡)
    confidence_score: int | None = Field(default=None, ge=1, le=10)
    # RFC 2026-05-05-task-architecture-v2 决策 D · Hook priority(默认 normal · 老调用方兼容)
    # urgent = 持仓股 / high = 候选股 / normal = 普通股
    priority: HookPriority = "normal"
    # Top-Tier-Audit v3 钦定(2026-05-05)· event_tier 事件类型 5 档(可选 · None 老调用方兼容)
    # L1 黑天鹅 / L2 涨停 / L3 公告 / L4 大单 / L5 题材
    event_tier: HookEventTier | None = None
    # 🔴 卡片 2.0 改版(全盘复盘 12-03 · 路 D · 行为表 D-1 / D-2):
    # · `view` = 主卡的结构化版面(数字格 · 表格 · 折叠 · 链接 · 见 `card_kit.build_view_card`)· None ⇒ 通用版面(`build_generic_card`)
    # · `card_key` = 台账键(`send_card` 发送前补上 · 定标题颜色的类别与页脚卡键;调用方不必传)
    view: dict[str, Any] | None = None
    card_key: str | None = None

    @model_validator(mode="after")
    def _check_lines_non_empty_strings(self) -> CardPayload:
        """info_lines / guidance 内每行不允许空字符串 / 纯空白
        project_action_block 整体由 Field(min_length=1) 守 · 内部 markdown 多行格式自由
        freshness_grade / confidence_score 由 Literal / Field(ge=1, le=10) 守
        """
        for field_name in ("info_lines", "guidance"):
            for line in getattr(self, field_name):
                if not line or not line.strip():
                    raise ValueError(f"{field_name} 内不允许空字符串 / 纯空白行")
        if not self.project_action_block.strip():
            raise ValueError("project_action_block 不允许纯空白")
        return self


def compute_idempotency_key(
    template: CardTemplate,
    info_lines: list[str],
    *,
    window_sec: int = IDEMPOTENCY_WINDOW_SEC,
    now: float | None = None,
) -> str:
    """生成幂等 key · 同 (template + info_hash + 时间窗) 视为同一条消息

    window_sec=60 默认 · 同消息内容 60s 内重复调用 push_card 只入队一次
    now 参数:测试可注入固定时间戳;生产传 None 用 time.time()

    注:idempotency_key 只看 template + info_lines · 不看 project_action_block ·
    避免 prompt 模板微调导致去重失效(RFC 003 v0.3 决策 D2 钦定 · 同信息层=同消息)
    """
    if now is None:
        now = time.time()
    window_bucket = int(now // window_sec)
    payload = f"{template}|{window_bucket}|" + "\n".join(info_lines)
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    return f"{template}-{digest[:16]}"


_FRESHNESS_TO_WORD: dict[FreshnessGrade, str] = {
    "realtime": "实时",
    "recent": "近期",
    "rolling": "滚动",
    "historical": "历史",
}


def _freshness_note(payload: CardPayload) -> str | None:
    """B0-12 R17 四级时效标 → 副标题一段(「时效 ⚡ 实时」)· 没填 ⇒ None.

    🔴 卡片 2.0 改版(全盘复盘 12-03 · 路 D · 行为表 D-1):时效标从标题前缀挪到副标题(标题条只放「这张卡是什么」);
    **置信度一律不印**(`carrier.card_no_confidence` · `confidence_score` 字段照收不渲染 · 现役调用方 0 处传它)。
    """
    if payload.freshness_grade is None:
        return None
    return f"时效 {_FRESHNESS_TO_EMOJI[payload.freshness_grade]} {_FRESHNESS_TO_WORD[payload.freshness_grade]}"


def render_card_v2(payload: CardPayload) -> dict[str, Any]:
    """CardPayload → 卡片 JSON 2.0(`card_kit` 零件拼 · 挂了 view 的主卡走 `build_view_card`,其余走 `build_generic_card`).

    🔴 卡片 1.0(一个彩色标题 + 一整块 markdown · 颜色只由 urgency 定)整体退场(行为表 D-1 · 设计稿第 7 部分 4.1):
    标题颜色改按卡的类别固定(卡键族 → 类别 · `card_kit.category_of`)· urgency 改成标签「紧急」· priority 改成标签「持仓 / 候选」。
    """
    from src.feishu import card_kit as ck

    if payload.view and payload.view.get("layout") != "generic":
        view = dict(payload.view)
        if payload.freshness_grade is not None and view.get("subtitle"):
            view["subtitle"] = f"{view['subtitle']} · {_freshness_note(payload)}"
        return ck.build_view_card(
            view,
            title=payload.title,
            template=payload.template,
            card_key=payload.card_key,
            info_lines=payload.info_lines,
            guidance=payload.guidance,
            action_block=payload.project_action_block,
        )
    c = ck.build_generic_card(
        title=payload.title,
        template=payload.template,
        urgency=payload.urgency,
        info_lines=payload.info_lines,
        guidance=payload.guidance,
        action_block=payload.project_action_block,
        data_quality_tag=payload.data_quality_tag,
        priority=payload.priority,
        card_key=payload.card_key,
        links=(payload.view or {}).get("links"),
    )
    note = _freshness_note(payload)
    if note and c.get("header", {}).get("subtitle"):
        c["header"]["subtitle"]["content"] = f"{c['header']['subtitle']['content']} · {note}"
    return c


def render_card(payload: CardPayload) -> dict[str, Any]:
    """把 CardPayload 渲染为 `{"msg_type": "interactive", "card": <卡片 JSON 2.0>}`(旧接口形状 · 内层已是 2.0)."""
    return {"msg_type": "interactive", "card": render_card_v2(payload)}


def render_card_content(payload: CardPayload) -> str:
    """渲染卡片为 lark-oapi message.create 用的 content JSON 字符串(卡片 JSON 2.0)

    校验:输出长度 ≤ 30KB(飞书硬上限)· 超了先由 `card_kit.fit_card` 把折叠里的明细挪成一行指针(不拆卡 · 不静默);
    挪完还超 ⇒ 抛 ValueError(永久错 · render 阶段拦截 · 不让 client 调 SDK 才报)
    """
    try:
        inner = render_card_v2(payload)
    except ValueError as e:
        raise ValueError(f"{e} · template={payload.template} title={payload.title!r}") from e
    s = json.dumps(inner, ensure_ascii=False, separators=(",", ":"))
    size = len(s.encode("utf-8"))
    if size > CARD_CONTENT_MAX_BYTES:
        raise ValueError(
            f"卡片 content 超 30KB · size={size}B max={CARD_CONTENT_MAX_BYTES}B · "
            f"template={payload.template} title={payload.title!r} · "
            "请缩短 info_lines / guidance / project_action_block"
        )
    return s


__all__ = [
    "CARD_CONTENT_MAX_BYTES",
    "IDEMPOTENCY_WINDOW_SEC",
    "CardPayload",
    "CardTemplate",
    "HookEventTier",
    "CardUrgency",
    "FreshnessGrade",
    "compute_idempotency_key",
    "render_card",
    "render_card_content",
]
