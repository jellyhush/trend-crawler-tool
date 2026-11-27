"""外部对接适配层：本地榜单库（拿链接）+ 截图软件（把链接变成图片）。

两个都通过 .env 配置，不写死任何路径：

    BAOKUAN_DB=D:\\你的项目\\db\\baokuan.db     ← 站内搜索的数据库
    CAPTURE_CMD="D:\\工具\\shot.exe" --url {url} --out {out}   ← 截图软件命令行

没配置时给出明确提示，不会静默失败。
"""

from __future__ import annotations

import os
import shutil
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

WORKSPACE = Path(__file__).resolve().parents[1]
PYLIB = WORKSPACE / ".pylibs"
if PYLIB.is_dir() and str(PYLIB) not in sys.path:
    sys.path.insert(0, str(PYLIB))

# 表里列名的模糊匹配
_URL_HINTS = ("url", "link", "share", "链接", "地址")
_TITLE_HINTS = ("title", "desc", "name", "标题", "名称", "商品", "文案")
_TIME_HINTS = ("date", "time", "日期", "时间")
_NUM_HINTS = ("gmv", "amount", "sales", "digg", "销量", "点赞", "金额")


def config() -> dict:
    return {
        "db": os.getenv("BAOKUAN_DB", "").strip(),
        "capture_cmd": os.getenv("CAPTURE_CMD", "").strip(),
    }


# ---------------------------------------------------------------------------
# 一、本地榜单库
# ---------------------------------------------------------------------------
def _pick_col(cols: list[str], hints: tuple[str, ...]) -> str | None:
    for hint in hints:
        for c in cols:
            if hint.lower() in c.lower():
                return c
    return None


def query_hits(category: str = "", days: int = 30, limit: int = 10) -> dict:
    """取爆款链接：优先本地数据库，其次导入的表格文件。"""
    cfg = config()
    db = cfg["db"]

    # 没配数据库就退回本地导入文件
    if not db:
        from . import localdata

        return localdata.query(category, days, limit)

    if not Path(db).exists():
        return {"ok": False, "error": f"数据库不存在：{db}", "hint": "检查 .env 里的 BAOKUAN_DB"}

    try:
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        con.row_factory = sqlite3.Row
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"打不开数据库：{exc}"}

    try:
        tables = [r[0] for r in con.execute(
            "select name from sqlite_master where type='table'").fetchall()]
        if not tables:
            return {"ok": False, "error": "库里没有表"}

        # 找带链接列的表
        target, cols = None, []
        for t in tables:
            try:
                c = [r[1] for r in con.execute(f'PRAGMA table_info("{t}")').fetchall()]
            except Exception:
                continue
            if _pick_col(c, _URL_HINTS):
                target, cols = t, c
                break

        if not target:
            return {"ok": False, "error": "没找到带链接列的表",
                    "tables": tables[:10],
                    "hint": "如果你的表里链接列叫别的名字，告诉我，我加进匹配规则"}

        url_c = _pick_col(cols, _URL_HINTS)
        title_c = _pick_col(cols, _TITLE_HINTS)
        time_c = _pick_col(cols, _TIME_HINTS)
        num_c = _pick_col(cols, _NUM_HINTS)

        sql = f'SELECT * FROM "{target}" LIMIT 5000'
        rows = con.execute(sql).fetchall()

        kw = (category or "").strip().lower()
        items: list[dict] = []
        for r in rows:
            d = dict(r)
            url = str(d.get(url_c) or "").strip()
            title = str(d.get(title_c) or "").strip() if title_c else ""
            if not url:
                continue
            if kw and kw not in (title + " " + str(d)).lower():
                continue
            items.append({
                "title": title[:60],
                "url": url[:300],
                "date": str(d.get(time_c) or "")[:20] if time_c else "",
                "metric": d.get(num_c) if num_c else None,
            })

        items = items[: max(1, int(limit or 10))]
        return {
            "ok": True,
            "count": len(items),
            "table": target,
            "columns": {"url": url_c, "title": title_c, "date": time_c, "metric": num_c},
            "items": items,
            "note": "来自你本地榜单库，未做任何抓取" if items else "没匹配到，检查品类关键词",
        }
    finally:
        con.close()


