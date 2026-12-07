"""终稿网页放进飞书云盘(全盘复盘 12-03 · 路 D · 行为表 D-3 · 设计稿第 7 部分 4.3).

## 它做什么

一份终稿网页(`_render/<stem>.html`)⇒ 上传到系统专用的云盘文件夹「<任务> / <月份>」⇒ 设权限 ⇒ **读回核权限** ⇒ 返回文件链接。
卡片「看全文」按钮打开它(手机飞书 App 打开云盘网页是排好版的页面 · 用户 12-03 实测)。

## 权限(用户 12-03:(略))

- 公开设置:`external_access=false` · `link_share_entity=closed`(链接分享关闭)· `invite_external=false` ·
  `share_entity=only_full_access`(只有可管理者能再分享);
- 协作者:用户(`openid` · `full_access`)+ 推卡的飞书群整体(`openchat` · `group_chat_ids` 第一个 · `view`)· 不发通知;
- **读回核**:公开设置四项与两条协作者都在且对 ⇒ 才给链接;任一不对 ⇒ 不给链接(调用方走网页附件兜底并推运维卡)。
  「不该在的不在」也核:协作者列表里除这两条与**应用自己**之外**多一个都不行**(含从文件夹继承来的);公开设置读回为 `None`
  (新版字段弃用时可能如此)**不当 `False` 放行**,照判不对(宁可兜底)。
- **应用自己**(12-04 部署时真文件读回实证):文件的所有者是应用 ⇒ 列表里固定多两条 `appid:<本应用 ID>` 与
  `openid:<本应用机器人的 open_id>`(都是 full_access · 后者从根文件夹继承)。白名单只认**这两个确切的 ID**(应用 ID 读 keyring ·
  机器人 open_id 现查 `/bot/v3/info`);任一查不到 ⇒ 那一条不进白名单 ⇒ 判多出来 ⇒ 兜底(安全方向)。
- **文件夹不挂群**(12-04 实证):文件夹的分享设置接口不收(`type=folder` 只读不改 · 默认「可阅读者即可添加协作者」)⇒ 群若挂在
  文件夹上,任何群成员都能往文件夹里拉人、继承到文件;所以根文件夹只有用户(可浏览)与应用,群只挂在每份文件上
  (文件层「只有可管理者能再分享」是锁住的)。
- **失败就删**(评审 12-04 主会话加):文件已上传而权限没设成 / 读回不对 / 取不到链接 ⇒ 当场删掉**本次自己传上去的那个**
  `file_token`(不碰文件夹与别的文件)· 删失败照记 · 运维卡写明文件名、所在文件夹与删没删成。

## 纪律

- 根文件夹 token 读 `config/feishu.yaml` 的 `folder_token`;没配 ⇒ 不上传(原因写明 · 调用方兜底 · 不在机器人个人空间里乱建文件夹)。
- 单测永不真传:pytest 进程里没注入 client ⇒ 直接返回失败(与 `client.push_card` 同一道双保险)。
- 每一步失败都带一句中文原因返回(不抛 · 不静默)· 调用方据此推运维卡。
"""

from __future__ import annotations

import io
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from src.core.logging import get_logger

logger = get_logger("feishu")

#: 上传大小硬闸(飞书 upload_all 单文件 20 MB)
MAX_UPLOAD_BYTES = 20 * 1024 * 1024

#: 公开设置的目标值(读回逐项核)
EXPECTED_PUBLIC: dict[str, Any] = {
    "external_access": False,
    "link_share_entity": "closed",
    "invite_external": False,
    "share_entity": "only_full_access",
}
#: 两条协作者的权限
USER_PERM = "full_access"
GROUP_PERM = "view"

#: 任务 → 子文件夹名(人看得懂 · 查不到用原键)
TASK_FOLDER_ZH: dict[str, str] = {
    "endgame_plan": "作战台",
    "mainline_review": "研判场",
    "daily_council": "裁决庭",
    "overnight_sentinel": "隔夜哨兵",
    "weekly_review": "周会",
    "industry_chain_research": "周锚轻会",
    "system_maintenance": "系统维护会",
}

#: 进程内文件夹缓存(根 token, 名字) → 子文件夹 token(同一进程一天上传多份不重复列目录)
_FOLDER_CACHE: dict[tuple[str, str], str] = {}
#: 进程内机器人 open_id 缓存(键 = 本应用 ID · 换了应用凭据不沿用旧机器人 · 查不到不缓存下次再查)
_BOT_OPEN_ID: dict[str, str] = {}


