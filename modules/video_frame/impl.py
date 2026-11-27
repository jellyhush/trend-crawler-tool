"""video_frame 模块全部实现。

对外只暴露 5 个函数 + TOOLS，全部返回统一返回壳。
"""

from __future__ import annotations

import base64
import hashlib
import json
import math
import os
import re
import subprocess
import time
from pathlib import Path

MODULE = "video_frame"
ROOT = Path(__file__).resolve().parents[2]
MOCK_DIR = Path(__file__).resolve().parent / "mock"

# ---- 底座导入：优先用项目的 shared/，没有就回退到本地兜底 ----
try:
    from shared.result import ok, fail          # type: ignore
    from shared.paths import TEMP, OUTPUT, DATA_DB  # type: ignore
    from shared.logx import log                 # type: ignore

    SHARED_AVAILABLE = True
except Exception:  # noqa: BLE001
    from ._fallback import ok, fail, log, TEMP, OUTPUT, DATA_DB  # type: ignore

    SHARED_AVAILABLE = False

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
REFERER = "https://www.douyin.com/"

_ID19 = re.compile(r"(?<!\d)(\d{19})(?!\d)")
_AWEME_ID = re.compile(r"^\d{19}$")


# ---------------------------------------------------------------------------
# 内部工具
# ---------------------------------------------------------------------------
def _t0() -> float:
    return time.time()


def _ms(t0: float) -> int:
    return int((time.time() - t0) * 1000)


def _load_dotenv() -> None:
    """没有 core/config 时，从项目根 .env 读模型配置（不覆盖已有环境变量）。"""
    p = ROOT / ".env"
    if not p.exists():
        return
    try:
        for raw in p.read_text(encoding="utf-8", errors="replace").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, _, v = line.partition("=")
            k, v = k.strip(), v.strip().strip('"').strip("'")
            if k and k not in os.environ:
                os.environ[k] = v
    except Exception:  # noqa: BLE001
        pass


def _vision() -> dict:
    """视觉模型配置：core/config 优先，其次环境变量。"""
    try:
        from core import config as core_config  # type: ignore

        cfg = core_config.load() if hasattr(core_config, "load") else {}
        v = (cfg.get("models") or {}).get("vision") or {}
        if v.get("api_key"):
            return {"api_key": v.get("api_key", ""), "base_url": v.get("base_url", ""),
                    "model": v.get("model", "")}
    except Exception:  # noqa: BLE001
        pass

    _load_dotenv()
    return {"api_key": os.getenv("VLM_API_KEY", ""),
            "base_url": os.getenv("VLM_BASE_URL", ""),
            "model": os.getenv("VLM_MODEL", "")}


def _ffmpeg() -> str:
    import imageio_ffmpeg  # type: ignore

    return imageio_ffmpeg.get_ffmpeg_exe()


def _ffprobe() -> str | None:
    """imageio-ffmpeg 一般只带 ffmpeg，同目录若有 ffprobe 就用。"""
    try:
        d = Path(_ffmpeg()).parent
        for p in d.glob("ffprobe*"):
            if p.suffix in (".exe", ""):
                return str(p)
    except Exception:  # noqa: BLE001
        pass
    return None


def _run(cmd: list[str], timeout: float = 120) -> subprocess.CompletedProcess:
    kwargs: dict = {"capture_output": True, "text": True, "encoding": "utf-8",
                    "errors": "replace", "timeout": timeout}
    if os.name == "nt":
        kwargs["creationflags"] = 0x08000000
    return subprocess.run(cmd, **kwargs)


def _probe(path: Path) -> dict:
    """读时长/宽高/帧率：优先 ffprobe，没有就解析 ffmpeg -i。"""
    exe = _ffprobe()
    if exe:
        r = _run([exe, "-v", "error", "-select_streams", "v:0", "-show_entries",
                  "stream=width,height,r_frame_rate,duration:format=duration",
                  "-of", "json", str(path)])
        try:
            d = json.loads(r.stdout or "{}")
            st = (d.get("streams") or [{}])[0]
            dur = float(d.get("format", {}).get("duration") or st.get("duration") or 0)
            num, _, den = str(st.get("r_frame_rate", "0/1")).partition("/")
            fps = float(num) / float(den or 1) if float(den or 1) else 0.0
            return {"duration_s": round(dur, 1), "width": int(st.get("width") or 0),
                    "height": int(st.get("height") or 0), "fps": round(fps, 2)}
        except Exception:  # noqa: BLE001
            pass

    r = _run([_ffmpeg(), "-hide_banner", "-i", str(path)])
    text = (r.stderr or "") + (r.stdout or "")
    dur = 0.0
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", text)
    if m:
        dur = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    w = h = 0
    m = re.search(r"Video:.*?(\d{2,5})x(\d{2,5})", text)
    if m:
        w, h = int(m.group(1)), int(m.group(2))
    fps = 0.0
    m = re.search(r"([\d.]+)\s*fps", text)
    if m:
        fps = float(m.group(1))
    return {"duration_s": round(dur, 1), "width": w, "height": h, "fps": round(fps, 2)}


