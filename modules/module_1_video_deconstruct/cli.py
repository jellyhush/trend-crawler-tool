"""命令行入口（联调 / 答辩现场演示）。

用法：
    python -m modules.module_1_video_deconstruct.cli mock
    python -m modules.module_1_video_deconstruct.cli run  D:\\video.mp4 --srt D:\\video.srt
    python -m modules.module_1_video_deconstruct.cli run  D:\\video.mp4 --json out.json
    python -m modules.module_1_video_deconstruct.cli frames D:\\video.mp4
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

if __package__ in (None, ""):  # 允许直接 python cli.py
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from modules.module_1_video_deconstruct.api import video_deconstruct, _tool_extract_frames
    from modules.module_1_video_deconstruct.mock import samples
else:
    from .api import video_deconstruct, _tool_extract_frames
    from .mock import samples


def _print(obj):
    if isinstance(obj, str):
        print(obj)
    else:
        print(json.dumps(obj, ensure_ascii=False, indent=2))


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except Exception:
            pass

    p = argparse.ArgumentParser("module_1_video_deconstruct")
    sub = p.add_subparsers(dest="cmd", required=True)

    sp = sub.add_parser("mock", help="输出预设样例")
    sp.add_argument("--index", type=int, default=0, choices=[0, 1, 2])
    sp.add_argument("--json", action="store_true")

    sp = sub.add_parser("run", help="拆解本地视频")
    sp.add_argument("video")
    sp.add_argument("--srt", dest="subtitle_path", default=None)
    sp.add_argument("--no-vision", action="store_true")
    sp.add_argument("--ocr", action="store_true")
    sp.add_argument("--json", dest="json_out", default=None)

    sp = sub.add_parser("frames", help="只抽帧")
    sp.add_argument("video")

    args = p.parse_args()

    if args.cmd == "mock":
        resp = video_deconstruct({"sample_index": args.index}, mock=True)
        if resp["ok"]:
            _print(json.dumps(resp, ensure_ascii=False, indent=2) if args.json else resp["markdown"])
        else:
            _print(resp)
        return 0 if resp["ok"] else 1

    if args.cmd == "run":
        payload = {
            "video_path": args.video,
            "enable_vision": not args.no_vision,
            "enable_ocr": args.ocr,
        }
        if args.subtitle_path:
            payload["subtitle_path"] = args.subtitle_path
        resp = video_deconstruct(payload)
        if resp["ok"]:
            if args.json_out:
                Path(args.json_out).write_text(
                    json.dumps(resp["data"], ensure_ascii=False, indent=2), encoding="utf-8"
                )
                print(f"已写入 {args.json_out}")
                print(resp["markdown"][:1200])
            else:
                _print(resp["markdown"])
        else:
            _print(resp["error"])
        return 0 if resp["ok"] else 1

    if args.cmd == "frames":
        resp = _tool_extract_frames({"video_path": args.video})
        _print(resp if not resp["ok"] else {
            "video": resp["data"]["video"],
            "shots": len(resp["data"]["shots"]),
        })
        return 0 if resp["ok"] else 1

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
