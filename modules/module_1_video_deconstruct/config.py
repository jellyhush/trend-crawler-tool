"""运行配置：全部可通过 payload 或环境变量覆盖。"""

from __future__ import annotations

import os
from dataclasses import dataclass, field, asdict


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass
class Config:
    # ---- 抽帧 ----
    fps: float = 1.0                 # 保底均匀抽帧频率（镜头检测失败时使用）
    frame_interval: float = 0.0      # >0 时按固定秒数截帧（0=按镜头切分）
    scene_threshold: float = 0.30    # 镜头切换灵敏度，越大切得越少
    max_shots: int = 60              # 最多输出多少个镜头（控制成本）
    min_shot_sec: float = 0.8        # 过短的镜头合并进前一个
    keyframe_width: int = 480        # 关键帧缩略图宽度

    # ---- 限制 ----
    max_duration: float = 600.0      # 超过则拒绝，防止成本失控

    # ---- 可选能力开关 ----
    enable_asr: bool = True
    enable_ocr: bool = False
    enable_vision: bool = True
    vision_batch: int = 8            # 一次请求塞几张关键帧
    vision_max_frames: int = 24      # 最多送几张给多模态模型

    # ---- 多模态模型（OpenAI 兼容）----
    vlm_base_url: str = field(default_factory=lambda: os.getenv("VLM_BASE_URL", ""))
    vlm_api_key: str = field(default_factory=lambda: os.getenv("VLM_API_KEY", ""))
    vlm_model: str = field(default_factory=lambda: os.getenv("VLM_MODEL", "qwen-vl-max"))
    vlm_timeout: float = 60.0

    # ---- 语音转写 ----
    asr_model: str = "small"
    asr_language: str = "zh"

    @classmethod
    def from_payload(cls, payload: dict) -> "Config":
        cfg = cls(
            enable_asr=_env_bool("M1_ENABLE_ASR", cls.enable_asr),
            enable_ocr=_env_bool("M1_ENABLE_OCR", cls.enable_ocr),
            enable_vision=_env_bool("M1_ENABLE_VISION", cls.enable_vision),
        )
        mapping = {
            "fps": float, "frame_interval": float, "scene_threshold": float, "max_shots": int,
            "min_shot_sec": float, "keyframe_width": int, "max_duration": float,
            "enable_asr": bool, "enable_ocr": bool, "enable_vision": bool,
            "vision_batch": int, "vision_max_frames": int,
            "asr_model": str, "asr_language": str,
        }
        for key, cast in mapping.items():
            if key in payload and payload[key] is not None:
                try:
                    setattr(cfg, key, cast(payload[key]))
                except (TypeError, ValueError):
                    pass
        for key in ("vlm_base_url", "vlm_api_key", "vlm_model"):
            if payload.get(key):
                setattr(cfg, key, str(payload[key]))
        return cfg

    @property
    def vision_ready(self) -> bool:
        return bool(self.enable_vision and self.vlm_base_url and self.vlm_api_key)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["vlm_api_key"] = "***" if self.vlm_api_key else ""
        d["vision_ready"] = self.vision_ready
        return d
