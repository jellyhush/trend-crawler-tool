"""对外接口层：统一响应包、Mock、异步任务、Agent 工具注册。

团队规范兼容说明
----------------
* 规范原文要求「输出 Markdown 字符串」——本模块同时提供：
  - ``video_deconstruct``   -> 统一响应包 dict（推荐，data 为结构化 JSON）
  - ``video_deconstruct_md``-> 纯 Markdown 字符串（严格按原文规范，供不改造的前端直接用）
* 长任务（>10s）支持 ``async_mode=True`` 返回 task_id，用 ``get_task`` 轮询。
"""

from __future__ import annotations

import subprocess
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

from . import pipeline
from .config import Config
from .mock import samples as mock_samples
from .render import render
from .utils import get_logger

log = get_logger()

MODULE_ID = "1"
MODULE_NAME = "video_deconstruct"

_EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="m1")
_TASKS: dict[str, dict] = {}


# ---------------------------------------------------------------------------
# 响应包
# ---------------------------------------------------------------------------
def _ok(data, markdown: str | None, meta: dict | None = None) -> dict:
    return {"ok": True, "code": "OK", "data": data, "markdown": markdown,
            "error": None, "meta": meta or {}}


def _err(code: str, msg: str, detail: str | None = None, meta: dict | None = None) -> dict:
    return {"ok": False, "code": code, "data": None, "markdown": None,
            "error": {"code": code, "msg": msg, "detail": detail}, "meta": meta or {}}


def _classify(exc: Exception) -> tuple[str, str]:
    if isinstance(exc, FileNotFoundError):
        return "VIDEO_NOT_FOUND", "视频文件不存在"
    if isinstance(exc, ValueError):
        return "INVALID_ARGUMENT", str(exc)
    if isinstance(exc, subprocess.TimeoutExpired):
        return "TIMEOUT", "视频处理超时"
    return "INTERNAL_ERROR", "模块内部错误"


# ---------------------------------------------------------------------------
# 核心入口
# ---------------------------------------------------------------------------
def video_deconstruct(payload: dict | None = None, mock: bool = False) -> dict:
    """视频 -> 爆款结构拆解。

    Args:
        payload: 见 README「入参契约」。
        mock: True 时返回预设样例（不调用任何真实接口），用于联调与答辩兜底。

    Returns:
        统一响应包：``{ok, code, data, markdown, error, meta}``
    """
    payload = dict(payload or {})
    t0 = time.time()

    if mock:
        return _run_mock(payload, t0)

    if payload.get("async_mode"):
        return _submit_async(payload, t0)

    try:
        result = pipeline.run(payload, Config.from_payload(payload))
        md = render(result)
        return _ok(result, md, {
            "module": MODULE_ID,
            "name": MODULE_NAME,
            "elapsed_ms": int((time.time() - t0) * 1000),
            "mock": False,
        })
    except Exception as exc:  # noqa: BLE001
        code, msg = _classify(exc)
        if code in ("INVALID_ARGUMENT", "VIDEO_NOT_FOUND"):
            log.warning("入参校验失败：%s", msg)   # 预期内错误，不打堆栈
        else:
            log.exception("拆解失败：%s", exc)
        return _err(code, msg, f"{exc.__class__.__name__}: {exc}",
                    {"module": MODULE_ID, "elapsed_ms": int((time.time() - t0) * 1000)})


def video_deconstruct_md(payload: dict | None = None, mock: bool = False) -> str:
    """严格按团队规范：直接返回 Markdown 字符串。"""
    resp = video_deconstruct(payload, mock=mock)
    if resp.get("ok"):
        return resp.get("markdown") or ""
    return f"## 拆解失败\n\n> {resp['error']['msg']}（{resp['error']['code']}）"


# ---------------------------------------------------------------------------
# Mock
# ---------------------------------------------------------------------------
def _run_mock(payload: dict, t0: float) -> dict:
    idx = payload.get("sample_index", 0)
    try:
        idx = int(idx)
    except (TypeError, ValueError):
        idx = 0
    data, meta = mock_samples.get(idx)
    md = render(data)
    return _ok(data, md, {
        "module": MODULE_ID,
        "name": MODULE_NAME,
        "mock": True,
        "sample": meta["name"],
        "sample_index": idx,
        "available_samples": [m["name"] for m in mock_samples.SAMPLES_META],
        "elapsed_ms": int((time.time() - t0) * 1000),
    })


