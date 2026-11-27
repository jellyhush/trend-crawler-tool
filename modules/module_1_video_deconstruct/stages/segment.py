"""结构切分与标签：把时间轴归约成「钩子-痛点-卖点-证据-机制-催单」。

这是模块 1 的核心资产 —— **标签体系在这里，判断权在这里**，
多模态模型只提供描述，不参与归因。

关键设计：切分单元 = 镜头边界 ∪ 字幕边界 ∪ 关键帧描述边界。
只按镜头切会导致「4s 一个镜头、3.2s 一句台词」错位，把台词判给错误的镜头。
"""

from __future__ import annotations

import re

from ..utils import ts, clamp, get_logger

log = get_logger()

SEG_TYPES = [
    ("hook", "钩子"),
    ("pain", "痛点"),
    ("sellpoint", "卖点"),
    ("proof", "证据"),
    ("offer", "机制"),
    ("cta", "催单"),
]
TYPE_CN = dict(SEG_TYPES)

KEYWORDS: dict[str, dict[str, float]] = {
    "hook": {
        "是不是": 2, "还在": 2, "别再": 2.5, "千万别": 2.5, "你知道吗": 2,
        "为什么": 1.5, "一招": 2, "教你": 1.5, "90%": 2, "看完": 1.5,
        "真的": 1, "居然": 1.5, "竟然": 1.5, "如果": 1, "你敢信": 2.5,
    },
    "pain": {
        "难": 1.5, "痛": 1, "臭": 2, "麻烦": 2, "累": 1.5, "尴尬": 2,
        "后悔": 2, "浪费": 2, "踩坑": 2.5, "智商税": 2.5, "不好用": 2,
        "洗不掉": 2, "去不掉": 2, "受不了": 2, "头疼": 2, "烦": 1.5,
        "还是": 1, "总是": 1.5, "每次": 1.5,
    },
    "sellpoint": {
        "成分": 2, "材质": 2, "专利": 2.5, "认证": 2, "升级": 1.5,
        "加厚": 1.5, "防水": 1.5, "除臭": 2, "抑菌": 2, "续航": 1.5,
        "功效": 2, "技术": 1.5, "配方": 2, "设计": 1, "采用": 1.5,
        "添加": 1.5, "含量": 1.5, "倍": 1,
    },
    "proof": {
        "对比": 2.5, "实测": 2.5, "测试": 2, "实验": 2, "检测": 2.5,
        "前后": 2, "数据": 1.5, "报告": 2, "拆开": 2, "称重": 2.5,
        "放大": 1.5, "你看": 1.5, "30秒": 1.5, "一小时": 1.5, "天后": 1.5,
        "我们试": 2, "现场": 1.5,
    },
    "offer": {
        "元": 2, "块": 1.5, "折": 1.5, "券": 2, "包邮": 2, "买一送一": 3,
        "第二件": 2.5, "限时": 2, "到手价": 2.5, "立减": 2, "满减": 2,
        "奶茶": 2, "划算": 2, "省": 1.5, "价格": 1.5, "优惠": 2,
    },
    "cta": {
        "左下角": 3, "购物车": 3, "下单": 2.5, "链接": 2, "小黄车": 3,
        "拍它": 2, "冲": 1.5, "库存": 2, "最后": 1.5, "赶紧": 1.5,
        "戳": 2, "点这里": 2, "直播间": 1.5, "评论区": 1,
    },
}

HOOK_PATTERNS = [
    ("痛点提问", r"(是不是|还在|为什么|有没有|你知道吗|你敢信)"),
    ("反常识", r"(别再|千万别|其实|错了|不是.*而是|居然|竟然)"),
    ("价格冲击", r"(元|块|折|券|便宜|奶茶|白给)"),
    ("效果对比", r"(前后|对比|从.*到|用了.*天)"),
    ("身份认同", r"(宝妈|学生|老人|上班族|新手|养猫|养狗|租房)"),
]
PROOF_PATTERNS = [
    ("前后对比", r"(前后|对比|之前|之后)"),
    ("实测计时", r"(实测|测试|实验|秒|分钟|小时|天)"),
    ("第三方检测", r"(检测|报告|认证|机构)"),
    ("拆解展示", r"(拆|打开|看看里面|结构)"),
    ("数据量化", r"(\d+%|\d+倍|\d+毫升|\d+克)"),
]
OFFER_PATTERNS = [
    ("买赠", r"(买一送一|买二送一|赠|送)"),
    ("组合", r"(套装|组合|整箱|多件)"),
    ("限时", r"(限时|今天|仅剩|最后)"),
    ("价格锚定", r"(原价|日常价|奶茶|一顿饭)"),
    ("券/立减", r"(券|立减|满减|到手价|折)"),
]
CTA_PATTERNS = [
    ("购物车", r"(购物车|小黄车|左下角|点这里|链接)"),
    ("直播间", r"(直播间|进来|进来看看)"),
    ("紧迫感", r"(库存|最后|赶紧|手慢无)"),
]


