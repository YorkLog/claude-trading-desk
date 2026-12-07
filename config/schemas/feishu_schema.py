"""feishu.yaml 的 pydantic schema(A-8.5 阶段 4 · DEC-040 v3 档 2 协同 + RFC 003 v0.3)

阶段 3 v2 字段(已就位 · 沿用):
- receive_id_type / rate_limit_qps / timeout_sec / client_retry_n / client_retry_base
- daemon_interval_sec / daemon_max_retries / daemon_total_window_sec
- undelivered_log_path / undelivered_db_path / session_opener_lookback_hours

阶段 4 档 2 协同新增字段(2026-04-26):
- folder_token · 飞书云空间根 folder(None=机器人个人空间根)
- bitable_*_app_token × 3(机会池 / 决策档案 / 游资 55)· setup_feishu_collab.py 自动建后写入
- docs_*_id × 3(操作手册 / 复盘 / 投资哲学)· 同上
- ws_enabled · 长连接 ws_client 是否启动(默认 False · 真测时改 True)
- ws_card_action_enabled · 卡片回调是否注册(依赖 ws_enabled)
- sync_interval_sec · PG ↔ 飞书双向同步 daemon 轮询间隔(60s · DEC-040 决策 E)
- bitable_record_delay_sec · 单条 record.create 间隔(0.2s · 防 1254291 写冲突)
- bitable_default_time_zone · 创建多维表格默认时区(Asia/Shanghai)

文档:
- bitable.app.create     https://open.feishu.cn/document/server-docs/docs/bitable-v1/app/create
- docx.document.create   https://open.feishu.cn/document/server-docs/docs/docs/docx-v1/document/create
- drive.permission_member.create https://open.feishu.cn/document/server-docs/docs/drive-v1/permission/permission-member/create

反偷懒:
- 所有数值有 ge / le · 防误配死循环
- 6 个 token 字段允许 None(初始 placeholder) · 但 setup 后必须有值否则 collab 模块拒跑
- ws_card_action_enabled=True 必须 ws_enabled=True(model_validator)
- sync_interval_sec ≥ 30(防短间隔 hammered 飞书 API)
- bitable_record_delay_sec ≥ 0.1(防 1254291 写冲突)
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, model_validator

ReceiveIdType = Literal["open_id", "user_id", "union_id", "email", "chat_id"]


class FeishuConfigSchema(BaseModel):
    """config/feishu.yaml 顶层 schema"""

    receive_id_type: ReceiveIdType = "open_id"
    # 群镜像双发(2026-07-28 用户拍板"全部卡都发")· 每张卡主发单聊成功后
    # 逐个镜像到这些群(receive_id_type 固定 chat_id)· 空列表 = 不镜像(默认)
    # 群失败不影响主发 · 详见 src/feishu/client.py push_card 第 6 步
    group_chat_ids: list[str] = Field(default_factory=list)
    rate_limit_qps: float = Field(default=0.2, gt=0, le=5.0)
    timeout_sec: float = Field(default=5.0, gt=0, le=60)
    client_retry_n: int = Field(default=3, ge=0, le=10)
    client_retry_base: float = Field(default=1.0, ge=0, le=10)
    daemon_interval_sec: int = Field(default=10, ge=1, le=300)
    daemon_max_retries: int = Field(default=15, ge=1, le=30)
    daemon_total_window_sec: int = Field(default=600, ge=60, le=3600)
    undelivered_log_path: str = Field(default="logs/undelivered/undelivered.log", min_length=1)
    undelivered_db_path: str = Field(default="data/undelivered.db", min_length=1)
    session_opener_lookback_hours: int = Field(default=24, ge=1, le=168)

    # ⭐ 2026-08-28(用户提出)· 卡片推送成功后,把**产生这张卡的源文件**(.md/.html)
    #    作为附件补发一条 —— 治「卡片 30KB 硬上限 ⇒ 手机上永远只看得到半份结论」。
    #    best-effort:附件失败只 warning,绝不让卡片进重试队列(会造成重复卡)。
    #    默认 False:每张卡多一条消息属偏好不属对错,开不开由用户定。
    attach_source_file: bool = False

    # ----- 阶段 4 档 2 协同新增(DEC-040 v3 + RFC 003 v0.3)-----

    # 飞书云空间根 folder · None = 机器人个人空间根(setup 自动建会建在根)
    folder_token: str | None = None

    # 多维表格 3 个 app_token + 配套 default_table_id(setup 自动建后写入 · 初始 None)
    bitable_opportunity_pool_app_token: str | None = None
    bitable_opportunity_pool_default_table_id: str | None = None
    bitable_decision_archive_app_token: str | None = None
    bitable_decision_archive_default_table_id: str | None = None
    bitable_traders55_app_token: str | None = None
    bitable_traders55_default_table_id: str | None = None

    # 飞书文档 3 个 document_id(setup 自动建后写入 · 初始 None)
    docs_operation_manual_id: str | None = None
    docs_review_id: str | None = None
    docs_philosophy_id: str | None = None

    # 知识空间(wiki · 用户在飞书 App 手建后给 Claude space_id)
    # space_id 是数字串(如 "7632952417767673051")
    # 3 docx move 进 wiki 后 wiki_node_token 也会写入(便于查 · 不必必填)
    wiki_space_id: str | None = None
    # 父节点 token · 飞书 wiki 不支持加机器人为空间级成员 · 但可以给某节点机器人"可管理"权限 ·
    # 然后 move_docs_to_wiki(parent_wiki_token=该节点) 就能成功(2026-04-26 实测发现)
    # 用法:用户在飞书 App 创建一个空间根节点 · 把机器人加为该节点"可管理" · 把 token 配这里
    wiki_parent_node_token: str | None = None
    wiki_operation_manual_node_token: str | None = None
    wiki_review_node_token: str | None = None
    wiki_philosophy_node_token: str | None = None

    # 长连接 ws_client 开关(默认 False · 真测时改 True · 启动后台线程跑)
    ws_enabled: bool = False
    # 卡片回调是否注册(依赖 ws_enabled · ws=False 时 card_action 无意义)
    ws_card_action_enabled: bool = False

    # PG ↔ 飞书双向同步 daemon 轮询间隔(60s · DEC-040 决策 E)
    sync_interval_sec: int = Field(default=60, ge=30, le=600)

    # 单条 record.create 间隔 · 防 1254291 写冲突(决策 6 + 7)
    bitable_record_delay_sec: float = Field(default=0.2, ge=0.1, le=2.0)

    # 创建多维表格默认时区(create_app 用)
    bitable_default_time_zone: str = Field(default="Asia/Shanghai", min_length=1)

    @model_validator(mode="after")
    def _check_ws_dependency(self) -> FeishuConfigSchema:
        """ws_card_action_enabled=True 必须 ws_enabled=True · 配置一致性"""
        if self.ws_card_action_enabled and not self.ws_enabled:
            raise ValueError(
                "ws_card_action_enabled=True 必须 ws_enabled=True · 卡片回调依赖长连接接收事件"
            )
        return self

    @model_validator(mode="after")
    def _check_group_chat_ids(self) -> FeishuConfigSchema:
        """group_chat_ids 每项必须是 oc_ 开头的群 chat_id · 防误配 open_id 导致发送期永久错"""
        for cid in self.group_chat_ids:
            if not cid.startswith("oc_"):
                raise ValueError(
                    f"group_chat_ids 项 {cid!r} 不是群 chat_id(必须 oc_ 开头)· "
                    "open_id/user_id 不允许配在镜像群列表"
                )
        return self


__all__ = ["FeishuConfigSchema", "ReceiveIdType"]
