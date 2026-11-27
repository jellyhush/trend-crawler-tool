"""通用工具：路径、日志、ffmpeg 定位、时间格式。

本文件不依赖任何第三方包，保证模块在「裸环境」下也能 import。
"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path

MODULE_DIR = Path(__file__).resolve().parent
WORKSPACE_DIR = MODULE_DIR.parents[1]          # .../default-workspace
OUTPUTS_DIR = MODULE_DIR / "outputs"
LOGS_DIR = MODULE_DIR / "logs"

# ---------------------------------------------------------------------------
# 依赖引导：团队约定把可选依赖装在 workspace/.pylibs 下，这里自动加进 sys.path
# ---------------------------------------------------------------------------
_PYLIB_DIR = WORKSPACE_DIR / ".pylibs"
if _PYLIB_DIR.is_dir() and str(_PYLIB_DIR) not in sys.path:
    sys.path.insert(0, str(_PYLIB_DIR))


def ensure_dir(path: str | Path) -> Path:
    p = Path(path)
    p.mkdir(parents=True, exist_ok=True)
    return p


def new_job_dir(prefix: str = "job") -> Path:
    """每次运行一个独立目录，避免互相覆盖（规范要求：数据不外溢）。"""
    name = f"{prefix}_{time.strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
    return ensure_dir(OUTPUTS_DIR / name)


def get_logger(name: str = "module1") -> logging.Logger:
    """日志只写自己模块目录（团队规范第 5 条：禁止 print）。"""
    logger = logging.getLogger(name)
    if logger.handlers:
        return logger
    logger.setLevel(logging.INFO)
    fmt = logging.Formatter("%(asctime)s | %(levelname)-7s | %(message)s", "%Y-%m-%d %H:%M:%S")

    ensure_dir(LOGS_DIR)
    fh = logging.FileHandler(LOGS_DIR / f"{name}.log", encoding="utf-8")
    fh.setFormatter(fmt)
    logger.addHandler(fh)

    sh = logging.StreamHandler(sys.stderr)
    sh.setFormatter(fmt)
    logger.addHandler(sh)
    return logger


def find_ffmpeg() -> str | None:
    """按「系统 PATH -> imageio-ffmpeg 内置二进制」顺序找 ffmpeg。"""
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg  # type: ignore

        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def run_cmd(cmd: list[str], timeout: float = 120.0) -> subprocess.CompletedProcess:
    """跑子进程，统一 UTF-8 与 Windows 无窗口。"""
    kwargs: dict = {
        "capture_output": True,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
        "timeout": timeout,
    }
    if os.name == "nt":
        kwargs["creationflags"] = 0x08000000  # CREATE_NO_WINDOW
    return subprocess.run(cmd, **kwargs)


def load_env(path: str | Path | None = None) -> None:
    """读取工作区根目录的 .env，写入环境变量（已存在的不覆盖）。

    这样配置多模态模型不用改代码，也不用每次开窗口前 set 一遍。
    """
    p = Path(path) if path else (WORKSPACE_DIR / ".env")
    if not p.exists():
        return
    try:
        for raw in p.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, val = line.partition("=")
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = val
    except Exception:
        pass


# 模块被 import 时就把 .env 读进来（早于 Config 实例化）
load_env()


def ts(seconds: float) -> str:
    """秒 -> mm:ss.s"""
    seconds = max(0.0, float(seconds))
    m, s = divmod(seconds, 60)
    return f"{int(m):02d}:{s:04.1f}"


def clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))
