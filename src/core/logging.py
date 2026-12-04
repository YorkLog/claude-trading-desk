"""loguru 日志系统(DEC-007 / Round 2 E4)

反偷懒:
- 禁默认 logger:禁止 `from loguru import logger`,必须 `get_logger("fetch")` 等 8 名
- 敏感词 mask:前后 3 字符保留,中间 ***;URL 密码单独处理(postgres://u:pass@h → u:***@h)
- ERROR / CRITICAL 级同时写 errors.db(DEC-007 索引)
- 按日切分 + 90 天后 gzip 归档(loguru 原生)
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path
from typing import Any

import yaml
from loguru import logger as _root_logger
from pydantic import ValidationError

from config.schemas.logging_schema import LoggerName, LoggingConfigSchema
from src.core.errors_db import ErrorRecord, ErrorsDB
from src.core.exceptions import ConfigSchemaError

# 提前编译,避免 mask 调用时重复编译
_URL_PASSWORD_RE = re.compile(r"(://[^:/\s]+):([^@\s]+)@")

#: 项目根(本文件 = <根>/src/core/logging.py)· 只用于 `load_config` 的相对路径兜底
_PROJECT_ROOT = Path(__file__).resolve().parents[2]

_CONFIG: LoggingConfigSchema | None = None
_ERRORS_DB: ErrorsDB | None = None
_CONFIGURED: bool = False
_LOGGERS_BOUND: dict[str, Any] = {}


def load_config(
    path: str | Path = "config/logging.yaml",
) -> LoggingConfigSchema:
    """读取 + pydantic 校验 logging.yaml

    相对路径先按当前目录找(各入口都 chdir 到项目根 · 行为不变);找不到再按项目根找 ——
    `src` 可编辑安装后(审计 A6 · 2026-10-29)仓库外的脚本也能 `import src.*`,而几乎每个模块 import 时就
    `get_logger`,只认当前目录会让它们在 import 那一步就因「config/logging.yaml 不存在」挂掉。
    走了项目根兜底时,配置里的相对 `logs_dir` / `errors_db_path` 也锚到项目根(不在调用者当前目录里另建 logs/)。
    """
    p = Path(path)
    anchored = False
    if not p.exists() and not p.is_absolute() and (_PROJECT_ROOT / p).exists():
        p, anchored = _PROJECT_ROOT / p, True
    if not p.exists():
        raise ConfigSchemaError(
            component="logging",
            operation=f"load_config({p})",
            root_cause=f"{p} 不存在",
        )
    try:
        data = yaml.safe_load(p.read_text(encoding="utf-8"))
        cfg = LoggingConfigSchema(**data)
    except (yaml.YAMLError, ValidationError) as e:
        raise ConfigSchemaError(
            component="logging",
            operation=f"load_config({p})",
            root_cause=str(e),
        ) from e
    if not anchored:
        return cfg
    upd = {
        k: str(_PROJECT_ROOT / v)
        for k in ("logs_dir", "errors_db_path")
        if isinstance(v := getattr(cfg, k, None), str) and not Path(v).is_absolute()
    }
    return cfg.model_copy(update=upd) if upd else cfg


def mask_sensitive(text: str, keywords: list[str]) -> str:
    """把敏感词后的值 mask:值 >6 字符保留首尾 3 字,中间 ***;≤6 字全 ***

    支持场景:
    - kv:password=abc123xyz → password=abc***xyz
    - URL:postgres://u:pass123@h → postgres://u:***@h
    - JSON / yaml / URL query / 嵌套 dict repr
    """
    # URL 中的 user:password@host
    text = _URL_PASSWORD_RE.sub(r"\1:***@", text)

    if not keywords:
        return text

    # key 可带闭合引号("token": "abc") + : 或 = + value 可带开引号
    kw_pattern = re.compile(
        r"(" + "|".join(re.escape(kw) for kw in keywords) + r")"
        r"([\"']?\s*[:=]\s*[\"']?)"
        r"([^\s\"'&,;}]+)",
        re.IGNORECASE,
    )

    def _sub(m: re.Match[str]) -> str:
        key, sep, val = m.group(1), m.group(2), m.group(3)
        masked = val[:3] + "***" + val[-3:] if len(val) > 6 else "***"
        return f"{key}{sep}{masked}"

    return kw_pattern.sub(_sub, text)


def _make_patcher(keywords: list[str]):
    def _patcher(record: Any) -> None:
        record["message"] = mask_sensitive(record["message"], keywords)

    return _patcher


def _make_name_filter(target: str, keywords: list[str]):
    def _filter(record: Any) -> bool:
        return record["extra"].get("logger_name") == target

    return _filter


def _errors_db_sink(message: Any) -> None:
    """loguru 自定义 sink · ERROR/CRITICAL 写入 errors.db"""
    global _ERRORS_DB
    if _ERRORS_DB is None:
        return
    rec = message.record
    if rec["level"].name not in ("ERROR", "CRITICAL"):
        return
    tb = None
    if rec["exception"] is not None:
        # 避免在 __repr__ 时 crash,优先字符串化
        try:
            tb = str(rec["exception"])
        except Exception:  # noqa: BLE001 · sink 不允许再 raise
            tb = "<traceback repr failed>"
    try:
        _ERRORS_DB.insert(
            ErrorRecord(
                timestamp=rec["time"],
                logger=rec["extra"].get("logger_name", "unknown"),
                level=rec["level"].name,
                module=rec["name"] or "unknown",
                function=rec.get("function"),
                message=rec["message"],
                traceback=tb,
                context_json=None,
            )
        )
    except Exception:  # noqa: BLE001 · sink 不允许再 raise,防止日志递归
        # 写失败打 stderr,不抛异常(否则 logger 本身挂)
        sys.stderr.write(f"[logging] errors.db sink 失败:message={rec['message']!r}\n")


def configure(cfg: LoggingConfigSchema | None = None) -> None:
    """初始化或重配 logger · 幂等"""
    global _CONFIG, _ERRORS_DB, _CONFIGURED, _LOGGERS_BOUND
    if cfg is None:
        cfg = load_config()
    _CONFIG = cfg
    _LOGGERS_BOUND = {}

    _root_logger.remove()
    _root_logger.configure(patcher=_make_patcher(cfg.mask_keywords))

    logs_dir = Path(cfg.logs_dir)
    logs_dir.mkdir(parents=True, exist_ok=True)

    # 控制台 sink(2026-06-24 P2-4 · D7-04 信噪比治本):
    #   默认(stdio MCP / 测试 / 其它进程)= 全级别 → stderr。🔴 关键:stdio MCP 的 stdout 是
    #   JSON-RPC 协议通道 · 绝不能写日志(否则污染协议流搞坏 18 个 server)· 保持原行为最安全。
    #   仅 scheduler(main.py 设 CHINA_INVEST_LOG_CONSOLE_SPLIT=1)开双轨:INFO→stdout(pm2 out.log)·
    #   WARNING/ERROR/CRITICAL→stderr(pm2 err.log)→ err.log 回归"只放需关注的异常"(原 99.6% 是
    #   INFO 心跳 · 真 ERROR 被 7.9 万行淹没 · 人工巡检几乎找不到)。
    #   per-logger 文件 sink(下方)始终各收全级别 · 不影响 grep logs/<name>-*.log 引用。
    # ⚠️ DEC-161 G7③(2026-07-11)· 时间戳加时区后缀 ZZ(如 +1000)· 防三时区错位人读误判
    #   (应用 UTC+10 +10 / PG 吉隆坡 +8 / cron 北京 +8 · DEC-156 搬澳后 loguru 本地=UTC+10)。
    _console_format = (
        "<green>{time:YYYY-MM-DD HH:mm:ss ZZ}</green> | "
        "<level>{level}</level> | "
        "{extra[logger_name]} | {message}"
    )
    if os.environ.get("CHINA_INVEST_LOG_CONSOLE_SPLIT") in ("1", "true", "True"):
        _warning_no = _root_logger.level("WARNING").no
        _root_logger.add(
            sys.stdout,
            level="INFO",
            filter=lambda r: r["level"].no < _warning_no,  # 仅 INFO/DEBUG → stdout
            format=_console_format,
        )
        _root_logger.add(sys.stderr, level="WARNING", format=_console_format)
    else:
        # 默认全级别 stderr(stdio MCP 安全 · 不污染 stdout 协议通道)
        _root_logger.add(sys.stderr, level="INFO", format=_console_format)

    # 每个 logger 一个文件
    # ⚠️ DEC-105(2026-06-01)治本 · loguru 午夜轮转 PermissionError [WinError 32]:
    #   每个调 configure() 的进程(1 scheduler + 18 stdio MCP)默认【急切】打开全部 9 个日志
    #   文件句柄(含从不写的 feishu)· 午夜 00:00 全去 rename 同一 feishu-YYYYMMDD.log → 跨进程
    #   rename 冲突 WinError 32(无害但刷错)。
    #   治本 delay=True:文件【首次写入时】才打开 → MCP 进程只写 mcp logger → 永不打开 feishu/fetch
    #   等(feishu 仅 scheduler 单进程写)→ 单写者无跨进程 rename 冲突。不改文件名 = 不破坏告警里
    #   一堆 grep logs/feishu-*.log / logs/fetch-*.log 引用(src/feishu/alerts.py 等)。
    #   详 docs/decisions/DEC-105-*.md。
    for lcfg in cfg.loggers:
        # ⚠️ DEC-162 P2-6(2026-07-12)· mcp = 唯一多进程共写 sink(1 scheduler + 18 stdio MCP ·
        #   每进程各 configure() 各写同名 mcp-YYYYMMDD.log)· gz 压缩在午夜轮转时对旧文件 os.remove ·
        #   跨进程句柄未释放 → PermissionError [WinError 32] 每天午夜固定刷 err.log + .log/.gz 双存。
        #   DEC-105 delay=True 只治单写者(feishu/fetch 仅 scheduler 写 · 首写才开句柄)· 对真多写者
        #   mcp 无效(18 进程都写 mcp)。治本:mcp sink 强制 compression=None(压缩交 pm2-logrotate /
        #   手动统一)· 不改文件名(改带 pid 名会散落日志 + 破坏 DEC-007 logs/mcp-*.log grep 引用)·
        #   副作用最小。retention 仍按 .log 清理 · 其余单写者 logger 保持各自 gz 不动。
        #   详见 docs/decisions/DEC-162-*.md。
        # 🔴 2026-10-20 扩到全部 sink:「feishu / fetch / db 仅 scheduler 写」的前提早已不成立 ——
        #   MCP 进程 import 了 fetch / db / feishu 模块,照样写这三个 logger(10-19 21:00 北京 = 本机 00:00
        #   轮转 · feishu-20261019 / fetch-20261019 两处 WinError 32 · db / feishu / fetch 三处 .log + .gz 双存)。
        #   压缩在轮转里抛错的代价不止噪声:loguru `_terminate_file` 抛在 `_create_file` 之前 ⇒ **触发轮转的
        #   那一条日志丢失**、retention 那一轮跳过;后到的进程见 .gz 已在 ⇒ 改名成带时间戳的副本再压一份(三存)。
        #   ⇒ 轮转一律不压缩(只换文件名 · 不 rename 不 remove · 不撞句柄);配置 `compression: gz` 改由
        #   每晚 03:30 `prune_dup_logs` 对 ≥2 天、没人再持句柄的旧 .log 压缩(先改名试锁 · 全量解压比对再删原件)。
        _compression = None
        _root_logger.add(
            str(logs_dir / f"{lcfg.name}-{{time:YYYYMMDD}}.log"),
            level=lcfg.level,
            filter=_make_name_filter(lcfg.name, cfg.mask_keywords),
            rotation=lcfg.rotation,
            retention=f"{lcfg.retention_days} days",
            compression=_compression,
            enqueue=lcfg.enqueue,
            delay=True,  # ⚠️ DEC-105 · 首次写入才开文件(治午夜跨进程 rename WinError 32)
            format=(
                # DEC-161 G7③ · 加时区后缀 ZZ 防三时区错位人读误判(UTC+10/吉隆坡/北京)
                "{time:YYYY-MM-DD HH:mm:ss.SSS ZZ} | {level} | {name}:{function}:{line} | {message}"
            ),
        )

    # errors.db sink
    if _ERRORS_DB is not None:
        _ERRORS_DB.close()
    _ERRORS_DB = ErrorsDB(cfg.errors_db_path).connect()
    _root_logger.add(_errors_db_sink, level="ERROR")

    _CONFIGURED = True


def get_logger(name: LoggerName) -> Any:
    """按 6 类名字返回绑定 logger(2026-10-29 删 hook / skill / error 三个零写方)(禁默认 logger · 禁止 from loguru import logger)"""
    global _LOGGERS_BOUND
    if not _CONFIGURED:
        configure()
    if name not in _LOGGERS_BOUND:
        _LOGGERS_BOUND[name] = _root_logger.bind(logger_name=name)
    return _LOGGERS_BOUND[name]


class _StdlibInterceptHandler:
    """stdlib logging → loguru 转发(DEC-161 G7①)· 让第三方库(APScheduler)内部事件可观测.

    真因:APScheduler misfire / max_instances skip 走 stdlib logging(loguru 默认不捕)→
    fetch_auction_1min 撞 1min cron + max_instances=1 的 skip 被静默瞒过(G5 根因之一)。
    治本:装 InterceptHandler 到指定 stdlib logger · 转发进 loguru(绑 logger_name=db 进文件 sink)。
    """

    def __init__(self, bind_name: str = "db") -> None:
        import logging

        self._logging = logging
        self.level = logging.NOTSET
        self._bind = bind_name

    # 满足 logging.Handler 接口(不继承以避免 loguru/stdlib 交叉复杂度)
    def handle(self, record: Any) -> None:
        try:
            level = _root_logger.level(record.levelname).name
        except (ValueError, AttributeError):
            level = record.levelno
        try:
            msg = record.getMessage()
        except Exception:  # noqa: BLE001
            msg = str(getattr(record, "msg", record))
        _root_logger.bind(logger_name=self._bind).opt(depth=1, exception=record.exc_info).log(
            level, f"[{record.name}] {msg}"
        )

    # logging 框架会调 handle();部分路径调 emit()——都指向同一转发
    emit = handle

    def createLock(self) -> None:  # noqa: N802 · logging.Handler 接口
        self.lock = None

    def acquire(self) -> None:
        pass

    def release(self) -> None:
        pass


def intercept_stdlib_logging(logger_names: list[str], *, bind_name: str = "db") -> None:
    """把指定 stdlib logger 的记录转发进 loguru(DEC-161 G7① · APScheduler 事件可观测).

    幂等:重复调用只保留一个 InterceptHandler。scheduler 启动时对 ['apscheduler'] 调用。
    """
    import logging

    handler = _StdlibInterceptHandler(bind_name=bind_name)
    for name in logger_names:
        lg = logging.getLogger(name)
        lg.handlers = [h for h in lg.handlers if not isinstance(h, _StdlibInterceptHandler)]
        lg.addHandler(handler)  # type: ignore[arg-type]
        lg.setLevel(logging.INFO)
        lg.propagate = False


def reset_for_test() -> None:
    """测试辅助:清状态,释放 errors.db 文件句柄"""
    global _CONFIG, _ERRORS_DB, _CONFIGURED, _LOGGERS_BOUND
    _root_logger.remove()
    if _ERRORS_DB is not None:
        _ERRORS_DB.close()
    _CONFIG = None
    _ERRORS_DB = None
    _CONFIGURED = False
    _LOGGERS_BOUND = {}


__all__ = [
    "get_logger",
    "configure",
    "intercept_stdlib_logging",
    "load_config",
    "mask_sensitive",
    "reset_for_test",
]
