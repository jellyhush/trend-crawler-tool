"""语音转写（ASR）与画面文字（OCR）。

两者都是**可选增强**：
- 没装 faster-whisper  -> 走「外部字幕文件」或直接跳过，不阻断主流程
- 没装 OCR 引擎        -> 跳过，记 warning
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from ..config import Config
from ..utils import get_logger

log = get_logger()

_SRT_TIME = re.compile(r"(\d{2}):(\d{2}):(\d{2})[,.](\d{3})\s*-->\s*(\d{2}):(\d{2}):(\d{2})[,.](\d{3})")


# ---------------------------------------------------------------------------
# 字幕文件解析（答辩演示最稳的路径：不装 whisper 也能跑通）
# ---------------------------------------------------------------------------
def parse_srt(text: str) -> list[dict]:
    out: list[dict] = []
    blocks = re.split(r"\n\s*\n", text.replace("\r\n", "\n").strip())
    for block in blocks:
        m = _SRT_TIME.search(block)
        if not m:
            continue
        g = list(map(int, m.groups()))
        start = g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000
        end = g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000
        body = _SRT_TIME.sub("", block).strip().split("\n")
        text_ = " ".join(x.strip() for x in body if x.strip() and not x.strip().isdigit())
        if text_:
            out.append({"start": round(start, 3), "end": round(end, 3), "text": text_})
    return out


def load_transcript(payload: dict) -> list[dict] | None:
    """支持三种外部字幕：payload.transcript(list) / subtitle_path(.srt/.json/.txt)。"""
    if isinstance(payload.get("transcript"), list):
        return [
            {"start": float(x.get("start", 0)), "end": float(x.get("end", 0)), "text": str(x.get("text", ""))}
            for x in payload["transcript"] if x.get("text")
        ]

    path = payload.get("subtitle_path")
    if not path:
        return None
    p = Path(path)
    if not p.exists():
        log.warning("字幕文件不存在：%s", p)
        return None

    raw = p.read_text(encoding="utf-8", errors="replace")
    if p.suffix.lower() == ".json":
        data = json.loads(raw)
        items = data.get("segments", data) if isinstance(data, dict) else data
        return [{"start": float(x.get("start", 0)), "end": float(x.get("end", 0)), "text": str(x.get("text", ""))}
                for x in items if x.get("text")]
    if p.suffix.lower() == ".srt":
        return parse_srt(raw)

    # 纯文本：按行平均分配到整段时长（仅作兜底）
    lines = [x.strip() for x in raw.splitlines() if x.strip()]
    return [{"start": float(i), "end": float(i + 1), "text": t} for i, t in enumerate(lines)]


# ---------------------------------------------------------------------------
# ASR
# ---------------------------------------------------------------------------
def transcribe(path: Path, cfg: Config) -> tuple[list[dict], str | None]:
    """返回 (字幕片段, 警告)。失败时返回空列表 + 警告，绝不抛异常。"""
    try:
        from faster_whisper import WhisperModel  # type: ignore
    except Exception:
        return [], "未安装 faster-whisper，已跳过语音转写（可在 payload 传 subtitle_path 绕过）"

    try:
        model = WhisperModel(cfg.asr_model, device="cpu", compute_type="int8")
        segments, _info = model.transcribe(
            str(path), language=cfg.asr_language, vad_filter=True, beam_size=1
        )
        out = [
            {"start": round(float(s.start), 3), "end": round(float(s.end), 3), "text": s.text.strip()}
            for s in segments if s.text and s.text.strip()
        ]
        return out, None
    except Exception as exc:  # noqa: BLE001
        log.warning("ASR 失败：%s", exc)
        return [], f"语音转写失败：{exc.__class__.__name__}"


# ---------------------------------------------------------------------------
# OCR：优先 RapidOCR（纯 pip，自带中英模型，不依赖系统 tesseract）
# ---------------------------------------------------------------------------
_rapid_engine = None
_rapid_failed = False


def _get_rapid():
    global _rapid_engine, _rapid_failed
    if _rapid_engine is not None or _rapid_failed:
        return _rapid_engine
    try:
        from rapidocr_onnxruntime import RapidOCR  # type: ignore

        _rapid_engine = RapidOCR()
    except Exception as exc:  # noqa: BLE001
        _rapid_failed = True
        log.warning("RapidOCR 不可用：%s", exc)
    return _rapid_engine


def _ocr_tesseract(shots: list[dict]) -> list[dict]:
    import pytesseract  # type: ignore
    from PIL import Image  # type: ignore

    out = []
    for shot in shots:
        kf = shot.get("keyframe")
        if not kf:
            continue
        txt = pytesseract.image_to_string(Image.open(kf), lang="chi_sim+eng").strip()
        if txt:
            out.append({"shot_idx": shot["idx"], "text": txt})
    return out


def ocr_frames(shots: list[dict]) -> tuple[list[dict], str | None]:
    """逐帧识别画面文字（花字/字幕）。返回 (结果, 警告)。"""
    engine = _get_rapid()

    if engine is not None:
        results: list[dict] = []
        try:
            for shot in shots:
                kf = shot.get("keyframe")
                if not kf:
                    continue
                raw = engine(kf)
                res = raw[0] if isinstance(raw, tuple) else raw
                if not res:
                    continue
                text = " ".join(str(item[1]) for item in res
                                if isinstance(item, (list, tuple)) and len(item) >= 2 and item[1])
                text = text.strip()
                if text:
                    results.append({"shot_idx": shot["idx"], "text": text})
            return results, None
        except Exception as exc:  # noqa: BLE001
            log.warning("RapidOCR 识别失败：%s", exc)
            return [], f"画面文字识别失败：{exc.__class__.__name__}"

    # 回退：tesseract
    try:
        return _ocr_tesseract(shots), None
    except Exception:  # noqa: BLE001
        pass

    # 回退：paddle
    try:
        from paddleocr import PaddleOCR  # type: ignore

        ocr = PaddleOCR(use_angle_cls=False, lang="ch", show_log=False)
        results = []
        for shot in shots:
            kf = shot.get("keyframe")
            if not kf:
                continue
            res = ocr.ocr(kf, cls=False) or []
            text = " ".join(line[1][0] for block in res for line in (block or [])
                            if line and len(line) > 1 and line[1]).strip()
            if text:
                results.append({"shot_idx": shot["idx"], "text": text})
        return results, None
    except Exception:  # noqa: BLE001
        pass

    return [], "未安装 OCR 引擎（pip install rapidocr-onnxruntime），已跳过画面文字识别"
