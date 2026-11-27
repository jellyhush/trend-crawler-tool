"""智能助手：自然语言 -> 工具调用 -> 结果整理。

工具链（对应你的实际流程）：
    query_hits      从本地榜单库拿链接
    capture_frames  调你自己的截图软件，把链接变成图片
    analyze_link    截图 + 拆解，一步到位
    analyze_video   拆本地视频
    analyze_images  拆已有的图片序列
    list_videos     列出本地可分析的视频
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
import uuid
from pathlib import Path

from . import douyin, integrations, settings
from .registry import MODULES_DIR

WORKSPACE = Path(__file__).resolve().parents[1]
CAPTURE_DIR = WORKSPACE / "gateway" / "store" / "captures"
MAX_ROUNDS = 6

SYSTEM_PROMPT = """你是短视频爆款分析助手，服务于宠物 / 养老赛道的账号运营。

工具：
- query_hits：从本地榜单库拿视频链接（按品类关键词 + 最近天数）
- capture_frames：调用户的截图软件，把一条抖音链接截成图片
- analyze_link：截图 + 拆解一步完成（最常用）
- analyze_video：拆解本地视频文件
- analyze_images：拆解已有的图片序列
- list_videos：列出本地可分析的视频

工作流程：
1. 用户说「XX爆款视频为什么爆」→ 用 analyze_keyword，它自己搜抖音 + 拆解 + 出对比
2. 用户问「某品类最近 N 天」→ analyze_top（读本地榜单库或导入表）
3. 用户粘贴了一串链接或表格 → 用 analyze_links
4. 用户只想要链接 → query_hits / douyin_search
5. 用户给的是本地视频或图片 → analyze_video / analyze_images
5. 多条结果要**整理成对比表**：标题 / 评分 / 结构模板 / 一句话为什么爆，然后给出
   「共同点是什么」「哪条最值得抄」「你下一条该怎么改」

规则：
1. 工具就是你的手，**永远不要说「我无法调用工具 / 模型未接入 / 没有访问权限」**。
   工具失败就报具体错误原文，不要编原因。