def _hits(text: str, table: dict[str, float]) -> tuple[float, list[str]]:
    score, matched = 0.0, []
    for kw, w in table.items():
        if kw in text:
            score += w
            matched.append(kw)
    return score, matched


def _pattern_label(text: str, patterns: list[tuple[str, str]]) -> str | None:
    for name, pat in patterns:
        if re.search(pat, text):
            return name
    return None


def _join_unique(a: str, b: str) -> str:
    """合并两段台词并按句子去重，避免同一句被重复拼进来。"""
    if not a.strip():
        return b.strip()
    if not b.strip():
        return a.strip()
    seen: list[str] = []
    for piece in re.split(r"[。！？；]", f"{a} {b}"):
        piece = piece.strip()
        if piece and piece not in seen:
            seen.append(piece)
    return "。".join(seen)


# ---------------------------------------------------------------------------
# 1. 时间轴单元
# ---------------------------------------------------------------------------
def _units(shots: list[dict], transcript: list[dict], captions: list[dict],
           ocr_items: list[dict], duration: float) -> list[dict]:
    """把镜头边界与字幕边界取并集，切成互不重叠的最小单元。"""
    bounds: set[float] = {0.0, round(duration, 3)}
    for s in shots:
        bounds.add(round(s["start"], 3))
        bounds.add(round(s["end"], 3))
    for t in transcript:
        for v in (t["start"], t["end"]):
            if 0 <= v <= duration:
                bounds.add(round(v, 3))

    pts = sorted(bounds)
    caps = {c.get("shot_idx"): c for c in captions}
    ocrs = {o.get("shot_idx"): o for o in ocr_items}

    units: list[dict] = []
    for a, b in zip(pts, pts[1:]):
        if b - a < 0.12:
            continue
        span = b - a

        # 文本：按「台词句子中点落在本单元」认领，避免一句台词被切给多个单元后重复拼接
        text = " ".join(
            t["text"] for t in transcript
            if t["text"].strip() and a <= (t["start"] + t["end"]) / 2 < b
        ).strip()

        # 归属镜头：取中点所在镜头
        mid = (a + b) / 2
        shot = next((s for s in shots if s["start"] <= mid < s["end"]), None) or (shots[-1] if shots else None)
        sid = shot["idx"] if shot else -1

        extra: list[str] = []
        if sid in caps:
            extra.append(" ".join(x for x in (caps[sid].get("scene", ""), caps[sid].get("action", "")) if x))
        if sid in ocrs:
            extra.append(ocrs[sid]["text"])
        full = " ".join([text] + [x for x in extra if x]).strip()

        units.append({"start": round(a, 3), "end": round(b, 3), "text": full, "speech": text,
                      "shot_idx": sid, "duration": round(span, 3)})
    return units


def _score(unit: dict, duration: float) -> dict[str, float]:
    # 没有文本的单元不参与判定，交给相邻段填充，避免位置先验凭空造段
    if not unit["text"].strip():
        return {typ: 0.0 for typ, _ in SEG_TYPES}

    pos = unit["start"] / max(duration, 0.1)
    scores: dict[str, float] = {}
    for typ, _cn in SEG_TYPES:
        sc, _ = _hits(unit["text"], KEYWORDS[typ])
        if typ == "hook" and unit["start"] < 3.5:
            sc += 2.0
        if typ == "cta" and pos > 0.85:
            sc += 2.0
        if typ == "offer" and 0.55 < pos < 0.92:
            sc += 1.0
        if typ == "proof" and 0.35 < pos < 0.85:
            sc += 0.5
        scores[typ] = sc
    return scores


# ---------------------------------------------------------------------------
# 2. 切分
# ---------------------------------------------------------------------------
def _ratio_skeleton(duration: float) -> list[dict]:
    plan = [("hook", 0.10), ("pain", 0.22), ("sellpoint", 0.36), ("proof", 0.18), ("offer", 0.10), ("cta", 0.04)]
    segs, cursor = [], 0.0
    for i, (typ, ratio) in enumerate(plan):
        dur = duration * ratio if i < len(plan) - 1 else duration - cursor
        segs.append({"type": typ, "start": round(cursor, 3), "end": round(cursor + dur, 3), "text": ""})
        cursor += dur
    return segs


