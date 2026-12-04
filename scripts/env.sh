#!/usr/bin/env bash
# 统一 uv 路径(清 A-1 负面自检局限 3)
# pre-commit / pre-push / commit-msg hooks 通过 `source scripts/env.sh` 获取 UV_BIN

# 优先用 PATH 中的 uv(换机 / 换装法都能找到)
if command -v uv &> /dev/null; then
    UV_BIN="$(command -v uv)"
elif command -v uv.exe &> /dev/null; then
    UV_BIN="$(command -v uv.exe)"
else
    # 回退常见 Windows 默认路径(winget 安装)
    FALLBACK_WINGET="/c/Users/${USER:-${USERNAME}}/AppData/Local/Microsoft/WinGet/Links/uv.exe"
    if [ -x "$FALLBACK_WINGET" ]; then
        UV_BIN="$FALLBACK_WINGET"
    else
        echo "[env.sh] ✗ 找不到 uv · 请确认已安装且在 PATH 中" >&2
        echo "          或设置环境变量 UV_BIN 指向实际路径" >&2
        return 1 2>/dev/null || exit 1
    fi
fi

export UV_BIN
export PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

# hooks 统一用此函数跑 uv run
uv_run() {
    "$UV_BIN" run "$@"
}
export -f uv_run
