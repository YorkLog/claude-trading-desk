"""飞书多维表格 OpenAPI 包装(A-8.5 阶段 4 · DEC-040 v3 决策 D §2)

公开 API:
- create_app(name, time_zone, folder_token, ...) → CreateAppResult
  调 bitable.v1.app.create · 返回 app_token + url + default_table_id

- rename_default_table(app_token, table_id, new_name)
  调 bitable.v1.app_table.patch · 改默认表名为业务标识(如"候选股池")

- create_field(app_token, table_id, field_def) → str(field_id)
  调 bitable.v1.app_table_field.create · 按 FieldDef 建一字段(含 type / property)

- create_record(app_token, table_id, fields) → str(record_id)
  调 bitable.v1.app_table_record.create · 单条写入 + 0.2s delay 防 1254291

- list_records(app_token, table_id, filter, page_size) → list[Record]
  调 bitable.v1.app_table_record.list · 分页查询 · sync.py 双向同步用

- update_record(app_token, table_id, record_id, fields)
  调 bitable.v1.app_table_record.update

- delete_record(app_token, table_id, record_id)
  调 bitable.v1.app_table_record.delete

- add_collaborator(token, member_id, perm, member_type="openid", file_type="bitable")
  调 drive.v1.permission_member.create · 把用户加为机器人建的多维表格协作者
  注:同一函数也用于 docs.py(file_type="docx" + token=document_id)

错误分类(client.py 同款):
- 永久错(_BITABLE_PERMANENT_CODES)→ 抛 BitableError(root_cause 含"永久错")
- 瞬时错(_BITABLE_RETRYABLE_CODES + 未知 code) → 内置 retry 3 次指数退避 · 用尽抛瞬时错

错误码来源:
- bitable.app.create  https://open.feishu.cn/document/server-docs/docs/bitable-v1/app/create
- bitable.app_table_field.create  https://open.feishu.cn/document/server-docs/docs/bitable-v1/app-table-field/create
- 通用错码  https://open.feishu.cn/document/server-docs/api-call-guide/generic-error-code

凭感觉区域(2026-04-26 RFC 002 防"凭感觉" 5 步验证 · 诚实标记):
- drive.permission_member.create 的 type 字段值 "bitable" vs "doc" vs "docx" SDK 没列举 ·
  WebFetch 飞书官方文档 4 次都没明确列举 · 真测确认
- BaseMember.member_type 取值 "openid" vs "open_id" 飞书 SDK 命名混乱 · 真测确认
- record.fields 字典的 value 类型(str / list[str] / int / dict 含 link / 用户 list)
  没有完整文档 · 简单字段(单选 = str / 多选 = list[str] / 日期 = int 毫秒)实测验证
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

import lark_oapi as lark
from lark_oapi.api.bitable.v1 import (
    AppTableField,
    AppTableRecord,
    AppTableViewProperty,
    AppTableViewPropertyFilterInfo,
    AppTableViewPropertyFilterInfoCondition,
    CreateAppRequest,
    CreateAppResponse,
    CreateAppTableFieldRequest,
    CreateAppTableFieldResponse,
    CreateAppTableRecordRequest,
    CreateAppTableRecordResponse,
    CreateAppTableViewRequest,
    CreateAppTableViewResponse,
    DeleteAppTableRecordRequest,
    DeleteAppTableRecordResponse,
    ListAppTableFieldRequest,
    ListAppTableFieldResponse,
    ListAppTableRecordRequest,
    ListAppTableRecordResponse,
    ListAppTableViewRequest,
    ListAppTableViewResponse,
    PatchAppTableRequest,
    PatchAppTableRequestBody,
    PatchAppTableResponse,
    PatchAppTableViewRequest,
    PatchAppTableViewRequestBody,
    PatchAppTableViewResponse,
    ReqApp,
    ReqView,
    UpdateAppTableRecordRequest,
    UpdateAppTableRecordResponse,
)
from lark_oapi.api.drive.v1 import (
    BaseMember,
    CreatePermissionMemberRequest,
    CreatePermissionMemberResponse,
)

from config.schemas.bitable_tables import FieldDef
from src.core.exceptions import ChinaInvestError
from src.core.logging import get_logger
from src.feishu.client import _ClientCache, _resolve_secret, load_feishu_config

logger = get_logger("feishu")


# ====== 错误体系 ======


class BitableError(ChinaInvestError):
    """多维表格调用失败基类(永久错 + 瞬时错重试用尽)"""


# 永久错 · 立即抛 · 不重试
_BITABLE_PERMANENT_CODES: frozenset[int] = frozenset(
    {
        1254013,  # table_id 无效
        1254014,  # 字段名重复
        1254015,  # 字段不存在
        1254028,  # 字段名为空
        1254029,  # 字段名格式错
        1254031,  # 名称超 255 字符
        1254037,  # client_token 无效(uuid v4)
        1254100,  # 表数量超限(>100)
        1254105,  # 字段数量超限
        1254302,  # 权限不足(需要管理权限)
        1254701,  # 云空间节点无权限
        1254702,  # 云空间节点不存在
    }
)

# 瞬时错 · 重试
_BITABLE_RETRYABLE_CODES: frozenset[int] = frozenset(
    {
        1254291,  # 并发写冲突
        99991400,  # 限频
        99991663,  # tenant token 过期
    }
)

# 内置 retry 配置(瞬时错)
_RETRY_MAX = 3
_RETRY_BASE_SEC = 0.5  # 0.5 / 1.0 / 2.0 秒


# ====== 数据结构 ======


@dataclass(frozen=True)
class CreateAppResult:
    """bitable.app.create 返回值结构(对齐 lark-oapi App 类)"""

    app_token: str
    name: str
    folder_token: str | None
    url: str | None
    default_table_id: str
    time_zone: str | None


@dataclass(frozen=True)
class BitableRecord:
    """list_records 返回的单条 record"""

    record_id: str
    fields: dict[str, Any]


@dataclass(frozen=True)
class BitableField:
    """list_fields 返回的字段元信息

    property: 字段配置 dict
        - 单选/多选:含 options 列表 · 每条 {"name": "关注", "id": "opt8mMFDb0", "color": 0}
        - 数字:含 formatter(如 "0.00")
        - 日期:含 date_formatter
        - 用户:含 multiple
    """

    field_id: str
    field_name: str
    field_type: int
    property: dict[str, Any] | None = None


@dataclass(frozen=True)
class BitableViewFilterCondition:
    """视图 filter 单条件 · 给 patch_view_property 用

    field_id : 必填 · 通过 list_fields 查
    operator : "is" / "isNot" / "contains" / "doesNotContain" / "isGreater" /
               "isGreaterEqual" / "isLess" / "isLessEqual"
               注:isEmpty / isNotEmpty 飞书 view filter 实测不支持(1254001)· 用其他逻辑替代
    value    : JSON 编码字符串 · 飞书侧规则(2026-04-26 实测确认):
                 单选 "is" : '["opt_id"]' ⚠️ 必须用 option_id 不是 option_name
                              (如 '["opt8mMFDb0"]' 而非 '["关注"]')
                 复选框 "is" : '[true]' 或 '[false]' ⚠️ JSON bool · 不是字符串
                              (如 '[true]' 而非 '["true"]')
                 时间 "is" 预设 : '["CurrentWeek"]' / '["Today"]' / '["CurrentMonth"]'
                 时间 "isGreater" : '["ExactDate","1642672432000"]' (ms 时间戳)
                 数字 "isGreater" : '["5"]' (字符串数字)
                 文本 "is"/"contains" : '["关键词"]'
    """

    field_id: str
    operator: str
    value: str


@dataclass(frozen=True)
class BitableViewSpec:
    """视图配置 spec · setup 脚本用 · 一次性建 + patch

    view_name        : 视图名
    view_type        : "grid"(网格)/ "kanban"(看板)/ "form"(表单)/ "gallery"(图册)/ "gantt"(甘特)
    filter_conditions: 过滤条件列表(空 → 不过滤 · 显示全部)
    filter_conjunction: "and" / "or"(多条件时)
    hidden_field_ids : 隐藏字段 ID 列表(空 → 显示全部)
    """

    view_name: str
    view_type: str = "grid"
    filter_conditions: tuple[BitableViewFilterCondition, ...] = ()
    filter_conjunction: str = "and"
    hidden_field_ids: tuple[str, ...] = ()


# ====== 内部工具 ======


def _get_client() -> lark.Client:
    """从 client.py 复用 _ClientCache 单例 lark.Client(共享 token 缓存)"""
    app_id = _resolve_secret("feishu_app_id", "企业自建应用 App ID")
    app_secret = _resolve_secret("feishu_app_secret", "企业自建应用 App Secret")
    return _ClientCache.get(app_id, app_secret)


def _classify_error(code: int, msg: str, op: str) -> tuple[str, bool]:
    """飞书 code → (kind, is_retryable)

    kind ∈ {"permanent", "retryable_known", "retryable_unknown"}
    """
    if code in _BITABLE_PERMANENT_CODES:
        return "permanent", False
    if code in _BITABLE_RETRYABLE_CODES:
        return "retryable_known", True
    logger.warning(f"bitable_unknown_code op={op} code={code} msg={msg!r} · 默认按瞬时错重试")
    return "retryable_unknown", True


def _raise_or_retry(code: int, msg: str, log_id: str, op: str, attempt: int) -> None:
    """非 0 code 的统一处理:永久错立即抛 · 瞬时错记录后让上层 retry(用 sentinel 异常)

    上层捕获 _RetryableBitableError 后做指数退避 · 重试 · 用尽抛 BitableError
    """
    kind, _ = _classify_error(code, msg, op)
    if kind == "permanent":
        raise BitableError(
            component="feishu/bitable",
            operation=op,
            root_cause=(
                f"永久错 code={code} msg={msg!r} log_id={log_id} · 不重试 · "
                "参考飞书 bitable v1 错误码表"
            ),
        )
    raise _RetryableBitableError(
        component="feishu/bitable",
        operation=op,
        root_cause=(f"瞬时错 code={code} msg={msg!r} log_id={log_id} attempt={attempt}"),
    )


class _RetryableBitableError(BitableError):
    """内部 sentinel · 标记瞬时错(上层 retry 循环识别)"""


def _send_with_retry(call_fn: Any, op: str) -> Any:
    """统一的 retry 包装 · call_fn 是无参 callable 返回 lark response

    瞬时错指数退避(0.5 / 1.0 / 2.0 秒) · 永久错立即抛 · 用尽抛 BitableError(瞬时)

    注:client.acquire_rate_token 由调用方自行决定(通常 setup 一次性建 6 对象不需要限速 ·
        record write 高频时由 sync.py 批量层加 0.2s delay)
    """
    last_err: _RetryableBitableError | None = None
    for attempt in range(_RETRY_MAX + 1):
        if attempt > 0:
            time.sleep(_RETRY_BASE_SEC * (2 ** (attempt - 1)))
        try:
            response = call_fn()
        except Exception as e:  # noqa: BLE001 · lark-oapi 异常类型不全
            # 网络抖动 / SDK 内部异常 → 当瞬时错让上层 retry
            last_err = _RetryableBitableError(
                component="feishu/bitable",
                operation=op,
                root_cause=f"lark-oapi raised · {type(e).__name__}: {e}",
            )
            logger.warning(f"bitable retry op={op} attempt={attempt + 1} err={e!r}")
            continue

        if response.success():
            if attempt > 0:
                logger.info(f"bitable success after retry op={op} attempt={attempt}")
            return response

        code = int(response.code or -1)
        msg = str(response.msg or "")
        log_id = response.get_log_id() or ""
        try:
            _raise_or_retry(code, msg, log_id, op, attempt)
        except _RetryableBitableError as e:
            last_err = e
            logger.warning(f"bitable retry op={op} attempt={attempt + 1} err={e.root_cause}")
            continue

    last_root = last_err.root_cause if last_err is not None else "<no last_err>"
    raise BitableError(
        component="feishu/bitable",
        operation=op,
        root_cause=f"瞬时错重试 {_RETRY_MAX} 次仍失败 · last_err={last_root}",
    )


# ====== 公开 API ======


def create_app(
    name: str,
    *,
    time_zone: str | None = None,
    folder_token: str | None = None,
) -> CreateAppResult:
    """创建多维表格 · 返回 app_token 等

    name        : 多维表格显示名(中文 OK · ≤ 255 字符)
    time_zone   : 时区(如 Asia/Shanghai)· None 则用 feishu.yaml 默认
    folder_token: 云空间 folder · None = 机器人个人空间根
    """
    if time_zone is None:
        time_zone = load_feishu_config().bitable_default_time_zone

    client = _get_client()
    req_app = ReqApp.builder().name(name).time_zone(time_zone)
    if folder_token is not None:
        req_app = req_app.folder_token(folder_token)
    request = CreateAppRequest.builder().request_body(req_app.build()).build()

    def _call() -> CreateAppResponse:
        return client.bitable.v1.app.create(request)

    response: CreateAppResponse = _send_with_retry(_call, op="create_app")
    if response.data is None or response.data.app is None:
        raise BitableError(
            component="feishu/bitable",
            operation="create_app",
            root_cause="永久错 · 飞书返回 success 但 data.app 为 None(异常返回)",
        )
    app = response.data.app
    if not app.app_token or not app.default_table_id:
        raise BitableError(
            component="feishu/bitable",
            operation="create_app",
            root_cause=(
                f"永久错 · app_token / default_table_id 缺失 · "
                f"app_token={app.app_token!r} default_table_id={app.default_table_id!r}"
            ),
        )
    logger.info(
        f"bitable_create_app · ok name={name!r} app_token={app.app_token} "
        f"default_table_id={app.default_table_id} url={app.url}"
    )
    return CreateAppResult(
        app_token=app.app_token,
        name=app.name or name,
        folder_token=app.folder_token,
        url=app.url,
        default_table_id=app.default_table_id,
        time_zone=app.time_zone,
    )


def rename_default_table(app_token: str, table_id: str, new_name: str) -> None:
    """改默认数据表名(setup 用 · 把"数据表 1"改成"候选股池"等业务名)"""
    client = _get_client()
    body = PatchAppTableRequestBody.builder().name(new_name).build()
    request = (
        PatchAppTableRequest.builder()
        .app_token(app_token)
        .table_id(table_id)
        .request_body(body)
        .build()
    )

    def _call() -> PatchAppTableResponse:
        return client.bitable.v1.app_table.patch(request)

    _send_with_retry(_call, op=f"rename_default_table({table_id})")
    logger.info(
        f"bitable_rename_table · ok app_token={app_token} table_id={table_id} new={new_name!r}"
    )


def create_field(app_token: str, table_id: str, field_def: FieldDef) -> str:
    """建一个字段 · 返回 field_id

    field_def : config/schemas/bitable_tables.py FieldDef(field_name + type + property)
    """
    client = _get_client()
    builder = AppTableField.builder().field_name(field_def.field_name).type(field_def.type)
    if field_def.property is not None:
        builder = builder.property(field_def.property)
    body = builder.build()

    request = (
        CreateAppTableFieldRequest.builder()
        .app_token(app_token)
        .table_id(table_id)
        .request_body(body)
        .build()
    )

    def _call() -> CreateAppTableFieldResponse:
        return client.bitable.v1.app_table_field.create(request)

    response: CreateAppTableFieldResponse = _send_with_retry(
        _call, op=f"create_field({field_def.field_name})"
    )
    if response.data is None or response.data.field is None or not response.data.field.field_id:
        raise BitableError(
            component="feishu/bitable",
            operation=f"create_field({field_def.field_name})",
            root_cause="永久错 · 飞书返回 success 但 data.field.field_id 缺失",
        )
    field_id = response.data.field.field_id
    logger.info(
        f"bitable_create_field · ok name={field_def.field_name!r} "
        f"type={field_def.type} field_id={field_id}"
    )
    return field_id


def create_record(
    app_token: str,
    table_id: str,
    fields: dict[str, Any],
    *,
    delay_sec: float | None = None,
) -> str:
    """单条写入 · 返回 record_id

    fields    : 字段名 → 值字典(单选 = str / 多选 = list[str] / 日期 = int 毫秒 / 数字 = float)
    delay_sec : 写完后 sleep · 防 1254291 写冲突 · None 则用 feishu.yaml 默认 0.2s
    """
    if delay_sec is None:
        delay_sec = load_feishu_config().bitable_record_delay_sec

    client = _get_client()
    record = AppTableRecord.builder().fields(fields).build()
    request = (
        CreateAppTableRecordRequest.builder()
        .app_token(app_token)
        .table_id(table_id)
        .request_body(record)
        .build()
    )

    def _call() -> CreateAppTableRecordResponse:
        return client.bitable.v1.app_table_record.create(request)

    response: CreateAppTableRecordResponse = _send_with_retry(_call, op="create_record")
    if response.data is None or response.data.record is None or not response.data.record.record_id:
        raise BitableError(
            component="feishu/bitable",
            operation="create_record",
            root_cause="永久错 · 飞书返回 success 但 data.record.record_id 缺失",
        )
    record_id = response.data.record.record_id
    if delay_sec > 0:
        time.sleep(delay_sec)
    logger.debug(
        f"bitable_create_record · ok record_id={record_id} fields_keys={list(fields.keys())}"
    )
    return record_id


def list_records(
    app_token: str,
    table_id: str,
    *,
    page_size: int = 100,
    filter_expr: str | None = None,
) -> list[BitableRecord]:
    """分页拉取所有 records(自动翻页 · 不分页返回 list)

    page_size  : 单页条数 ≤ 500
    filter_expr: 飞书 filter 表达式(可选)· None 拉全表
    """
    client = _get_client()
    all_records: list[BitableRecord] = []
    page_token: str | None = None

    while True:
        builder = (
            ListAppTableRecordRequest.builder()
            .app_token(app_token)
            .table_id(table_id)
            .page_size(page_size)
        )
        if filter_expr is not None:
            builder = builder.filter(filter_expr)
        if page_token is not None:
            builder = builder.page_token(page_token)
        request = builder.build()

        def _call(req: ListAppTableRecordRequest = request) -> ListAppTableRecordResponse:
            return client.bitable.v1.app_table_record.list(req)

        response: ListAppTableRecordResponse = _send_with_retry(_call, op="list_records")
        if response.data is None:
            break

        items = response.data.items or []
        for item in items:
            if not item.record_id:
                continue
            all_records.append(BitableRecord(record_id=item.record_id, fields=item.fields or {}))

        if not response.data.has_more:
            break
        page_token = response.data.page_token
        if page_token is None:
            break

    logger.info(
        f"bitable_list_records · ok table_id={table_id} count={len(all_records)} "
        f"filter={filter_expr!r}"
    )
    return all_records


def update_record(
    app_token: str,
    table_id: str,
    record_id: str,
    fields: dict[str, Any],
) -> None:
    """更新一条 record · 只更新指定字段(其他字段保留)"""
    client = _get_client()
    record = AppTableRecord.builder().fields(fields).build()
    request = (
        UpdateAppTableRecordRequest.builder()
        .app_token(app_token)
        .table_id(table_id)
        .record_id(record_id)
        .request_body(record)
        .build()
    )

    def _call() -> UpdateAppTableRecordResponse:
        return client.bitable.v1.app_table_record.update(request)

    _send_with_retry(_call, op=f"update_record({record_id})")
    logger.debug(
        f"bitable_update_record · ok record_id={record_id} fields_keys={list(fields.keys())}"
    )


def delete_record(app_token: str, table_id: str, record_id: str) -> None:
    """删除一条 record"""
    client = _get_client()
    request = (
        DeleteAppTableRecordRequest.builder()
        .app_token(app_token)
        .table_id(table_id)
        .record_id(record_id)
        .build()
    )

    def _call() -> DeleteAppTableRecordResponse:
        return client.bitable.v1.app_table_record.delete(request)

    _send_with_retry(_call, op=f"delete_record({record_id})")
    logger.info(f"bitable_delete_record · ok record_id={record_id}")


def list_fields(app_token: str, table_id: str) -> list[BitableField]:
    """列出表的所有字段 · 返回 BitableField 列表

    用途:setup 脚本根据字段名查 field_id(配 view filter 时必需)
    """
    client = _get_client()
    all_fields: list[BitableField] = []
    page_token: str | None = None

    while True:
        builder = (
            ListAppTableFieldRequest.builder()
            .app_token(app_token)
            .table_id(table_id)
            .page_size(100)
        )
        if page_token is not None:
            builder = builder.page_token(page_token)
        request = builder.build()

        def _call(req: ListAppTableFieldRequest = request) -> ListAppTableFieldResponse:
            return client.bitable.v1.app_table_field.list(req)

        response: ListAppTableFieldResponse = _send_with_retry(_call, op="list_fields")
        if response.data is None:
            break
        items = response.data.items or []
        for f in items:
            if not f.field_id or not f.field_name or f.type is None:
                continue
            # property 转 dict(lark SDK 用 AppTableFieldProperty 对象 · 我们要 dict 便于查 options)
            prop_dict: dict[str, Any] | None = None
            if f.property is not None:
                try:
                    prop_dict = lark.JSON.unmarshal(lark.JSON.marshal(f.property), dict)
                except Exception:  # noqa: BLE001 · marshal 失败回退 None
                    prop_dict = None
            all_fields.append(
                BitableField(
                    field_id=f.field_id,
                    field_name=f.field_name,
                    field_type=f.type,
                    property=prop_dict,
                )
            )
        if not response.data.has_more:
            break
        page_token = response.data.page_token
        if page_token is None:
            break

    logger.info(f"bitable_list_fields · ok table_id={table_id} count={len(all_fields)}")
    return all_fields


def list_views(app_token: str, table_id: str) -> dict[str, str]:
    """列所有视图 · 返回 view_name → view_id 字典(供 setup 幂等判断)"""
    client = _get_client()
    all_views: dict[str, str] = {}
    page_token: str | None = None
    while True:
        builder = (
            ListAppTableViewRequest.builder().app_token(app_token).table_id(table_id).page_size(100)
        )
        if page_token is not None:
            builder = builder.page_token(page_token)
        request = builder.build()

        def _call(req: ListAppTableViewRequest = request) -> ListAppTableViewResponse:
            return client.bitable.v1.app_table_view.list(req)

        response: ListAppTableViewResponse = _send_with_retry(_call, op="list_views")
        if response.data is None:
            break
        for v in response.data.items or []:
            if v.view_id and v.view_name:
                all_views[v.view_name] = v.view_id
        if not response.data.has_more:
            break
        page_token = response.data.page_token
        if page_token is None:
            break
    return all_views


def create_view(
    app_token: str,
    table_id: str,
    view_name: str,
    *,
    view_type: str = "grid",
) -> str:
    """创建视图 · 返回 view_id

    view_type:grid(默认 · 网格)/ kanban / form / gallery / gantt
    注:create 时只能传 view_name + view_type · filter / hidden_fields 必须 patch_view_property 改
    """
    client = _get_client()
    body = ReqView.builder().view_name(view_name).view_type(view_type).build()
    request = (
        CreateAppTableViewRequest.builder()
        .app_token(app_token)
        .table_id(table_id)
        .request_body(body)
        .build()
    )

    def _call() -> CreateAppTableViewResponse:
        return client.bitable.v1.app_table_view.create(request)

    response: CreateAppTableViewResponse = _send_with_retry(_call, op=f"create_view({view_name})")
    if response.data is None or response.data.view is None or not response.data.view.view_id:
        raise BitableError(
            component="feishu/bitable",
            operation=f"create_view({view_name})",
            root_cause="永久错 · 飞书返回 success 但 data.view.view_id 缺失",
        )
    view_id = response.data.view.view_id
    logger.info(
        f"bitable_create_view · ok view_name={view_name!r} view_type={view_type} view_id={view_id}"
    )
    return view_id


def patch_view_property(
    app_token: str,
    table_id: str,
    view_id: str,
    *,
    view_name: str | None = None,
    filter_conditions: list[BitableViewFilterCondition] | None = None,
    filter_conjunction: str = "and",
    hidden_field_ids: list[str] | None = None,
) -> None:
    """改视图 property · 加 filter / 隐藏字段

    传 None = 不改 · 传空列表 [] = 清空(去掉 filter / hidden_fields)
    注:lark-oapi 1.5.5 不暴露 sort + frozen_field_count(由用户在飞书 App 内手动配)
    """
    prop_builder = AppTableViewProperty.builder()
    if filter_conditions is not None and filter_conditions:
        condition_objs = [
            AppTableViewPropertyFilterInfoCondition.builder()
            .field_id(c.field_id)
            .operator(c.operator)
            .value(c.value)
            .build()
            for c in filter_conditions
        ]
        filter_info = (
            AppTableViewPropertyFilterInfo.builder()
            .conjunction(filter_conjunction)
            .conditions(condition_objs)
            .build()
        )
        prop_builder = prop_builder.filter_info(filter_info)
    # 空列表 = 清空 filter · 不传 filter_info(飞书侧默认无 filter)
    if hidden_field_ids is not None:
        prop_builder = prop_builder.hidden_fields(list(hidden_field_ids))

    body_builder = PatchAppTableViewRequestBody.builder().property(prop_builder.build())
    if view_name is not None:
        body_builder = body_builder.view_name(view_name)

    request = (
        PatchAppTableViewRequest.builder()
        .app_token(app_token)
        .table_id(table_id)
        .view_id(view_id)
        .request_body(body_builder.build())
        .build()
    )

    client = _get_client()

    def _call() -> PatchAppTableViewResponse:
        return client.bitable.v1.app_table_view.patch(request)

    _send_with_retry(_call, op=f"patch_view({view_id})")
    logger.info(
        f"bitable_patch_view · ok view_id={view_id} "
        f"filter_count={len(filter_conditions) if filter_conditions else 0} "
        f"hidden_count={len(hidden_field_ids) if hidden_field_ids else 0}"
    )


def setup_view(
    app_token: str,
    table_id: str,
    spec: BitableViewSpec,
) -> str:
    """create_view + patch_view_property 二合一便利函数 · 返回 view_id

    注:create 时只能传 view_name + view_type · filter / hidden_fields 用 patch 改
    """
    view_id = create_view(app_token, table_id, spec.view_name, view_type=spec.view_type)
    if spec.filter_conditions or spec.hidden_field_ids:
        patch_view_property(
            app_token,
            table_id,
            view_id,
            filter_conditions=list(spec.filter_conditions) if spec.filter_conditions else None,
            filter_conjunction=spec.filter_conjunction,
            hidden_field_ids=list(spec.hidden_field_ids) if spec.hidden_field_ids else None,
        )
    return view_id


def add_collaborator(
    token: str,
    member_id: str,
    *,
    file_type: str,
    perm: str = "full_access",
    member_type: str = "openid",
    need_notification: bool = False,
) -> None:
    """drive.permission_member.create · 给文档/表格加协作者

    token        : 多维表格 app_token / 文档 document_id
    member_id    : 用户的 open_id(ou_xxx · 跟 feishu_receive_id 一致)
    file_type    : "bitable" / "docx" / "doc" / "sheet" / "file" / "wiki" 等
                   (凭感觉区域:不同对象类型字符串待真测确认)
    perm         : "view" / "edit" / "full_access"(管理 · 默认)
    member_type  : "openid" / "userid" / "email" / "openchat"
                   (凭感觉区域:命名 SDK 混乱 · "openid" 不带下划线 · 真测确认)
    need_notification: 是否给用户发飞书通知(默认 False · 不打扰)
    """
    client = _get_client()
    base_member = (
        BaseMember.builder().member_type(member_type).member_id(member_id).perm(perm).build()
    )
    request = (
        CreatePermissionMemberRequest.builder()
        .token(token)
        .type(file_type)
        .need_notification(need_notification)
        .request_body(base_member)
        .build()
    )

    def _call() -> CreatePermissionMemberResponse:
        return client.drive.v1.permission_member.create(request)

    _send_with_retry(_call, op=f"add_collaborator({file_type}/{token[:8]}...)")
    logger.info(
        f"drive_add_collaborator · ok type={file_type} token={token[:12]}... "
        f"member={member_id[:12]}... perm={perm}"
    )


__all__ = [
    "BitableError",
    "BitableField",
    "BitableRecord",
    "BitableViewFilterCondition",
    "BitableViewSpec",
    "CreateAppResult",
    "add_collaborator",
    "create_app",
    "create_field",
    "create_record",
    "create_view",
    "delete_record",
    "list_fields",
    "list_records",
    "list_views",
    "patch_view_property",
    "rename_default_table",
    "setup_view",
    "update_record",
]
