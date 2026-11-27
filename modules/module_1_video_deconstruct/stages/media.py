"""媒体处理：视频探测、镜头切分、关键帧抽取。

只依赖 ffmpeg（系统安装或 imageio-ffmpeg 内置二选一），不依赖 OpenCV。
"""

from __future__ import annotations

import re
from pathlib import Path

from ..config import Config
from ..utils import run_cmd, ts, find_ffmpeg, get_logger

log = get_logger()

_DUR_RE = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")
_RES_RE = re.compile(r"Video:.*?(\d{2,5})x(\d{2,5})")
_FPS_RE = re.compile(r"([\d.]+)\s*fps")
_PTS_RE = re.compile(r"pts_time:([\d.]+)")


def probe(path: Path) -> dict:
    """用 ffmpeg -i 的输出解析时长/分辨率/帧率（无需 ffprobe）。"""
    exe = find_ffmpeg()
    if not exe:
        raise RuntimeError("未找到 ffmpeg，请安装 ffmpeg 或 pip install imageio-ffmpeg")

    proc = run_cmd([exe, "-hide_banner", "-i", str(path)], timeout=30)
    text = (proc.stderr or "") + (proc.stdout or "")

    duration = 0.0
    m = _DUR_RE.search(text)
    if m:
        duration = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))

    width = height = 0
    m = _RES_RE.search(text)
    if m:
        width, height = int(m.group(1)), int(m.group(2))

    fps = 0.0
    m = _FPS_RE.search(text)
    if m:
        fps = float(m.group(1))

    if duration <= 0:
        raise RuntimeError("无法解析视频时长，文件可能损坏或不是视频")

    return {
        "duration": round(duration, 3),
        "duration_text": ts(duration),
        "width": width,
        "height": height,
        "fps": fps,
        "size_mb": round(path.stat().st_size / 1024 / 1024, 2),
        "file": path.name,
    }


def detect_cuts(path: Path, cfg: Config, duration: float) -> list[float]:
    """用 ffmpeg 的 scene 滤镜做镜头边界检测，返回切点时间（不含 0 与结尾）。"""
    exe = find_ffmpeg()
    filter_expr = f"select='gt(scene,{cfg.scene_threshold})',showinfo"
    proc = run_cmd(
        [exe, "-hide_banner", "-i", str(path), "-filter:v", filter_expr,
         "-an", "-f", "null", "-"],
        timeout=180,
    )
    text = (proc.stderr or "") + (proc.stdout or "")
    cuts = sorted({round(float(t), 3) for t in _PTS_RE.findall(text) if 0.4 < float(t) < duration - 0.4})

    if len(cuts) < 2 and duration >= 3:
        # 兜底：镜头检测失败（纯色/慢动作/长镜头）时按固定频率切
        step = max(1.0, 1.0 / max(cfg.fps, 0.2))
        cuts = [round(step * i, 3) for i in range(1, int(duration / step)) if step * i < duration - 0.4]
        log.info("镜头检测结果过少，退化为 %.1fs 均匀切分（%d 个切点）", step, len(cuts))

    return [c for c in cuts if c < duration]


def build_shots(path: Path, cfg: Config, duration: float) -> list[dict]:
    """切点 -> 镜头区间列表，合并过短镜头并限制总数。

    cfg.frame_interval > 0 时走「固定间隔截帧」：30 秒视频、间隔 3 秒 -> 10 帧。
    """
    if cfg.frame_interval and cfg.frame_interval > 0:
        step = max(0.5, float(cfg.frame_interval))
        n = max(1, int(round(duration / step)))
        log.info("固定间隔截帧：每 %.1fs 一帧，共 %d 帧", step, n)
        shots = []
        for i in range(n):
            s = i * step
            e = min(s + step, duration)
            shots.append({"idx": i, "start": round(s, 3), "end": round(e, 3),
                          "start_text": ts(s), "end_text": ts(e)})
        return shots

    cuts = detect_cuts(path, cfg, duration)
    bounds = [0.0] + cuts + [duration]

    raw = []
    for i in range(len(bounds) - 1):
        s, e = bounds[i], bounds[i + 1]
        if e - s <= 0:
            continue
        raw.append([s, e])

    # 合并过短镜头
    merged: list[list[float]] = []
    for s, e in raw:
        if merged and (e - s) < cfg.min_shot_sec:
            merged[-1][1] = e
        else:
            merged.append([s, e])

    # 超上限时按等时长重新均分（保证首尾完整）
    if len(merged) > cfg.max_shots:
        step = duration / cfg.max_shots
        merged = [[round(step * i, 3), round(step * (i + 1), 3)] for i in range(cfg.max_shots)]
        log.info("镜头数超过上限，按 %.2fs 均分为 %d 段", step, cfg.max_shots)

    return [
        {"idx": i, "start": round(s, 3), "end": round(e, 3), "start_text": ts(s), "end_text": ts(e)}
        for i, (s, e) in enumerate(merged)
    ]


def extract_keyframes(path: Path, shots: list[dict], job_dir: Path, cfg: Config) -> None:
    """每个镜头取中间时刻抽一帧，原地写入 shots[i]['keyframe']。"""
    exe = find_ffmpeg()
    frames_dir = job_dir / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)

    for shot in shots:
        mid = (shot["start"] + shot["end"]) / 2
        out = frames_dir / f"shot_{shot['idx']:03d}.jpg"
        proc = run_cmd(
            [exe, "-hide_banner", "-loglevel", "error", "-y",
             "-ss", f"{mid:.3f}", "-i", str(path),
             "-frames:v", "1",
             "-vf", f"scale={cfg.keyframe_width}:-2",
             "-q:v", "3", str(out)],
            timeout=30,
        )
        shot["keyframe"] = str(out) if out.exists() and out.stat().st_size > 0 else None
        if not shot["keyframe"]:
            log.warning("镜头 %d 抽帧失败：%s", shot["idx"], (proc.stderr or "")[:200])
