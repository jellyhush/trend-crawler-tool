"""video_frame —— 视频抽帧与画面拆解。

对外只暴露 5 个函数和 TOOLS，全部返回统一返回壳。
"""

from .impl import (
    TOOLS,
    analyze_frames,
    fetch_video,
    grab_frames,
    parse_link,
    video_report,
)

__all__ = [
    "parse_link",
    "fetch_video",
    "grab_frames",
    "analyze_frames",
    "video_report",
    "TOOLS",
]