@dataclass
class UploadResult:
    """一次上传的结局 · `url` 只在读回核全对时才有."""

    ok: bool
    url: str | None = None
    file_token: str | None = None
    folder_token: str | None = None
    reason: str | None = None
    #: 读回核逐项(键 → (期望, 实际, 对不对))
    checks: dict[str, tuple[Any, Any, bool]] = field(default_factory=dict)
    #: 云盘里的文件名与所在文件夹(人话 · 「<任务> / <月份>」)
    file_name: str | None = None
    folder_path: str | None = None
    #: 失败后删本次上传的文件:None = 没传上去 / 不用删 · True = 删了 · False = 删失败(`delete_reason`)
    deleted: bool | None = None
    delete_reason: str | None = None

    def drive_note(self) -> str | None:
        """运维卡那一行:文件名 · 所在文件夹 · 删没删成(没传上去 ⇒ None)."""
        if not self.file_token:
            return None
        where = f"「{self.file_name or '—'}」(云盘文件夹「{self.folder_path or '—'}」· token {self.file_token})"
        if self.deleted is True:
            return f"云盘里的文件 {where} 已当场删掉(权限没核对就不留在云盘里)"
        if self.deleted is False:
            return (
                f"云盘里的文件 {where} 删失败({self.delete_reason or '原因没写'})⇒ 请到云盘里手动删"
            )
        return f"云盘里的文件 {where}"


def _pytest_guard() -> bool:
    from src.db.db_safety import pytest_running

    return (
        os.environ.get("CHINA_INVEST_PYTEST_RUN") == "1" or pytest_running()
    ) and os.environ.get("CHINA_INVEST_REAL_FEISHU_OK") != "1"


def _default_client() -> Any:
    from src.feishu.attach import _client

    return _client()


def _ok(resp: Any) -> bool:
    try:
        return bool(resp.success())
    except Exception:  # noqa: BLE001
        return False


def _err(resp: Any, op: str) -> str:
    code = getattr(resp, "code", None)
    msg = getattr(resp, "msg", None)
    return f"{op} 失败 code={code} msg={msg!s:.120}"


def _list_children(client: Any, folder_token: str) -> list[Any]:
    from lark_oapi.api.drive.v1 import ListFileRequest

    out: list[Any] = []
    page_token: str | None = None
    for _ in range(20):  # 一层最多 20 页 × 200(足够:任务 7 个 · 月份每年 12 个)
        b = ListFileRequest.builder().folder_token(folder_token).page_size(200)
        if page_token:
            b = b.page_token(page_token)
        resp = client.drive.v1.file.list(b.build())
        if not _ok(resp):
            raise RuntimeError(_err(resp, "列文件夹"))
        data = resp.data
        out += list(getattr(data, "files", None) or [])
        if not getattr(data, "has_more", False):
            break
        page_token = getattr(data, "next_page_token", None)
    return out


def ensure_folder(client: Any, parent: str, name: str) -> str:
    """父文件夹下名为 `name` 的子文件夹 token(没有就建)."""
    ck = (parent, name)
    if ck in _FOLDER_CACHE:
        return _FOLDER_CACHE[ck]
    for f in _list_children(client, parent):
        if getattr(f, "type", None) == "folder" and getattr(f, "name", None) == name:
            _FOLDER_CACHE[ck] = str(f.token)
            return _FOLDER_CACHE[ck]
    from lark_oapi.api.drive.v1 import CreateFolderFileRequest, CreateFolderFileRequestBody

    resp = client.drive.v1.file.create_folder(
        CreateFolderFileRequest.builder()
        .request_body(CreateFolderFileRequestBody.builder().name(name).folder_token(parent).build())
        .build()
    )
    if not _ok(resp):
        raise RuntimeError(_err(resp, f"建文件夹「{name}」"))
    _FOLDER_CACHE[ck] = str(resp.data.token)
    return _FOLDER_CACHE[ck]