def _id_from_url(url: str) -> str:
    m = _ID19.search(url or "")
    return m.group(1) if m else ""


# ---------------------------------------------------------------------------
# 1. parse_link
# ---------------------------------------------------------------------------
def parse_link(text: str) -> dict:
    """支持：短链 / /video/<id> / ?modal_id=<id> / 纯 19 位数字。"""
    t0 = _t0()
    s = (text or "").strip()
    if not s:
        return fail("无法解析链接", MODULE)

    if _AWEME_ID.fullmatch(s):
        return ok({"aweme_id": s, "url": s}, MODULE, source="input", cost_ms=_ms(t0))

    m = _ID19.search(s)
    if m:
        return ok({"aweme_id": m.group(1), "url": s}, MODULE, source="input", cost_ms=_ms(t0))

    if "douyin.com" in s:
        url = s if s.startswith("http") else "https://" + s
        try:
            import httpx

            with httpx.Client(follow_redirects=True, timeout=8.0,
                              headers={"User-Agent": UA}) as c:
                resp = c.get(url)
            m = _ID19.search(str(resp.url)) or _ID19.search(resp.text or "")
            if m:
                return ok({"aweme_id": m.group(1), "url": str(resp.url)},
                          MODULE, source="short_link", cost_ms=_ms(t0))
        except Exception as exc:  # noqa: BLE001
            log(f"短链展开失败：{exc.__class__.__name__}", MODULE, "WARN")

    return fail("无法解析链接", MODULE, code="link_unresolved")


