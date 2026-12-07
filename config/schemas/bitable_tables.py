"""3 张多维表格 schema 定义(A-8.5 阶段 4 · DEC-040 v3 §2 严格对齐)

3 张表:
- 机会池(opportunity_pool)· 8 字段
- 决策档案(decision_archive)· 10 字段
- 游资 55(traders55)· 7 字段

字段类型代号(飞书 bitable v1):
- 1  · 文本(含长文本)
- 2  · 数字
- 3  · 单选
- 4  · 多选
- 5  · 日期 / 时间(date_formatter 区分)
- 7  · 复选框
- 11 · 用户(@人)

来源:
- DEC-040 v3 §2 字段表
- lark-oapi N.5 .venv/.../bitable/v1/model/app_table_field.py(本地 SDK 实证)
- WebFetch 飞书 app_table_field.create 官方文档 type 数字代号

凭感觉区域(2026-04-26 RFC 002 防"凭感觉" 5 步验证 · 诚实标记):
- "长文本"飞书没独立 type · 用 type=1 + property={} 撑长内容(实测验证)
- 单选 options 的 color 取值 0-15(飞书内部颜色映射)· 不指定走默认配色
- 时间 vs 日期 都是 type=5 · 用 property["date_formatter"] 区分(yyyy-MM-dd vs yyyy-MM-dd HH:mm)

每张表的 schema 数据结构:
- table_name: str · 飞书内表格显示名(创建 app 时同时设)
- fields: list[FieldDef] · 字段定义列表(顺序即表格列顺序)
- description: str · 给 setup 脚本注释用
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class FieldDef:
    """单个字段定义 · 喂给 lark-oapi AppTableField.builder()

    field_name : 飞书内字段显示名(中文 OK)
    type       : 字段类型代号(1/2/3/4/5/7/11 见模块顶部说明)
    property   : 子配置(单选 options / 数字 formatter / 日期 date_formatter / 用户 multiple)
                 None = 走类型默认(等价于不传 property)

    注:lark-oapi AppTableField.property 字段允许任意 dict · 飞书后端按 type 解释
    """

    field_name: str
    type: int
    property: dict[str, Any] | None = None
    description: str = ""


@dataclass(frozen=True)
class TableSchema:
    """单张表 schema · setup_feishu_collab.py 创建多维表格 + 字段时用"""

    key: str  # 内部标识(对应 feishu.yaml token 字段名)
    feishu_app_name: str  # 飞书内多维表格显示名(中文)
    feishu_default_table_name: str  # 表格内"默认数据表"名(中文)
    fields: list[FieldDef]
    description: str = ""

    def field_count(self) -> int:
        return len(self.fields)


# ============= 表 1 · 机会池(opportunity_pool)=============
# DEC-040 v3 §2 表 1
OPPORTUNITY_POOL = TableSchema(
    key="opportunity_pool",
    feishu_app_name="中国投资·机会池",
    feishu_default_table_name="候选股池",
    description="候选股池 · 用户在飞书直接打标签 · 系统读回 PG · 不再推该股同类提醒",
    fields=[
        FieldDef("股票代码", 1, description="600519 / 000001 / 688256"),
        FieldDef("股票名称", 1, description="贵州茅台 / 平安银行"),
        FieldDef(
            "加入日期",
            5,
            property={"date_formatter": "yyyy-MM-dd", "auto_fill": False},
            description="候选股加入候选池的日期",
        ),
        FieldDef(
            "加入来源",
            3,
            property={
                "options": [
                    {"name": "系统推送"},
                    {"name": "用户手动"},
                    {"name": "朋友推荐"},
                    {"name": "Skill 38 输出"},
                ]
            },
            description="候选股的来源渠道",
        ),
        FieldDef(
            "用户状态",
            3,
            property={
                "options": [
                    {"name": "关注"},
                    {"name": "已淘汰"},
                    {"name": "待研究"},
                    {"name": "已建仓"},
                    {"name": "已退出"},
                ]
            },
            description="用户对该候选股的态度 · 系统读回不再推",
        ),
        FieldDef(
            "当前价",
            2,
            property={"formatter": "0.00"},
            description="自动同步 PG · 每 5 分钟",
        ),
        FieldDef(
            "市值",
            2,
            property={"formatter": "0"},
            description="自动同步 · 单位元",
        ),
        FieldDef("简短理由", 1, description="用户写一两句 / 系统填 Skill 38 摘要"),
    ],
)


# ============= 表 2 · 决策档案(decision_archive)=============
# DEC-040 v3 §2 表 2
DECISION_ARCHIVE = TableSchema(
    key="decision_archive",
    feishu_app_name="中国投资·决策档案",
    feishu_default_table_name="决策记录",
    description="决策完整档案 · Skill 输出 + 用户最终决定 + T+5/T+20 浮盈 + 复盘备注",
    fields=[
        FieldDef("决策 ID", 1, description="UUID · 对齐 PG decisions.id"),
        FieldDef(
            "时间",
            5,
            property={"date_formatter": "yyyy-MM-dd HH:mm", "auto_fill": False},
            description="决策时间(含时分)",
        ),
        FieldDef("股票", 1, description="600519 贵州茅台"),
        FieldDef(
            "决策类型",
            3,
            property={
                "options": [
                    {"name": "买入"},
                    {"name": "卖出"},
                    {"name": "加仓"},
                    {"name": "减仓"},
                    {"name": "观望"},
                ]
            },
        ),
        FieldDef("Skill 输出摘要", 1, description="Skill 38/59 等输出的核心结论"),
        FieldDef(
            "用户最终决定",
            3,
            property={
                "options": [
                    {"name": "采纳"},
                    {"name": "拒绝"},
                    {"name": "推迟"},
                ]
            },
        ),
        FieldDef(
            "浮盈 T+5",
            2,
            property={"formatter": "0.00%"},
            description="T+5 浮盈(自动回填 · A-9 之后)",
        ),
        FieldDef(
            "浮盈 T+20",
            2,
            property={"formatter": "0.00%"},
            description="T+20 浮盈(自动回填)",
        ),
        FieldDef(
            "复盘备注",
            1,
            description="用户在飞书直接编辑 · 系统读回 PG decisions.review_notes",
        ),
        FieldDef(
            "复盘标签",
            4,
            property={
                "options": [
                    {"name": "FOMO"},
                    {"name": "太冲动"},
                    {"name": "应该再等"},
                    {"name": "完美执行"},
                    {"name": "漏机会"},
                    {"name": "重蹈覆辙"},
                    {"name": "纪律执行"},
                ]
            },
        ),
    ],
)


# ============= 表 3 · 游资 55(traders55)=============
# DEC-040 v3 §2 表 3 · 跟 B-3 阶段 traders 表对应
TRADERS55 = TableSchema(
    key="traders55",
    feishu_app_name="中国投资·游资 55",
    feishu_default_table_name="游资关注列表",
    description="55 个游资画像 · 用户关注 / 取关 · 系统读回 PG traders.user_attention",
    fields=[
        FieldDef("游资名称", 1, description="赵老哥 / 方新侠"),
        FieldDef("主席位", 1, description="拉萨团结路 / 方新村"),
        FieldDef(
            "阶段",
            3,
            property={
                "options": [
                    {"name": "超一线"},
                    {"name": "一线"},
                    {"name": "机构"},
                    {"name": "二线活跃池"},
                ]
            },
        ),
        FieldDef(
            "状态",
            3,
            property={
                "options": [
                    {"name": "热手期"},
                    {"name": "冷手期"},
                    {"name": "观察期"},
                ]
            },
        ),
        FieldDef(
            "用户关注",
            7,
            description="复选框 · 取消勾 = 取关 · 系统读回 PG traders.user_attention",
        ),
        FieldDef(
            "最近 7 天动作数",
            2,
            property={"formatter": "0"},
            description="自动同步 PG actions",
        ),
        FieldDef(
            "最近 N 笔动作",
            1,
            description="格式:2026-04-25 买入 XXXXXX 茅台 N 亿(自动同步)",
        ),
    ],
)


# 全部表清单 · setup 脚本批量遍历
ALL_TABLES: list[TableSchema] = [OPPORTUNITY_POOL, DECISION_ARCHIVE, TRADERS55]


__all__ = [
    "ALL_TABLES",
    "DECISION_ARCHIVE",
    "FieldDef",
    "OPPORTUNITY_POOL",
    "TRADERS55",
    "TableSchema",
]