def build(
    shots: list[dict],
    transcript: list[dict],
    captions: list[dict],
    ocr_items: list[dict],
    duration: float,
) -> tuple[list[dict], dict]:
    """返回 (结构段列表, 诊断信息)。"""
    units = _units(shots, transcript, captions, ocr_items, duration)
    has_text = any(len(u["text"]) >= 3 for u in units)

    if not has_text:
        log.info("无可用文本信号，使用比例骨架切分")
        segs = [_finalize(i, s["type"], s["start"], s["end"], "", shots, confidence=0.35)
                for i, s in enumerate(_ratio_skeleton(duration))]
        return segs, {"method": "ratio_fallback", "reason": "no_text_signal", "units": len(units)}

    # ---- 逐单元打分 ----
    labeled: list[dict] = []
    for u in units:
        scores = _score(u, duration)
        best = max(scores, key=lambda k: scores[k])
        _sc, matched = _hits(u["text"], KEYWORDS[best])
        labeled.append({**u, "type": best if scores[best] > 0 else None,
                        "score": round(scores[best], 2), "matched": matched})

    # ---- 合并同类相邻 ----
    blocks: list[dict] = []
    for item in labeled:
        if blocks and item["type"] is not None and blocks[-1]["type"] == item["type"]:
            blocks[-1]["end"] = item["end"]
            blocks[-1]["text"] = _join_unique(blocks[-1]["text"], item["text"])
            blocks[-1]["matched"] += item["matched"]
        else:
            blocks.append({"type": item["type"], "start": item["start"], "end": item["end"],
                           "text": item["text"], "matched": list(item["matched"])})

    # ---- 空标签填充（空单元是过渡帧，优先跟随下一段）----
    for i, b in enumerate(blocks):
        if b["type"] is None:
            nxt = next((x["type"] for x in blocks[i + 1:] if x["type"]), None)
            prev = next((x["type"] for x in reversed(blocks[:i]) if x["type"]), None)
            b["type"] = nxt or prev or "sellpoint"

    # ---- 填充后再次合并同类相邻，否则会出现一串 0.2s 的同类型碎段 ----
    merged: list[dict] = []
    for b in blocks:
        if merged and merged[-1]["type"] == b["type"]:
            merged[-1]["end"] = b["end"]
            merged[-1]["text"] = _join_unique(merged[-1]["text"], b["text"])
            merged[-1]["matched"] += b["matched"]
        else:
            merged.append(b)
    blocks = merged

    # ---- 位置修正 ----
    if blocks[0]["start"] <= max(3.5, duration * 0.12):
        blocks[0]["type"] = "hook"
    if blocks[-1]["end"] >= duration * 0.85:
        blocks[-1]["type"] = "cta"

    # 合并后仍只有 2 段说明信号不足，回退（避免给出假结构）
    if len(blocks) < 3:
        log.info("结构段过少（%d 段），回退到比例骨架", len(blocks))
        segs = [_finalize(i, s["type"], s["start"], s["end"], "", shots, confidence=0.35)
                for i, s in enumerate(_ratio_skeleton(duration))]
        return segs, {"method": "ratio_fallback", "reason": "too_few_blocks", "units": len(units)}

    segs = []
    for b in blocks:
        if b["end"] - b["start"] < 0.2:
            continue
        conf = clamp(0.45 + 0.05 * len(b["matched"]) + (0.2 if b["text"] else 0), 0.3, 0.95)
        segs.append(_finalize(len(segs), b["type"], b["start"], b["end"], b["text"], shots,
                              confidence=round(conf, 2)))

    return segs, {"method": "keyword_position_v1",
                  "units": len(units),
                  "shots_with_text": sum(1 for u in units if u["text"]),
                  "shots_total": len(shots)}


def _finalize(i: int, typ: str, start: float, end: float, text: str,
              shots: list[dict], confidence: float) -> dict:
    ids = [s["idx"] for s in shots if min(end, s["end"]) - max(start, s["start"]) > 0]
    return {
        "id": i + 1,
        "type": typ,
        "type_cn": TYPE_CN[typ],
        "start": round(start, 3),
        "end": round(end, 3),
        "start_text": ts(start),
        "end_text": ts(end),
        "duration": round(end - start, 2),
        "text": text,
        "shot_ids": ids,
        "tags": _tags(typ, text),
        "confidence": round(confidence, 2),
    }


def _tags(typ: str, text: str) -> dict:
    tags: dict = {"hook_type": None, "proof_type": None, "offer_type": None, "cta_type": None, "persona": None}
    if typ == "hook":
        tags["hook_type"] = _pattern_label(text, HOOK_PATTERNS)
    elif typ == "proof":
        tags["proof_type"] = _pattern_label(text, PROOF_PATTERNS)
    elif typ == "offer":
        tags["offer_type"] = _pattern_label(text, OFFER_PATTERNS)
    elif typ == "cta":
        tags["cta_type"] = _pattern_label(text, CTA_PATTERNS)

    if re.search(r"(我家|我老公|我孩子|我买|我用)", text):
        tags["persona"] = "素人自述"
    elif re.search(r"(医生|专家|老师|营养师|工程师)", text):
        tags["persona"] = "专业背书"
    elif re.search(r"(测评|实测|对比了|试了)", text):
        tags["persona"] = "测评号"
    return {k: v for k, v in tags.items() if v}
