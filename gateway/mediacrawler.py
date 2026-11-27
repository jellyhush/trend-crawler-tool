"""MediaCrawler 适配层：调用第三方开源爬虫，抓抖音搜索结果。

它装在 third_party/MediaCrawler/，我们只做「调它 + 读它的输出」，不 import 它的代码。

注意：
- MediaCrawler 首次需要扫码登录，登录态它自己存；
- 它的输出目录是它自己的 data/，我们只读不改；
- 版本更新可能改命令行参数，这里做了容错。
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

WORKSPACE = Path(__file__).resolve().parents[1]
BASE = WORKSPACE / "third_party" / "MediaCrawler"
MAIN = BASE / "main.py"
PYLIB = WORKSPACE / ".pylibs"
# 我们自己的一份缓存：MediaCrawler 每次跑会清它自己的 media 目录，这里不会
CACHE = WORKSPACE / "data" / "video_cache"
HIDDEN = WORKSPACE / "data" / "hidden_ids.json"
HISTORY = WORKSPACE / "data" / "history.json"


def _read_json_file(p: Path, default):
    try:
        if p.exists():
            return json.loads(p.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        pass
    return default


def _write_json_file(p: Path, data) -> None:
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass


def hide_all() -> dict:
    """把当前列表里的视频全部标记为隐藏（不删文件）。"""
    ids = [it["id"] for it in list_media(limit=500).get("items", [])]
    old = set(_read_json_file(HIDDEN, []))
    old.update(ids)
    _write_json_file(HIDDEN, sorted(old))
    return {"ok": True, "hidden": len(ids)}


def unhide_all() -> dict:
    _write_json_file(HIDDEN, [])
    return {"ok": True}


def unhide_ids(ids: list[str]) -> int:
    """新抓到的条目从隐藏名单里移除，保证列表里看得见。"""
    if not ids:
        return 0
    hidden = [x for x in _read_json_file(HIDDEN, []) if x not in set(ids)]
    before = len(_read_json_file(HIDDEN, []))
    _write_json_file(HIDDEN, hidden)
    return before - len(hidden)


def add_history(entry: dict) -> None:
    items = _read_json_file(HISTORY, [])
    items.insert(0, entry)
    _write_json_file(HISTORY, items[:100])


def get_history(limit: int = 30) -> dict:
    items = _read_json_file(HISTORY, [])[:limit]
    return {"ok": True, "count": len(items), "items": items}


def clear_history() -> dict:
    _write_json_file(HISTORY, [])
    return {"ok": True}


def _cookie_string() -> str:
    """把网页端扫码保存的登录态拼成 cookie 串，供 --lt cookie 用。"""
    p = WORKSPACE / "gateway" / "store" / "douyin_state.json"
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        pairs = [f"{c['name']}={c['value']}" for c in data.get("cookies", []) if c.get("name")]
        return "; ".join(pairs)
    except Exception:  # noqa: BLE001
        return ""


def _login_args() -> list[str]:
    """有登录态就用 cookie 登录（不弹二维码），没有才扫码。"""
    ck = _cookie_string()
    if ck:
        return ["--lt", "cookie", "--cookies", ck]
    return ["--lt", "qrcode"]


def _cache_path(aid: str) -> Path:
    return CACHE / f"{aid}.mp4"


def _cache_get(aid: str) -> str:
    p = _cache_path(aid)
    return str(p) if p.exists() and p.stat().st_size > 0 else ""


def _cache_put(aid: str, src: Path) -> str:
    try:
        if not aid or not src.exists():
            return ""
        CACHE.mkdir(parents=True, exist_ok=True)
        dst = _cache_path(aid)
        if not dst.exists() or dst.stat().st_size != src.stat().st_size:
            import shutil

            shutil.copy2(src, dst)
        return str(dst)
    except Exception:  # noqa: BLE001
        return ""

# MediaCrawler 用固定的浏览器 profile，同一时间只能跑一个
_RUN_LOCK = threading.Lock()


def available() -> bool:
    return MAIN.exists()


def status() -> dict:
    if not available():
        return {"installed": False, "path": str(BASE),
                "hint": "把 MediaCrawler 解压到 third_party/MediaCrawler"}

    data = BASE / "data"
    jsons = sorted(data.rglob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True) if data.exists() else []
    return {
        "installed": True,
        "path": str(BASE),
        "data_dir": str(data),
        "json_files": len(jsons),
        "latest": jsons[0].name if jsons else "",
    }


def _newest_json(after_ts: float) -> Path | None:
    data = BASE / "data"
    if not data.exists():
        return None
    best = None
    for p in data.rglob("*.json"):
        try:
            if p.stat().st_mtime >= after_ts - 5:
                if best is None or p.stat().st_mtime > best.stat().st_mtime:
                    best = p
        except OSError:
            continue
    return best


def _rows(path: Path) -> list[dict]:
    for enc in ("utf-8-sig", "utf-8", "gbk"):
        try:
            raw = json.loads(path.read_text(encoding=enc))
            break
        except Exception:  # noqa: BLE001
            continue
    else:
        return []

    if isinstance(raw, dict):
        for k in ("data", "items", "list", "aweme_list"):
            if isinstance(raw.get(k), list):
                raw = raw[k]
                break
        else:
            raw = [raw]
    return [x for x in raw if isinstance(x, dict)] if isinstance(raw, list) else []


def _field(row: dict, names: list[str]) -> str:
    for n in names:
        if n in row and row[n] not in (None, ""):
            return str(row[n])
    return ""


def _build_items(rows: list[dict], limit: int) -> list[dict]:
    items: list[dict] = []
    seen: set[str] = set()
    for row in rows:
        aid = _field(row, ["aweme_id", "awemeid", "id"])
        title = _field(row, ["desc", "title", "文案", "content"])
        if not title and not aid:
            continue
        if aid and aid in seen:
            continue
        if aid:
            seen.add(aid)
        url = _field(row, ["aweme_url", "url", "share_url"])
        if not url and aid:
            url = f"https://www.douyin.com/video/{aid}"

        # --get_media 会把视频放在 data/dy/media/<id>/video.mp4
        local = ""
        if aid:
            for cand in (BASE / "data" / "dy" / "media" / aid / "video.mp4",
                         BASE / "data" / "douyin" / "media" / aid / "video.mp4"):
                if cand.exists() and cand.stat().st_size > 0:
                    local = str(cand)
                    break

        items.append({
            "title": title[:80],
            "url": url,
            "local_video": local,
            "digg": _field(row, ["liked_count", "digg_count", "点赞"]),
            "author": _field(row, ["nickname", "author"]),
            "keyword": _field(row, ["source_keyword"]),
        })

    items.sort(key=lambda x: float(x.get("digg") or 0), reverse=True)
    return items


def cached_search(keyword: str, limit: int = 3) -> dict | None:
    """已有抓取结果就直接用，不再开浏览器。"""
    data = BASE / "data" / "douyin" / "json"
    if not data.exists():
        return None
    files = sorted(data.glob("search_contents_*.json"),
                   key=lambda p: p.stat().st_mtime, reverse=True)
    if not files:
        return None

    kw = (keyword or "").strip()
    rows = []
    for f in files:                       # 合并所有历史抓取文件
        for row in _rows(f):
            src = str(row.get("source_keyword") or "")
            desc = str(row.get("desc") or row.get("title") or "")
            if kw and kw not in src and kw not in desc:
                continue
            rows.append(row)

    items = _build_items(rows, limit)[:limit]
    if not items:
        return None
    return {"ok": True, "keyword": kw, "count": len(items), "items": items,
            "cached": True, "file": files[0].name}


def fetch_video(target: str, timeout: int = 420) -> dict:
    """用 MediaCrawler 的 detail 模式下载指定视频（单条）。

    target 可以是 19 位 ID、视频 URL 或短链。
    做法：从 .bak 备份读原始配置 → 改写 ID 列表 → 跑 → 还原。
    """
    if not available():
        return {"ok": False, "error": "MediaCrawler 还没装"}

    entry = (target or "").strip()
    if not entry:
        return {"ok": False, "error": "没有给链接或 ID"}
    if re.fullmatch(r"\d{19}", entry):
        entry = f"https://www.douyin.com/video/{entry}"
    elif not entry.startswith("http"):
        return {"ok": False, "error": "既不是链接也不是 19 位 ID"}

    cfg = BASE / "config" / "dy_config.py"
    bak = BASE / "config" / "dy_config.py.bak"

    # 备份不存在就从当前文件生成（只在文件是原始状态时才正确）
    if not bak.exists():
        if not cfg.exists():
            return {"ok": False, "error": "找不到 dy_config.py"}
        bak.write_text(cfg.read_text(encoding="utf-8", errors="replace"), encoding="utf-8")

    original = bak.read_text(encoding="utf-8", errors="replace")
    patched, n = re.subn(
        r"DY_SPECIFIED_ID_LIST\s*=\s*\[.*?\]",
        'DY_SPECIFIED_ID_LIST = [\n    "%s",\n]' % entry,
        original, flags=re.S,
    )
    if n == 0:
        return {"ok": False, "error": "配置里没有 DY_SPECIFIED_ID_LIST"}

    env = dict(os.environ)
    env["PYTHONPATH"] = f"{PYLIB};{WORKSPACE}"
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"

    cmd = [sys.executable, "main.py",
           "--platform", "dy", "--type", "detail",
           "--save_data_option", "json", "--get_media", "true",
           "--max_comments_count_singlenotes", "0"] + _login_args()

    t0 = time.time()
    last_tail = ""
    for attempt in range(1, 4):
        try:
            with _RUN_LOCK:
                cfg.write_text(patched, encoding="utf-8")
                proc = subprocess.run(cmd, cwd=str(BASE), capture_output=True, text=True,
                                      encoding="utf-8", errors="replace", timeout=timeout, env=env)
        except subprocess.TimeoutExpired:
            return {"ok": False, "error": f"下载超时（>{timeout}s）"}
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": f"启动失败：{exc.__class__.__name__}: {exc}"}
        finally:
            try:
                cfg.write_text(original, encoding="utf-8")
            except Exception:  # noqa: BLE001
                pass

        # 找这次运行产生的视频
        fresh = []
        for media_root in (BASE / "data" / "dy" / "media", BASE / "data" / "douyin" / "media"):
            if not media_root.exists():
                continue
            for p in media_root.rglob("video.mp4"):
                try:
                    if p.stat().st_mtime >= t0 - 30 and p.stat().st_size > 0:
                        fresh.append(p)
                except OSError:
                    continue

        if fresh:
            newest = max(fresh, key=lambda p: p.stat().st_mtime)
            return {"ok": True, "video": str(newest), "aweme_id": newest.parent.name,
                    "elapsed_s": int(time.time() - t0),
                    "size_mb": round(newest.stat().st_size / 1024 / 1024, 1)}

        # 文件之前就下过了：从日志里拿到解析出的 ID，直接用现成的
        text_out = (proc.stdout or "") + (proc.stderr or "")
        ids = re.findall(r"(?:Parsed aweme ID|Short link resolved to aweme ID):\s*(\d{19})", text_out)
        for aid in ids:
            for media_root in (BASE / "data" / "dy" / "media", BASE / "data" / "douyin" / "media"):
                cand = media_root / aid / "video.mp4"
                if cand.exists() and cand.stat().st_size > 0:
                    return {"ok": True, "video": str(cand), "aweme_id": aid,
                            "cached": True, "elapsed_s": int(time.time() - t0),
                            "size_mb": round(cand.stat().st_size / 1024 / 1024, 1)}

        last_tail = text_out[-300:]
        # 浏览器 profile 被占用：等几秒重试
        if "has been closed" in last_tail or "TargetClosed" in last_tail:
            time.sleep(5)
            t0 = time.time()
            continue
        break

    return {"ok": False, "error": "没拿到视频文件", "output": last_tail}


def _id_from(text: str) -> str:
    s = text or ""
    # 优先从 /video/<id> 或 /share/video/<id> 里取
    m = re.search(r"/(?:share/)?video/(\d{19})", s)
    if m:
        return m.group(1)
    # 其次：独立的 19 位数字（第一位不能是 0，排除时间戳之类的误匹配）
    m = re.search(r"(?<!\d)([1-9]\d{18})(?!\d)", s)
    if m:
        return m.group(1)

    # 短链：先自己跟随跳转，再退回用 douyin 模块的解析器
    if "v.douyin.com" in s:
        try:
            import httpx

            url = s if s.startswith("http") else "https://" + s
            with httpx.Client(follow_redirects=True, timeout=10.0,
                              headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}) as c:
                resp = c.get(url)
            target = str(resp.url) + "\n" + (resp.text or "")
            m = re.search(r"/(?:share/)?video/(\d{19})", target) or \
                re.search(r"(?<!\d)([1-9]\d{18})(?!\d)", target)
            if m:
                return m.group(1)
        except Exception:  # noqa: BLE001
            pass

        try:
            from . import douyin

            r = douyin.parse_link(s)
            if r.get("ok"):
                return r["data"]["aweme_id"]
        except Exception:  # noqa: BLE001
            pass
    return ""


def list_media(limit: int = 60, only_downloaded: bool = False) -> dict:
    """列出抓到的视频：有本地文件的 + 只有元数据的（拆解时再下载）。"""
    if not available():
        return {"ok": False, "error": "MediaCrawler 还没装", "items": []}

    meta: dict[str, dict] = {}
    for jf in sorted((BASE / "data" / "douyin" / "json").glob("*.json"),
                     key=lambda p: p.stat().st_mtime, reverse=True):
        for row in _rows(jf):
            aid = _field(row, ["aweme_id", "awemeid", "id"])
            if not aid or aid in meta:
                continue
            meta[aid] = {
                "title": _field(row, ["desc", "title", "文案"])[:70],
                "digg": _field(row, ["liked_count", "digg_count"]),
                "author": _field(row, ["nickname", "author"])[:20],
                "comment": _field(row, ["comment_count"]),
                "share": _field(row, ["share_count"]),
                "collect": _field(row, ["collected_count"]),
                "keyword": _field(row, ["source_keyword"]),
                "url": _field(row, ["aweme_url", "url"]) or f"https://www.douyin.com/video/{aid}",
            }

    items = []
    # 只下过视频、没留在 json 里的，也让它出现在列表里
    try:
        for p in CACHE.glob("*.mp4"):
            aid = p.stem
            if aid not in meta and p.stat().st_size > 0:
                meta[aid] = {"title": f"已下载视频 {aid}", "digg": 0, "author": "",
                             "url": f"https://www.douyin.com/video/{aid}"}
    except Exception:  # noqa: BLE001
        pass

    for aid, m in meta.items():
        local = _cache_get(aid)
        if not local:
            for cand in (BASE / "data" / "dy" / "media" / aid / "video.mp4",
                         BASE / "data" / "douyin" / "media" / aid / "video.mp4"):
                if cand.exists() and cand.stat().st_size > 0:
                    local = str(cand)
                    break
        if only_downloaded and not local:
            continue
        items.append({
            "id": aid,
            "title": m.get("title") or aid,
            "digg": int(float(m.get("digg") or 0)),
            "author": m.get("author", ""),
            "comment": int(float(m.get("comment") or 0)),
            "collect": int(float(m.get("collect") or 0)),
            "share": int(float(m.get("share") or 0)),
            "keyword": m.get("keyword", ""),
            "url": m.get("url", ""),
            "path": local,
            "has_video": bool(local),
            "size_mb": round(Path(local).stat().st_size / 1024 / 1024, 1) if local else 0,
        })

    # 已下载的排前面（拆解更快），再按点赞
    items.sort(key=lambda x: (1 if x["has_video"] else 0, x["digg"]), reverse=True)
    hidden = set(_read_json_file(HIDDEN, []))
    seen, uniq = set(), []
    for it in items:
        if it["id"] in seen or it["id"] in hidden:
            continue
        seen.add(it["id"])
        uniq.append(it)

    return {"ok": True, "count": len(uniq[:limit]), "items": uniq[:limit],
            "hidden_total": len(hidden)}


def run_search(keyword: str, limit: int = 10, timeout: int = 150,
               media: bool = False, fresh: bool = False) -> dict:
    """跑一次 MediaCrawler 搜索，读它落盘的 json。

    media=False（默认）：只抓元数据（标题/点赞/链接），不下载视频。
    拆解时再按需下载那一条，速度快很多。
    """
    if not available():
        return {"ok": False, "error": "MediaCrawler 还没装",
                "hint": "把仓库解压到 third_party/MediaCrawler"}

    kw = (keyword or "").strip()
    if not kw:
        return {"ok": False, "error": "关键词为空"}

    if not fresh:
        hit = cached_search(kw, limit)
        if hit:
            return hit

    env = dict(os.environ)
    env["PYTHONPATH"] = f"{PYLIB};{WORKSPACE}"
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"

    cmd = [sys.executable, "main.py",
           "--platform", "dy", "--type", "search",
           "--keywords", kw, "--save_data_option", "json",
           "--crawler_max_notes_count", str(max(1, int(limit or 3))),
           "--max_comments_count_singlenotes", "0"] + _login_args()
    if media:
        cmd += ["--get_media", "true"]

    started = time.time()
    out = ""
    jf = None
    LOG = WORKSPACE / "gateway" / "store" / "crawl_last.log"
    LOG.parent.mkdir(parents=True, exist_ok=True)

    # 先用 cookie 登录；失败就用浏览器里已保存的登录态再试一次
    attempts: list[list[str]] = [_login_args()]
    if attempts[0][1] != "qrcode":
        attempts.append(["--lt", "qrcode"])

    for idx, login in enumerate(attempts):
        this_cmd = cmd + login
        if media and "--get_media" not in this_cmd:
            this_cmd += ["--get_media", "true"]
        try:
            with LOG.open("a", encoding="utf-8", errors="replace") as fh:
                fh.write(f"\n===== 第 {idx + 1} 次尝试 {time.strftime('%H:%M:%S')} "
                         f"({'cookie' if login[1] == 'cookie' else 'qrcode'}) =====\n")
                fh.flush()
                proc = subprocess.run(this_cmd, cwd=str(BASE), stdout=fh,
                                      stderr=subprocess.STDOUT,
                                      timeout=timeout, env=env)
        except subprocess.TimeoutExpired:
            out = f"第 {idx + 1} 次尝试超时（{timeout}s）"
            continue
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": f"启动失败：{exc.__class__.__name__}: {exc}"}

        try:
            out = LOG.read_text(encoding="utf-8", errors="replace")[-800:]
        except Exception:  # noqa: BLE001
            out = ""
        jf = _newest_json(started)
        if jf:
            break

    if not jf:
        return {"ok": False, "error": "没产出 json（两种登录方式都失败了）",
                "output": out,
                "hint": "点页面右上角「抖音登录」重新扫码，然后再试"}

    items: list[dict] = []
    for row in _rows(jf):
        # 同一个 json 会累积多次搜索：关键词必须真的出现在来源或标题里
        src = str(row.get("source_keyword") or "")
        desc = str(row.get("desc") or row.get("title") or "")
        if kw not in src and kw not in desc:
            continue
        aid = _field(row, ["aweme_id", "awemeid", "id"])
        title = _field(row, ["desc", "title", "文案", "content"])
        if not title and not aid:
            continue
        url = _field(row, ["aweme_url", "url", "share_url"])
        if not url and aid:
            url = f"https://www.douyin.com/video/{aid}"

        # --get_media 会把视频放在 data/dy/media/<id>/video.mp4
        local = ""
        if aid:
            for cand in (BASE / "data" / "dy" / "media" / aid / "video.mp4",
                         BASE / "data" / "douyin" / "media" / aid / "video.mp4"):
                if cand.exists() and cand.stat().st_size > 0:
                    local = str(cand)
                    break

        items.append({
            "title": title[:80],
            "url": url,
            "local_video": local,
            "digg": _field(row, ["liked_count", "digg_count", "点赞"]),
            "author": _field(row, ["nickname", "author"]),
            "source": jf.name,
        })

    items.sort(key=lambda x: float(x.get("digg") or 0), reverse=True)
    items = items[: max(1, int(limit or 10))]
    unhide_ids([x["aweme_id"] for x in items if x.get("aweme_id")])

    return {"ok": True, "keyword": kw, "count": len(items), "items": items,
            "file": jf.name, "elapsed_s": int(time.time() - started)}