# ---------------------------------------------------------------------------
# 2. fetch_video
# ---------------------------------------------------------------------------
def fetch_video(aweme_id: str, *, mock: bool = False) -> dict:
    """取视频元信息。真实模式依赖 shared.browser 的登录态。"""
    t0 = _t0()
    aid = str(aweme_id)

    if not _AWEME_ID.fullmatch(aid):
        return fail("aweme_id 必须是 19 位数字", MODULE)

    if mock:
        try:
            meta = json.loads((MOCK_DIR / "video.json").read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            return fail(f"mock 数据缺失：{exc.__class__.__name__}", MODULE, code="mock_missing")
        meta["aweme_id"] = aid
        out = ok(meta, MODULE, source="mock", cost_ms=_ms(t0))
        out["meta"]["mock"] = True
        return out

    try:
        from shared.browser import with_page  # type: ignore
    except Exception:  # noqa: BLE001
        return fail("未提供浏览器能力，无法取视频详情", MODULE, code="browser_unavailable")

    try:
        url = f"https://www.douyin.com/video/{aid}"
        detail = {}

        def _on_response(resp):  # noqa: ANN001
            if "/aweme/v1/web/aweme/detail/" in (resp.url or ""):
                try:
                    detail.update(resp.json().get("aweme_detail") or {})
                except Exception:  # noqa: BLE001
                    pass

        with_page(url, on_response=_on_response, wait_ms=2500)
        if not detail:
            return fail("没抓到视频详情", MODULE, code="detail_missing")

        play = (detail.get("video") or {}).get("play_addr") or {}
        urls = play.get("url_list") or []
        stats = detail.get("statistics") or {}
        meta = {
            "aweme_id": aid,
            "title": (detail.get("desc") or "")[:120],
            "author": ((detail.get("author") or {}).get("nickname") or ""),
            "duration_s": round(float((detail.get("video") or {}).get("duration") or 0) / 1000, 1),
            "play_url": urls[-1] if urls else "",
        }
        st = {k: int(stats[k]) for k in ("digg_count", "comment_count", "share_count", "play_count")
              if isinstance(stats.get(k), int)}
        if st:
            meta["stats"] = {"digg": st.get("digg_count", 0), "comment": st.get("comment_count", 0),
                             "share": st.get("share_count", 0), "play": st.get("play_count", 0)}
        if not meta["play_url"]:
            return fail("没拿到播放直链", MODULE, code="play_url_missing")
        return ok(meta, MODULE, source="douyin", cost_ms=_ms(t0))
    except Exception as exc:  # noqa: BLE001
        log(f"fetch_video 失败：{exc.__class__.__name__}", MODULE, "WARN")
        return fail("取视频详情失败", MODULE, code="fetch_failed")


# ---------------------------------------------------------------------------
# 3. grab_frames
# ---------------------------------------------------------------------------
def _timestamps(duration: float, n: int) -> list[float]:
    """0s 必取 + 剩余时长均分 n-1 段取中点。"""
    if n <= 1:
        return [0.0]
    seg = duration / (n - 1)
    return [0.0] + [round(seg * i + seg / 2, 2) for i in range(n - 1)]


def _make_grid(frames: list[str], stamps: list[float], out: Path, cols: int = 3) -> str:
    from PIL import Image, ImageDraw

    tile_w = 480
    imgs = []
    for p in frames:
        try:
            im = Image.open(p).convert("RGB")
        except Exception:  # noqa: BLE001
            continue
        ratio = tile_w / im.width
        imgs.append((im.resize((tile_w, max(1, int(im.height * ratio)))), p))

    if not imgs:
        return ""

    tile_h = max(im.height for im, _ in imgs)
    rows = math.ceil(len(imgs) / cols)
    canvas = Image.new("RGB", (tile_w * cols, tile_h * rows), (16, 24, 35))
    draw = ImageDraw.Draw(canvas)

    for idx, (im, path) in enumerate(imgs):
        x, y = (idx % cols) * tile_w, (idx // cols) * tile_h
        canvas.paste(im, (x, y))
        label = f"{stamps[idx]:.1f}s" if idx < len(stamps) else ""
        draw.rectangle([x, y, x + 64, y + 18], fill=(0, 0, 0))
        draw.text((x + 4, y + 4), label, fill=(255, 255, 255))

    out.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out, quality=88)
    return str(out)


def grab_frames(play_url: str, *, n: int = 9, grid: bool = True) -> dict:
    """下载视频并按策略抽帧（0s + 均分中点），可选拼九宫格。"""
    t0 = _t0()
    if not play_url or not str(play_url).startswith("http"):
        return fail("play_url 不合法", MODULE)
    n = max(1, min(30, int(n or 9)))

    tid = _id_from_url(play_url) or hashlib.sha1(play_url.encode()).hexdigest()[:12]
    TEMP.mkdir(parents=True, exist_ok=True)
    video = TEMP / f"video_{tid}.mp4"

    if not video.exists() or video.stat().st_size == 0:
        try:
            import httpx

            with httpx.Client(follow_redirects=True, timeout=60.0,
                              headers={"User-Agent": UA, "Referer": REFERER}) as c:
                with c.stream("GET", play_url) as resp:
                    resp.raise_for_status()
                    with video.open("wb") as f:
                        for chunk in resp.iter_bytes(65536):
                            f.write(chunk)
        except Exception as exc:  # noqa: BLE001
            log(f"下载失败：{exc.__class__.__name__}", MODULE, "WARN")
            return fail("视频下载失败", MODULE, code="download_failed")

    if video.stat().st_size == 0:
        return fail("下载到的视频是空文件", MODULE, code="empty_file")

    info = _probe(video)
    duration = float(info.get("duration_s") or 0)
    if duration <= 0:
        return fail("读不到视频时长", MODULE, code="probe_failed")

    stamps = _timestamps(duration, n)
    frames_dir = TEMP / f"frames_{tid}"
    frames_dir.mkdir(parents=True, exist_ok=True)

    exe = _ffmpeg()
    paths: list[str] = []
    for i, ts in enumerate(stamps):
        out = frames_dir / f"f{i:02d}.jpg"
        r = _run([exe, "-hide_banner", "-loglevel", "error", "-y",
                  "-ss", f"{ts:.2f}", "-i", str(video), "-frames:v", "1",
                  "-vf", "scale=480:-2", str(out)])
        if out.exists() and out.stat().st_size > 0:
            paths.append(str(out))
        else:
            log(f"第 {i} 帧抽取失败：{(r.stderr or '')[:80]}", MODULE, "WARN")

    if not paths:
        return fail("一帧都没抽出来", MODULE, code="no_frames")

    grid_path = ""
    if grid:
        grid_path = _make_grid(paths, stamps[:len(paths)], TEMP / f"grid_{tid}.jpg")

    data = {
        "frames": paths,
        "grid_image": grid_path,
        "duration_s": round(duration, 1),
        "width": int(info.get("width") or 0),
        "height": int(info.get("height") or 0),
        "fps": float(info.get("fps") or 0),
    }
    out = ok(data, MODULE, source="ffmpeg", cost_ms=_ms(t0))
    if len(paths) != n:
        out["meta"]["degraded"].append("partial_frames")
    return out


# ---------------------------------------------------------------------------
# 4. analyze_frames
# ---------------------------------------------------------------------------
_ANALYSIS_KEYS = ("hook_type", "first3s", "scene", "light", "subject",
                  "subtitle", "imitable", "difficulty")
_HOOK_ENUM = {"效果前置", "痛点提问", "反差", "拟人剧情", "测评对比", "价格钩子", "其他"}

_PROMPT = """这是一段抖音视频的九宫格抽帧，左上角标了时间点。
只输出一个 JSON 对象，不要解释，不要代码块：
{"hook_type":"效果前置|痛点提问|反差|拟人剧情|测评对比|价格钩子|其他",
 "first3s":"前3秒具体发生了什么动作，≤60字",
 "scene":"场景","light":"光线","subject":"主体","subtitle":"画面文字",
 "imitable":["可模仿点，1-3条，每条≤30字"],
 "difficulty":1到5的整数}
看不清的字段留空字符串，不要编造。"""


def _empty_analysis() -> dict:
    return {k: None for k in _ANALYSIS_KEYS}


def _parse_json(text: str) -> dict:
    t = (text or "").strip()
    t = re.sub(r"^```(?:json)?|```$", "", t, flags=re.MULTILINE).strip()
    try:
        d = json.loads(t)
        return d if isinstance(d, dict) else {}
    except Exception:  # noqa: BLE001
        m = re.search(r"\{.*\}", t, re.S)
        if m:
            try:
                return json.loads(m.group(0))
            except Exception:  # noqa: BLE001
                return {}
    return {}


def _clean_analysis(raw: dict) -> dict:
    out: dict = {}
    hook = str(raw.get("hook_type") or "").strip()
    out["hook_type"] = hook if hook in _HOOK_ENUM else (hook[:8] or None)
    for k in ("first3s", "scene", "light", "subject", "subtitle"):
        v = raw.get(k)
        out[k] = str(v).strip()[:60] if v else None
    imi = raw.get("imitable")
    if isinstance(imi, list):
        out["imitable"] = [str(x).strip()[:30] for x in imi if str(x).strip()][:3] or None
    else:
        out["imitable"] = None
    try:
        d = int(raw.get("difficulty"))
        out["difficulty"] = d if 1 <= d <= 5 else None
    except Exception:  # noqa: BLE001
        out["difficulty"] = None
    return out


def analyze_frames(grid_image: str, *, mock: bool = False) -> dict:
    """九宫格 -> 视觉模型 -> 结构化分析。"""
    t0 = _t0()

    if mock:
        try:
            data = json.loads((MOCK_DIR / "analysis.json").read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            return fail(f"mock 数据缺失：{exc.__class__.__name__}", MODULE, code="mock_missing")
        out = ok(_clean_analysis(data), MODULE, source="mock", cost_ms=_ms(t0))
        out["meta"]["mock"] = True
        return out

    vcfg = _vision()
    if not vcfg.get("api_key"):
        out = ok(_empty_analysis(), MODULE, source="none", cost_ms=_ms(t0),
                 degraded=["vision_key_missing"])
        return out

    p = Path(grid_image or "")
    if not p.exists():
        return fail("九宫格图片不存在", MODULE, code="grid_missing")

    try:
        b64 = base64.b64encode(p.read_bytes()).decode()
        import httpx

        body = {
            "model": vcfg.get("model"),
            "messages": [{"role": "user", "content": [
                {"type": "text", "text": _PROMPT},
                {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
            ]}],
            "temperature": 0.1,
            "max_tokens": 800,
        }
        url = vcfg.get("base_url", "").rstrip("/") + "/chat/completions"
        with httpx.Client(timeout=90.0) as c:
            r = c.post(url, json=body,
                       headers={"Authorization": f"Bearer {vcfg['api_key']}"})
            r.raise_for_status()
            content = ((r.json().get("choices") or [{}])[0].get("message") or {}).get("content", "")

        return ok(_clean_analysis(_parse_json(content)), MODULE, source="vision", cost_ms=_ms(t0))
    except Exception as exc:  # noqa: BLE001
        log(f"视觉分析失败：{exc.__class__.__name__}", MODULE, "WARN")
        return ok(_empty_analysis(), MODULE, source="vision", cost_ms=_ms(t0),
                  degraded=["vision_call_failed"])


# ---------------------------------------------------------------------------
# 5. video_report
# ---------------------------------------------------------------------------
def video_report(link: str, *, mock: bool = False) -> dict:
    """一站式：解析 -> 取详情 -> 抽帧 -> 分析。任一环失败不中断。"""
    t0 = _t0()
    degraded: list[str] = []
    data: dict = {"video": {}, "frames": {}, "analysis": {}}

    parsed = parse_link(link)
    if not parsed.get("ok"):
        if not mock:
            return parsed
        aweme_id = "7300000000000000000"
        degraded.append("link_unresolved")
    else:
        aweme_id = parsed["data"]["aweme_id"]
        degraded.extend(parsed["meta"].get("degraded", []))

    video = fetch_video(aweme_id, mock=mock)
    if video.get("ok"):
        data["video"] = video["data"]
    else:
        degraded.extend(video["meta"].get("degraded", []) or ["fetch_failed"])

    play_url = data["video"].get("play_url", "")
    if mock:
        frames = json.loads((MOCK_DIR / "frames.json").read_text(encoding="utf-8"))
        # mock 里存相对名，运行时还原成绝对路径（保证换机器也能用）
        frames["frames"] = [str(MOCK_DIR / f) for f in frames.get("frames", [])]
        if frames.get("grid_image"):
            frames["grid_image"] = str(MOCK_DIR / frames["grid_image"])
        data["frames"] = frames
        frames_ok = True
    elif play_url:
        fr = grab_frames(play_url, n=9, grid=True)
        data["frames"] = fr.get("data", {}) if fr.get("ok") else {}
        frames_ok = bool(fr.get("ok"))
        if not frames_ok:
            degraded.extend(fr["meta"].get("degraded", []) or ["frames_failed"])
    else:
        frames_ok = False
        degraded.append("play_url_missing")

    grid = data["frames"].get("grid_image", "")
    if frames_ok and grid:
        an = analyze_frames(grid, mock=mock)
        data["analysis"] = an.get("data", {})
        degraded.extend(an["meta"].get("degraded", []))
    elif frames_ok:
        an = analyze_frames("", mock=mock)
        data["analysis"] = an.get("data", {})
    else:
        an = analyze_frames("", mock=mock) if mock else {"meta": {"degraded": ["analysis_skipped"]}}
        data["analysis"] = an.get("data", {})
        degraded.extend(an.get("meta", {}).get("degraded", []))

    if not any(data.values()):
        return fail("全流程都没拿到数据", MODULE, degraded=list(dict.fromkeys(degraded)))

    out = ok(data, MODULE, source="mock" if mock else "chain",
             cost_ms=_ms(t0), degraded=list(dict.fromkeys(degraded)))
    out["meta"]["mock"] = bool(mock)
    return out


# ---------------------------------------------------------------------------
# TOOLS
# ---------------------------------------------------------------------------
TOOLS = [
    {"name": "video_frames", "desc": "从视频直链抽 9 帧并拼成九宫格",
     "schema": {"play_url": {"type": "str", "required": True, "desc": "视频直链"},
                "n": {"type": "int", "required": False, "desc": "抽帧数", "default": 9}},
     "fn": grab_frames, "returns": "dict"},
    {"name": "video_report", "desc": "输入抖音链接，一键出帧与画面拆解",
     "schema": {"link": {"type": "str", "required": True, "desc": "抖音视频链接"}},
     "fn": video_report, "returns": "dict"},
]
