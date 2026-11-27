"""模型配置：读写 .env + 连通性测试（全部用标准库，不依赖 openai 包）。"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

WORKSPACE = Path(__file__).resolve().parents[1]
ENV_PATH = WORKSPACE / ".env"

KEYS = ["VLM_BASE_URL", "VLM_MODEL", "VLM_API_KEY"]

_HEADER = """# 多模态模型配置（画面理解用）
# 改完重启工作台即可生效。支持任何 OpenAI 兼容接口：
#   火山方舟  base_url=https://ark.cn-beijing.volces.com/api/v3   model=ep-xxxxxxxx
#   通义千问  base_url=https://dashscope.aliyuncs.com/compatible-mode/v1   model=qwen-vl-max
#   智谱      base_url=https://open.bigmodel.cn/api/paas/v4      model=glm-4v-plus
"""


def _parse(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, _, v = line.partition("=")
        out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def _mask(key: str) -> str:
    if not key:
        return ""
    if len(key) <= 8:
        return "*" * len(key)
    return key[:4] + "*" * (len(key) - 8) + key[-4:]


def load() -> dict[str, str]:
    if not ENV_PATH.exists():
        return {}
    return _parse(ENV_PATH.read_text(encoding="utf-8", errors="replace"))


def public() -> dict:
    cfg = load()
    base = cfg.get("VLM_BASE_URL", "").strip()
    model = cfg.get("VLM_MODEL", "").strip()
    key = cfg.get("VLM_API_KEY", "").strip()
    return {
        "base_url": base,
        "model": model,
        "api_key_masked": _mask(key),
        "has_key": bool(key),
        "configured": bool(base and model and key),
    }


def save(base_url: str, api_key: str, model: str) -> dict:
    """写回 .env，保留其它行和注释。"""
    values = {
        "VLM_BASE_URL": _clean(base_url).rstrip("/"),
        "VLM_MODEL": _clean(model),
        "VLM_API_KEY": _clean(api_key),
    }

    # 留空 = 不修改已保存的 key（避免误清空）
    if not values["VLM_API_KEY"]:
        values["VLM_API_KEY"] = load().get("VLM_API_KEY", "")

    lines: list[str] = []
    if ENV_PATH.exists():
        lines = ENV_PATH.read_text(encoding="utf-8", errors="replace").splitlines()

    seen = set()
    out: list[str] = []
    for raw in lines:
        stripped = raw.strip()
        key = stripped.split("=", 1)[0].strip() if "=" in stripped and not stripped.startswith("#") else ""
        if key in values:
            seen.add(key)
            if values[key]:
                out.append(f"{key}={values[key]}")
            else:
                out.append(f"{key}=")
        else:
            out.append(raw)

    if not out:
        out = _HEADER.splitlines()

    for k in KEYS:
        if k not in seen:
            out.append(f"{k}={values[k]}")

    ENV_PATH.write_text("\n".join(out) + "\n", encoding="utf-8")

    # 让当前进程立刻生效，不用重启
    for k, v in values.items():
        os.environ[k] = v

    return public()


def _list_models(base_url: str, api_key: str, timeout: float = 10.0) -> list[str]:
    """模型不存在时，尝试列一下这个 key 到底能用哪些模型。"""
    try:
        req = urllib.request.Request(
            base_url.rstrip("/") + "/models",
            headers={"Authorization": f"Bearer {api_key}"},
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", "replace"))
        items = data.get("data") if isinstance(data, dict) else data
        ids = [str(x.get("id", "")) for x in (items or []) if isinstance(x, dict)]
        return [i for i in ids if i][:8]
    except Exception:
        return []


_INVISIBLE = "\u200b\u200c\u200d\ufeff\u00a0\u3000"


def _clean(value: str) -> str:
    """去掉粘贴时常见的不可见字符、首尾空白。"""
    s = (value or "").strip()
    return "".join(ch for ch in s if ch not in _INVISIBLE).strip()


def _illegal(value: str) -> str:
    """返回第一个非法字符（HTTP 头只允许 ASCII，中文/表情/换行都会炸）。"""
    for ch in value:
        if ord(ch) > 126 or ch in "\r\n\t":
            return ch
    return ""


def test(base_url: str, api_key: str, model: str, timeout: float = 20.0) -> dict:
    """发一个最小请求验证通不通。不依赖 openai 包。"""
    base_url = _clean(base_url).rstrip("/")
    model = _clean(model)
    api_key = _clean(api_key)

    if not base_url or not model:
        return {"ok": False, "msg": "base_url 和 model 都要填"}
    if not api_key:
        return {"ok": False, "msg": "api_key 没填"}

    if not base_url.startswith(("http://", "https://")):
        return {"ok": False, "msg": "base_url 必须以 http:// 或 https:// 开头"}

    for label, val in (("base_url", base_url), ("model", model), ("api_key", api_key)):
        bad = _illegal(val)
        if bad:
            return {"ok": False,
                    "msg": f"{label} 里混进了非法字符「{bad}」——中文、表情、换行都不行，"
                           f"请重新粘贴（多半是把报错信息一起复制进来了）"}

    url = base_url + "/chat/completions"
    body = json.dumps({
        "model": model,
        "messages": [{"role": "user", "content": "ping"}],
        "max_tokens": 8,
        "temperature": 0,
    }).encode("utf-8")

    req = urllib.request.Request(url, data=body, method="POST", headers={
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}",
    })

    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", "replace")
        ms = int((time.time() - t0) * 1000)
        try:
            data = json.loads(raw)
            content = (data.get("choices") or [{}])[0].get("message", {}).get("content", "")
        except Exception:
            content = raw[:80]
        return {"ok": True, "latency_ms": ms, "msg": f"连通，返回：{str(content)[:40] or '(空)'}"}

    except urllib.error.HTTPError as exc:
        ms = int((time.time() - t0) * 1000)
        detail = ""
        try:
            detail = exc.read().decode("utf-8", "replace")[:400]
        except Exception:
            pass

        hint = {
            401: "api_key 不对或没权限",
            403: "该 key 没有这个模型的权限",
            429: "额度用完或请求太频繁",
        }.get(exc.code, "")

        if exc.code == 404:
            low = detail.lower()
            if "model" in low and ("not exist" in low or "not found" in low or "model_not_found" in low):
                hint = ("model 这个字段在服务端不存在。"
                        "火山方舟要填「推理接入点」的 ep- 开头 ID，不是模型名；"
                        "通义千问要填 qwen-vl-max / qwen-vl-plus")
                models = _list_models(base_url, api_key)
                if models:
                    hint += "。这个 key 下可用的模型：" + "、".join(models)
            else:
                hint = "路径不对：base_url 多半写错了（末尾不要带 /chat/completions）"

        return {"ok": False, "latency_ms": ms,
                "msg": f"HTTP {exc.code} {hint}｜{detail[:200]}".strip()}

    except urllib.error.URLError as exc:
        return {"ok": False, "msg": f"连不上：{exc.reason}（检查 base_url 和网络）"}

    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "msg": f"{exc.__class__.__name__}: {exc}"}
