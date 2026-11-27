"""模块 1 的「统一网关适配器」。

网关不认识 video_deconstruct 的细节，只认这个签名：

    handle(payload: dict, files: dict[str, (文件名, bytes)], work_dir: Path) -> dict

返回：
    {
      "ok": bool,
      "html": str,          # 结果区直接渲染
      "markdown": str,      # 备用
      "data": dict,         # 结构化结果
      "artifacts": {...},   # 要传给其它模块的产物
      "error": str
    }
"""

from __future__ import annotations

import sys
from pathlib import Path

from .api import video_deconstruct
from .web.render_html import render_html

_PYLIB = Path(__file__).resolve().parents[2] / ".pylibs"
if _PYLIB.is_dir() and str(_PYLIB) not in sys.path:
    sys.path.insert(0, str(_PYLIB))

VIDEO_SUFFIX = {".mp4", ".mov", ".webm", ".mkv", ".m4v", ".flv"}


def _truthy(v) -> bool:
    return str(v).strip().lower() in {"1", "true", "on", "yes"}


def _cookiefile(work_dir: Path) -> str:
    """把抖音登录态转成 yt-dlp 能用的 Netscape cookie 文件。"""
    state = Path(__file__).resolve().parents[2] / "gateway" / "store" / "douyin_state.json"
    if not state.exists():
        return ""
    try:
        import json

        data = json.loads(state.read_text(encoding="utf-8"))
        cookies = data.get("cookies") or []
        if not cookies:
            return ""

        lines = ["# Netscape HTTP Cookie File"]
        for c in cookies:
            domain = c.get("domain") or ".douyin.com"
            flag = "TRUE" if str(domain).startswith(".") else "FALSE"
            path = c.get("path") or "/"
            secure = "TRUE" if c.get("secure") else "FALSE"
            expires = int(c.get("expires") or 0)
            name = c.get("name") or ""
            value = c.get("value") or ""
            if not name:
                continue
            lines.append(f"{domain}\t{flag}\t{path}\t{secure}\t{expires}\t{name}\t{value}")

        out = Path(work_dir) / "cookies.txt"
        out.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return str(out)
    except Exception:  # noqa: BLE001
        return ""


def _local_media(aid: str) -> str:
    """本地已抓过的视频直接复用（先看我们自己的持久缓存）。"""
    root = Path(__file__).resolve().parents[2]
    cached = root / "data" / "video_cache" / f"{aid}.mp4"
    if cached.exists() and cached.stat().st_size > 0:
        return str(cached)

    base = root / "third_party" / "MediaCrawler" / "data"
    for p in (base / "dy" / "media" / aid / "video.mp4",
              base / "douyin" / "media" / aid / "video.mp4"):
        if p.exists() and p.stat().st_size > 0:
            # 顺手存一份到持久缓存，防止 MediaCrawler 下次清掉
            try:
                import shutil

                cached.parent.mkdir(parents=True, exist_ok=True)
                if not cached.exists():
                    shutil.copy2(p, cached)
                return str(cached)
            except Exception:  # noqa: BLE001
                return str(p)
    return ""


def _download(url: str, work_dir: Path) -> dict:
    """把视频链接下载成本地文件，供模块抽帧。"""
    import re

    if not url.startswith("http"):
        return {"ok": False, "error": f"不是有效链接：{url[:60]}"}

    # 分清是哪种非视频页面，给对应提示
    if "/user/" in url:
        return {"ok": False,
                "error": "这是创作者主页（/user/），不是视频。点进任意一条视频，再「分享 → 复制链接」"}
    if "/search/" in url or "/jingxuan" in url:
        return {"ok": False,
                "error": "这是搜索页（/search/），不是视频。点进任意一条视频，再「分享 → 复制链接」"}
    if "/discover" in url or "/hot" in url:
        return {"ok": False,
                "error": "这是榜单/发现页，不是视频。点进任意一条视频，再「分享 → 复制链接」"}

    # 带了 19 位视频 id 的，统一转成标准视频地址
    m = re.search(r"(\d{19})", url)
    if m and "/video/" not in url:
        url = f"https://www.douyin.com/video/{m.group(1)}"
    elif not m and "v.douyin.com" not in url and "/video/" not in url:
        return {"ok": False,
                "error": "链接里找不到 19 位视频 ID。正确形式：douyin.com/video/730xxxxxxxxxxxxxxx"}

    # 短链：先解析出真实 ID，再看本地是否已有下载好的视频
    if "v.douyin.com" in url:
        try:
            import httpx

            with httpx.Client(follow_redirects=True, timeout=10.0,
                              headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}) as c:
                resp = c.get(url)
            final = str(resp.url)
            m = re.search(r"/(?:share/)?video/(\d{19})", final + (resp.text or ""))
            if m:
                url = f"https://www.douyin.com/video/{m.group(1)}"
            elif "douyin.com" in final and "/video/" not in final and "modal_id" not in final:
                return {"ok": False,
                        "error": "这条短链已失效（会跳到抖音首页）。请从浏览器地址栏复制 /video/<ID> 的链接"}
        except Exception:  # noqa: BLE001
            pass

    # 本地已抓过就直接用（秒级）
    m = re.search(r"/video/(\d{19})", url)
    if m:
        local = _local_media(m.group(1))
        if local:
            return {"ok": True, "video": local}

    try:
        import yt_dlp  # type: ignore
    except Exception:  # noqa: BLE001
        return {"ok": False, "error": "缺少 yt-dlp，无法下载链接（pip install yt-dlp）"}

    out = Path(work_dir) / "dl"
    out.mkdir(parents=True, exist_ok=True)
    opts = {
        "outtmpl": str(out / "%(id)s.%(ext)s"),
        "quiet": True, "no_warnings": True, "noprogress": True,
        "noplaylist": True, "format": "mp4/bestvideo*+bestaudio/best",
        "socket_timeout": 60, "nocheckcertificate": True, "retries": 2,
    }
    cookie = _cookiefile(work_dir)
    if cookie:
        opts["cookiefile"] = cookie
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            ydl.extract_info(url, download=True)
    except Exception as exc:  # noqa: BLE001
        msg = str(exc)
        # yt-dlp 解析不了直链时，会先把 ID 解出来再报 cookie 错；
        # 这时把 ID 交给 MediaCrawler（它用真浏览器，能过）
        m = re.search(r"(?<!\d)([1-9]\d{18})(?!\d)", msg)
        if m:
            try:
                from gateway import mediacrawler

                if mediacrawler.available():
                    r = mediacrawler.fetch_video(m.group(1))
                    if r.get("ok"):
                        return {"ok": True, "video": r["video"]}
                    return {"ok": False, "error": f"下载失败：{r.get('error', '')[:60]}"}
            except Exception:  # noqa: BLE001
                pass
        return {"ok": False, "error": f"下载失败：{msg[:80]}"}

    files = [p for p in out.glob("*") if p.suffix.lower() in VIDEO_SUFFIX]
    if not files:
        return {"ok": False, "error": "下载完成但没找到视频文件"}
    return {"ok": True, "video": str(max(files, key=lambda p: p.stat().st_size))}