def _upload(client: Any, path: Path, folder: str) -> str:
    from lark_oapi.api.drive.v1 import UploadAllFileRequest, UploadAllFileRequestBody

    body = path.read_bytes()
    resp = client.drive.v1.file.upload_all(
        UploadAllFileRequest.builder()
        .request_body(
            UploadAllFileRequestBody.builder()
            .file_name(path.name)
            .parent_type("explorer")
            .parent_node(folder)
            .size(len(body))
            .file(io.BytesIO(body))
            .build()
        )
        .build()
    )
    if not _ok(resp):
        raise RuntimeError(_err(resp, "上传网页"))
    return str(resp.data.file_token)


def _patch_public(client: Any, token: str) -> None:
    from lark_oapi.api.drive.v1 import PatchPermissionPublicRequest, PermissionPublicRequest

    body = (
        PermissionPublicRequest.builder()
        .external_access(EXPECTED_PUBLIC["external_access"])
        .link_share_entity(EXPECTED_PUBLIC["link_share_entity"])
        .invite_external(EXPECTED_PUBLIC["invite_external"])
        .share_entity(EXPECTED_PUBLIC["share_entity"])
        .build()
    )
    resp = client.drive.v1.permission_public.patch(
        PatchPermissionPublicRequest.builder().token(token).type("file").request_body(body).build()
    )
    if not _ok(resp):
        raise RuntimeError(_err(resp, "设公开权限"))


def _add_member(client: Any, token: str, *, member_type: str, member_id: str, perm: str) -> None:
    from lark_oapi.api.drive.v1 import BaseMember, CreatePermissionMemberRequest

    resp = client.drive.v1.permission_member.create(
        CreatePermissionMemberRequest.builder()
        .token(token)
        .type("file")
        .need_notification(False)
        .request_body(
            BaseMember.builder().member_type(member_type).member_id(member_id).perm(perm).build()
        )
        .build()
    )
    if not _ok(resp):
        raise RuntimeError(_err(resp, f"加协作者 {member_type}"))


def _read_public(client: Any, token: str) -> dict[str, Any]:
    from lark_oapi.api.drive.v1 import GetPermissionPublicRequest

    resp = client.drive.v1.permission_public.get(
        GetPermissionPublicRequest.builder().token(token).type("file").build()
    )
    if not _ok(resp):
        raise RuntimeError(_err(resp, "读回公开权限"))
    pp = getattr(resp.data, "permission_public", None)
    return {k: getattr(pp, k, None) for k in EXPECTED_PUBLIC}


def _read_members(client: Any, token: str) -> list[tuple[str, str, str]]:
    from lark_oapi.api.drive.v1 import ListPermissionMemberRequest

    resp = client.drive.v1.permission_member.list(
        ListPermissionMemberRequest.builder().token(token).type("file").build()
    )
    if not _ok(resp):
        raise RuntimeError(_err(resp, "读回协作者"))
    return [
        (
            str(getattr(m, "member_type", "")),
            str(getattr(m, "member_id", "")),
            str(getattr(m, "perm", "")),
        )
        for m in getattr(resp.data, "items", None) or []
    ]


def _delete_file(client: Any, token: str) -> None:
    """删云盘里的一个文件(只删给定 token · 不碰文件夹)."""
    from lark_oapi.api.drive.v1 import DeleteFileRequest

    resp = client.drive.v1.file.delete(
        DeleteFileRequest.builder().file_token(token).type("file").build()
    )
    if not _ok(resp):
        raise RuntimeError(_err(resp, "删文件"))


def _discard(client: Any, res: UploadResult, name: str) -> UploadResult:
    """权限没核对的文件不留在云盘:删掉本次上传的那一个 · 删失败照记(不抛)."""
    if not res.file_token:
        return res
    try:
        _delete_file(client, res.file_token)
        res.deleted = True
    except Exception as e:  # noqa: BLE001 · 删失败照记 · 运维卡里写明
        res.deleted, res.delete_reason = False, f"{type(e).__name__}: {e!s:.160}"
    logger.warning(
        f"drive_upload · {name} · 权限没核对 ⇒ 删本次上传的文件 {res.file_token} · "
        f"{'已删' if res.deleted else '删失败 ' + str(res.delete_reason)}"
    )
    return res


