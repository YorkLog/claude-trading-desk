"""自定义异常层级(DEC-008 · A-2)

反偷懒约束:所有异常必须提供 3 个字段
- component: 出错模块(如 "pg" / "fetch/akshare" / "mcp/china-market")
- operation: 正在做什么(如 "connect" / "get_stock_daily")
- root_cause: 具体原因(如 "keyring entry 'pg_password' not found")

基类签名强制三字段:缺参数抛 TypeError(Python 签名层拦截),
空字符串抛 ValueError(运行时显式拦截)。禁止写不带 root_cause 的异常。
"""

from __future__ import annotations


class ChinaInvestError(Exception):
    """所有业务异常基类"""

    def __init__(self, component: str, operation: str, root_cause: str) -> None:
        if not component or not operation or not root_cause:
            raise ValueError(
                "ChinaInvestError 三字段 (component / operation / root_cause) 不允许为空"
            )
        self.component = component
        self.operation = operation
        self.root_cause = root_cause
        super().__init__(f"[{component}] {operation} → {root_cause}")


# --- 数据源 ---
class DataSourceError(ChinaInvestError):
    """数据源基类(AKShare / Tushare / 巨潮 / 东方财富)"""


class AKShareError(DataSourceError):
    """AKShare 抓取失败"""


class TushareError(DataSourceError):
    """Tushare 抓取失败"""


class DataSourceAllFailedError(DataSourceError):
    """三源同时挂(Round 1 A1)→ 触发降级告警"""


# --- MCP ---
class MCPServerError(ChinaInvestError):
    """MCP Server 调用失败(stdio / 健康检查)"""


# --- Skill ---
class SkillError(ChinaInvestError):
    """Skill 调用失败"""


class SkillOutputParseError(SkillError):
    """Skill 输出反偷懒四件套解析失败(Round 2 F2)→ 自动重跑 ≤3 次"""


# --- Hook ---
class HookError(ChinaInvestError):
    """Hook 基类"""


class HookTriggerError(HookError):
    """Hook 触发阶段异常"""


# --- 飞书 ---
class FeishuError(ChinaInvestError):
    """飞书推送基类"""


class FeishuPushFailedError(FeishuError):
    """推送失败 → 写入 undelivered_messages 队列(Round 2 E3)"""


# --- 数据库 ---
class DatabaseError(ChinaInvestError):
    """数据库基类(PG / DuckDB / SQLite)"""


class TransactionError(DatabaseError):
    """事务一致性失败 → ROLLBACK + 告警(Round 2 E4)"""


# --- 配置 / Secrets ---
class ConfigError(ChinaInvestError):
    """配置基类"""


class ConfigSchemaError(ConfigError):
    """pydantic schema 验证失败(Round 2 E4 启动前)"""


class SecretMissingError(ConfigError):
    """keyring 读不到指定 key"""


class SecretBackendError(ConfigError):
    """keyring backend 不可用(Windows 凭据管理服务未启 / 平台不支持)"""


__all__ = [
    "ChinaInvestError",
    "DataSourceError",
    "AKShareError",
    "TushareError",
    "DataSourceAllFailedError",
    "MCPServerError",
    "SkillError",
    "SkillOutputParseError",
    "HookError",
    "HookTriggerError",
    "FeishuError",
    "FeishuPushFailedError",
    "DatabaseError",
    "TransactionError",
    "ConfigError",
    "ConfigSchemaError",
    "SecretMissingError",
    "SecretBackendError",
]
