"""自检脚本：12 项断言，覆盖 mock / 真实视频 / 降级 / 异常 / 异步。

运行：
    python -m modules.module_1_video_deconstruct.selftest
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from modules.module_1_video_deconstruct.api import video_deconstruct, get_task
else:
    from .api import video_deconstruct, get_task

MODULE_DIR = Path(__file__).resolve().parent
WORKSPACE = MODULE_DIR.parents[1]
VIDEO = MODULE_DIR / "samples_media" / "test_12s.mp4"
SRT = MODULE_DIR / "samples_media" / "test_12s.srt"

PASS, FAIL = 0, 0


def check(name: str, cond: bool, extra: str = ""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ✅ {name}")
    else:
        FAIL += 1
        print(f"  ❌ {name} {extra}")


def main() -> int:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except Exception:
            pass

    print("\n[1] Mock 三组样例")
    for i in range(3):
        r = video_deconstruct({"sample_index": i}, mock=True)
        check(f"mock[{i}] ok", r["ok"])
        check(f"mock[{i}] 六段结构", len(r["data"]["segments"]) == 6)
        check(f"mock[{i}] 有结构分", r["data"]["structure"]["score"]["total"] > 0)
        check(f"mock[{i}] Markdown 非空", len(r["markdown"] or "") > 200)

    print("\n[2] 异常入参")
    r = video_deconstruct({"video_path": "https://v.douyin.com/xxxx"})
    check("URL 被拒绝", (not r["ok"]) and r["code"] == "INVALID_ARGUMENT")
    r = video_deconstruct({"video_path": str(WORKSPACE / "nope.mp4")})
    check("文件不存在", (not r["ok"]) and r["code"] == "VIDEO_NOT_FOUND")
    r = video_deconstruct({})
    check("缺参数", (not r["ok"]) and r["code"] == "INVALID_ARGUMENT")

    if not VIDEO.exists():
        print("\n[3] 真实视频 —— 跳过（samples_media/test_12s.mp4 不存在）")
    else:
        print("\n[3] 真实视频：无字幕 -> 必须降级")
        r = video_deconstruct({"video_path": str(VIDEO), "enable_vision": False})
        check("跑通", r["ok"], str(r.get("error")))
        if r["ok"]:
            check("置信度为 low", r["data"]["structure"]["confidence"] == "low")
            check("结构分 <= 45", r["data"]["structure"]["score"]["total"] <= 45)
            check("抽出镜头", len(r["data"]["shots"]) >= 2)

        print("\n[4] 真实视频：带字幕 -> 必须走关键词切分")
        r = video_deconstruct({"video_path": str(VIDEO), "subtitle_path": str(SRT),
                               "enable_vision": False})
        check("跑通", r["ok"], str(r.get("error")))
        if r["ok"]:
            d = r["data"]
            types = [s["type"] for s in d["segments"]]
            check("置信度为 high", d["structure"]["confidence"] == "high")
            check("识别出钩子", "hook" in types, str(types))
            check("识别出催单", "cta" in types, str(types))
            check("钩子在前 4s", d["segments"][0]["end"] <= 4.5,
                  str(d["segments"][0]))
            check("结果已落盘", (Path(WORKSPACE) / "modules" / "module_1_video_deconstruct"
                                / "outputs" / d["video"]["job_id"] / "result.json").exists())

    print("\n[5] 异步模式")
    r = video_deconstruct({"video_path": str(VIDEO) if VIDEO.exists() else "x.mp4",
                           "async_mode": True}, mock=False)
    if VIDEO.exists():
        check("返回 task_id", r["ok"] and r["meta"].get("async"))
        tid = r["data"]["task_id"]
        t = {"meta": {"status": "running"}}
        for _ in range(120):
            t = get_task(tid)
            if t["meta"].get("status") != "running":
                break
            time.sleep(0.5)
        check("任务完成", t["ok"] and t["meta"].get("status") == "done")
        check("任务有结构", t["ok"] and len(t["data"]["segments"]) >= 1)
    else:
        print("  跳过")

    print(f"\n结果：{PASS} passed, {FAIL} failed")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
