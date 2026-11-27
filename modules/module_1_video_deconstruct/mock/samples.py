"""3 组预设样例（mock=True 时返回）。

要求：**结构与真实输出完全一致**，否则前端联调时会在 mock 和真实之间切换崩溃。
"""

from __future__ import annotations

from ..stages import template
from ..utils import ts

SAMPLES_META = [
    {"index": 0, "name": "宠物除臭喷雾（宠物赛道）", "duration": 45.0},
    {"index": 1, "name": "老人防滑扶手（养老赛道）", "duration": 52.0},
    {"index": 2, "name": "猫粮冻干双拼（宠物赛道）", "duration": 38.0},
]


def _mk_shots(spec: list[tuple[float, float, int]]) -> list[dict]:
    shots: list[dict] = []
    idx = 0
    for start, end, n in spec:
        step = (end - start) / n
        for k in range(n):
            s = start + step * k
            e = s + step
            shots.append({
                "idx": idx,
                "start": round(s, 3),
                "end": round(e, 3),
                "start_text": ts(s),
                "end_text": ts(e),
                "keyframe": None,
            })
            idx += 1
    return shots


def _mk_segments(items: list[dict]) -> list[dict]:
    out = []
    for i, s in enumerate(items):
        out.append({
            "id": i + 1,
            "type": s["type"],
            "type_cn": s["cn"],
            "start": s["start"],
            "end": s["end"],
            "start_text": ts(s["start"]),
            "end_text": ts(s["end"]),
            "duration": round(s["end"] - s["start"], 2),
            "text": s.get("text", ""),
            "shot_ids": s.get("shots", []),
            "tags": s.get("tags", {}),
            "confidence": s.get("conf", 0.82),
        })
    return out


# ---------------------------------------------------------------------------
# 样例 1：宠物除臭喷雾
# ---------------------------------------------------------------------------
_S1 = {
    "video": {
        "duration": 45.0, "duration_text": "00:45.0", "width": 1080, "height": 1920,
        "fps": 30.0, "size_mb": 12.4, "file": "mock_pet_spray.mp4",
    },
    "shot_spec": [(0, 3, 2), (3, 11, 4), (11, 23, 5), (23, 33, 4), (33, 40, 3), (40, 45, 2)],
    "segments": [
        {"type": "hook", "cn": "钩子", "start": 0.0, "end": 3.0,
         "text": "你家猫砂盆是不是一开门就想吐？", "shots": [0, 1],
         "tags": {"hook_type": "痛点提问"}, "conf": 0.9},
        {"type": "pain", "cn": "痛点", "start": 3.0, "end": 11.0,
         "text": "铲完还是臭，喷香薰又治标不治本，每次铲屎都头疼得不行，真的太麻烦了。",
         "shots": [2, 3, 4, 5], "tags": {"persona": "素人自述"}, "conf": 0.86},
        {"type": "sellpoint", "cn": "卖点", "start": 11.0, "end": 23.0,
         "text": "它用的是生物酶分解技术，不是用香味盖住臭味，成分里有抑菌配方，喷两下就能分解异味分子。",
         "shots": [6, 7, 8, 9, 10], "tags": {}, "conf": 0.81},
        {"type": "proof", "cn": "证据", "start": 23.0, "end": 33.0,
         "text": "我们来实测一下，喷完计时 30 秒，你看这个前后对比，味道真的没了。",
         "shots": [11, 12, 13, 14], "tags": {"proof_type": "实测计时"}, "conf": 0.88},
        {"type": "offer", "cn": "机制", "start": 33.0, "end": 40.0,
         "text": "日常价 89，今天到手价 49，买一送一，还包邮，一杯奶茶的钱。",
         "shots": [15, 16, 17], "tags": {"offer_type": "买赠"}, "conf": 0.9},
        {"type": "cta", "cn": "催单", "start": 40.0, "end": 45.0,
         "text": "库存不多了，点左下角购物车直接拍它。", "shots": [18, 19],
         "tags": {"cta_type": "购物车"}, "conf": 0.92},
    ],
    "transcript": [
        {"start": 0.2, "end": 3.0, "text": "你家猫砂盆是不是一开门就想吐？"},
        {"start": 3.2, "end": 7.0, "text": "铲完还是臭，喷香薰又治标不治本。"},
        {"start": 7.2, "end": 10.8, "text": "每次铲屎都头疼得不行，真的太麻烦了。"},
        {"start": 11.2, "end": 17.0, "text": "它用的是生物酶分解技术，不是用香味盖住臭味。"},
        {"start": 17.2, "end": 22.8, "text": "成分里有抑菌配方，喷两下就能分解异味分子。"},
        {"start": 23.2, "end": 28.0, "text": "我们来实测一下，喷完计时 30 秒。"},
        {"start": 28.2, "end": 32.8, "text": "你看这个前后对比，味道真的没了。"},
        {"start": 33.2, "end": 39.6, "text": "日常价 89，今天到手价 49，买一送一，还包邮，一杯奶茶的钱。"},
        {"start": 40.2, "end": 44.6, "text": "库存不多了，点左下角购物车直接拍它。"},
    ],
    "diagnostics": {"method": "keyword_position_v1", "asr": "mock", "vision": "mock"},
}

