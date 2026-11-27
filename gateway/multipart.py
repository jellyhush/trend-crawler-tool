"""极简 multipart/form-data 解析（标准库实现，不引第三方）。"""

from __future__ import annotations

import re


def parse(body: bytes, boundary: bytes) -> dict[str, tuple[str, bytes]]:
    """返回 {字段名: (文件名 或 空串, 内容)}"""
    fields: dict[str, tuple[str, bytes]] = {}
    for chunk in body.split(b"--" + boundary):
        chunk = chunk.strip(b"\r\n")
        if not chunk or chunk.startswith(b"--"):
            continue
        if b"\r\n\r\n" not in chunk:
            continue
        raw_head, data = chunk.split(b"\r\n\r\n", 1)
        head = raw_head.decode("utf-8", "replace")
        m = re.search(r'name="([^"]+)"', head)
        if not m:
            continue
        f = re.search(r'filename="([^"]*)"', head)
        fields[m.group(1)] = (f.group(1) if f else "", data.rstrip(b"\r\n"))
    return fields


def boundary_of(content_type: str) -> bytes | None:
    m = re.search(r"boundary=(.+)$", content_type or "")
    return m.group(1).encode() if m else None
