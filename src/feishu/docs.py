"""飞书文档(docx)OpenAPI 包装(A-8.5 阶段 4 · DEC-040 v3 决策 D §3)

公开 API:
- create_document(title, folder_token=None) → str(document_id)
  调 docx.v1.document.create · 注:create 只能指定 title · 不能创建时带内容

- create_block_children(document_id, parent_block_id, children, index=0) → list[str]
  调 docx.v1.document_block_children.create · 给文档加段落 / 标题 / 列表

- write_outline(document_id, outline) → list[block_id]
  便利函数:接收 OutlineItem 列表 · 一次性写入多段(包装 create_block_children)

- read_outline(document_id) → list[BlockSummary]
  调 docx.v1.document_block.list · 拉文档所有 block 摘要(供 sync.py 读取)

- 协作者:复用 src.feishu.bitable.add_collaborator(file_type="docx" + token=document_id)
  注:不在本模块重复实现 · 同一 drive permission_member API · 只是 file_type 字符串不同

block_type:
- 2  · 文本(段落)
- 3  · H1
- 4  · H2
- 5  · H3
- 6  · H4
- 7  · H5
- 8  · H6
- 9  · H7
- 10 · H8
- 11 · H9
- 12 · 无序列表
- 13 · 有序列表
- 14 · 代码块
- 15 · 引用
- 22 · 分隔线

错误码(docx v1):
- 1770001 · 参数无效
- 1770036 · 并发创建/编辑限制(同 doc 限 3/秒)
- 1770039 · folder 不存在
- 1770040 · 无 folder 权限(HTTP 403)
- 99991400 · 限频(3/秒)

凭感觉区域(2026-04-26 RFC 002 防"凭感觉"):
- block_type 中文段落字数硬限制 · 飞书文档没明确(实测 1k 内 OK)
- create_document 时 folder_token=None 行为 = 创建在机器人个人空间根 · 待真测确认
- block elements text_run.content 转义(换行 \\n 等)需要测
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

import lark_oapi as lark
from lark_oapi.api.docx.v1 import (
    Block,
    CreateDocumentBlockChildrenRequest,
    CreateDocumentBlockChildrenRequestBody,
    CreateDocumentBlockChildrenResponse,
    CreateDocumentRequest,
    CreateDocumentRequestBody,
    CreateDocumentResponse,
    ListDocumentBlockRequest,
    ListDocumentBlockResponse,
    Text,
    TextElement,
    TextRun,
)

from src.core.exceptions import ChinaInvestError
from src.core.logging import get_logger
from src.feishu.client import _ClientCache, _resolve_secret

logger = get_logger("feishu")


# ====== 错误体系 ======


class DocsError(ChinaInvestError):
    """飞书文档调用失败基类"""


_DOCS_PERMANENT_CODES: frozenset[int] = frozenset(
    {
        1770001,  # 参数无效
        1770039,  # folder 不存在
        1770040,  # 无 folder 权限
    }
)
_DOCS_RETRYABLE_CODES: frozenset[int] = frozenset(
    {
        1770036,  # 并发不支持
        99991400,  # 限频
        99991663,  # tenant token 过期
    }
)
_RETRY_MAX = 3
_RETRY_BASE_SEC = 0.5

# block_type 常量(给调用方用 · 不强制 · 接 int 即可)
BLOCK_TYPE_TEXT = 2
BLOCK_TYPE_H1 = 3
BLOCK_TYPE_H2 = 4
BLOCK_TYPE_H3 = 5
BLOCK_TYPE_DIVIDER = 22

# 飞书 docx 同 doc 并发限 3/秒 · create_block_children 调用间隔 ≥ 0.4s 防限频
_BLOCK_WRITE_DELAY_SEC = 0.4


# ====== 数据结构 ======


@dataclass(frozen=True)
class OutlineItem:
    """write_outline 用的"段落项" · 简化 SDK 嵌套构建

    block_type : 2 文本 / 3-11 H1-H9 / 22 分隔线
    content    : 文本内容(分隔线传 ""即可)
    """

    block_type: int
    content: str


@dataclass(frozen=True)
class BlockSummary:
    """read_outline 返回的 block 摘要 · 给 sync.py 解析用"""

    block_id: str
    block_type: int
    parent_id: str | None
    text_content: str  # 拼接所有 text_run.content(若为文本/标题类 block)


# ====== 内部工具 ======


def _get_client() -> lark.Client:
    """复用 client.py _ClientCache 单例"""
    app_id = _resolve_secret("feishu_app_id", "企业自建应用 App ID")
    app_secret = _resolve_secret("feishu_app_secret", "企业自建应用 App Secret")
    return _ClientCache.get(app_id, app_secret)


class _RetryableDocsError(DocsError):
    """内部 sentinel"""


def _classify_error(code: int, msg: str, op: str) -> tuple[str, bool]:
    if code in _DOCS_PERMANENT_CODES:
        return "permanent", False
    if code in _DOCS_RETRYABLE_CODES:
        return "retryable_known", True
    logger.warning(f"docs_unknown_code op={op} code={code} msg={msg!r} · 默认按瞬时错")
    return "retryable_unknown", True


def _send_with_retry(call_fn: Any, op: str) -> Any:
    """指数退避 retry · 跟 bitable._send_with_retry 同款"""
    last_err: _RetryableDocsError | None = None
    for attempt in range(_RETRY_MAX + 1):
        if attempt > 0:
            time.sleep(_RETRY_BASE_SEC * (2 ** (attempt - 1)))
        try:
            response = call_fn()
        except Exception as e:  # noqa: BLE001
            last_err = _RetryableDocsError(
                component="feishu/docs",
                operation=op,
                root_cause=f"lark-oapi raised · {type(e).__name__}: {e}",
            )
            logger.warning(f"docs retry op={op} attempt={attempt + 1} err={e!r}")
            continue

        if response.success():
            if attempt > 0:
                logger.info(f"docs success after retry op={op} attempt={attempt}")
            return response

        code = int(response.code or -1)
        msg = str(response.msg or "")
        log_id = response.get_log_id() or ""
        kind, _ = _classify_error(code, msg, op)
        if kind == "permanent":
            raise DocsError(
                component="feishu/docs",
                operation=op,
                root_cause=(
                    f"永久错 code={code} msg={msg!r} log_id={log_id} · 不重试 · "
                    "参考飞书 docx v1 错误码表"
                ),
            )
        last_err = _RetryableDocsError(
            component="feishu/docs",
            operation=op,
            root_cause=f"瞬时错 code={code} msg={msg!r} log_id={log_id} attempt={attempt}",
        )
        logger.warning(f"docs retry op={op} attempt={attempt + 1} err={last_err.root_cause}")

    last_root = last_err.root_cause if last_err is not None else "<no last_err>"
    raise DocsError(
        component="feishu/docs",
        operation=op,
        root_cause=f"瞬时错重试 {_RETRY_MAX} 次仍失败 · last_err={last_root}",
    )


def _build_text(content: str) -> Text:
    """构建 Text 对象(单个 text_run · 无样式)"""
    text_run = TextRun.builder().content(content).build()
    element = TextElement.builder().text_run(text_run).build()
    return Text.builder().elements([element]).build()


def _build_block(block_type: int, content: str) -> Block:
    """按 block_type 构建 Block 对象

    block_type=2 → text · 3-11 → heading1-9 · 22 → divider(content 忽略)
    其他类型暂不支持(本系统 v0.1 只用文本+标题+分隔线)
    """
    builder = Block.builder().block_type(block_type)
    if block_type == BLOCK_TYPE_TEXT:
        return builder.text(_build_text(content)).build()
    if block_type == BLOCK_TYPE_H1:
        return builder.heading1(_build_text(content)).build()
    if block_type == BLOCK_TYPE_H2:
        return builder.heading2(_build_text(content)).build()
    if block_type == BLOCK_TYPE_H3:
        return builder.heading3(_build_text(content)).build()
    if block_type in (6, 7, 8, 9, 10, 11):
        # H4-H9 · setattr 风格构建(builder 有对应方法但需要动态选)
        method_name = f"heading{block_type - 2}"  # 6→heading4 / ... / 11→heading9
        text = _build_text(content)
        builder = getattr(builder, method_name)(text)
        return builder.build()
    if block_type == BLOCK_TYPE_DIVIDER:
        # divider 不需要 content · SDK 用 Divider() 空对象
        from lark_oapi.api.docx.v1 import Divider

        return builder.divider(Divider()).build()
    raise DocsError(
        component="feishu/docs",
        operation="_build_block",
        root_cause=(
            f"永久错 · 不支持的 block_type={block_type} · "
            "v0.1 仅支持 2(文本)/ 3-11(H1-H9)/ 22(分隔线)"
        ),
    )


def _extract_text_content(block: Block) -> str:
    """从 Block 提取拼接后的纯文本(用于 read_outline)

    支持 text / heading1-9 类 · 其他类型返回 ""
    """
    text_attr_names = (
        "text",
        "heading1",
        "heading2",
        "heading3",
        "heading4",
        "heading5",
        "heading6",
        "heading7",
        "heading8",
        "heading9",
        "bullet",
        "ordered",
        "quote",
    )
    text_obj: Text | None = None
    for attr in text_attr_names:
        candidate = getattr(block, attr, None)
        if candidate is not None:
            text_obj = candidate
            break
    if text_obj is None or text_obj.elements is None:
        return ""

    parts: list[str] = []
    for elem in text_obj.elements:
        if elem.text_run is not None and elem.text_run.content is not None:
            parts.append(elem.text_run.content)
    return "".join(parts)


# ====== 公开 API ======


def create_document(title: str, *, folder_token: str | None = None) -> str:
    """创建飞书文档 · 返回 document_id

    title       : 文档标题(中文 OK)
    folder_token: 云空间 folder · None = 机器人个人空间根
    """
    client = _get_client()
    body_builder = CreateDocumentRequestBody.builder().title(title)
    if folder_token is not None:
        body_builder = body_builder.folder_token(folder_token)
    request = CreateDocumentRequest.builder().request_body(body_builder.build()).build()

    def _call() -> CreateDocumentResponse:
        return client.docx.v1.document.create(request)

    response: CreateDocumentResponse = _send_with_retry(_call, op="create_document")
    if (
        response.data is None
        or response.data.document is None
        or not response.data.document.document_id
    ):
        raise DocsError(
            component="feishu/docs",
            operation="create_document",
            root_cause="永久错 · 飞书返回 success 但 data.document.document_id 缺失",
        )
    document_id = response.data.document.document_id
    logger.info(f"docs_create_document · ok title={title!r} document_id={document_id}")
    return document_id


def create_block_children(
    document_id: str,
    parent_block_id: str,
    children: list[Block],
    *,
    index: int = -1,
    delay_sec: float = _BLOCK_WRITE_DELAY_SEC,
) -> list[str]:
    """给文档加 children blocks · 返回新 block_id 列表

    document_id    : 目标文档 id
    parent_block_id: 父 block · 顶层段落用 document_id 自身(飞书规范)
    children       : 一次最多 50 个 block · _build_block 可构造
    index          : 插入位置(-1 = 末尾)
    delay_sec      : 写完 sleep · 防同 doc 3/秒限频
    """
    if len(children) > 50:
        raise DocsError(
            component="feishu/docs",
            operation="create_block_children",
            root_cause=f"永久错 · children 一批最多 50 · 当前 {len(children)}",
        )

    client = _get_client()
    body_builder = CreateDocumentBlockChildrenRequestBody.builder().children(children)
    if index >= 0:
        body_builder = body_builder.index(index)
    request = (
        CreateDocumentBlockChildrenRequest.builder()
        .document_id(document_id)
        .block_id(parent_block_id)
        .request_body(body_builder.build())
        .build()
    )

    def _call() -> CreateDocumentBlockChildrenResponse:
        return client.docx.v1.document_block_children.create(request)

    response: CreateDocumentBlockChildrenResponse = _send_with_retry(
        _call, op="create_block_children"
    )
    if response.data is None or response.data.children is None:
        raise DocsError(
            component="feishu/docs",
            operation="create_block_children",
            root_cause="永久错 · 飞书返回 success 但 data.children 为空",
        )
    block_ids = [b.block_id for b in response.data.children if b.block_id]
    if delay_sec > 0:
        time.sleep(delay_sec)
    logger.info(f"docs_create_blocks · ok document_id={document_id} count={len(block_ids)}")
    return block_ids


def write_outline(
    document_id: str,
    outline: list[OutlineItem],
    *,
    parent_block_id: str | None = None,
) -> list[str]:
    """便利函数 · 一次性写多段 outline(超 50 自动分批 + delay)

    document_id    : 目标文档 id
    outline        : OutlineItem 列表(block_type + content)
    parent_block_id: None = 用 document_id 当父(顶层段落)
    返回:所有新 block_id(按 outline 顺序)
    """
    if not outline:
        return []

    if parent_block_id is None:
        parent_block_id = document_id

    all_block_ids: list[str] = []
    batch_size = 50
    for i in range(0, len(outline), batch_size):
        batch = outline[i : i + batch_size]
        children = [_build_block(item.block_type, item.content) for item in batch]
        ids = create_block_children(
            document_id, parent_block_id, children, delay_sec=_BLOCK_WRITE_DELAY_SEC
        )
        all_block_ids.extend(ids)
    logger.info(
        f"docs_write_outline · ok document_id={document_id} total_blocks={len(all_block_ids)}"
    )
    return all_block_ids


def read_outline(document_id: str, *, page_size: int = 100) -> list[BlockSummary]:
    """拉文档所有 block 摘要(分页自动翻完)· 给 sync.py 读 block 内容用

    page_size: 单页条数 ≤ 500
    返回:BlockSummary 列表(顺序按 block 在文档内出现顺序)
    """
    client = _get_client()
    all_blocks: list[BlockSummary] = []
    page_token: str | None = None

    while True:
        builder = ListDocumentBlockRequest.builder().document_id(document_id).page_size(page_size)
        if page_token is not None:
            builder = builder.page_token(page_token)
        request = builder.build()

        def _call(req: ListDocumentBlockRequest = request) -> ListDocumentBlockResponse:
            return client.docx.v1.document_block.list(req)

        response: ListDocumentBlockResponse = _send_with_retry(_call, op="read_outline")
        if response.data is None:
            break

        items = response.data.items or []
        for block in items:
            if not block.block_id or block.block_type is None:
                continue
            all_blocks.append(
                BlockSummary(
                    block_id=block.block_id,
                    block_type=block.block_type,
                    parent_id=block.parent_id,
                    text_content=_extract_text_content(block),
                )
            )

        if not response.data.has_more:
            break
        page_token = response.data.page_token
        if page_token is None:
            break

    logger.info(f"docs_read_outline · ok document_id={document_id} count={len(all_blocks)}")
    return all_blocks


__all__ = [
    "BLOCK_TYPE_DIVIDER",
    "BLOCK_TYPE_H1",
    "BLOCK_TYPE_H2",
    "BLOCK_TYPE_H3",
    "BLOCK_TYPE_TEXT",
    "BlockSummary",
    "DocsError",
    "OutlineItem",
    "create_block_children",
    "create_document",
    "read_outline",
    "write_outline",
]