# ---------------------------------------------------------------------------
# 样例 2：老人防滑扶手（养老赛道）
# ---------------------------------------------------------------------------
_S2 = {
    "video": {
        "duration": 52.0, "duration_text": "00:52.0", "width": 1080, "height": 1920,
        "fps": 30.0, "size_mb": 15.8, "file": "mock_elder_grab_bar.mp4",
    },
    "shot_spec": [(0, 4, 2), (4, 16, 5), (16, 30, 6), (30, 41, 4), (41, 47, 2), (47, 52, 2)],
    "segments": [
        {"type": "hook", "cn": "钩子", "start": 0.0, "end": 4.0,
         "text": "家里老人洗澡摔一跤，可能就是一个家庭的转折点。", "shots": [0, 1],
         "tags": {"hook_type": "痛点提问"}, "conf": 0.9},
        {"type": "pain", "cn": "痛点", "start": 4.0, "end": 16.0,
         "text": "卫生间地滑，老人蹲下去起不来，子女不在身边，每次洗澡都提心吊胆，这是很多家庭的麻烦。",
         "shots": [2, 3, 4, 5, 6], "tags": {"persona": "素人自述"}, "conf": 0.87},
        {"type": "sellpoint", "cn": "卖点", "start": 16.0, "end": 30.0,
         "text": "这款扶手采用 304 不锈钢材质，承重 200 斤，免打孔安装，加厚底座，带防滑纹理，老人一抓就稳。",
         "shots": [7, 8, 9, 10, 11, 12], "tags": {}, "conf": 0.83},
        {"type": "proof", "cn": "证据", "start": 30.0, "end": 41.0,
         "text": "我们现场测试，挂 200 斤配重，拆开看看里面的结构，检测报告也在这里。",
         "shots": [13, 14, 15, 16], "tags": {"proof_type": "拆解展示"}, "conf": 0.86},
        {"type": "offer", "cn": "机制", "start": 41.0, "end": 47.0,
         "text": "一套 199，送安装配件，包邮，比请人装便宜太多。", "shots": [17, 18],
         "tags": {"offer_type": "价格锚定"}, "conf": 0.88},
        {"type": "cta", "cn": "催单", "start": 47.0, "end": 52.0,
         "text": "给爸妈装一个，点左下角链接。", "shots": [19, 20],
         "tags": {"cta_type": "购物车"}, "conf": 0.9},
    ],
    "transcript": [
        {"start": 0.2, "end": 4.0, "text": "家里老人洗澡摔一跤，可能就是一个家庭的转折点。"},
        {"start": 4.2, "end": 9.8, "text": "卫生间地滑，老人蹲下去起不来。"},
        {"start": 10.0, "end": 15.8, "text": "子女不在身边，每次洗澡都提心吊胆。"},
        {"start": 16.2, "end": 22.0, "text": "这款扶手采用 304 不锈钢材质，承重 200 斤。"},
        {"start": 22.2, "end": 29.8, "text": "免打孔安装，加厚底座，带防滑纹理，老人一抓就稳。"},
        {"start": 30.2, "end": 36.0, "text": "我们现场测试，挂 200 斤配重。"},
        {"start": 36.2, "end": 40.8, "text": "拆开看看里面的结构，检测报告也在这里。"},
        {"start": 41.2, "end": 46.8, "text": "一套 199，送安装配件，包邮。"},
        {"start": 47.2, "end": 51.8, "text": "给爸妈装一个，点左下角链接。"},
    ],
    "diagnostics": {"method": "keyword_position_v1", "asr": "mock", "vision": "mock"},
}