2. 用户给链接、给路径、给图片时，工具已经由系统执行过了，你只需要解读结果。
3. 工具没配置或没数据时，如实说清楚缺什么、去哪里配，不要编造。
4. 回答用中文：先结论，再依据，最后一条可执行建议。
5. 不要输出大段 JSON，要提炼成人话。"""

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "query_hits",
            "description": "从本地榜单库查爆款视频链接，按品类和最近天数过滤。",
            "parameters": {
                "type": "object",
                "properties": {
                    "category": {"type": "string", "description": "品类关键词，如 宠物玩具、猫抓板"},
                    "days": {"type": "integer", "description": "最近多少天，默认 30"},
                    "limit": {"type": "integer", "description": "返回条数，默认 10"},
                },
                "required": ["category"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "capture_frames",
            "description": "调用用户的截图软件，把一条抖音链接截成图片序列。",
            "parameters": {
                "type": "object",
                "properties": {"url": {"type": "string", "description": "抖音视频链接"}},
                "required": ["url"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "analyze_link",
            "description": "对一条视频链接执行「截图 + 爆款结构拆解」，返回结构、评分、可复用脚本。",
            "parameters": {
                "type": "object",
                "properties": {
                    "url": {"type": "string", "description": "抖音视频链接"},
                    "interval_seconds": {"type": "number", "description": "每几秒截一帧，默认 3"},
                },
                "required": ["url"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "analyze_video",
            "description": "对本地视频文件抽帧并拆解爆款结构。",
            "parameters": {
                "type": "object",
                "properties": {
                    "video_path": {"type": "string"},
                    "interval_seconds": {"type": "number", "description": "每几秒截一帧，默认 3"},
                },
                "required": ["video_path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "analyze_images",
            "description": "对已有的图片序列做爆款结构拆解。",
            "parameters": {
                "type": "object",
                "properties": {
                    "image_paths": {"type": "array", "items": {"type": "string"}},
                    "interval_seconds": {"type": "number", "description": "每张图代表几秒，默认 3"},
                },
                "required": ["image_paths"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "analyze_top",
            "description": "一步完成：从本地榜单库按品类取前 N 条 → 逐条截图拆解 → 返回对比数据。"
                           "用户问「某品类最近N天」时优先用这个。",
            "parameters": {
                "type": "object",
                "properties": {
                    "category": {"type": "string", "description": "品类关键词，如 宠物玩具"},
                    "days": {"type": "integer", "description": "最近多少天，默认 30"},
                    "top_n": {"type": "integer", "description": "分析前几条，默认 3，最多 5"},
                },
                "required": ["category"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "analyze_links",
            "description": "一次分析多条链接（最多 5 条）：逐条截图 + 拆解，返回对比数据。"
                           "用户粘贴一串链接或表格时用这个。",
            "parameters": {
                "type": "object",
                "properties": {
                    "urls": {"type": "array", "items": {"type": "string"},
                             "description": "视频链接列表"},
                    "interval_seconds": {"type": "number", "description": "每几秒截一帧，默认 3"},
                },
                "required": ["urls"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "analyze_keyword",
            "description": "输入关键词（如「猫粮」），自动搜索抖音爆款视频并逐条拆解结构。"
                           "用户说「XX爆款视频为什么爆」时用这个。",
            "parameters": {
                "type": "object",
                "properties": {
                    "keyword": {"type": "string", "description": "关键词，如 猫粮、宠物玩具"},
                    "top_n": {"type": "integer", "description": "分析前几条，默认 2，最多 3"},
                },
                "required": ["keyword"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "mc_search",
            "description": "用第三方爬虫 MediaCrawler 搜抖音（多平台版），返回视频列表。装好后才可用。",
            "parameters": {
                "type": "object",
                "properties": {
                    "keyword": {"type": "string", "description": "关键词"},
                    "limit": {"type": "integer", "description": "条数，默认 10"},
                },
                "required": ["keyword"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_videos",
            "description": "列出本地可以分析的视频文件。",
            "parameters": {"type": "object", "properties": {}},
        },
    },
]


# ---------------------------------------------------------------------------
# 工具实现
# ---------------------------------------------------------------------------
def _compact(resp: dict) -> dict:
    """把模块输出压成模型能读得下的摘要；同时带上渲染好的 HTML 给界面用。"""
    if not resp.get("ok"):
        return {"ok": False, "error": (resp.get("error") or {}).get("msg", "拆解失败")}

    d = resp["data"]
    st = d["structure"]
    out = {
        "ok": True,
        "video": {"file": d["video"].get("file"), "duration": d["video"].get("duration"),
                  "frames": len(d["shots"])},
        "score": st["score"]["total"],
        "grade": st["score"]["grade"],
        "template": st["template_name"],
        "segments": [
            {"段": s["type_cn"], "时间": f"{s['start_text']}-{s['end_text']}",
             "台词": (s.get("text") or "")[:40]}
            for s in d["segments"]
        ],
        "why_viral": st.get("why_viral", []),
        "frames_desc": [{"帧": c["shot_idx"], "画面": c.get("scene", "")}
                        for c in d.get("captions", [])][:12],
        "reusable": st.get("reusable", []),
    }
    try:
        from modules.module_1_video_deconstruct.web.render_html import render_html

        out["_html"] = render_html(d)
    except Exception:  # noqa: BLE001
        pass
    return out


def _analyze_images(paths: list[str], interval: float) -> dict:
    from modules.module_1_video_deconstruct.api import video_deconstruct

    return _compact(video_deconstruct({
        "image_paths": paths,
        "image_interval": interval,
        "enable_vision": True,
    }))


def _tool_query_hits(args: dict) -> dict:
    return integrations.query_hits(
        category=args.get("category", ""),
        days=int(args.get("days", 30) or 30),
        limit=int(args.get("limit", 10) or 10),
    )


def _tool_capture_frames(args: dict) -> dict:
    out = CAPTURE_DIR / uuid.uuid4().hex[:8]
    return integrations.capture(args.get("url", ""), out)


def _tool_analyze_link(args: dict) -> dict:
    url = (args.get("url") or "").strip()
    if not url:
        return {"ok": False, "error": "没有给链接"}

    interval = float(args.get("interval_seconds", 3) or 3)
    out = CAPTURE_DIR / uuid.uuid4().hex[:8]

    # 首选：全自动下载视频，交给模块按间隔抽帧
    dl = integrations.fetch_video(url, out)
    if dl.get("ok"):
        result = _tool_analyze_video({"video_path": dl["video"], "interval_seconds": interval})
        result["source"] = "download"
        result["url"] = url
        if dl.get("title"):
            result["title"] = dl["title"]
        return result

    # 退路：调用户配置的截图软件
    cap = integrations.capture(url, out)
    if cap.get("ok"):
        result = _analyze_images(cap["images"], interval)
        result["source"] = "capture"
        result["url"] = url
        result["frames"] = cap["count"]
        return result

    return {
        "ok": False,
        "stage": "download",
        "error": dl.get("error", "拿不到视频"),
        "hint": dl.get("hint", ""),
        "capture_error": cap.get("error", ""),
    }


def _tool_analyze_video(args: dict) -> dict:
    path = str(args.get("video_path", "")).strip()
    if not path:
        return {"ok": False, "error": "没有给视频路径"}
    if not Path(path).exists():
        return {"ok": False, "error": f"文件不存在：{path}"}

    from modules.module_1_video_deconstruct.api import video_deconstruct

    return _compact(video_deconstruct({
        "video_path": path,
        "frame_interval": args.get("interval_seconds", 3),
        "enable_vision": True,
    }))


def _tool_analyze_images(args: dict) -> dict:
    paths = [str(p) for p in (args.get("image_paths") or []) if str(p).strip()]
    if not paths:
        return {"ok": False, "error": "没有给图片路径"}
    return _analyze_images(paths, float(args.get("interval_seconds", 3) or 3))


def _tool_analyze_top(args: dict) -> dict:
    """取前 N 条 → 逐条截图拆解 → 返回对比数据，供模型汇总。"""
    top_n = max(1, min(5, int(args.get("top_n", 3) or 3)))
    q = integrations.query_hits(
        category=args.get("category", ""),
        days=int(args.get("days", 30) or 30),
        limit=top_n,
    )
    if not q.get("ok"):
        return q

    rows = []
    for it in q.get("items", [])[:top_n]:
        r = _tool_analyze_link({"url": it["url"], "interval_seconds": 3})
        rows.append({
            "标题": it.get("title", ""),
            "链接": it.get("url", ""),
            "ok": r.get("ok"),
            "评分": r.get("score"),
            "模板": r.get("template"),
            "为什么爆": (r.get("why_viral") or [])[:2],
            "错误": r.get("error"),
        })

    return {
        "ok": True,
        "count": len(rows),
        "category": args.get("category", ""),
        "days": args.get("days", 30),
        "items": rows,
        "note": "逐条拆解完成，请按评分排序后给出对比结论",
    }


def _tool_analyze_links(args: dict) -> dict:
    """多条链接批量：逐条 截图 + 拆解。"""
    urls = [str(u).strip() for u in (args.get("urls") or []) if str(u).strip().startswith("http")][:5]
    if not urls:
        return {"ok": False, "error": "没有有效链接（必须以 http 开头）"}

    interval = float(args.get("interval_seconds", 3) or 3)
    rows = []
    for u in urls:
        r = _tool_analyze_link({"url": u, "interval_seconds": interval})
        rows.append({
            "链接": u,
            "ok": r.get("ok"),
            "评分": r.get("score"),
            "模板": r.get("template"),
            "为什么爆": (r.get("why_viral") or [])[:2],
            "错误": r.get("error"),
        })

    return {"ok": True, "count": len(rows), "items": rows,
            "note": "逐条完成，请按评分排序后给对比结论"}


def _tool_analyze_keyword(args: dict) -> dict:
    """关键词 -> 搜抖音 -> 只自动拆最爆的一条，其余留在列表由用户自己挑。"""
    kw = (args.get("keyword") or "").strip()
    if not kw:
        return {"ok": False, "error": "没有给关键词"}
    top_n = max(1, min(5, int(args.get("top_n", 1) or 1)))

    from . import mediacrawler

    if mediacrawler.available():
        # 只抓元数据，不下载；拆哪条就下哪条
        sr = mediacrawler.run_search(kw, limit=max(top_n, 5), media=False)
        if sr.get("ok") and sr.get("items"):
            rows = []
            parts: list[str] = []
            for idx, it in enumerate(sr["items"][:top_n], start=1):
                local = it.get("local_video") or ""
                if not local:
                    got = mediacrawler.fetch_video(it.get("url") or it.get("id") or "")
                    if got.get("ok"):
                        local = got.get("video") or ""
                # 多条时把间隔放宽，保证总时长可控
                step = 3 if top_n == 1 else 5
                if local:
                    r = _tool_analyze_video({"video_path": local, "interval_seconds": step})
                else:
                    r = _tool_analyze_link({"url": it["url"], "interval_seconds": step})
                if r.get("_html"):
                    bar = (
                        f'<div style="margin:22px 0 14px;padding:10px 14px;border-radius:10px;'
                        f'background:#f6f7f9;border:1px solid #e6e8eb;font-size:13px;color:#444">'
                        f'第 {idx} 条 · <b>{str(it.get("title") or it.get("id"))[:60]}</b>'
                        f' · 赞 {it.get("digg") or 0}'
                        f' · <a href="{str(it.get("url") or "")}" target="_blank" '
                        f'style="color:#e8465f">原视频</a></div>'
                    )
                    parts.append(bar + r["_html"])
                rows.append({
                    "标题": it.get("title") or "",
                    "点赞": it.get("digg", ""),
                    "链接": it.get("url", ""),
                    "ok": r.get("ok"),
                    "评分": r.get("score"),
                    "模板": r.get("template"),
                    "为什么爆": (r.get("why_viral") or [])[:2],
                    "错误": r.get("error"),
                })

            head = ""
            ok_rows = [x for x in rows if x.get("ok")]
            if len(ok_rows) > 1:
                head = (
                    f'<div class="rp-sec">本次共拆解 {len(ok_rows)} 条（按点赞排序）</div>'
                    '<table class="rp-table"><thead><tr><th>#</th><th>标题</th><th>赞</th>'
                    '<th>评分</th><th>模板</th></tr></thead><tbody>'
                    + "".join(
                        f'<tr><td>{i}</td><td>{str(x["标题"])[:34]}</td>'
                        f'<td class="mono">{x["点赞"]}</td>'
                        f'<td class="ok">{x["评分"]}</td>'
                        f'<td class="dim">{x["模板"]}</td></tr>'
                        for i, x in enumerate(ok_rows, start=1)
                    )
                    + "</tbody></table>"
                )

            more = len(sr["items"]) - len([x for x in rows if x.get("ok")])
            hint = ""
            if more > 0:
                hint = (
                    '<div style="margin:0 0 14px;padding:10px 14px;border-radius:10px;'
                    'background:#fff8e6;border:1px solid #ffe1a8;font-size:12.5px;color:#7a5b00">'
                    f'本次只自动拆了最爆的 1 条；另外 {max(0, more)} 条在下方'
                    '「📥 已抓取的视频」列表里，点哪条拆哪条（已下载的秒出报告）。'
                    '</div>'
                )

            return {"ok": True, "keyword": kw, "count": len(rows), "items": rows,
                    "_html": hint + head + "".join(parts),
                    "note": "已搜索并逐条拆解，请整理成对比结论"}
        # MediaCrawler 失败就回退到内置搜索

    sr = douyin.search(kw, limit=top_n)
    if not sr.get("ok"):
        return {"ok": False, "stage": "search", "error": sr.get("error", "搜索失败"),
                "hint": sr.get("hint", "先在页面左下角点「抖音登录」扫码")}

    rows = []
    for it in sr.get("items", [])[:top_n]:
        r = _tool_analyze_link({"url": it["url"], "interval_seconds": 3})
        rows.append({
            "标题": it.get("title") or it["aweme_id"],
            "点赞": it.get("digg", 0),
            "链接": it["url"],
            "ok": r.get("ok"),
            "评分": r.get("score"),
            "模板": r.get("template"),
            "为什么爆": (r.get("why_viral") or [])[:2],
            "错误": r.get("error"),
        })

    return {"ok": True, "keyword": kw, "count": len(rows), "items": rows,
            "note": "抖音搜索 + 逐条拆解完成，请整理成对比结论"}


def _tool_douyin_search(args: dict) -> dict:
    return douyin.search(args.get("keyword", ""), limit=int(args.get("limit", 10) or 10))


def _tool_mc_search(args: dict) -> dict:
    from . import mediacrawler

    if not mediacrawler.available():
        return {"ok": False, "error": "MediaCrawler 还没装",
                "hint": "运行 tools\\安装MediaCrawler.py，或把仓库放到 third_party/MediaCrawler"}
    return mediacrawler.run_search(args.get("keyword", ""),
                                   limit=int(args.get("limit", 10) or 10))


def _tool_list_videos(_args: dict) -> dict:
    found = [str(p) for p in MODULES_DIR.rglob("*.mp4") if "samples_media" in str(p)]
    return {"ok": True, "videos": found[:20]}


_DISPATCH = {
    "query_hits": _tool_query_hits,
    "capture_frames": _tool_capture_frames,
    "analyze_link": _tool_analyze_link,
    "analyze_top": _tool_analyze_top,
    "analyze_links": _tool_analyze_links,
    "analyze_keyword": _tool_analyze_keyword,
    "douyin_search": _tool_douyin_search,
    "mc_search": _tool_mc_search,
    "analyze_video": _tool_analyze_video,
    "analyze_images": _tool_analyze_images,
    "list_videos": _tool_list_videos,
}


# ---------------------------------------------------------------------------
# 模型调用
# ---------------------------------------------------------------------------
def _model_config() -> tuple[str, str, str]:
    cfg = settings.load()
    return (cfg.get("VLM_BASE_URL", "").rstrip("/"),
            cfg.get("VLM_API_KEY", ""),
            os.getenv("VLM_MODEL") or cfg.get("VLM_MODEL", ""))


def _call(messages: list[dict]) -> dict:
    base, key, model = _model_config()
    if not (base and key and model):
        raise RuntimeError("没有配置模型，请先在左下角「模型配置」里填 base_url / model / api_key")

    payload = {"model": model, "messages": messages, "temperature": 0.3,
               "max_tokens": 1500, "tools": TOOLS, "tool_choice": "auto"}

    req = urllib.request.Request(
        base + "/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        method="POST",
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"},
    )
    with urllib.request.urlopen(req, timeout=180) as resp:
        return json.loads(resp.read().decode("utf-8", "replace"))


# ---------------------------------------------------------------------------
# 确定性路由：出现链接/路径就直接执行，不依赖模型自觉
# ---------------------------------------------------------------------------
_URL_RE = re.compile(r"https?://[^\s，,。；;）)\]】]+")
_PATH_RE = re.compile(r"[A-Za-z]:\\[^\s，,。；;）)\]】]+\.(?:mp4|mov|mkv|avi|m4v)", re.I)


_FILLER = ("帮我", "帮忙", "请你", "请", "我想知道", "我想", "我要", "看看", "看一下",
           "看下", "分析一下", "分析下", "分析", "一下", "麻烦", "能不能", "可以", "给我",
           "那个", "这个")
_BAD_IN_KW = ("搜", "看", "找", "给", "拿", "帮", "你", "我", "他", "这", "那", "视频",
              "抖音", "直接", "然后", "为什", "不能", "没有", "怎么", "还是", "可以",
              "分析", "一下", "哪些", "什么", "如何", "为什么", "卖得", "爆款")


def _pick_keywords(text: str) -> list[str]:
    """支持一次说多个品类，如「鞋子、袜子」「鞋子和裤子」。

    任何商品词都行，不限于固定清单。
    """
    whole = _pick_keyword(text)
    parts = re.split(r"[、，,和与及/\s]+", (text or "").strip())
    out: list[str] = []
    if len(parts) > 1:
        for part in parts:
            kw = _pick_keyword(part)
            if kw and kw not in out:
                out.append(kw)
    if not out and whole:
        out = [whole]
    return out[:3]


def _pick_keyword(text: str) -> str:
    """从一句话里猜出品类词；猜不准就返回空，交给模型。"""
    cands: list[str] = []
    for pat in (
        r"([\u4e00-\u9fa5A-Za-z0-9]{2,8})的?(?:爆款|热门|好卖|卖得|爆火|火了|火)",
        r"([\u4e00-\u9fa5A-Za-z0-9]{2,8}?)(?:为什么|为啥|凭什么|怎么)(?:能|会|这么)?"
        r"(?:卖得|卖|爆|火|受欢迎)",
        r"(?:爆款|热门)([\u4e00-\u9fa5A-Za-z0-9]{2,8})",   # 「爆款衣服」
    ):
        for m in re.finditer(pat, text or ""):
            cands.append(m.group(1))

    for raw in cands:
        kw = raw
        changed = True
        while changed:
            changed = False
            for f in _FILLER:
                if kw.startswith(f) and len(kw) > len(f):
                    kw = kw[len(f):]
                    changed = True
                if kw.endswith(f) and len(kw) > len(f):
                    kw = kw[: -len(f)]
                    changed = True
        kw = kw.strip("的了呢吗啊呀吧")
        if 2 <= len(kw) <= 8 and not any(b in kw for b in _BAD_IN_KW):
            return kw

    # 只写了一个品类（如「猫粮」「猫抓板」）：也当成要抓取
    whole = (text or "").strip().strip("，,。.！!？?")
    if re.fullmatch(r"[\u4e00-\u9fa5]{2,8}", whole) and not any(b in whole for b in _BAD_IN_KW):
        return whole
    return ""


def _auto_execute(text: str) -> dict | None:
    """消息里有链接或本地视频路径时，直接跑工具，不让模型决定调不调。"""
    urls = [u for u in _URL_RE.findall(text or "") if "127.0.0.1" in u or "douyin" in u
            or u.endswith((".mp4", ".mov", ".m3u8")) or "v.douyin" in u][:3]
    paths = [p for p in _PATH_RE.findall(text or "") if Path(p).exists()][:3]

    if not urls and not paths:
        # 「猫粮爆款视频为什么爆」「猫粮为什么卖得好」这类：直接走抖音搜索
        text_now = text or ""
        kws = _pick_keywords(text_now)
        if kws and not re.search(r"近\s*\d+\s*天|最近\s*\d+\s*天", text_now):
            results, trace = [], []
            for kw in kws[:2]:
                r = _tool_analyze_keyword({"keyword": kw, "top_n": 1})
                brief = (f"{r.get('count')} 条" if r.get("ok")
                         else (r.get("error") or "失败"))
                trace.append({"tool": "analyze_keyword", "args": {"keyword": kw}, "brief": brief})
                results.append({**r, "关键词": kw})
            return {"results": results, "trace": trace}
        return None

    trace: list[dict] = []
    report_html = ""
    results: list[dict] = []

    for u in urls:
        r = _tool_analyze_link({"url": u, "interval_seconds": 3})
        trace.append({"tool": "analyze_link", "args": {"url": u},
                      "brief": f"评分 {r.get('score')}" if r.get("ok") else r.get("error", "")})
        results.append({"来源": u, **r})

    for p in paths:
        r = _tool_analyze_video({"video_path": p, "interval_seconds": 3})
        trace.append({"tool": "analyze_video", "args": {"video_path": p},
                      "brief": f"评分 {r.get('score')}" if r.get("ok") else r.get("error", "")})
        results.append({"来源": p, **r})

    return {"results": results, "trace": trace}


def _summarize(messages: list[dict]) -> str:
    """把工具结果交给模型，让它只负责组织语言（不再给它工具，避免又跑偏）。"""
    base, key, model = _model_config()
    payload = {"model": model, "messages": messages, "temperature": 0.3, "max_tokens": 1500}
    req = urllib.request.Request(
        base + "/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        method="POST",
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"},
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        data = json.loads(resp.read().decode("utf-8", "replace"))
    return ((data.get("choices") or [{}])[0].get("message") or {}).get("content", "") or ""


# ---------------------------------------------------------------------------
# 主循环
# ---------------------------------------------------------------------------
def chat(user_text: str, history: list[dict] | None = None) -> dict:
    messages: list[dict] = [{"role": "system", "content": SYSTEM_PROMPT}]
    report_html = ""
    for h in (history or [])[-6:]:
        if h.get("role") in ("user", "assistant") and h.get("content"):
            messages.append({"role": h["role"], "content": str(h["content"])[:2000]})
    messages.append({"role": "user", "content": user_text})

    # 1) 先看能不能确定性执行
    forced = _auto_execute(user_text)

    # 完全没有中文、也没有链接/路径：多半是在问配置或输错了，直接给用法
    if not forced and not re.search(r"[\u4e00-\u9fa5]", user_text or ""):
        return {"ok": True, "trace": [], "html": "",
                "reply": ("没看懂要抓什么。这个框是**下指令**用的，不是填模型名。\n\n"
                          "可以这样输入：\n"
                          "· `猫粮爆款视频为什么爆` —— 自动搜抖音 + 拆解\n"
                          "· `猫抓板` —— 只给品类也行\n"
                          "· 粘贴抖音链接 / 19 位视频 ID —— 直接拆那条\n\n"
                          "模型名请在左下角「⚙ 模型配置」里改，不要填在这里。")}

    if forced and forced["results"]:
        html = ""
        for item in forced["results"]:
            if item.get("_html"):
                html = item["_html"]

        payload = json.dumps(
            [{k: v for k, v in item.items() if k != "_html"} for item in forced["results"]],
            ensure_ascii=False,
        )[:6000]
        messages.append({
            "role": "system",
            "content": ("系统已经自动执行了工具，下面是真实结果，请据此回答：\n" + payload + "\n\n"
                        "硬性要求：\n"
                        "1) 只能依据上面的结果作答，不许补充结果里没有的原因（例如风控、权限、网络）。\n"
                        "2) 结果里 error 写的是什么，你就复述什么，并给出对应动作（例如「去点右上角抖音登录」）。\n"
                        "3) 不许说自己无法调用工具或模型未接入。\n"
                        "4) 先结论，再依据，最后一条可执行建议，不要长篇大论。"),
        })
        try:
            reply = _summarize(messages)
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": f"总结失败：{exc.__class__.__name__}: {exc}",
                    "trace": forced["trace"], "html": html}
        return {"ok": True, "reply": reply.strip(), "trace": forced["trace"], "html": html}

    # 2) 否则走正常的模型 + 工具循环
    trace: list[dict] = []

    for _ in range(MAX_ROUNDS):
        try:
            data = _call(messages)
        except urllib.error.HTTPError as exc:
            detail = ""
            try:
                detail = exc.read().decode("utf-8", "replace")[:200]
            except Exception:
                pass
            return {"ok": False, "error": f"模型调用失败 HTTP {exc.code}", "detail": detail, "trace": trace}
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": f"{exc.__class__.__name__}: {exc}", "trace": trace}

        msg = (data.get("choices") or [{}])[0].get("message", {}) or {}
        calls = msg.get("tool_calls") or []

        if not calls:
            return {"ok": True, "reply": (msg.get("content") or "").strip(),
                    "trace": trace, "html": report_html}

        messages.append({"role": "assistant", "content": msg.get("content") or "", "tool_calls": calls})

        for call in calls:
            fn = call.get("function") or {}
            name = fn.get("name", "")
            try:
                args = json.loads(fn.get("arguments") or "{}")
            except Exception:
                args = {}

            handler = _DISPATCH.get(name)
            result = handler(args) if handler else {"ok": False, "error": f"未知工具 {name}"}
            if result.get("_html") and not report_html:
                report_html = result["_html"]

            brief = result.get("error") or (
                f"{result.get('count', '')} 条" if "count" in result else
                f"评分 {result.get('score')}" if "score" in result else "完成"
            )
            trace.append({"tool": name, "args": args, "brief": brief})

            messages.append({
                "role": "tool",
                "tool_call_id": call.get("id", ""),
                "content": json.dumps({k: v for k, v in result.items() if k != "_html"},
                                      ensure_ascii=False)[:6000],
            })

    return {"ok": True, "reply": "（我查了几轮还没得出结论，换个说法或缩小范围再试一次）",
                "trace": trace, "html": report_html}
