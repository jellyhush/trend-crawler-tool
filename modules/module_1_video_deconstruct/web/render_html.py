"""把拆解结果渲染成 HTML 片段（服务端渲染，前端直接注入）。"""

from __future__ import annotations

import base64
import html
import io
from pathlib import Path

TYPE_COLOR = {
    "hook": "#fe2c55", "pain": "#ff8a3d", "sellpoint": "#2f6bff",
    "proof": "#0aa06e", "offer": "#8b5cf6", "cta": "#161823",
}


def _thumb_b64(path: str, max_w: int = 220) -> str:
    """把帧图转成 base64 缩略图，直接内嵌 HTML，不依赖静态文件服务。"""
    try:
        p = Path(path)
        if not p.exists():
            return ""
        from PIL import Image

        im = Image.open(p).convert("RGB")
        if im.width > max_w:
            h = max(1, int(im.height * max_w / im.width))
            im = im.resize((max_w, h))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=68)
        return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
    except Exception:  # noqa: BLE001
        return ""


def _e(text) -> str:
    return html.escape(str(text or ""))


def _pct(v: float, total: float) -> float:
    return round(max(0.0, min(1.0, v / total)) * 100, 2) if total else 0


def render_html(data: dict) -> str:
    v = data.get("video", {})
    segs = data.get("segments", [])
    st = data.get("structure", {})
    sc = st.get("score", {})
    rh = st.get("rhythm", {})
    diag = data.get("diagnostics", {})
    dur = v.get("duration", 1) or 1
    low = st.get("confidence") == "low"

    out: list[str] = []
    out.append('<div class="rp">')

    # ---- 顶部指标 ----
    out.append('<div class="rp-stats">')
    for label, value in [
        ("时长", v.get("duration_text", "—")),
        ("镜头数", rh.get("shots", 0)),
        ("节奏", rh.get("level", "—")),
        ("结构分", f"{sc.get('total', 0)}"),
    ]:
        out.append(f'<div class="rp-stat"><div class="k">{label}</div><div class="v">{_e(value)}</div></div>')
    out.append("</div>")

    if low:
        out.append('<div class="rp-warn">⚠️ 低置信度：未获取到台词与画面文字，结构为按比例推断，只能参考。'
                   '建议上传 .srt 字幕，或配置多模态模型后重跑。</div>')

    out.append(f'<div class="rp-template">结构模板：<b>{_e(st.get("template_name", "—"))}</b></div>')

    # ---- 时间轴 ----
    out.append('<div class="rp-sec">结构时间轴</div>')
    out.append('<div class="rp-timeline">')
    for s in segs:
        w = _pct(s["duration"], dur)
        color = TYPE_COLOR.get(s["type"], "#999")
        out.append(
            f'<div class="rp-tl-seg" style="width:{w}%;background:{color}" '
            f'title="{_e(s["type_cn"])} {_e(s["start_text"])}-{_e(s["end_text"])}">'
            f'<span>{_e(s["type_cn"])}</span></div>'
        )
    out.append("</div>")

    # ---- 逐帧截图（抽帧原图） ----
    shots = data.get("shots", [])
    if shots:
        out.append('<div class="rp-sec">逐帧截图（按抽帧间隔，每张都标了时间）</div>')
        out.append('<div class="rp-frames">')
        for shot in shots:
            img = _thumb_b64(shot.get("keyframe") or "")
            if img:
                cell = f'<img src="{img}" alt="frame">'
            else:
                cell = '<div class="rp-frame-empty">无帧</div>'
            out.append(
                f'<div class="rp-frame"><div class="t">{_e(shot["start_text"])}</div>{cell}</div>'
            )
        out.append("</div>")

    # ---- 分镜表 ----
    out.append('<div class="rp-sec">分镜表（可直接转拍摄脚本）</div>')
    owner: dict[int, dict] = {}
    for shot in data.get("shots", []):
        best, best_ov = None, 0.0
        for s in segs:
            ov = min(shot["end"], s["end"]) - max(shot["start"], s["start"])
            if ov > best_ov:
                best, best_ov = s, ov
        if best:
            owner[shot["idx"]] = best

    first_of: dict[int, int] = {}
    for sid, seg in owner.items():
        if seg["id"] not in first_of or sid < first_of[seg["id"]]:
            first_of[seg["id"]] = sid

    out.append('<table class="rp-table"><thead><tr><th>时间</th><th>画面</th><th>台词</th><th>结构</th></tr></thead><tbody>')
    for shot in data.get("shots", []):
        seg = owner.get(shot["idx"], {})
        color = TYPE_COLOR.get(seg.get("type", ""), "#999")
        tag = f'<span class="rp-pill" style="background:{color}">{_e(seg.get("type_cn", ""))}</span>'
        text = _e(seg.get("text", "")) if first_of.get(seg.get("id")) == shot["idx"] else "⋯"
        out.append(
            f'<tr><td class="mono">{_e(shot["start_text"])}–{_e(shot["end_text"])}</td>'
            f'<td class="dim">关键帧 {shot["idx"]:02d}</td><td>{text}</td><td>{tag}</td></tr>'
        )
    out.append("</tbody></table>")

    # ---- 评分 ----
    out.append('<div class="rp-sec">结构评分</div>')
    out.append(f'<div class="rp-score"><b>{sc.get("total", 0)}</b><span>/100 · {_e(sc.get("grade", ""))}</span></div>')
    out.append('<table class="rp-table"><thead><tr><th>维度</th><th>得分</th><th>判定依据</th></tr></thead><tbody>')
    for b in sc.get("breakdown", []):
        ok = b["got"] >= b["full"]
        cls = "ok" if ok else ("mid" if b["got"] > 0 else "bad")
        out.append(
            f'<tr><td>{_e(b["item"])}</td><td class="{cls}">{b["got"]}/{b["full"]}</td>'
            f'<td class="dim">{_e(b["reason"])}</td></tr>'
        )
    out.append("</tbody></table>")

    # ---- 为什么爆 ----
    out.append('<div class="rp-sec">为什么爆（基于结构证据）</div>')
    out.append('<ul class="rp-list">')
    for r in st.get("why_viral", []):
        out.append(f"<li>{_e(r)}</li>")
    out.append("</ul>")

    # ---- 可复用 ----
    out.append('<div class="rp-sec">可复用的拍摄脚本</div>')
    out.append('<table class="rp-table"><thead><tr><th>段</th><th>时长</th><th>原片做法</th><th>你可以怎么套</th></tr></thead><tbody>')
    for item in st.get("reusable", []):
        out.append(
            f'<tr><td><b>{_e(item["段"])}</b></td><td class="mono">{_e(item["时长"])}</td>'
            f'<td class="dim">{_e(item["原片做法"])}</td><td>{_e(item["你可以怎么套"])}</td></tr>'
        )
    out.append("</tbody></table>")

    warnings = diag.get("warnings") or []
    if warnings:
        out.append('<div class="rp-sec">降级说明</div><ul class="rp-list dim">')
        for w in warnings:
            out.append(f"<li>{_e(w)}</li>")
        out.append("</ul>")

    out.append(f'<div class="rp-foot">拆解方法：{_e(diag.get("method", "—"))}｜'
               '仅做结构分析，不存储、不分发原始视频</div>')
    out.append("</div>")
    return "".join(out)
