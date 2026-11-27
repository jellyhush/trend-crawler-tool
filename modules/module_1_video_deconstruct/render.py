"""Markdown 渲染：给前端直接渲染用（团队规范里的「输出 Markdown」）。"""

from __future__ import annotations


def _cell(text: str, limit: int = 48) -> str:
    t = (text or "").replace("\n", " ").replace("|", "/").strip()
    return (t[:limit] + "…") if len(t) > limit else (t or "—")


def render(result: dict) -> str:
    v = result.get("video", {})
    segs = result.get("segments", [])
    st = result.get("structure", {})
    sc = st.get("score", {})
    rhythm = st.get("rhythm", {})

    lines: list[str] = []
    lines.append("# 视频结构拆解报告")
    lines.append("")
    lines.append(f"**文件**：{v.get('file', '—')}　**时长**：{v.get('duration_text', '—')}"
                 f"　**分辨率**：{v.get('width', 0)}×{v.get('height', 0)}"
                 f"　**镜头数**：{rhythm.get('shots', 0)}")
    lines.append("")

    if st.get("confidence") == "low":
        lines.append("> ⚠️ **低置信度**：未获取到台词与画面文字，本结构为按比例推断，只能参考，不能当结论。"
                     "建议传入 `subtitle_path` 字幕，或配置多模态模型后重跑。")
        lines.append("")

    # ---- 结构时间轴 ----
    lines.append("## 一、结构时间轴")
    lines.append("")
    lines.append("| 段 | 类型 | 时间 | 时长 | 台词/内容 |")
    lines.append("| --- | --- | --- | --- | --- |")
    for s in segs:
        lines.append(f"| {s['id']} | **{s['type_cn']}** | {s['start_text']}–{s['end_text']} "
                     f"| {s['duration']:.1f}s | {_cell(s.get('text', ''), 40)} |")
    lines.append("")

    # ---- 分镜表 ----
    lines.append("## 二、分镜表（可直接转拍摄脚本）")
    lines.append("")
    shots = result.get("shots", [])
    caps = {c.get("shot_idx"): c for c in result.get("captions", [])}

    low_conf = st.get("confidence") == "low"
    if low_conf:
        # 结构是推断出来的，再按镜头套结构标签会误导，只给原始分镜
        lines.append("| 时间 | 关键帧 | 画面/文字 |")
        lines.append("| --- | --- | --- |")
        for shot in shots:
            cap = caps.get(shot["idx"])
            scene = " ".join(x for x in (cap.get("scene", ""), cap.get("action", "")) if x) if cap else ""
            lines.append(f"| {shot['start_text']}–{shot['end_text']} | {shot['idx']:02d} | {_cell(scene or '—', 30)} |")
        lines.append("")
    else:
        # 每个镜头归属到「重叠最多」的结构段
        shot_owner: dict[int, dict] = {}
        for shot in shots:
            best, best_ov = None, 0.0
            for s in segs:
                ov = min(shot["end"], s["end"]) - max(shot["start"], s["start"])
                if ov > best_ov:
                    best, best_ov = s, ov
            if best:
                shot_owner[shot["idx"]] = best

        first_shot_of_seg = {}
        for sid, seg in shot_owner.items():
            cur = first_shot_of_seg.get(seg["id"])
            if cur is None or sid < cur:
                first_shot_of_seg[seg["id"]] = sid

        lines.append("| 时间 | 画面 | 台词 | 功能标签 |")
        lines.append("| --- | --- | --- | --- |")
        for shot in shots:
            seg = shot_owner.get(shot["idx"], {})
            tag = seg.get("type_cn", "")
            if seg.get("tags"):
                tag += "｜" + "/".join(str(x) for x in seg["tags"].values() if x)

            cap = caps.get(shot["idx"])
            scene = " ".join(x for x in (cap.get("scene", ""), cap.get("action", "")) if x) if cap else ""
            scene = scene or f"关键帧 {shot['idx']:02d}"

            if seg and first_shot_of_seg.get(seg["id"]) == shot["idx"] and seg.get("text"):
                line_text = _cell(seg["text"], 36)
            else:
                line_text = "⋯"

            lines.append(f"| {shot['start_text']}–{shot['end_text']} | {_cell(scene, 24)} | {line_text} | {tag} |")
        lines.append("")

    # ---- 结构评分 ----
    lines.append("## 三、结构评分")
    lines.append("")
    lines.append(f"**{sc.get('total', 0)} / 100　{sc.get('grade', '')}**")
    lines.append("")
    lines.append("| 维度 | 得分 | 判定依据 |")
    lines.append("| --- | --- | --- |")
    for b in sc.get("breakdown", []):
        lines.append(f"| {b['item']} | {b['got']}/{b['full']} | {b['reason']} |")
    lines.append("")

    # ---- 为什么爆 ----
    lines.append("## 四、为什么爆（基于结构证据）")
    lines.append("")
    for r in st.get("why_viral", []):
        lines.append(f"- {r}")
    lines.append(f"- 结构模板：**{st.get('template_name', '')}**")
    lines.append("")

    # ---- 可复用 ----
    lines.append("## 五、可复用的拍摄脚本")
    lines.append("")
    lines.append("| 段 | 时长 | 原片做法 | 你可以怎么套 |")
    lines.append("| --- | --- | --- | --- |")
    for item in st.get("reusable", []):
        lines.append(f"| {item['段']} | {item['时长']} | {_cell(item['原片做法'], 32)} | {item['你可以怎么套']} |")
    lines.append("")

    diag = result.get("diagnostics", {})
    if diag.get("warnings"):
        lines.append("## 六、降级说明")
        lines.append("")
        for w in diag["warnings"]:
            lines.append(f"- {w}")
        lines.append("")

    lines.append("---")
    lines.append(f"*拆解方法：{diag.get('method', '—')}｜数据为本地分析，不存储、不分发原始视频。*")
    return "\n".join(lines)
