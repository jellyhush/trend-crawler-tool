"""模块模板：把别人的代码接进来，改这一个文件就行。

网关只认这个签名，别的什么都不管：

    handle(payload, files, work_dir) -> dict

返回值里 **必须有 ok**，其余都可选。
"""

from __future__ import annotations

from pathlib import Path


def _truthy(v) -> bool:
    return str(v).strip().lower() in {"1", "true", "on", "yes"}


def handle(payload: dict, files: dict[str, tuple[str, bytes]], work_dir: Path) -> dict:
    # ---------- 1. 取出上传的文件 ----------
    # files 长这样：{"file": ("原文件名.jpg", b"\x89PNG...")}
    item = files.get("file")
    if not item or not item[1]:
        return {"ok": False, "error": "没有收到文件"}

    name, data = item
    suffix = Path(name).suffix or ".bin"
    saved = Path(work_dir) / f"input{suffix}"
    saved.write_bytes(data)

    # ---------- 2. 取表单参数 ----------
    # 值都是字符串，复选框是 "1" / "0"
    debug = _truthy(payload.get("debug", "0"))

    # ---------- 3. 取上游产物（可选）----------
    # 别的模块跑过，这里就能拿到它的产物 ID
    artifacts_map = payload.get("_artifacts") or {}
    if "structure" in artifacts_map:
        pass  # 想用模块 1 的结构表，就在这里按 ID 取

    # ---------- 4. 调你自己的逻辑 ----------
    # 这里换成队友的函数，例如：
    #     from modules.module_6_comment_intent.core import analyze
    #     result = analyze(str(saved))
    result = {
        "score": 88,
        "label": "高意向",
        "note": f"收到 {name}，{len(data)} 字节" + ("（调试）" if debug else ""),
    }

    # ---------- 5. 拼展示内容 ----------
    # html 直接渲染到右侧，写法随意，能显示就行
    html = f"""
    <div style="font-size:13px;line-height:1.9">
      <p><b>文件：</b>{name}</p>
      <p><b>意向分：</b><span style="color:#fe2c55;font-size:20px;font-weight:800">{result['score']}</span></p>
      <p><b>判定：</b>{result['label']}</p>
      <p style="color:#6b7280">{result['note']}</p>
    </div>
    """

    # ---------- 6. 返回 ----------
    return {
        "ok": True,
        "html": html,                      # 必填，页面右侧显示
        "markdown": "",                    # 可选
        "data": result,                    # 可选，结构化结果
        "artifacts": {"my_output": result},  # 可选，产出给其它模块用
    }
