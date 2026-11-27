"""模块注册表：扫描 manifest，按模块编号排序；未接入的模块来自 planned.json。

新增一个模块 = 在 modules/<name>/ 下放一份 manifest.json，本文件不用动。

支持两种启动方式：
    run_all.py            —— 加载全部模块（大工作台）
    模块目录下的 start.py  —— 只加载自己（set_filter）
"""

from __future__ import annotations

import importlib
import json
from pathlib import Path

WORKSPACE = Path(__file__).resolve().parents[1]
MODULES_DIR = WORKSPACE / "modules"
PLANNED_FILE = Path(__file__).resolve().parent / "planned.json"

_ALL: list[dict] | None = None
_FILTER: str | None = None


def set_filter(module_id: str | None) -> None:
    """只启动某个模块时用（模块自己的 start.py 会调它）。"""
    global _FILTER
    _FILTER = module_id


def load_modules(force: bool = False) -> list[dict]:
    global _ALL
    if _ALL is None or force:
        _ALL = _scan()

    if _FILTER:
        return [m for m in _ALL if m.get("id") == _FILTER]
    return _ALL


def _read_json(p: Path) -> dict:
    return json.loads(p.read_text(encoding="utf-8"))


def _scan() -> list[dict]:
    mods: list[dict] = []

    for mf in sorted(MODULES_DIR.glob("*/manifest.json")):
        if mf.parent.name.startswith("_"):
            continue  # _template 这类模板目录不参与注册
        try:
            data = _read_json(mf)
        except Exception:
            continue
        # 没有 handler 的是「库模块」（只给代码调用、没有界面），不注册到左侧列表
        if not data.get("handler") and data.get("status", "ready") == "ready":
            continue
        data["_dir"] = str(mf.parent)
        data.setdefault("status", "ready")
        mods.append(data)

    if PLANNED_FILE.exists():
        try:
            for p in _read_json(PLANNED_FILE):
                p.setdefault("status", "planned")
                mods.append(p)
        except Exception:
            pass

    mods.sort(key=lambda m: (m.get("module_no", 99), m.get("id", "")))
    return mods


def get_module(module_id: str) -> dict | None:
    for m in load_modules():
        if m.get("id") == module_id:
            return m
    return None


def load_handler(manifest: dict):
    """manifest 里写 handler: "包路径:函数名"，这里动态导入。"""
    spec = manifest.get("handler")
    if not spec:
        return None
    mod_path, _, func_name = spec.partition(":")
    try:
        mod = importlib.import_module(mod_path)
    except Exception:
        return None
    return getattr(mod, func_name, None)


def public_view(m: dict) -> dict:
    """给前端的版本：去掉内部字段和 handler 字符串。"""
    return {k: v for k, v in m.items() if not k.startswith("_") and k != "handler"}
