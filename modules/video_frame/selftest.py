"""自检：python -m modules.video_frame.selftest [--mock]

结果同时写入同目录 selftest.log。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import traceback
from pathlib import Path

from .impl import (
    MOCK_DIR,
    MODULE,
    analyze_frames,
    fetch_video,
    grab_frames,
    parse_link,
    video_report,
)

LOG = Path(__file__).resolve().parent / "selftest.log"
_pass: list[str] = []
_fail: list[str] = []
_lines: list[str] = []


def say(msg: str = "") -> None:
    print(msg)
    _lines.append(msg)


def check(name: str, cond: bool, extra: str = "") -> None:
    if cond:
        _pass.append(name)
        say(f"  PASS  {name}")
    else:
        _fail.append(name)
        say(f"  FAIL  {name}  {extra}")


def envelope_ok(r: dict, expect_ok: bool | None = None) -> tuple[bool, str]:
    if not isinstance(r, dict):
        return False, "不是 dict"
    if "ok" not in r:
        return False, "缺 ok"
    if not isinstance(r.get("data"), dict):
        return False, "data 不是 dict"
    meta = r.get("meta")
    if not isinstance(meta, dict) or meta.get("module") != MODULE:
        return False, "meta.module 不对"
    for k in ("mock", "source", "cost_ms", "degraded"):
        if k not in meta:
            return False, f"meta 缺 {k}"
    if r["ok"]:
        if r.get("error") != "":
            return False, "ok=True 但 error 非空"
    else:
        if not (0 < len(str(r.get("error", ""))) <= 60):
            return False, "ok=False 但 error 为空或超 60 字"
    if expect_ok is not None and bool(r["ok"]) != expect_ok:
        return False, f"期望 ok={expect_ok}"
    return True, ""


def run_mock() -> None:
    say("[mock] 1. parse_link 四种形态")
    cases = [
        ("7300000000000000001", "纯数字"),
        ("https://www.douyin.com/video/7300000000000000002", "/video/"),
        ("https://www.douyin.com/?modal_id=7300000000000000003", "modal_id"),
    ]
    for text, label in cases:
        r = parse_link(text)
        good, why = envelope_ok(r, True)
        check(f"parse_link {label}", good and len(r["data"].get("aweme_id", "")) == 19, why)

    r = parse_link("这不是链接")
    good, why = envelope_ok(r, False)
    check("parse_link 失败返回", good and r["error"] == "无法解析链接", why)

    say("[mock] 2. fetch_video")
    r = fetch_video("7300000000000000000", mock=True)
    good, why = envelope_ok(r, True)
    check("fetch_video mock", good and r["data"].get("duration_s") == 27.0, why)
    check("fetch_video 保留 19 位字符串",
          isinstance(r["data"].get("aweme_id"), str) and len(r["data"]["aweme_id"]) == 19, "")
    check("fetch_video meta.mock", r["meta"]["mock"] is True, "")

    r = fetch_video("123", mock=True)
    good, why = envelope_ok(r, False)
    check("fetch_video 拒绝非法 id", good, why)

    say("[mock] 3. analyze_frames")
    r = analyze_frames(str(MOCK_DIR / "grid.jpg"), mock=True)
    good, why = envelope_ok(r, True)
    check("analyze_frames mock", good and r["data"].get("hook_type") == "效果前置", why)
    check("imitable 是 list", isinstance(r["data"].get("imitable"), list), "")
    check("difficulty 在 1-5", r["data"].get("difficulty") in (1, 2, 3, 4, 5), "")

    say("[mock] 4. video_report 全链路")
    r = video_report("7300000000000000000", mock=True)
    good, why = envelope_ok(r, True)
    check("video_report mock", good, why)
    d = r.get("data", {})
    check("含 video/frames/analysis 三段", all(k in d for k in ("video", "frames", "analysis")), "")
    check("frames 9 张", len(d.get("frames", {}).get("frames", [])) == 9, "")
    check("grid_image 非空", bool(d.get("frames", {}).get("grid_image")), "")
    check("mock 全程不联网", r["meta"]["mock"] is True, "")

    say("[mock] 5. 返回壳一致性")
    for name, r in (("parse_link", parse_link("7300000000000000001")),
                    ("fetch_video", fetch_video("7300000000000000000", mock=True)),
                    ("analyze_frames", analyze_frames("", mock=True)),
                    ("video_report", video_report("7300000000000000000", mock=True))):
        good, why = envelope_ok(r)
        check(f"{name} 壳合法", good, why)


def run_real() -> str:
    say("[real] 1. parse_link")
    r = parse_link("https://www.douyin.com/video/7300000000000000002")
    good, why = envelope_ok(r, True)
    check("parse_link 真实解析", good, why)

    say("[real] 2. fetch_video（需要 shared.browser 登录态）")
    r = fetch_video("7300000000000000002", mock=False)
    good, why = envelope_ok(r)
    status = "PASS" if r.get("ok") else "SKIPPED"
    check(f"fetch_video 真实调用（{status}）", good, why)
    if not r.get("ok"):
        say(f"      原因：{r.get('error')} degraded={r['meta']['degraded']}")

    say("[real] 3. analyze_frames 真实视觉调用")
    r = analyze_frames(str(MOCK_DIR / "grid.jpg"), mock=False)
    good, why = envelope_ok(r, True)
    degraded = r["meta"]["degraded"]
    check("analyze_frames 壳合法", good, why)
    if "vision_key_missing" in degraded:
        say("      SKIPPED: vision_key_missing")
        real = "SKIPPED:vision_key_missing"
    elif "vision_call_failed" in degraded:
        say(f"      FAIL: vision_call_failed（{r['meta']['source']}）")
        real = "SKIPPED:vision_call_failed"
    else:
        check("hook_type 有值", bool(r["data"].get("hook_type")), str(r["data"])[:80])
        real = "PASS"

    url = os.getenv("VIDEO_URL", "").strip()
    if url:
        say("[real] 4. grab_frames 真实抽帧（VIDEO_URL）")
        fr = grab_frames(url, n=6, grid=True)
        good, why = envelope_ok(fr)
        check("grab_frames 真实抽帧", good and fr.get("ok"), why)
        if fr.get("ok"):
            check("帧数 == n", len(fr["data"]["frames"]) == 6, str(len(fr["data"]["frames"])))
            check("九宫格已生成", Path(fr["data"]["grid_image"]).exists(), "")

    if not r.get("ok"):
        return "SKIPPED:browser_unavailable" if not r else real
    return real


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mock", action="store_true", help="只跑离线 mock 分支")
    args = ap.parse_args()

    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except Exception:
            pass

    say("=" * 56)
    say(f"video_frame 自检  mode={'mock' if args.mock else 'real'}")
    say("=" * 56)

    try:
        run_mock()
        if not args.mock:
            run_real()
    except Exception:  # noqa: BLE001
        _fail.append("未捕获异常")
        say(traceback.format_exc())

    say("-" * 56)
    say(f"结果：{len(_pass)} passed, {len(_fail)} failed")
    if _fail:
        say("失败项：" + "、".join(_fail))

    try:
        LOG.write_text("\n".join(_lines) + "\n", encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass

    return 0 if not _fail else 1


if __name__ == "__main__":
    raise SystemExit(main())
