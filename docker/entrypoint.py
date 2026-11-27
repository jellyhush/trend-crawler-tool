"""容器启动入口：把工作台监听到 0.0.0.0，供宿主机访问。

不改动 gateway 源码，只在运行时替换监听地址。
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import gateway.server as server


class LanServer(server._Server):
    def __init__(self, addr, handler, *args, **kwargs):
        super().__init__(("0.0.0.0", addr[1]), handler, *args, **kwargs)


server._Server = LanServer

if __name__ == "__main__":
    server.main(8787, open_browser=False)
