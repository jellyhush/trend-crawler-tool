"""模块 1：视频抽帧与爆款结构自动拆解

对外只暴露一个顶层函数 ``video_deconstruct``（另有 Markdown 版与异步查询）。
"""

from .api import (
    video_deconstruct,
    video_deconstruct_md,
    get_task,
    register_tools,
    MODULE_ID,
    MODULE_NAME,
)

__all__ = [
    "video_deconstruct",
    "video_deconstruct_md",
    "get_task",
    "register_tools",
    "MODULE_ID",
    "MODULE_NAME",
]
