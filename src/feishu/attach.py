"""飞书附件发送 —— 把报告原文件(.md/.html)跟在卡片后面一起发(2026-08-28 · 用户提出)

## 它解决什么

飞书卡片有 **30KB 硬上限**,而 Cowork 任务的报告原文常常几万字符
⇒ 卡面只能放摘要,用户在手机上**看到的永远是半份结论**,想看全貌必须回到电脑前开文件。
本模块在卡片推送成功之后,把**产生这张卡的那份源文件**作为附件补发一条,
于是手机上「摘要卡 + 全文附件」成对到达。

## 三条设计取舍(都不是随手定的)

1. **best-effort,永不反噬卡片**:附件失败只 `logger.warning`。
   卡是业务、附件是便利;为了附件让卡进重试队列会造成重复卡(与
   `client.push_card` 群镜像同款取舍)。
2. **发在卡片之后**:卡是判断摘要,先到;附件是原始材料,后到。
   顺序反了会让手机通知栏先弹一个没有上下文的文件。
3. **跟随卡片的投递面**:主发单聊 + 逐个群镜像,与 `push_card` 一致 ——
   否则会出现「群里有卡没附件」这种不对称。

## 口径与限制(实测,不是查文档抄的)

- 飞书 `im/v1/files` 上传实测可用(2026-08-28 真调返 `file_key`,应用已有该权限);
- `.md` / `.html` **不在**飞书的 `file_type` 白名单(opus/mp4/pdf/doc/xls/ppt/stream)
  ⇒ 一律用 `stream`,飞书按通用附件展示,手机端可直接打开或转存;
- 单文件上限按飞书文档 30MB;本系统报告实测 3~30KB,离限制很远,
  但仍设了硬闸 —— 无上限的上传迟早会遇到一份异常大的产物。

⚠️ 默认**关闭**(`FeishuConfigSchema.attach_source_file`),打开是用户的选择:
每张卡多一条消息,是否想要属偏好不属对错。
"""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any

from src.core.logging import get_logger

logger = get_logger("feishu")

#: 附件大小硬闸(字节)· 飞书单文件上限 30MB,这里留一位数余量
MAX_ATTACH_BYTES = 20 * 1024 * 1024

#: 飞书 file_type 白名单;.md/.html 都不在其中 ⇒ 走通用流
_STREAM_TYPE = "stream"


def _client() -> Any:
    """复用 `push_card` 的单例 client(同一套凭据与限速器)。"""
    import lark_oapi as lark  # 局部 import:与 client.py 同款,避免导入期副作用

    from src.feishu.client import _ClientCache, _resolve_secret

    app_id = _resolve_secret("feishu_app_id", "企业自建应用 App ID")
    app_secret = _resolve_secret("feishu_app_secret", "企业自建应用 App Secret")
    assert lark  # 只为显式声明依赖,真正的构造在 _ClientCache 里
    return _ClientCache.get(app_id, app_secret)


def upload_file(path: Path, *, client: Any | None = None) -> str | None:
    """上传一份文件 → `file_key`(失败返 None,不抛)。

    上传本身**不会发给任何人** —— 它只是把文件存进飞书拿一个键,
    所以这一步在探测权限时是安全的。
    """
    try:
        from lark_oapi.api.im.v1 import CreateFileRequest, CreateFileRequestBody

        data = path.read_bytes()
        if len(data) > MAX_ATTACH_BYTES:
            logger.warning(
                f"feishu_attach · 跳过超大附件 {path.name} · "
                f"{len(data):,} 字节 > 上限 {MAX_ATTACH_BYTES:,}"
            )
            return None
        cli = client or _client()
        body = (
            CreateFileRequestBody.builder()
            .file_type(_STREAM_TYPE)
            .file_name(path.name)
            .file(io.BytesIO(data))
            .build()
        )
        resp = cli.im.v1.file.create(CreateFileRequest.builder().request_body(body).build())
        if not resp.success():
            logger.warning(
                f"feishu_attach · 上传失败 {path.name} · code={resp.code} msg={resp.msg}"
            )
            return None
        return str(resp.data.file_key)
    except Exception as e:  # noqa: BLE001 · 附件绝不反噬卡片
        logger.warning(f"feishu_attach · 上传异常 {path.name} · {type(e).__name__}: {e}")
        return None


def _send_file_once(
    cli: Any, receive_id: str, receive_id_type: str, file_key: str, uuid: str
) -> bool:
    import json

    from lark_oapi.api.im.v1 import CreateMessageRequest, CreateMessageRequestBody

    req = (
        CreateMessageRequest.builder()
        .receive_id_type(receive_id_type)
        .request_body(
            CreateMessageRequestBody.builder()
            .receive_id(receive_id)
            .msg_type("file")
            .content(json.dumps({"file_key": file_key}))
            .uuid(uuid)
            .build()
        )
        .build()
    )
    resp = cli.im.v1.message.create(req)
    if not resp.success():
        logger.warning(f"feishu_attach · 发送失败 · code={resp.code} msg={resp.msg}")
        return False
    return True