# ---------------------------------------------------------------------------
# 二、截图软件
# ---------------------------------------------------------------------------
def capture(url: str, out_dir: Path, timeout: float = 120.0) -> dict:
    """调用你配置的截图/录屏软件，把一条链接变成图片。

    CAPTURE_CMD 里用 {url} 和 {out} 占位，例如：
        CAPTURE_CMD="D:\\Tools\\shot.exe" --url {url} --dir {out}
        CAPTURE_CMD=python D:\\Tools\\grab.py {url} {out}
    """
    cmd_tpl = config()["capture_cmd"]
    if not cmd_tpl:
        return {
            "ok": False,
            "error": "还没配置截图软件",
            "hint": '在 .env 里加：CAPTURE_CMD="D:\\你的工具.exe" --url {url} --out {out}',
        }

    if not url.startswith("http"):
        return {"ok": False, "error": f"不是有效链接：{url[:60]}"}

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    cmd = cmd_tpl.replace("{url}", url).replace("{out}", str(out_dir))
    before = {p.name for p in out_dir.glob("*")}

    t0 = time.time()
    try:
        proc = subprocess.run(cmd, shell=True, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": f"截图超时（>{timeout:.0f}s）"}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"调用失败：{exc.__class__.__name__}: {exc}"}

    new_imgs = [str(p) for p in out_dir.glob("*")
                if p.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"} and p.name not in before]

    if not new_imgs:
        return {
            "ok": False,
            "error": "命令跑完了，但没产出图片",
            "returncode": proc.returncode,
            "stderr": (proc.stderr or "")[:300],
            "hint": "检查 CAPTURE_CMD 的输出参数是不是写成了 {out} 目录",
        }

    return {
        "ok": True,
        "images": sorted(new_imgs),
        "count": len(new_imgs),
        "elapsed_ms": int((time.time() - t0) * 1000),
    }


# ---------------------------------------------------------------------------
# 三、链接 -> 本地视频（yt-dlp，全自动，不需要截图软件）
# ---------------------------------------------------------------------------
VIDEO_SUFFIX = {".mp4", ".mov", ".webm", ".mkv", ".m4v", ".flv"}


def fetch_video(url: str, out_dir: Path, timeout: float = 180.0) -> dict:
    """把链接下载成本地视频文件，交给模块按「每 N 秒抽帧」处理。"""
    if not url.startswith("http"):
        return {"ok": False, "error": f"不是有效链接：{url[:60]}"}

    try:
        import yt_dlp  # type: ignore
    except Exception:
        return {"ok": False, "error": "缺少 yt-dlp",
                "hint": '在项目目录执行：pip install --target .pylibs yt-dlp'}

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    opts = {
        "outtmpl": str(out_dir / "%(id)s.%(ext)s"),
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "noplaylist": True,
        "format": "mp4/bestvideo*+bestaudio/best",
        "socket_timeout": timeout,
        "nocheckcertificate": True,
        "retries": 2,
    }

    t0 = time.time()
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
    except Exception as exc:  # noqa: BLE001
        msg = str(exc)
        hint = "链接可能失效、需要登录，或平台限制了下载"
        if "Unsupported URL" in msg:
            hint = "这个链接 yt-dlp 还不支持，可以先用截图方式"
        return {"ok": False, "error": f"下载失败：{msg[:160]}", "hint": hint}

    files = [p for p in out_dir.glob("*") if p.suffix.lower() in VIDEO_SUFFIX]
    if not files:
        return {"ok": False, "error": "下载完成但没找到视频文件"}

    video = max(files, key=lambda p: p.stat().st_size)
    return {
        "ok": True,
        "video": str(video),
        "title": (info or {}).get("title", "")[:80],
        "duration": (info or {}).get("duration"),
        "elapsed_ms": int((time.time() - t0) * 1000),
    }


def status() -> dict:
    cfg = config()
    try:
        import yt_dlp  # type: ignore

        ytdlp = yt_dlp.version.__version__
    except Exception:
        ytdlp = ""

    return {
        "db": cfg["db"] or "(未配置)",
        "db_ok": bool(cfg["db"]) and Path(cfg["db"]).exists(),
        "capture": cfg["capture_cmd"] or "(未配置)",
        "capture_ok": bool(cfg["capture_cmd"]),
        "ytdlp": ytdlp or "(未安装)",
        "auto_download": bool(ytdlp),
        "ffmpeg": shutil.which("ffmpeg") or "(用内置)",
    }