# ---------------------------------------------------------------------------
# 样例 3：猫粮冻干双拼
# ---------------------------------------------------------------------------
_S3 = {
    "video": {
        "duration": 38.0, "duration_text": "00:38.0", "width": 1080, "height": 1920,
        "fps": 30.0, "size_mb": 9.7, "file": "mock_cat_food.mp4",
    },
    "shot_spec": [(0, 2, 1), (2, 10, 4), (10, 22, 6), (22, 30, 4), (30, 35, 2), (35, 38, 1)],
    "segments": [
        {"type": "hook", "cn": "钩子", "start": 0.0, "end": 2.0,
         "text": "别再给猫买十几块一斤的粮了。", "shots": [0],
         "tags": {"hook_type": "反常识"}, "conf": 0.88},
        {"type": "pain", "cn": "痛点", "start": 2.0, "end": 10.0,
         "text": "猫不爱吃、掉毛、软便，你以为是猫的问题，其实是粮里肉太少，踩坑太多次了。",
         "shots": [1, 2, 3, 4], "tags": {"persona": "素人自述"}, "conf": 0.84},
        {"type": "sellpoint", "cn": "卖点", "start": 10.0, "end": 22.0,
         "text": "冻干双拼，鲜肉含量 80%，无谷配方，添加益生菌，粗蛋白 40%，配料表第一位是鸡肉。",
         "shots": [5, 6, 7, 8, 9, 10], "tags": {}, "conf": 0.85},
        {"type": "proof", "cn": "证据", "start": 22.0, "end": 30.0,
         "text": "拆开看看，冻干是整块的，我们称重给你看，一袋 300 克实打实。",
         "shots": [11, 12, 13, 14], "tags": {"proof_type": "称重"}, "conf": 0.87},
        {"type": "offer", "cn": "机制", "start": 30.0, "end": 35.0,
         "text": "两袋 99，第二件半价，比进口粮便宜一半。", "shots": [15, 16],
         "tags": {"offer_type": "组合"}, "conf": 0.89},
        {"type": "cta", "cn": "催单", "start": 35.0, "end": 38.0,
         "text": "点左下角小黄车，先试一袋。", "shots": [17],
         "tags": {"cta_type": "购物车"}, "conf": 0.9},
    ],
    "transcript": [
        {"start": 0.1, "end": 2.0, "text": "别再给猫买十几块一斤的粮了。"},
        {"start": 2.2, "end": 6.0, "text": "猫不爱吃、掉毛、软便，你以为是猫的问题。"},
        {"start": 6.2, "end": 9.8, "text": "其实是粮里肉太少，踩坑太多次了。"},
        {"start": 10.2, "end": 16.0, "text": "冻干双拼，鲜肉含量 80%，无谷配方。"},
        {"start": 16.2, "end": 21.8, "text": "添加益生菌，粗蛋白 40%，配料表第一位是鸡肉。"},
        {"start": 22.2, "end": 26.0, "text": "拆开看看，冻干是整块的。"},
        {"start": 26.2, "end": 29.8, "text": "我们称重给你看，一袋 300 克实打实。"},
        {"start": 30.2, "end": 34.8, "text": "两袋 99，第二件半价，比进口粮便宜一半。"},
        {"start": 35.2, "end": 37.8, "text": "点左下角小黄车，先试一袋。"},
    ],
    "diagnostics": {"method": "keyword_position_v1", "asr": "mock", "vision": "mock"},
}


def _build(spec: dict, meta: dict) -> dict:
    shots = _mk_shots(spec["shot_spec"])
    segments = _mk_segments(spec["segments"])
    structure = template.build(segments, shots, spec["video"]["duration"])
    return {
        "video": {**spec["video"], "keyframes": len(shots)},
        "shots": shots,
        "transcript": spec["transcript"],
        "segments": segments,
        "structure": structure,
        "diagnostics": {**spec["diagnostics"], "mock": True, "sample": meta["name"]},
    }


SAMPLES = [(_build(_S1, SAMPLES_META[0]), SAMPLES_META[0]),
           (_build(_S2, SAMPLES_META[1]), SAMPLES_META[1]),
           (_build(_S3, SAMPLES_META[2]), SAMPLES_META[2])]


def get(index: int = 0) -> tuple[dict, dict]:
    index = index if 0 <= index < len(SAMPLES) else 0
    return SAMPLES[index]