def send_file_key(file_key: str, *, idempotency_uuid: str, config: Any | None = None) -> bool:
    """把**已上传**的 `file_key` 作为文件消息发到卡片同样的投递面 · 返回是否至少主发成功。

    2026-09-23 从 `send_source_file` 拆出(运维日报 HTML 化):日报要先上传拿到 file_key、
    **确认附件能发**之后才推摘要卡 —— 否则「摘要卡说全文在附件里」而附件没到 = 截断。
    上传(`upload_file`)与发送分成两步,调用方可以在两步之间做自己的判断。

    ⚠️ 全程 best-effort:任何异常只 warning,**绝不抛给调用方**(与 `send_source_file` 同款)。
    """
    # 🔴 跨项目恒定铁律 · pytest 双保险防真发飞书 —— **与 `client.push_card` 逐字同款**
    #    (2026-05-06 用户钦定 · Memory `feedback_pytest_never_real_feishu`)。
    #    本函数是本模块的第二个外发入口,守卫必须与 `send_source_file` 各写一份:
    #    覆盖面由 `tests/unit/test_feishu_pytest_guard_coverage.py` 钉住。
    import os

    from src.db.db_safety import (
        pytest_running as _pytest_running,
    )

    if (os.environ.get("CHINA_INVEST_PYTEST_RUN") == "1" or _pytest_running()) and os.environ.get(
        "CHINA_INVEST_REAL_FEISHU_OK"
    ) != "1":
        logger.warning(
            f"feishu_attach · pytest 双保险拦截 · file_key={file_key[:12]}… · "
            "防 e2e 漏 mock 真发到用户飞书 · 如真测真发请显式 export CHINA_INVEST_REAL_FEISHU_OK=1"
        )
        return False
    try:
        from src.feishu.client import _resolve_secret, load_feishu_config

        cfg = config or load_feishu_config()
        cli = _client()
        receive_id = _resolve_secret("feishu_receive_id", "接收人 open_id")
        ok = _send_file_once(
            cli, receive_id, cfg.receive_id_type, file_key, f"{idempotency_uuid}-att"
        )
        # 群镜像:与 push_card 同面,否则「群里有卡没附件」
        # uuid 逐群不同 —— 飞书 uuid 去重是**应用级全局**,同 uuid 第二次发送会被静默吞掉
        for i, gid in enumerate(getattr(cfg, "group_chat_ids", []) or []):
            try:
                _send_file_once(cli, gid, "chat_id", file_key, f"{idempotency_uuid}-att-g{i}")
            except Exception as e:  # noqa: BLE001
                logger.warning(f"feishu_attach · 群镜像附件失败 chat_id={gid} · {e}")
        return ok
    except Exception as e:  # noqa: BLE001 · 附件绝不反噬卡片
        logger.warning(f"feishu_attach · 发送异常(已吞,不影响卡片)· {type(e).__name__}: {e}")
        return False


def send_source_file(path: Path, *, idempotency_uuid: str, config: Any | None = None) -> bool:
    """把 `path` 作为附件发到卡片同样的投递面 · 返回是否至少主发成功。

    ⚠️ 全程 best-effort:任何异常只 warning,**绝不抛给调用方**
    —— 调用方是推卡主链,附件失败不该让卡进重试队列(会造成重复卡)。
    上传 + 发送两步分别住 `upload_file` / `send_file_key`;本函数只是把两步串起来。
    """
    # 🔴 跨项目恒定铁律 · pytest 双保险防真发飞书 —— **与 `client.push_card` 逐字同款**
    #    (2026-05-06 用户钦定 · Memory `feedback_pytest_never_real_feishu`)。
    #
    #    ⚠️ **本模块 2026-08-28 建成时漏了这一条,2026-08-29 当场咬人**:
    #    `tests/unit/test_cowork_outputs_pusher_v8.py` 的夹具
    #    (`demo_final-*.md` / `mystery_task_20260719.md`)在**每一次全量 pytest**里
    #    被真发到用户飞书 —— 那一夜跑了多轮,用户的飞书整晚在收测试文件。
    #    卡片侧没事,因为 `push_card` 有这道守卫;**附件侧是新开的第二个外发口,
    #    而没有任何东西检查「两个外发口的守卫是否一致」**。
    #    ⇒ 这正是本轮治本件要治的形状(新增一端、旧守卫没跟上、无人对账);
    #    覆盖面守卫见 `tests/unit/test_feishu_pytest_guard_coverage.py`
    #    (它扫 `src/feishu/**` 的每一个外发口,**新加第三个外发口漏守卫会当场红**)。
    import os

    from src.db.db_safety import (
        pytest_running as _pytest_running,
    )

    if (os.environ.get("CHINA_INVEST_PYTEST_RUN") == "1" or _pytest_running()) and os.environ.get(
        "CHINA_INVEST_REAL_FEISHU_OK"
    ) != "1":
        logger.warning(
            f"feishu_attach · pytest 双保险拦截 · file={path.name} · "
            "防 e2e 漏 mock 真发到用户飞书 · "
            "如真测真发请显式 export CHINA_INVEST_REAL_FEISHU_OK=1"
        )
        return False

    try:
        from src.feishu.client import load_feishu_config

        cfg = config or load_feishu_config()
        if not path.exists():
            return False
        cli = _client()
        file_key = upload_file(path, client=cli)
        if not file_key:
            return False
        ok = send_file_key(file_key, idempotency_uuid=idempotency_uuid, config=cfg)
        if ok:
            logger.info(f"feishu_attach · 附件已发 {path.name}({path.stat().st_size:,} 字节)")
        return ok
    except Exception as e:  # noqa: BLE001 · 附件绝不反噬卡片
        logger.warning(f"feishu_attach · 异常(已吞,不影响卡片)· {type(e).__name__}: {e}")
        return False


__all__ = ["MAX_ATTACH_BYTES", "send_file_key", "send_source_file", "upload_file"]
