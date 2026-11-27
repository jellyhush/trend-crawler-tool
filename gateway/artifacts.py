"""产物仓库：模块之间传递中间结果用。

模块 1 产出「structure（结构表）」，模块 8 可以引用它生成剪辑时间线。
产物以 JSON 落盘，进程重启不丢。
"""

from __future__ import annotations

import json
import time
import uuid
from pathlib import Path

STORE = Path(__file__).resolve().parent / "store" / "artifacts"


def _ensure() -> None:
    STORE.mkdir(parents=True, exist_ok=True)


def save(key: str, data, module_id: str, name: str = "") -> dict:
    _ensure()
    aid = f"{key}-{time.strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:4]}"
    meta = {
        "id": aid,
        "key": key,
        "name": name or key,
        "module": module_id,
        "created": time.time(),
        "created_text": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    (STORE / f"{aid}.json").write_text(
        json.dumps({**meta, "data": data}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return meta


def get(artifact_id: str) -> dict | None:
    p = STORE / f"{artifact_id}.json"
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def list_all(limit: int = 50) -> list[dict]:
    _ensure()
    items = []
    for p in sorted(STORE.glob("*.json"), key=lambda x: x.stat().st_mtime, reverse=True):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        items.append({k: d.get(k) for k in ("id", "key", "name", "module", "created_text")})
        if len(items) >= limit:
            break
    return items


def latest_map() -> dict[str, str]:
    """key -> 最新产物 id，供模块按 key 取用。"""
    out: dict[str, str] = {}
    for item in list_all(limit=200):
        out.setdefault(item["key"], item["id"])
    return out