# ---------------------------------------------------------------------------
# 异步任务
# ---------------------------------------------------------------------------
def _submit_async(payload: dict, t0: float) -> dict:
    task_id = uuid.uuid4().hex[:12]
    _TASKS[task_id] = {
        "task_id": task_id, "status": "running", "created": time.time(),
        "result": None, "error": None,
    }

    def _work():
        try:
            result = pipeline.run(payload, Config.from_payload(payload))
            _TASKS[task_id].update(status="done", result=result,
                                   markdown=render(result), finished=time.time())
        except Exception as exc:  # noqa: BLE001
            code, msg = _classify(exc)
            log.exception("异步任务失败：%s", exc)
            _TASKS[task_id].update(status="failed", finished=time.time(),
                                   error={"code": code, "msg": msg,
                                          "detail": f"{exc.__class__.__name__}: {exc}"})

    _EXECUTOR.submit(_work)
    return _ok({"task_id": task_id, "status": "running"},
               None, {"async": True, "poll": f"get_task('{task_id}')",
                      "elapsed_ms": int((time.time() - t0) * 1000)})


def get_task(task_id: str) -> dict:
    """轮询异步任务。状态统一放在 meta.status（running / done / failed）。"""
    task = _TASKS.get(task_id)
    if not task:
        return _err("TASK_NOT_FOUND", f"任务不存在：{task_id}")
    if task["status"] == "running":
        return _ok({"task_id": task_id,
                    "elapsed_s": round(time.time() - task["created"], 1)},
                   None, {"async": True, "status": "running"})
    if task["status"] == "failed":
        resp = _err(task["error"]["code"], task["error"]["msg"], task["error"]["detail"])
        resp["meta"] = {"async": True, "status": "failed"}
        return resp
    return _ok(task["result"], task.get("markdown"), {"async": True, "status": "done"})


# ---------------------------------------------------------------------------
# Agent 工具注册（团队规范：模块名_动作）
# ---------------------------------------------------------------------------
def register_tools() -> list[dict]:
    return [
        {
            "name": "video_deconstruct",
            "description": "输入本地视频路径，输出爆款结构拆解（钩子/痛点/卖点/证据/机制/催单 + 结构分 + 可复用脚本）。",
            "params": {
                "type": "object",
                "properties": {
                    "video_path": {"type": "string", "description": "本地视频路径"},
                    "subtitle_path": {"type": "string", "description": "可选，.srt/.json 字幕，传了就不跑 ASR"},
                    "enable_vision": {"type": "boolean", "default": True},
                    "enable_ocr": {"type": "boolean", "default": False},
                    "async_mode": {"type": "boolean", "default": False},
                },
                "required": ["video_path"],
            },
            "func": video_deconstruct,
        },
        {
            "name": "video_extract_frames",
            "description": "只做镜头切分与关键帧抽取，返回镜头列表（轻量，不调用大模型）。",
            "params": {
                "type": "object",
                "properties": {"video_path": {"type": "string"}},
                "required": ["video_path"],
            },
            "func": _tool_extract_frames,
        },
        {
            "name": "video_get_task",
            "description": "轮询异步拆解任务结果。",
            "params": {
                "type": "object",
                "properties": {"task_id": {"type": "string"}},
                "required": ["task_id"],
            },
            "func": get_task,
        },
    ]


def _tool_extract_frames(payload: dict, mock: bool = False) -> dict:
    """轻量工具：只抽帧，不跑 ASR/视觉/结构。"""
    t0 = time.time()
    try:
        from pathlib import Path
        from .stages import media
        from .utils import new_job_dir

        cfg = Config.from_payload(payload)
        path = Path(payload["video_path"])
        if not path.exists():
            raise FileNotFoundError(str(path))
        info = media.probe(path)
        shots = media.build_shots(path, cfg, info["duration"])
        media.extract_keyframes(path, shots, new_job_dir("frames"), cfg)
        return _ok({"video": info, "shots": shots}, None,
                   {"elapsed_ms": int((time.time() - t0) * 1000)})
    except Exception as exc:  # noqa: BLE001
        code, msg = _classify(exc)
        return _err(code, msg, f"{exc.__class__.__name__}: {exc}")
