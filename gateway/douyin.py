"""抖音登录态 + 搜索抓取。

思路：驱动本机已装的 Edge（不下载浏览器内核），用户扫码登录一次，
把登录态存到本地 JSON；之后搜索用这份登录态，拦截页面自身发出的搜索接口响应。

风险提示（调用方需知晓）：
- 违反平台用户协议，账号有被限流/封禁的可能；
- 反爬策略会变，接口字段可能失效；
- 只建议在本人账号、低频、人工触发的场景下使用。
"""

from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path

WORKSPACE = Path(__file__).resolve().parents[1]
STORE = WORKSPACE / "gateway" / "store"
STATE = STORE / "douyin_state.json"

_lock = threading.Lock()
_login_thread: threading.Thread | None = None
_login_msg = "未登录"


def _has_playwright() -> bool:
    try:
        import playwright  # noqa: F401

        return True
    except Exception:  # noqa: BLE001
        return False


def status() -> dict:
    return {
        "playwright": _has_playwright(),
        "has_state": STATE.exists(),
        "state_path": str(STATE),
        "message": _login_msg,
        "browser": "msedge（本机已装）",
    }


# ---------------------------------------------------------------------------
# 登录
# ---------------------------------------------------------------------------
def _do_login(timeout_s: int) -> None:
    global _login_msg
    from playwright.sync_api import sync_playwright

    STORE.mkdir(parents=True, exist_ok=True)
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(channel="msedge", headless=False)
            ctx = browser.new_context()
            page = ctx.new_page()
            page.goto("https://www.douyin.com/", wait_until="domcontentloaded", timeout=60000)
            _login_msg = "浏览器已打开，请扫码登录"

            deadline = time.time() + timeout_s
            ok = False
            while time.time() < deadline:
                cookies = {c.get("name") for c in ctx.cookies()}
                if "sessionid" in cookies or "sessionid_ss" in cookies:
                    ok = True
                    break
                page.wait_for_timeout(2000)

            if ok:
                ctx.storage_state(path=str(STATE))
                _login_msg = "登录成功，登录态已保存"
            else:
                _login_msg = "超时未检测到登录"
            browser.close()
    except Exception as exc:  # noqa: BLE001
        _login_msg = f"登录失败：{exc.__class__.__name__}: {str(exc)[:80]}"


def login(timeout_s: int = 180) -> dict:
    """后台启动有头浏览器，用户扫码；立刻返回，进度看 status()。"""
    global _login_thread, _login_msg

    if not _has_playwright():
        return {"ok": False, "error": "缺少 playwright，执行：pip install --target .pylibs playwright"}
    if _login_thread and _login_thread.is_alive():
        return {"ok": True, "message": "登录窗口已打开，请扫码"}

    _login_msg = "正在启动浏览器…"
    _login_thread = threading.Thread(target=_do_login, args=(timeout_s,), daemon=True)
    _login_thread.start()
    return {"ok": True, "message": "浏览器即将打开，请用抖音 App 扫码"}


# ---------------------------------------------------------------------------
# 搜索
# ---------------------------------------------------------------------------
_VID = re.compile(r"(\d{19})")


def _walk(obj, out: list[dict]) -> None:
    """递归找带 aweme_id 的对象，不管接口外面包了几层。"""
    if isinstance(obj, dict):
        aid = obj.get("aweme_id")
        if isinstance(aid, (str, int)) and _VID.fullmatch(str(aid)):
            out.append(obj)
            return
        for v in obj.values():
            _walk(v, out)
    elif isinstance(obj, list):
        for v in obj:
            _walk(v, out)


def _pick_items(data) -> list[dict]:
    """从任意结构的搜索响应里抠出视频条目。"""
    nodes: list[dict] = []
    _walk(data, nodes)

    out: list[dict] = []
    seen: set[str] = set()
    for info in nodes:
        aid = str(info.get("aweme_id"))
        if aid in seen:
            continue
        seen.add(aid)
        stats = info.get("statistics") or {}
        author = info.get("author") or {}
        out.append({
            "aweme_id": aid,
            "title": (info.get("desc") or "")[:80],
            "author": (author.get("nickname") or "")[:30],
            "digg": int(stats.get("digg_count") or 0),
            "url": f"https://www.douyin.com/video/{aid}",
        })
    return out