def _bot_open_id(client: Any, app_id: str) -> str | None:
    """本应用机器人的 open_id(`/bot/v3/info` · 应用身份)· 查不到 ⇒ None(白名单少这一条 ⇒ 安全方向)."""
    if app_id in _BOT_OPEN_ID:
        return _BOT_OPEN_ID[app_id]
    import json

    import lark_oapi as lark

    req = (
        lark.BaseRequest.builder()
        .http_method(lark.HttpMethod.GET)
        .uri("/open-apis/bot/v3/info")
        .token_types({lark.AccessTokenType.TENANT})
        .build()
    )
    resp = client.request(req)
    body = json.loads(resp.raw.content)
    oid = (body.get("bot") or {}).get("open_id") if body.get("code") == 0 else None
    if oid:
        _BOT_OPEN_ID[app_id] = str(oid)
    return _BOT_OPEN_ID.get(app_id)


def self_ids(client: Any) -> set[tuple[str, str]]:
    """应用自己在协作者列表里的两条身份:(`appid`, 本应用 ID) · (`openid`, 本应用机器人 open_id) · 查不到的不进."""
    out: set[tuple[str, str]] = set()
    try:
        from src.feishu.client import _resolve_secret

        app_id = _resolve_secret("feishu_app_id", "企业自建应用 App ID")
    except Exception as e:  # noqa: BLE001 · 读不到应用 ID ⇒ 两条都不进白名单 ⇒ 判多出来 ⇒ 兜底
        logger.warning(f"drive_upload · 读应用 ID 失败 · {type(e).__name__}: {e!s:.120}")
        return out
    out.add(("appid", app_id))
    try:
        bid = _bot_open_id(client, app_id)
        if bid:
            out.add(("openid", bid))
    except Exception as e:  # noqa: BLE001 · 同上
        logger.warning(f"drive_upload · 查机器人 open_id 失败 · {type(e).__name__}: {e!s:.120}")
    return out


def _file_url(client: Any, token: str, *, url_base: str | None) -> str | None:
    """云盘文件链接:元数据批查带 url 优先 · 查不到 ⇒ `url_base/file/<token>`(配了才拼)."""
    try:
        from lark_oapi.api.drive.v1 import BatchQueryMetaRequest, MetaRequest, RequestDoc

        resp = client.drive.v1.meta.batch_query(
            BatchQueryMetaRequest.builder()
            .request_body(
                MetaRequest.builder()
                .request_docs([RequestDoc.builder().doc_token(token).doc_type("file").build()])
                .with_url(True)
                .build()
            )
            .build()
        )
        if _ok(resp):
            for m in getattr(resp.data, "metas", None) or []:
                if getattr(m, "url", None):
                    return str(m.url)
    except Exception as e:  # noqa: BLE001 · 只少一条取链接的路
        logger.warning(f"drive_upload · 元数据批查链接失败 · {type(e).__name__}: {e!s:.120}")
    if url_base:
        return f"{url_base.rstrip('/')}/file/{token}"
    return None


def verify_permissions(
    public: dict[str, Any],
    members: list[tuple[str, str, str]],
    *,
    user_open_id: str,
    group_chat_id: str,
    app_self: set[tuple[str, str]] | frozenset[tuple[str, str]] = frozenset(),
) -> dict[str, tuple[Any, Any, bool]]:
    """读回核(纯函数):公开设置四项 · 两条协作者 · 不该在的不在 · 返回 {项: (期望, 实际, 对不对)}.

    `app_self` = 应用自己的确切身份(见模块头「应用自己」)· 只有这几条不算多出来。

    读回为 `None`(读不到 / 字段弃用)一律判不对 —— 不当 `False` 放行(宁可兜底 · 评审 12-04 S-2)。
    """
    out: dict[str, tuple[Any, Any, bool]] = {}
    for k, want in EXPECTED_PUBLIC.items():
        got = public.get(k)
        out[k] = (want, got, got is not None and got == want)

    def _perm_of(mt: str, mid: str) -> str | None:
        for t, i, p in members:
            if t == mt and i == mid:
                return p
        return None

    yp = _perm_of("openid", user_open_id)
    out["协作者用户"] = (USER_PERM, yp, yp == USER_PERM)
    gp = _perm_of("openchat", group_chat_id)
    out["协作者 群"] = (GROUP_PERM, gp, gp == GROUP_PERM)
    # 不该在的不在:除用户 · 群 · 应用自己(确切 ID)之外多一个都不行(含从文件夹继承来的)
    allowed = {("openid", user_open_id), ("openchat", group_chat_id), *app_self}
    extra = [f"{t}:{i}({p})" for t, i, p in members if (t, i) not in allowed]
    out["多出来的协作者"] = ("无", extra or "无", not extra)
    return out


