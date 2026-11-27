"""仅在项目根缺少 shared/ 时启用的兜底实现。

正常情况下 impl.py 会优先 `from shared.result import ok, fail`；
只有在没有 shared/ 的独立环境里才回退到这里，保证模块可自测。

注意：这里只提供同名同签名的纯函数，不创建 shared/ 目录，也不碰 core/。
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from pathlib import Path

MODULE = "video_frame"
ROOT = Path(__file__).resolve().parents[2]

# 与 shared.paths 同名常量
# 注：本机系统临时目录对 ffmpeg 不可写，兜底版把 TEMP 放到模块目录内，保证产物不越界
OUTPUT = Path(__file__).resolve().parent / ".tmp"
TEMP = OUTPUT
DATA_DB = ROOT / "db" / "baokuan.db"

_LOG_DIR = Path(__file__).resolve().parent / "logs"


def ok(data: dict, module: str, source: str = "", cost_ms: int = 0, degraded: list | None = None) -> dict:
    return {
        "ok": True,
        "data": data if isinstance(data, dict) else {},
        "error": "",
        "meta": {
            "mock": False,
            "source": source or "local",
            "cost_ms": int(cost_ms or 0),
            "module": module,
            "degraded": list(degraded or []),
        },
    }


def fail(error: str, module: str, code: str = "", degraded: list | None = None) -> dict:
    return {
        "ok": False,
        "data": {},
        "error": (error or "未知错误")[:60],
        "meta": {
            "mock": False,
            "source": "local",
            "cost_ms": 0,
            "module": module,
            "degraded": list(degraded or []) + ([code] if code else []),
        },
    }


def log(msg: str, module: str, level: str = "INFO") -> None:
    """兜底日志：写文件，不碰 stdout。"""
    try:
        _LOG_DIR.mkdir(parents=True, exist_ok=True)
        line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} | {level:<5} | {module} | {msg}\n"
        with (_LOG_DIR / f"{module}.log").open("a", encoding="utf-8") as f:
            f.write(line)
    except Exception:
        pass


def vision_config() -> dict:
    """没有 core/config 时，从环境变量读视觉模型配置。"""
    return {
        "api_key": os.getenv("VLM_API_KEY", ""),
        "base_url": os.getenv("VLM_BASE_URL", ""),
        "model": os.getenv("VLM_MODEL", ""),
    }


__all__ = ["ok", "fail", "log", "vision_config", "TEMP", "OUTPUT", "DATA_DB", "MODULE", "ROOT"]