def handle(payload: dict, files: dict[str, tuple[str, bytes]], work_dir: Path) -> dict:
    url = (payload.get("video_url") or "").strip()
    video = files.get("video")

    if video and video[1]:
        name, data = video
        suffix = Path(name).suffix or ".mp4"
        video_path = Path(work_dir) / f"input{suffix}"
        video_path.write_bytes(data)
    elif url.startswith("http"):
        dl = _download(url, Path(work_dir))
        if not dl.get("ok"):
            return {"ok": False, "error": dl.get("error", "链接下载失败")}
        video_path = Path(dl["video"])
    elif url.isdigit() and len(url) == 19:
        # 只给 ID 也行：先看本地有没有，再交给 MediaCrawler 下
        local = _local_media(url)
        if local:
            video_path = Path(local)
        else:
            try:
                from gateway import mediacrawler

                r = mediacrawler.fetch_video(url)
                if not r.get("ok"):
                    return {"ok": False, "error": r.get("error", "ID 下载失败")}
                video_path = Path(r["video"])
            except Exception as exc:  # noqa: BLE001
                return {"ok": False, "error": f"ID 下载失败：{exc.__class__.__name__}"}
    else:
        return {"ok": False, "error": "请上传视频文件，或粘贴一条视频链接 / 19 位视频 ID"}

    req: dict = {
        "video_path": str(video_path),
        "enable_vision": _truthy(payload.get("enable_vision", "1")),
        "enable_ocr": _truthy(payload.get("enable_ocr", "0")),
    }

    srt = files.get("subtitle")
    if srt and srt[1]:
        srt_path = Path(work_dir) / ("subtitle" + (Path(srt[0]).suffix or ".srt"))
        srt_path.write_bytes(srt[1])
        req["subtitle_path"] = str(srt_path)

    # 固定间隔截帧：表单里填了才生效
    interval = payload.get("frame_interval")
    if interval not in (None, "", "0"):
        try:
            req["frame_interval"] = float(interval)
        except (TypeError, ValueError):
            pass

    resp = video_deconstruct(req)
    if not resp.get("ok"):
        err = resp.get("error") or {}
        return {"ok": False, "error": err.get("msg", "拆解失败")}

    data_ = resp["data"]
    structure = data_["structure"]

    # 给其它模块的产物：只留可复用的部分，不带关键帧路径
    artifact = {
        "video": {
            "file": data_["video"].get("file"),
            "duration": data_["video"].get("duration"),
            "shots": len(data_["shots"]),
        },
        "segments": [
            {
                "type": s["type"],
                "type_cn": s["type_cn"],
                "start": s["start"],
                "end": s["end"],
                "duration": s["duration"],
                "text": s["text"],
            }
            for s in data_["segments"]
        ],
        "structure": {
            "template_name": structure.get("template_name"),
            "sequence": structure.get("sequence"),
            "score": structure.get("score", {}).get("total"),
            "grade": structure.get("score", {}).get("grade"),
            "confidence": structure.get("confidence"),
            "reusable": structure.get("reusable", []),
        },
    }

    return {
        "ok": True,
        "html": render_html(data_),
        "markdown": resp.get("markdown", ""),
        "data": data_,
        "artifacts": {"structure": artifact},
    }
