"""流水线编排：探测 -> 抽帧 -> 转写/OCR -> 画面理解 -> 结构切分 -> 模板归纳。"""

from __future__ import annotations

import json
from pathlib import Path

from .config import Config
from .stages import media, speech, vision, segment, template
from .utils import new_job_dir, get_logger, ts

log = get_logger()

ALLOWED_SUFFIX = {".mp4", ".mov", ".m4v", ".avi", ".mkv", ".webm", ".flv"}


def run(payload: dict, cfg: Config | None = None) -> dict:
    """执行完整拆解，返回结构化结果。异常由 api 层兜住。"""
    cfg = cfg or Config.from_payload(payload)

    job_dir = new_job_dir("v1")
    warnings: list[str] = []

    images = [str(p) for p in (payload.get("image_paths") or []) if str(p).strip()]
    path: Path | None = None

    if images:
        # 直接吃「截图序列」：跳过 ffmpeg，每张图按 interval 占一个时间段
        interval = float(payload.get("image_interval") or cfg.frame_interval or 3.0)
        shots = []
        for i, p in enumerate(images):
            s, e = i * interval, (i + 1) * interval
            shots.append({"idx": i, "start": round(s, 3), "end": round(e, 3),
                          "start_text": ts(s), "end_text": ts(e), "keyframe": p})
        duration = round(len(shots) * interval, 3)
        info = {
            "duration": duration, "duration_text": ts(duration),
            "width": 0, "height": 0, "fps": 0, "size_mb": 0,
            "file": Path(images[0]).name, "keyframes": len(shots),
        }
        log.info("按图片序列分析：%d 张，间隔 %.1fs，总时长 %.1fs", len(shots), interval, duration)
    else:
        raw_path = payload.get("video_path") or payload.get("path")
        if not raw_path:
            raise ValueError("缺少 video_path（或传 image_paths 直接分析截图）")
        if str(raw_path).startswith(("http://", "https://")):
            raise ValueError(
                "本模块不支持在线 URL 解析：批量抓取/在线解析存在合规风险。"
                "请传入已获授权的本地视频文件，或先用你自己的截图工具取帧后传 image_paths。"
            )

        path = Path(raw_path)
        if not path.exists():
            raise FileNotFoundError(f"视频不存在：{path}")
        if path.suffix.lower() not in ALLOWED_SUFFIX:
            raise ValueError(f"不支持的格式：{path.suffix}（支持 {', '.join(sorted(ALLOWED_SUFFIX))}）")

        # ---- 1. 探测 ----
        info = media.probe(path)
        if info["duration"] > cfg.max_duration:
            raise ValueError(f"视频时长 {info['duration']:.1f}s 超过上限 {cfg.max_duration:.0f}s，请先裁剪")
        log.info("探测完成：%s %.1fs", info["file"], info["duration"])

        # ---- 2. 抽帧 ----
        shots = media.build_shots(path, cfg, info["duration"])
        media.extract_keyframes(path, shots, job_dir, cfg)
        info["keyframes"] = sum(1 for s in shots if s.get("keyframe"))
        log.info("抽帧完成：%d 个镜头，%d 张关键帧", len(shots), info["keyframes"])

    # ---- 3. 文本信号：字幕文件优先，其次 ASR ----
    transcript = speech.load_transcript(payload)
    if transcript is None:
        if cfg.enable_asr and path is not None:
            transcript, warn = speech.transcribe(path, cfg)
            if warn:
                warnings.append(warn)
        else:
            transcript = []
            if cfg.enable_asr:
                warnings.append("这是图片序列输入，没有音轨，已跳过语音转写")
    transcript = transcript or []

    # ---- 4. OCR（默认关闭）----
    ocr_items: list[dict] = []
    if cfg.enable_ocr:
        ocr_items, warn = speech.ocr_frames(shots)
        if warn:
            warnings.append(warn)

    # ---- 5. 画面理解（可选）----
    captions: list[dict] = []
    if cfg.enable_vision:
        captions, warn = vision.describe(shots, cfg)
        if warn:
            warnings.append(warn)

    # ---- 6. 结构切分 ----
    segments, diag = segment.build(shots, transcript, captions, ocr_items, info["duration"])

    # ---- 7. 模板归纳 ----
    structure = template.build(segments, shots, info["duration"], method=diag.get("method", ""))

    result = {
        "video": {**info, "job_id": job_dir.name},
        "shots": shots,
        "transcript": transcript,
        "ocr": ocr_items,
        "captions": captions,
        "segments": segments,
        "structure": structure,
        "diagnostics": {
            **diag,
            "asr": "on" if cfg.enable_asr and transcript else "off",
            "vision": "on" if cfg.vision_ready and captions else "off",
            "ocr": "on" if ocr_items else "off",
            "warnings": warnings,
            "config": cfg.to_dict(),
        },
    }

    # 落盘，方便人工复核与评测（只写自己模块目录）
    try:
        (job_dir / "result.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        from .render import render as _render

        (job_dir / "report.md").write_text(_render(result), encoding="utf-8")
    except Exception as exc:  # noqa: BLE001
        log.warning("结果落盘失败：%s", exc)

    return result
