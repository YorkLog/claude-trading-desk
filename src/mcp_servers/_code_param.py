"""MCP 工具「股票代码」入参的类型别名(0827B 治本 · 2026-08-28)

## 它治什么(v6 首日 P0 · 三个独立报告同日撞上同一堵墙)

2026-08-27 夜链首战,三个 Cowork 任务各自独立报告了同一个故障:

- 主线研判场:`query_consensus_revision` / `query_research_reports` /
  `query_main_business_segment` / `query_kpl_concept` 四个工具,13 席里 12 席命中;
- 裁决庭:`record_decision` 对 `XXXXXX` / `601899` 不可用 ⇒ **闸门 18 红旗门与决策档案
  当晚对 3xxxxx / 6xxxxx 代码双失效**,4 张 verdict 只能落产物;
- 个股深备忘批:`record_dossier` 同型,并**经名单门间接卡死整个 deep_memo 写口**
  (名单门读 `decisions`,而两票正因本 bug 没能写进 `decisions`)。

报错原文一律是:
`code Input should be a valid string [type=string_type, input_value=601899, input_type=int]`

## 真根因(不是「schema 无 type 声明」)

研判场当晚推断「schema 里 stock_code 无 type 声明」——**查证后不成立**,schema 里有 type。
真判据是**形状**,三条互相独立的证据同向:

| 参数 schema 形状 | 08-27/28 实战 |
|---|---|
| `{"type":"string"}`(必填 · 扁平) | `search_announcement` / `get_realtime_quote_extended` / `get_consensus_eps` 全部正常 |
| `{"anyOf":[{"type":"string"},{"type":"null"}]}`(可选) | 上述四个 query + `record_decision` + `record_dossier` 全挂 |
| 同一 anyOf 工具但传 `0` 开头代码 | `query_decisions(002354/002179/000938)` 正常 |

⇒ 联合模型面对 `anyOf[string,null]` 时,会把「看起来像数字」的 code 写成 JSON number;
而 `000938` 这类**前导零代码不是合法 JSON number**,只能保持带引号 —— 这解释了为什么
故障恰好只打 3xxxxx / 6xxxxx,且恰好只打可选参数。

## 修法(只动服务端,因为客户端不在我们手里)

`BeforeValidator` 在 pydantic 校验前把 int 归一成 6 位零填充字符串。
**JSON schema 不变**(仍是 `anyOf[string,null]`)—— 不去 schema 里把 integer 声明成合法,
避免把「客户端的坏习惯」写成契约。

零填充是安全的:任何**能**以 int 到达的 code 本身就无前导零(有前导零就不是合法 JSON number),
`str(601899).zfill(6) == "601899"` 恒等;zfill 只对将来可能出现的短整型代码兜底。

⚠️ **生效条件**:MCP server 改动**必须重启 Cowork 才对 LLM 生效**(C 组 2026-08-27 钦定)。
"""

from __future__ import annotations

from typing import Annotated, Any

from pydantic import BeforeValidator

__all__ = [
    "SHORT_INT_CODE_MSG",
    "Code",
    "CodeList",
    "MixedCodeList",
    "OptCode",
    "OptCodeList",
    "coerce_code",
    "coerce_mixed_code",
]


def coerce_code(v: Any) -> Any:
    """int 型股票代码 → 6 位零填充 str · 其余原样透传(校验交给 pydantic 本身)"""
    if isinstance(v, bool):  # bool 是 int 子类 · 不是代码,别悄悄变成 "000001"
        return v
    if isinstance(v, int):
        return str(v).zfill(6)
    if isinstance(v, list):
        return [str(x).zfill(6) if isinstance(x, int) and not isinstance(x, bool) else x for x in v]
    return v


def coerce_ref(v: Any) -> Any:
    """决策号前缀:全数字的前缀同样会被转 int(`rotation_of` / `supersedes`)· 还原成 ≥8 位 str · 其余原样."""
    if isinstance(v, bool):
        return v
    if isinstance(v, int):
        return str(v).zfill(8)
    if isinstance(v, list):
        return [str(x).zfill(8) if isinstance(x, int) and not isinstance(x, bool) else x for x in v]
    return v


# 可选决策号(完整 UUID 或 ≥8 位前缀)· 单个 / 单个或列表
OptRef = Annotated[str | None, BeforeValidator(coerce_ref)]
OptRefOrList = Annotated[list[str] | str | None, BeforeValidator(coerce_ref)]

# 可选单只代码入参(`stock_code: OptCode = None` / `code: OptCode = None`)
OptCode = Annotated[str | None, BeforeValidator(coerce_code)]

# 可选代码列表入参(`stock_codes: OptCodeList = None`)
OptCodeList = Annotated[list[str] | None, BeforeValidator(coerce_code)]

Code = Annotated[str, BeforeValidator(coerce_code)]
CodeList = Annotated[list[str], BeforeValidator(coerce_code)]

#: A 股 / 港股混用的入参里,数字代码不足 6 位时的拒收话(工单 2026-11-24 第二轮 R8)
SHORT_INT_CODE_MSG = (
    "数字代码不足 6 位 · A 股与港股分不清 · 请发字符串(A 股 '002771' · 港股 '00700.HK')"
)
#: 6 位数字代码的下界(≥ 它的整数照转字符串 · 不补零也不会丢位)
_SIX_DIGIT_MIN = 100000


def _mixed_one(x: Any) -> Any:
    if isinstance(x, bool) or not isinstance(
        x, int
    ):  # bool 不是代码 · 字符串原样(港股 `00700` / `06127.HK` 都是串)
        return x
    if x >= _SIX_DIGIT_MIN:
        return str(x)
    raise ValueError(SHORT_INT_CODE_MSG)


def coerce_mixed_code(v: Any) -> Any:
    """A 股 / 港股混用的代码(列表):≥ 100000 的整数照转字符串;**不足 6 位的整数拒收**(不补零);其余原样.

    为什么不跟 `coerce_code` 一样补零:`700` 可以是 A 股 `000700`,也可以是港股 `00700` —— 补成 A 股码是静默猜错
    (一轮评审 Q4:`get_realtime_quote_extended` 说明明写收港股码,原先整单拒收、改用 `CodeList` 后变成悄悄读成 A 股)。
    """
    if isinstance(v, list):
        return [_mixed_one(x) for x in v]
    return _mixed_one(v)


# A 股 / 港股混用的代码列表(`get_realtime_quote_extended.codes` · R8)· JSON schema 不变(array of string)
MixedCodeList = Annotated[list[str], BeforeValidator(coerce_mixed_code)]
