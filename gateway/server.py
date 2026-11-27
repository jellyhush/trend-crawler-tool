"""统一网关服务：一个界面挂载所有模块。

启动：
    python run_all.py
    → http://127.0.0.1:8787
"""

from __future__ import annotations

import json
import sys
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from . import agent, artifacts, settings
from . import douyin
from .multipart import boundary_of, parse
from .registry import get_module, load_handler, load_modules, public_view, set_filter

HERE = Path(__file__).resolve().parent
JOBS = HERE / "store" / "jobs"
MAX_UPLOAD = 300 * 1024 * 1024
PORT = 8787


class _Server(ThreadingHTTPServer):
    # Windows 下 SO_REUSEADDR 会让多个进程绑同一端口，请求被分给旧实例，
    # 表现为「改了代码却不生效」。必须关掉。
    allow_reuse_address = False


class Handler(BaseHTTPRequestHandler):
    server_version = "ModuleGateway/1.0"

    # ---------- 兜底：任何异常都返回 JSON，不让连接断开 ----------
    def _safe_err(self, exc: Exception):
        try:
            self._json({"ok": False,
                        "error": "服务端异常：" + exc.__class__.__name__,
                        "detail": str(exc)[:200]}, 500)
        except Exception:  # noqa: BLE001
            pass

    def do_GET(self):
        try:
            self._do_GET()
        except Exception as exc:  # noqa: BLE001
            self._safe_err(exc)

    def do_POST(self):
        try:
            self._do_POST()
        except Exception as exc:  # noqa: BLE001
            self._safe_err(exc)

    def log_message(self, fmt, *args):
        pass

    # ---------- 基础 ----------
    def _send(self, code: int, body: bytes, ctype="application/json; charset=utf-8"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code: int = 200):
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"))

    # ---------- GET ----------
    def _do_GET(self):
        path = urlparse(self.path).path

        if path in ("/", "/index.html"):
            page = (HERE / "shell.html").read_bytes()
            self._send(200, page, "text/html; charset=utf-8")
            return

        if path == "/api/health":
            self._json({"ok": True, "service": "gateway", "modules": len(load_modules())})
            return

        if path == "/api/modules":
            self._json({"ok": True, "modules": [public_view(m) for m in load_modules()]})
            return

        if path.startswith("/api/modules/"):
            mid = path[len("/api/modules/"):].strip("/")
            m = get_module(mid)
            if not m:
                self._json({"ok": False, "error": "模块不存在"}, 404)
            else:
                self._json({"ok": True, "module": public_view(m)})
            return

        if path == "/api/media/list":
            from . import mediacrawler

            self._json(mediacrawler.list_media())
            return

        if path == "/api/history":
            from . import mediacrawler

            self._json(mediacrawler.get_history())
            return

        if path == "/api/douyin/status":
            self._json({"ok": True, "status": douyin.status()})
            return

        if path == "/api/settings":
            self._json({"ok": True, "settings": settings.public()})
            return

        if path == "/api/artifacts":
            self._json({"ok": True, "artifacts": artifacts.list_all()})
            return

        if path.startswith("/api/artifacts/"):
            aid = path[len("/api/artifacts/"):].strip("/")
            a = artifacts.get(aid)
            if not a:
                self._json({"ok": False, "error": "产物不存在"}, 404)
            else:
                self._json({"ok": True, "artifact": a})
            return

        self._json({"ok": False, "error": "not found"}, 404)

    # ---------- POST ----------
    def _do_POST(self):
        path = urlparse(self.path).path

        # ---------- 抖音登录 / 搜索 ----------
        if path in ("/api/douyin/login", "/api/douyin/search"):
            length = int(self.headers.get("Content-Length", "0"))
            try:
                body = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}
            except Exception:
                body = {}

            if path == "/api/douyin/login":
                self._json(douyin.login(int(body.get("timeout_s", 180) or 180)))
                return

            r = douyin.search(body.get("keyword", ""),
                              int(body.get("limit", 10) or 10),
                              headless=bool(body.get("headless", True)))
            self._json(r)
            return

        # ---------- 列表管理：清除 / 恢复 / 清历史 ----------
        if path in ("/api/media/clear", "/api/media/unhide", "/api/history/clear"):
            from . import mediacrawler

            if path == "/api/media/clear":
                self._json(mediacrawler.hide_all())
            elif path == "/api/media/unhide":
                self._json(mediacrawler.unhide_all())
            else:
                self._json(mediacrawler.clear_history())
            return

        # ---------- 用我的模块拆解已抓取的视频 ----------
        if path == "/api/media/analyze":
            length = int(self.headers.get("Content-Length", "0"))
            try:
                body = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}
            except Exception:
                body = {}

            video_path = (body.get("path") or "").strip()
            if not video_path:
                vid = (body.get("id") or "").strip()
                from . import mediacrawler

                for it in mediacrawler.list_media(limit=500).get("items", []):
                    if it["id"] == vid:
                        video_path = it.get("path") or ""
                        break

            # 没下载过：先按需下载这一条
            if (not video_path or not Path(video_path).exists()) and (body.get("id") or "").strip():
                from . import mediacrawler

                got = mediacrawler.fetch_video((body.get("id") or "").strip())
                if not got.get("ok"):
                    self._json({"ok": False,
                                "error": f"下载失败：{got.get('error', '')[:60]}"}, 200)
                    return
                video_path = got["video"]

            if not video_path or not Path(video_path).exists():
                self._json({"ok": False, "error": "找不到视频文件"}, 200)
                return

            t0 = time.time()
            try:
                from modules.module_1_video_deconstruct.api import video_deconstruct
                from modules.module_1_video_deconstruct.web.render_html import render_html

                resp = video_deconstruct({
                    "video_path": video_path,
                    "frame_interval": body.get("frame_interval", 3),
                    "enable_vision": True,
                    "enable_ocr": bool(body.get("ocr", False)),
                })
            except Exception as exc:  # noqa: BLE001
                self._json({"ok": False, "error": f"{exc.__class__.__name__}: {exc}"}, 500)
                return

            if not resp.get("ok"):
                self._json({"ok": False, "error": (resp.get("error") or {}).get("msg", "拆解失败")}, 200)
                return

            d = resp["data"]
            try:
                from . import mediacrawler as _mc

                _mc.add_history({
                    "id": Path(video_path).parent.name,
                    "file": d["video"].get("file"),
                    "duration": d["video"].get("duration"),
                    "frames": len(d["shots"]),
                    "score": d["structure"]["score"]["total"],
                    "grade": d["structure"]["score"]["grade"],
                    "template": d["structure"]["template_name"],
                    "at": time.strftime("%Y-%m-%d %H:%M:%S"),
                })
            except Exception:  # noqa: BLE001
                pass

            self._json({
                "ok": True,
                "html": render_html(d),
                "markdown": resp.get("markdown", ""),
                "brief": {
                    "file": d["video"].get("file"),
                    "duration": d["video"].get("duration"),
                    "frames": len(d["shots"]),
                    "score": d["structure"]["score"]["total"],
                    "grade": d["structure"]["score"]["grade"],
                    "template": d["structure"]["template_name"],
                },
                "elapsed_ms": int((time.time() - t0) * 1000),
            })
            return

        # ---------- 导入榜单文件 ----------
        if path == "/api/import":
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0:
                self._json({"ok": False, "error": "空请求"}, 400)
                return
            boundary = boundary_of(self.headers.get("Content-Type", ""))
            if not boundary:
                self._json({"ok": False, "error": "需要 multipart/form-data"}, 400)
                return

            fields = parse(self.rfile.read(length), boundary)
            item = fields.get("file")
            if not item or not item[1]:
                self._json({"ok": False, "error": "没有收到文件"}, 400)
                return

            name, data = item
            if Path(name).suffix.lower() not in {".csv", ".xlsx", ".xls", ".json"}:
                self._json({"ok": False, "error": "只支持 .csv / .xlsx / .xls / .json"}, 400)
                return

            from . import localdata

            localdata.DATA_DIR.mkdir(parents=True, exist_ok=True)
            dst = localdata.DATA_DIR / Path(name).name
            dst.write_bytes(data)
            self._json({"ok": True, "saved": dst.name, "status": localdata.status()})
            return

        # ---------- 智能助手 ----------
        if path == "/api/agent/chat":
            length = int(self.headers.get("Content-Length", "0"))
            try:
                body = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}
            except Exception:
                self._json({"ok": False, "error": "请求体不是合法 JSON"}, 400)
                return

            text = (body.get("message") or "").strip()
            if not text:
                self._json({"ok": False, "error": "说点什么吧"}, 400)
                return

            self._json(agent.chat(text, body.get("history")))
            return

        # ---------- 模型配置 ----------
        if path in ("/api/settings", "/api/settings/test"):
            length = int(self.headers.get("Content-Length", "0"))
            try:
                body = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}
            except Exception:
                self._json({"ok": False, "error": "请求体不是合法 JSON"}, 400)
                return

            if path == "/api/settings":
                s = settings.save(body.get("base_url", ""), body.get("api_key", ""), body.get("model", ""))
                self._json({"ok": True, "settings": s})
                return

            r = settings.test(body.get("base_url", ""), body.get("api_key", ""), body.get("model", ""))
            self._json({"ok": True, "result": r})
            return

        if not path.startswith("/api/modules/") or not path.endswith("/run"):
            self._json({"ok": False, "error": "not found"}, 404)
            return

        module_id = path[len("/api/modules/"):-len("/run")].strip("/")
        manifest = get_module(module_id)
        if not manifest:
            self._json({"ok": False, "error": "模块不存在"}, 404)
            return
        if manifest.get("status") != "ready":
            self._json({"ok": False, "error": "该模块还没接入"}, 200)
            return

        handler = load_handler(manifest)
        if not handler:
            self._json({"ok": False, "error": "模块处理器缺失（检查 manifest 的 handler 字段）"}, 500)
            return

        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0:
            self._json({"ok": False, "error": "空请求"}, 400)
            return
        if length > MAX_UPLOAD:
            self._json({"ok": False, "error": "文件超过 300MB"}, 413)
            return

        body = self.rfile.read(length)
        payload: dict = {}
        files: dict[str, tuple[str, bytes]] = {}

        ctype = self.headers.get("Content-Type", "")
        if "multipart/form-data" in ctype:
            boundary = boundary_of(ctype)
            if not boundary:
                self._json({"ok": False, "error": "multipart 缺少 boundary"}, 400)
                return
            for k, (fn, data) in parse(body, boundary).items():
                if fn:
                    files[k] = (fn, data)
                else:
                    payload[k] = data.decode("utf-8", "replace")
        else:
            try:
                payload = json.loads(body.decode("utf-8"))
            except Exception:
                self._json({"ok": False, "error": "请求体不是合法 JSON"}, 400)
                return

        # 把已有产物挂上去，模块可以按 key 取用
        payload["_artifacts"] = artifacts.latest_map()

        work = JOBS / uuid.uuid4().hex[:10]
        work.mkdir(parents=True, exist_ok=True)

        t0 = time.time()
        try:
            result = handler(payload, files, work)
        except Exception as exc:  # noqa: BLE001
            self._json({"ok": False, "error": f"{exc.__class__.__name__}: {exc}"}, 500)
            return

        if not result:
            self._json({"ok": False, "error": "模块没有返回结果"}, 500)
            return

        if not result.get("ok", True):
            self._json({"ok": False, "error": result.get("error", "执行失败")}, 200)
            return

        # 保存产出
        saved = []
        for key, data in (result.get("artifacts") or {}).items():
            decl = next((p for p in manifest.get("produces", []) if p.get("key") == key), {})
            meta = artifacts.save(key, data, module_id, decl.get("name", key))
            saved.append({"key": key, "id": meta["id"], "name": meta["name"]})

        # 记录拆解历史
        try:
            from . import mediacrawler as _mc

            d = result.get("data") or {}
            if d.get("structure"):
                v = d.get("video") or {}
                _mc.add_history({
                    "id": v.get("job_id", ""),
                    "file": v.get("file", ""),
                    "duration": v.get("duration"),
                    "frames": len(d.get("shots") or []),
                    "score": d["structure"]["score"]["total"],
                    "grade": d["structure"]["score"]["grade"],
                    "template": d["structure"]["template_name"],
                    "at": time.strftime("%Y-%m-%d %H:%M:%S"),
                })
        except Exception:  # noqa: BLE001
            pass

        self._json({
            "ok": True,
            "html": result.get("html", ""),
            "markdown": result.get("markdown", ""),
            "data": result.get("data"),
            "artifacts": saved,
            "elapsed_ms": int((time.time() - t0) * 1000),
        })


