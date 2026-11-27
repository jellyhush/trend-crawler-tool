"""结构归纳：节奏、结构分、归因、可复用模板。

「为什么爆」的结论**只从结构证据推导**，不凭空生成，保证答辩可解释。
"""

from __future__ import annotations

from ..utils import clamp

TYPE_ORDER = ["hook", "pain", "sellpoint", "proof", "offer", "cta"]

WEIGHTS = {"hook": 20, "hook_fast": 15, "pain": 10, "sellpoint": 10, "proof": 20, "offer": 15, "cta": 10}

REUSE_HINT = {
    "hook": "前 3 秒用「是不是/还在/别再」+ 具体场景开场，不要自我介绍",
    "pain": "把痛点说成一个具体动作（铲屎、拖地、开柜门），不要用抽象形容词",
    "sellpoint": "只讲 1 个核心卖点 + 1 个支撑参数，讲多了记不住",
    "proof": "必须给可视化证据：前后对比、计时、称重、拆解任选其一",
    "offer": "把价格换算成日常参照物（一杯奶茶钱），并给一个组合机制",
    "cta": "只给一个动作指令（点左下角），不要同时要求点赞关注评论",
}


def build(segments: list[dict], shots: list[dict], duration: float,
          method: str = "keyword_position_v1") -> dict:
    """method != keyword_* 时说明是比例推断，必须降级打分，否则会给出假的高分。"""
    inferred = not method.startswith("keyword")
    seq = [s["type"] for s in segments]
    present = set(seq)

    # ---- 节奏 ----
    shot_lens = [s["end"] - s["start"] for s in shots] or [duration]
    avg_shot = sum(shot_lens) / len(shot_lens)
    cut_density = len(shots) / max(duration, 0.1)

    # ---- 结构分（六维，扣分明细可解释）----
    breakdown: list[dict] = []
    score = 0.0

    def add(key: str, got: float, full: float, reason: str):
        nonlocal score
        score += got
        breakdown.append({"item": key, "got": round(got, 1), "full": full, "reason": reason})

    if "hook" in present:
        add("开场钩子", WEIGHTS["hook"], WEIGHTS["hook"], "存在明确的钩子段")
        first = next(s for s in segments if s["type"] == "hook")
        if first["end"] <= 3.0:
            add("钩子前置", WEIGHTS["hook_fast"], WEIGHTS["hook_fast"],
                f"钩子在 {first['end']:.1f}s 内完成，越过 3 秒流失线")
        elif first["end"] <= 5.0:
            add("钩子前置", 8.0, WEIGHTS["hook_fast"],
                f"钩子拖到 {first['end']:.1f}s 才完成，晚于 3 秒线")
        else:
            add("钩子前置", 0, WEIGHTS["hook_fast"],
                f"钩子拖到 {first['end']:.1f}s，前 3 秒基本被浪费")
    else:
        add("开场钩子", 0, WEIGHTS["hook"], "没有识别到钩子段")

    if "pain" in present:
        add("痛点共鸣", WEIGHTS["pain"], WEIGHTS["pain"], "有痛点放大段")
    else:
        add("痛点共鸣", 0, WEIGHTS["pain"], "缺少痛点段，用户没有代入理由")

    if "sellpoint" in present:
        add("卖点清晰", WEIGHTS["sellpoint"], WEIGHTS["sellpoint"], "有明确卖点段")
    else:
        add("卖点清晰", 0, WEIGHTS["sellpoint"], "没有独立卖点段")

    if "proof" in present:
        add("证据支撑", WEIGHTS["proof"], WEIGHTS["proof"], "有可视化证据段")
    else:
        add("证据支撑", 0, WEIGHTS["proof"], "缺少证据，转化靠运气")

    if "offer" in present:
        add("价格机制", WEIGHTS["offer"], WEIGHTS["offer"], "有价格/机制段")
    else:
        add("价格机制", 0, WEIGHTS["offer"], "没有机制设计，客单转化弱")

    if "cta" in present:
        add("行动指令", WEIGHTS["cta"], WEIGHTS["cta"], "有明确 CTA")
    else:
        add("行动指令", 0, WEIGHTS["cta"], "看完不知道下一步做什么")

    total = round(score, 1)
    if inferred:
        # 没有台词/画面文本时，结构是按比例猜的，不能给高分
        total = min(total, 45.0)
        grade = "D（推断结构，未获取台词，需人工复核）"
    else:
        grade = "A（结构完整，可直接套用）" if total >= 85 else \
                "B（结构基本完整，缺 1 项）" if total >= 70 else \
                "C（结构有明显缺口）" if total >= 50 else "D（结构松散，爆量靠投流或运气）"

    # ---- 归因：只讲有证据的三条 ----
    reasons: list[str] = []
    if inferred:
        reasons.append("未获取到台词与画面文字，本结构按行业通用比例推断，只能作为参考，不能作为结论")
    first_hook = next((s for s in segments if s["type"] == "hook"), None)
    if first_hook and first_hook["end"] <= 3.0:
        reasons.append(f"前 {first_hook['end']:.1f}s 完成钩子，跨过了「3 秒流失」这道坎")
    elif first_hook and first_hook["end"] <= 5.0:
        reasons.append(f"钩子在 {first_hook['end']:.1f}s 完成，略晚于 3 秒线但仍在可接受区间")
    if "proof" in present:
        p = next(s for s in segments if s["type"] == "proof")
        reasons.append(f"第 {p['start_text']}–{p['end_text']} 放了可视化证据（{p['duration']:.1f}s），把「我说好」变成「你看见好」")
    if "offer" in present:
        o = next(s for s in segments if s["type"] == "offer")
        reasons.append(f"第 {o['start_text']} 给出价格锚定与机制，降低决策成本")
    if inferred:
        # 推断模式下，只保留「节奏」这类可从画面直接观测的结论
        reasons = reasons[:1] + [
            f"镜头密度 {cut_density:.2f} 个/秒（平均单镜头 {avg_shot:.1f}s），节奏{'偏快，适合信息流' if avg_shot < 2.5 else '偏慢，依赖内容本身'}"
        ]
    if len(reasons) < 3:
        reasons.append(f"镜头密度 {cut_density:.2f} 个/秒（平均单镜头 {avg_shot:.1f}s），节奏{'偏快，适合信息流' if avg_shot < 2.5 else '偏慢，依赖内容本身'}")
    if len(reasons) < 3:
        reasons.append(f"结构类型 {len(present)}/6，覆盖{'较完整' if len(present) >= 5 else '偏少'}")

    # ---- 可复用脚本 ----
    outline = []
    for s in segments:
        outline.append({
            "段": s["type_cn"],
            "时长": f"{s['duration']:.1f}s",
            "原片做法": (s["text"][:60] + "…") if len(s["text"]) > 60 else (s["text"] or "（无台词，靠画面）"),
            "你可以怎么套": REUSE_HINT.get(s["type"], ""),
        })

    return {
        "sequence": seq,
        "sequence_cn": [s["type_cn"] for s in segments],
        "template_name": " · ".join(s["type_cn"] for s in segments),
        "coverage": f"{len(present)}/6",
        "missing": [T for T in TYPE_ORDER if T not in present],
        "method": method,
        "confidence": "low" if inferred else "high",
        "rhythm": {
            "shots": len(shots),
            "avg_shot_sec": round(avg_shot, 2),
            "cut_density": round(cut_density, 2),
            "level": "快节奏" if avg_shot < 1.8 else "中速" if avg_shot < 3.5 else "慢节奏",
            "duration": round(duration, 2),
        },
        "score": {
            "total": total,
            "grade": grade,
            "breakdown": breakdown,
        },
        "why_viral": reasons[:3],
        "reusable": outline,
    }
