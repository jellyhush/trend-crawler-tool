"""只启动本模块（单模块模式）。

在大工作台里进到本目录，双击「run_module.bat」，或执行：
    python start.py

它只加载自己，左侧列表里就一项，端口 8790。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

MODULE_DIR = Path(__file__).resolve().parent
WORKSPACE = MODULE_DIR.parents[1]

for p in (str(WORKSPACE), str(WORKSPACE / ".pylibs")):
    if p not in sys.path:
        sys.path.insert(0, p)


def main() -> int:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except Exception:
            pass

    manifest_path = MODULE_DIR / "manifest.json"
    if not manifest_path.exists():
        print("找不到 manifest.json，这个目录不是标准模块。")
        return 1

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    try:
        from gateway.server import main as serve
    except Exception as exc:  # noqa: BLE001
        print("\n  找不到工作台外壳（gateway/）。")
        print("  这个模块要放在大工作台的 modules/ 目录下才能单独启动。")
        print(f"  详细：{exc}\n")
        return 1

    serve(port=8790, open_browser=True, only=manifest["id"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
