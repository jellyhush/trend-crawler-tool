"""统一工作台启动入口（所有模块汇总在一个界面）。

    python run_all.py
    → http://127.0.0.1:8787

和在 PyCharm 里右键 Run 一样。
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PYLIB = ROOT / ".pylibs"

for p in (str(ROOT), str(PYLIB)):
    if p not in sys.path:
        sys.path.insert(0, p)


def ensure_ffmpeg() -> bool:
    from modules.module_1_video_deconstruct.utils import find_ffmpeg

    if find_ffmpeg():
        return True
    print("\n  首次运行：正在安装视频处理组件 ffmpeg（约 30 秒）...\n")
    try:
        subprocess.check_call([sys.executable, "-m", "pip", "install", "--quiet",
                               "--target", str(PYLIB), "imageio-ffmpeg"])
    except Exception as exc:  # noqa: BLE001
        print(f"\n  [失败] {exc}")
        return False
    return find_ffmpeg() is not None


def main() -> int:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except Exception:
            pass

    if not ensure_ffmpeg():
        input("按回车退出...")
        return 1

    from gateway.server import main as serve
    serve(8787, open_browser=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