def _kill_stale(port: int) -> None:
    """启动前把占用该端口的旧实例清掉，避免请求被分给跑着旧代码的进程。"""
    try:
        out = subprocess.run(["netstat", "-ano"], capture_output=True, text=True,
                             encoding="utf-8", errors="replace").stdout or ""
        pids = set()
        for line in out.splitlines():
            if f":{port}" in line and "LISTENING" in line:
                pid = line.split()[-1].strip()
                if pid.isdigit() and pid != "0":
                    pids.add(pid)
        for pid in pids:
            subprocess.run(["taskkill", "/F", "/PID", pid],
                           capture_output=True, text=True)
            time.sleep(0.6)
    except Exception:  # noqa: BLE001
        pass


def main(port: int = PORT, open_browser: bool = False, only: str | None = None):
    """only=None 加载全部模块；传模块 id 则只启动那一个。"""
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except Exception:
            pass

    set_filter(only)

    JOBS.mkdir(parents=True, exist_ok=True)
    _kill_stale(port)
    try:
        httpd = _Server(("127.0.0.1", port), Handler)
    except OSError:
        _kill_stale(port + 1)
        port += 1
        httpd = _Server(("127.0.0.1", port), Handler)

    mods = [m for m in load_modules() if m.get("status") == "ready"]
    title = "爆款结构工作台 · 统一界面"
    if only:
        title = f"单模块模式 · {mods[0]['name'] if mods else only}"

    print("\n  =======================================")
    print(f"   {title}")
    print(f"   http://127.0.0.1:{port}")
    print(f"   已接入模块：{len(mods)} 个")
    print("   关闭窗口 = 停止服务")
    print("  =======================================\n")

    if open_browser:
        import threading
        import webbrowser

        threading.Timer(1.0, lambda: webbrowser.open(f"http://127.0.0.1:{port}")).start()

    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止")


if __name__ == "__main__":
    main()
