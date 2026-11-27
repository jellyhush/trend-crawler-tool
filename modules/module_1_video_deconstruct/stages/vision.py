"""多模态关键帧理解（零第三方依赖，直接用标准库发请求）。

设计原则：**模型只做「描述」，不做「归因」**。
归因（为什么这条视频爆）由 segment/template 层的标签体系完成，
避免把判断权交给一个会幻觉的模型。
"""

from __future__ import annotations

import base64
import json
import re
import urllib.error
import urllib.request
from pathlib import Path

from ..config import Config
from ..utils import get_logger

log = get_logger()

_PROMPT = """你是短视频内容分析助手。下面是同一个视频按时间顺序抽取的若干关键帧，每帧前标注了帧序号。
请逐帧描述，只描述你**看得见**的内容，不要推测销量、不要评价好坏。

输出严格 JSON 数组，不要任何解释文字：
[{"idx": 帧序号, "scene": "画面场景一句话", "action": "人物/物体在做什么", "on_screen_text": "画面上的花字或字幕原文，没有则为空字符串", "mood": "情绪/氛围，2-4字"}]

要求：
1. 帧序号必须与输入一致；
2. 每项不超过 40 字；
3. 看不清的信息写空字符串，不要编造。"""


def _b64(path: str) -> str | None:
    try:
        return base64.b64encode(Path(path).read_bytes()).decode()
    except Exception:
        return None


def _parse_json(text: str) -> list[dict]:
    text = (text or "").strip()
    text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.MULTILINE).strip()
    try:
        data = json.loads(text)
        return data if isinstance(data, list) else data.get("frames", [])
    except Exception:
        m = re.search(r"\[.*\]", text, re.S)
        if not m:
            return []
        try:
            return json.loads(m.group(0))
        except Exception:
            return []


def _post(cfg: Config, content: list[dict]) -> str:
    url = cfg.vlm_base_url.rstrip("/") + "/chat/completions"
    body = json.dumps({
        "model": cfg.vlm_model,
        "messages": [{"role": "user", "content": content}],
        "temperature": 0.1,
        "max_tokens": 1200,
    }).encode("utf-8")

    req = urllib.request.Request(url, data=body, method="POST", headers={
        "Content-Type": "application/json",
        "Authorization": f"Bearer {cfg.vlm_api_key}",
    })

    with urllib.request.urlopen(req, timeout=cfg.vlm_timeout) as resp:
        raw = resp.read().decode("utf-8", "replace")

    data = json.loads(raw)
    return (data.get("choices") or [{}])[0].get("message", {}).get("content", "") or ""


def describe(shots: list[dict], cfg: Config) -> tuple[list[dict], str | None]:
    """返回 (逐镜头描述, 警告)。未配置模型时返回空列表 + 警告，不阻断。"""
    if not cfg.vision_ready:
        return [], "未配置多模态模型（工作台左下角「模型配置」填 base_url / model / api_key）"

    usable = [s for s in shots if s.get("keyframe")]
    if not usable:
        return [], "没有可用关键帧，已跳过画面理解"

    if len(usable) > cfg.vision_max_frames:
        step = len(usable) / cfg.vision_max_frames
        usable = [usable[int(i * step)] for i in range(cfg.vision_max_frames)]

    results: list[dict] = []
    warnings: list[str] = []

    for i in range(0, len(usable), cfg.vision_batch):
        batch = usable[i:i + cfg.vision_batch]
        content: list[dict] = [{"type": "text", "text": _PROMPT}]
        for s in batch:
            b64 = _b64(s["keyframe"])
            if not b64:
                continue
            content.append({"type": "text", "text": f"帧序号 {s['idx']}"})
            content.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}})

        if len(content) == 1:
            warnings.append("关键帧读取失败，跳过画面理解")
            continue

        try:
            text = _post(cfg, content)
            for item in _parse_json(text):
                results.append({
                    "shot_idx": int(item.get("idx", -1)),
                    "scene": str(item.get("scene", ""))[:80],
                    "action": str(item.get("action", ""))[:80],
                    "on_screen_text": str(item.get("on_screen_text", ""))[:120],
                    "mood": str(item.get("mood", ""))[:12],
                })
        except urllib.error.HTTPError as exc:
            detail = ""
            try:
                detail = exc.read().decode("utf-8", "replace")[:160]
            except Exception:
                pass
            log.warning("视觉理解失败 HTTP %s %s", exc.code, detail)
            warnings.append(f"画面理解失败：HTTP {exc.code}（检查模型配置）")
            continue
        except Exception as exc:  # noqa: BLE001
            log.warning("视觉理解批次失败：%s", exc)
            warnings.append(f"画面理解部分失败：{exc.__class__.__name__}")
            continue

    if not results and not warnings:
        warnings.append("画面理解未返回有效结果（模型可能不支持图片输入）")
    return results, ("；".join(warnings) if warnings else None)
