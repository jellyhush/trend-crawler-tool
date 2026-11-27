"""统一网关：把各个模块汇总到一个界面。

扫描 modules/*/manifest.json 自动注册，新增模块不需要改这里的代码。
"""

from .registry import load_modules, get_module, load_handler
from .server import main

__all__ = ["load_modules", "get_module", "load_handler", "main"]