def search(keyword: str, limit: int = 10, headless: bool = True, timeout_s: int = 60) -> dict:
    if not _has_playwright():
        return {"ok": False, "error": "缺少 playwright"}
    if not STATE.exists():
        return {"ok": False, "error": "还没登录抖音", "hint": "先调 /api/douyin/login 扫码"}

    kw = (keyword or "").strip()
    if not kw:
        return {"ok": False, "error": "关键词为空"}

    from urllib.parse import quote

    from playwright.sync_api import sync_playwright

    found: list[dict] = []
    seen: set[str] = set()
    debug = {"matched": 0, "urls": [], "title": "", "final_url": ""}

    def _collect(payload: dict) -> None:
        for it in _pick_items(payload):
            if it["aweme_id"] not in seen:
                seen.add(it["aweme_id"])
                found.append(it)

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(channel="msedge", headless=headless)
            ctx = browser.new_context(storage_state=str(STATE),
                                      user_agent=("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                                                  "AppleWebKit/537.36 (KHTML, like Gecko) "
                                                  "Chrome/124.0 Safari/537.36"))
            page = ctx.new_page()

            def _on_resp(resp):  # noqa: ANN001
                u = resp.url or ""
                if "/aweme/v1/web/" in u and "search" in u:
                    debug["matched"] += 1
                    if len(debug["urls"]) < 5:
                        debug["urls"].append(u.split("?")[0][-60:])
                    try:
                        _collect(resp.json())
                    except Exception:  # noqa: BLE001
                        pass

            page.on("response", _on_resp)
            page.goto(f"https://www.douyin.com/search/{quote(kw)}?type=video",
                      wait_until="domcontentloaded", timeout=timeout_s * 1000)

            deadline = time.time() + timeout_s
            while time.time() < deadline and len(found) < limit:
                page.wait_for_timeout(1500)
                try:
                    page.mouse.wheel(0, 2400)   # 触发懒加载
                except Exception:  # noqa: BLE001
                    pass

            debug["title"] = (page.title() or "")[:40]
            debug["final_url"] = (page.url or "")[:80]

            # 兜底：从 DOM 里捞链接
            if len(found) < limit:
                html = page.content()
                for aid in dict.fromkeys(re.findall(r"/video/(\d{19})", html)):
                    if aid not in seen:
                        seen.add(aid)
                        found.append({"aweme_id": aid, "title": "", "author": "",
                                      "digg": 0, "url": f"https://www.douyin.com/video/{aid}"})
                    if len(found) >= limit:
                        break

            browser.close()
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"搜索失败：{exc.__class__.__name__}: {str(exc)[:100]}",
                "debug": debug}

    if not found:
        title = debug.get("title", "")
        if "验证码" in title or "验证" in title:
            return {"ok": False, "debug": debug,
                    "error": "抖音搜索被验证码拦截，自动化进不去",
                    "hint": "这是平台风控，不是配置问题。改用：① 粘贴视频链接 ② 导入蝉妈妈榜单表"}
        if debug.get("matched", 0) > 0:
            return {"ok": False, "debug": debug,
                    "error": "搜索接口返回空数据（被风控识别为自动化）",
                    "hint": "接口通了但没给结果。改用：① 粘贴视频链接 ② 导入蝉妈妈榜单表 ③ 用 MediaCrawler"}
        return {"ok": False, "error": "没搜到视频", "debug": debug,
                "hint": "页面没加载出结果，可重新登录后再试，或直接粘贴视频链接"}

    found.sort(key=lambda x: x.get("digg", 0), reverse=True)
    return {"ok": True, "keyword": kw, "count": len(found[:limit]), "items": found[:limit]}
