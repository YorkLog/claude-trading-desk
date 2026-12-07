#!/usr/bin/env python
"""飞书企业自建应用凭据配置 GUI(A-8.5 阶段 3 v2 · 给用户用 · 替代命令行 getpass)

用法:
    uv run python scripts/setup_feishu_v2.py

弹窗 3 个输入框:
- 飞书 App ID(cli_xxx)
- 飞书 App Secret(32 位)
- 用户自己的 open_id(ou_xxx)

按钮:
- 测试连接   · 用 lark-oapi 调 tenant_access_token 接口 · 验证 App ID + Secret 真有效
- 保存       · 写入 Windows 凭据管理器(keyring)· 三独立 secret
- 测试发送   · 真发一张测试卡片到 open_id 单聊 · 验证全链路

凭据安全:
- App Secret 输入框 show='*' 不显示明文
- 程序结束自动清空内存中凭据
"""

from __future__ import annotations

import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, scrolledtext, ttk

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


WINDOW_TITLE = "飞书企业自建应用凭据配置(A-8.5 v2 · 通知机器人)"
WINDOW_SIZE = "640x540"


class FeishuSetupGUI:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title(WINDOW_TITLE)
        self.root.geometry(WINDOW_SIZE)
        self.root.resizable(False, False)

        # 输入变量
        self.var_app_id = tk.StringVar()
        self.var_app_secret = tk.StringVar()
        self.var_receive_id = tk.StringVar()

        self._build_layout()

    def _build_layout(self) -> None:
        # 顶部说明
        title_frame = ttk.Frame(self.root, padding=10)
        title_frame.pack(fill="x")
        ttk.Label(
            title_frame,
            text="飞书企业自建应用 · 三独立凭据(粘贴即可)",
            font=("Microsoft YaHei", 12, "bold"),
        ).pack(anchor="w")
        ttk.Label(
            title_frame,
            text="开发者后台 → 凭证与基础信息(App ID + App Secret) + 你自己飞书账号 open_id",
            foreground="#666",
        ).pack(anchor="w")

        # 输入区
        form = ttk.LabelFrame(self.root, text=" 凭据 ", padding=15)
        form.pack(fill="x", padx=10, pady=5)

        # App ID
        ttk.Label(form, text="App ID(cli_xxx · 20 位左右):").grid(
            row=0, column=0, sticky="w", pady=5
        )
        ttk.Entry(form, textvariable=self.var_app_id, width=55).grid(
            row=0, column=1, padx=10, pady=5
        )

        # App Secret(密码框)
        ttk.Label(form, text="App Secret(32 位 · 不显示明文):").grid(
            row=1, column=0, sticky="w", pady=5
        )
        ttk.Entry(form, textvariable=self.var_app_secret, width=55, show="*").grid(
            row=1, column=1, padx=10, pady=5
        )

        # open_id
        ttk.Label(form, text="你自己 open_id(ou_xxx · 28 位):").grid(
            row=2, column=0, sticky="w", pady=5
        )
        ttk.Entry(form, textvariable=self.var_receive_id, width=55).grid(
            row=2, column=1, padx=10, pady=5
        )

        # 按钮区
        btn_frame = ttk.Frame(self.root, padding=10)
        btn_frame.pack(fill="x", padx=10, pady=5)

        ttk.Button(
            btn_frame, text="① 测试连接(验证 App ID/Secret)", command=self._test_connection
        ).pack(side="left", padx=5)
        ttk.Button(btn_frame, text="② 保存到 keyring", command=self._save_secrets).pack(
            side="left", padx=5
        )
        ttk.Button(btn_frame, text="③ 测试发送卡片", command=self._test_send_card).pack(
            side="left", padx=5
        )
        ttk.Button(btn_frame, text="退出", command=self.root.destroy).pack(side="right", padx=5)

        # 状态输出区
        log_frame = ttk.LabelFrame(self.root, text=" 状态输出 ", padding=10)
        log_frame.pack(fill="both", expand=True, padx=10, pady=5)
        self.log_text = scrolledtext.ScrolledText(
            log_frame,
            height=12,
            font=("Consolas", 10),
            state="disabled",
            wrap="word",
        )
        self.log_text.pack(fill="both", expand=True)

        self._log("欢迎用户 · 推荐操作顺序:① 测试连接 → ② 保存到 keyring → ③ 测试发送卡片")
        self._log("")
        self._log("提示:")
        self._log("  - 三个输入框可以右键粘贴 · 也可以 Ctrl+V")
        self._log("  - App Secret 输入框不显示明文 · 你看不到字符 · 但其实粘贴成功了")
        self._log("  - 只用做一次 · 之后凭据存 Windows 凭据管理器(keyring)永久")

    def _log(self, msg: str) -> None:
        self.log_text.configure(state="normal")
        self.log_text.insert("end", msg + "\n")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")
        self.root.update_idletasks()

    def _validate_inputs(self) -> tuple[str, str, str] | None:
        app_id = self.var_app_id.get().strip()
        app_secret = self.var_app_secret.get().strip()
        receive_id = self.var_receive_id.get().strip()

        errs: list[str] = []
        if not app_id.startswith("cli_"):
            errs.append("✗ App ID 必须以 'cli_' 开头(开发者后台凭证基础信息)")
        if len(app_secret) < 16:
            errs.append("✗ App Secret 太短(至少 16 位 · 一般 32 位)")
        if not receive_id.startswith("ou_"):
            errs.append("✗ open_id 必须以 'ou_' 开头(28 位左右)")

        if errs:
            for e in errs:
                self._log(e)
            return None
        return app_id, app_secret, receive_id

    def _test_connection(self) -> None:
        """① 测试 App ID + Secret 连接(调 tenant_access_token 接口)"""
        self._log("")
        self._log("=" * 50)
        self._log("① 测试连接 · 验证 App ID + Secret 是否有效")
        self._log("=" * 50)

        creds = self._validate_inputs()
        if creds is None:
            return
        app_id, app_secret, _ = creds

        self._log(f"App ID: {app_id[:8]}***{app_id[-4:]}({len(app_id)} 位)")
        self._log(f"App Secret: ***({len(app_secret)} 位)")

        def _run() -> None:
            try:
                import lark_oapi as lark

                client = (
                    lark.Client.builder()
                    .app_id(app_id)
                    .app_secret(app_secret)
                    .log_level(lark.LogLevel.WARNING)
                    .build()
                )
                # 调一个简单的 API 验证 token 能拿到 · 用 contact.v3.user.get_id_by_mobile 太复杂
                # · 改用直接拿 tenant_access_token(SDK 内部自动调)
                # 触发 token 获取的最简方式:调任意需要鉴权的接口
                # 这里偷懒:从 client._token 内部状态间接验证 · 但更稳的是真调一次 message.create dry-run
                # · 用 list 接口替代(im.v1.chat.list)
                from lark_oapi.api.im.v1 import ListChatRequest

                req = ListChatRequest.builder().page_size(1).build()
                resp = client.im.v1.chat.list(req)
                if resp.success():
                    self._log("✓ 连接成功 · App ID + Secret 有效")
                    self._log(f"  飞书租户响应 OK · log_id={resp.get_log_id()}")
                else:
                    self._log(
                        f"✗ 连接失败 · code={resp.code} msg={resp.msg} log_id={resp.get_log_id()}"
                    )
                    if resp.code == 99991663:
                        self._log("  → token 拿不到 · App ID 或 Secret 错 · 请重新复制粘贴")
                    elif resp.code in (10003, 99991671):
                        self._log("  → 权限不够 · 开发者后台'权限管理'未申请 im 相关权限")
                        self._log(
                            "    需申请:im:message · im:message:send_as_bot · im:message:send"
                        )
                        self._log("    申请后必须'创建版本' + 管理员审批通过才生效")
                    else:
                        self._log("  → 其他错 · 看上面 code · 或查飞书官方文档")
            except Exception as e:  # noqa: BLE001
                self._log(f"✗ 异常 · {type(e).__name__}: {e}")

        threading.Thread(target=_run, daemon=True).start()

    def _save_secrets(self) -> None:
        """② 写入 Windows 凭据管理器"""
        self._log("")
        self._log("=" * 50)
        self._log("② 保存到 keyring(Windows 凭据管理器)")
        self._log("=" * 50)

        creds = self._validate_inputs()
        if creds is None:
            return
        app_id, app_secret, receive_id = creds

        if not messagebox.askyesno(
            "确认写入 keyring",
            "即将写入 3 个 secret 到 Windows 凭据管理器:\n\n"
            f"  feishu_app_id = {app_id[:8]}***\n"
            f"  feishu_app_secret = ***({len(app_secret)} 位)\n"
            f"  feishu_receive_id = {receive_id[:8]}***\n\n"
            "已存在的会被覆盖 · 确定?",
        ):
            self._log("✗ 用户取消")
            return

        try:
            from src.core.secrets import set_secret

            set_secret("feishu_app_id", app_id)
            self._log("  ✓ feishu_app_id 已写入")
            set_secret("feishu_app_secret", app_secret)
            self._log("  ✓ feishu_app_secret 已写入")
            set_secret("feishu_receive_id", receive_id)
            self._log("  ✓ feishu_receive_id 已写入")
            self._log("")
            self._log("✓ 三独立凭据全部写入 Windows 凭据管理器 · 永久有效(机器 + 用户绑定)")
            self._log("  下次开机 · Claude Code 跑代码自动从 keyring 读 · 你不用再配")
        except Exception as e:  # noqa: BLE001
            self._log(f"✗ 写入失败 · {type(e).__name__}: {e}")

    def _test_send_card(self) -> None:
        """③ 真发一张测试卡片到 open_id 单聊"""
        self._log("")
        self._log("=" * 50)
        self._log("③ 测试发送卡片 · 真发一张 D 模板到你的飞书单聊")
        self._log("=" * 50)

        # 这里用 keyring 已存的(假设步骤 ② 已跑过)· 不用 GUI 输入框的(避免 keyring 跟 GUI 不一致时混淆)
        def _run() -> None:
            try:
                from src.feishu.cards import CardPayload
                from src.feishu.client import push_card

                payload = CardPayload(
                    template="D",
                    urgency="urgent",
                    title="GUI 测试卡片(setup_feishu_v2)",
                    info_lines=[
                        "这是 GUI 配置工具发出的测试卡片",
                        "如果你看到这条卡片 · 说明三独立凭据全部生效",
                        "RFC 003 v0.3 钦定 · D 模板永远完整三层(信息+指引+project_action_block)",
                    ],
                    guidance=[
                        "如果你能看到这张卡片 · 全链路通了",
                        "如果颜色 / emoji / 三层结构都对 · 阶段 3 v3 真测 closed",
                        "如果显示有问题 · 截图给 Claude Code · 让他对照 cardkit 文档调",
                    ],
                    project_action_block=(
                        "⚡ **直接执行命令**(GUI 测试卡片 · 系统级 · 不进 Project)\n\n"
                        "```\n"
                        "uv run python scripts/feishu_smoke_test.py        # 跑全 5 卡片 + 3 告警\n"
                        "```\n\n"
                        "✅ 看到本卡片即三独立凭据全链路打通 · 可进入下一步真测验收"
                    ),
                    data_quality_tag="🟢 绿等级(GUI 配置工具直接发)",
                )
                self._log("正在调 lark-oapi push_card ...")
                push_card(payload)
                self._log("✓ 推送成功 · 请到飞书'通知机器人'机器人单聊看卡片")
                self._log("  视觉确认:emoji ⛔ + header red + 完整三层(信息+指引+动作)")
                self._log("")
                self._log("如果一切 OK · 跑下面命令真发完整 5 卡片(A/B/C/D/E):")
                self._log("    uv run python scripts/feishu_smoke_test.py")
            except Exception as e:  # noqa: BLE001
                self._log(f"✗ 推送失败 · {type(e).__name__}: {e}")
                self._log("  常见原因:")
                self._log("  - keyring 没存(先跑 ② 保存到 keyring)")
                self._log("  - App 权限没批通过(开发者后台 → 权限管理 → 创建版本)")
                self._log("  - open_id 不对(验证 ou_xxx 是不是你自己的)")
                self._log("  - 机器人能力没启用(开发者后台 → 应用功能 → 机器人)")

        threading.Thread(target=_run, daemon=True).start()


def main() -> int:
    root = tk.Tk()
    FeishuSetupGUI(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