def upload_final_html(
    path: Path,
    *,
    task_id: str,
    month: str,
    client: Any | None = None,
    config: Any | None = None,
    user_open_id: str | None = None,
    app_self: set[tuple[str, str]] | None = None,
) -> UploadResult:
    """上传 → 设权限 → 加两条协作者 → 读回核 → 链接(任一步不对 ⇒ ok=False + 原因 · 不抛)."""
    if client is None and _pytest_guard():
        return UploadResult(ok=False, reason="pytest 进程不真传云盘(双保险)")
    try:
        if config is None:
            from src.feishu.client import load_feishu_config

            config = load_feishu_config()
        root = getattr(config, "folder_token", None)
        if not root:
            return UploadResult(
                ok=False, reason="云盘根文件夹没配(config/feishu.yaml folder_token 为空)"
            )
        groups = list(getattr(config, "group_chat_ids", None) or [])
        if not groups:
            return UploadResult(
                ok=False, reason="没有推卡的飞书群(group_chat_ids 为空)⇒ 群协作者加不了"
            )
        if not path.is_file():
            return UploadResult(ok=False, reason=f"网页文件不在:{path.name}")
        size = path.stat().st_size
        if size > MAX_UPLOAD_BYTES:
            return UploadResult(
                ok=False, reason=f"网页 {size:,} 字节超过上传上限 {MAX_UPLOAD_BYTES:,}"
            )
        if user_open_id is None:
            from src.feishu.client import _resolve_secret

            user_open_id = _resolve_secret("feishu_receive_id", "接收人 open_id")
        if client is None:
            client = _default_client()
        task_folder = ensure_folder(client, root, TASK_FOLDER_ZH.get(task_id, task_id))
        folder = ensure_folder(client, task_folder, month)
        token = _upload(client, path, folder)
    except Exception as e:  # noqa: BLE001 · 上传前半段任一步失败 ⇒ 兜底
        logger.warning(f"drive_upload · 上传失败 · {path.name} · {type(e).__name__}: {e!s:.200}")
        return UploadResult(ok=False, reason=f"{e!s:.200}")
    res = UploadResult(
        ok=False,
        file_token=token,
        folder_token=folder,
        file_name=path.name,
        folder_path=f"{TASK_FOLDER_ZH.get(task_id, task_id)} / {month}",
    )
    try:
        _patch_public(client, token)
        _add_member(
            client, token, member_type="openid", member_id=str(user_open_id), perm=USER_PERM
        )
        _add_member(
            client, token, member_type="openchat", member_id=str(groups[0]), perm=GROUP_PERM
        )
        public = _read_public(client, token)
        members = _read_members(client, token)
    except Exception as e:  # noqa: BLE001
        res.reason = f"文件已上传但权限没设成:{e!s:.200}"
        logger.warning(f"drive_upload · {path.name} · {res.reason}")
        return _discard(client, res, path.name)
    res.checks = verify_permissions(
        public,
        members,
        user_open_id=str(user_open_id),
        group_chat_id=str(groups[0]),
        app_self=self_ids(client) if app_self is None else app_self,
    )
    bad = [k for k, (_w, _g, ok) in res.checks.items() if not ok]
    if bad:
        res.reason = "权限读回不对:" + " · ".join(
            f"{k} 期望 {res.checks[k][0]} 实际 {res.checks[k][1]}" for k in bad
        )
        logger.warning(f"drive_upload · {path.name} · {res.reason}")
        return _discard(client, res, path.name)
    url = _file_url(client, token, url_base=getattr(config, "drive_url_base", None))
    if not url:
        res.reason = (
            "文件已上传、权限读回都对,但取不到文件链接(元数据批查无 url · drive_url_base 没配)"
        )
        return _discard(client, res, path.name)
    res.ok, res.url = True, url
    logger.info(f"drive_upload · 已上传并核过权限 · {path.name} → {url}")
    return res


__all__ = [
    "EXPECTED_PUBLIC",
    "GROUP_PERM",
    "TASK_FOLDER_ZH",
    "UploadResult",
    "USER_PERM",
    "ensure_folder",
    "self_ids",
    "upload_final_html",
    "verify_permissions",
]
