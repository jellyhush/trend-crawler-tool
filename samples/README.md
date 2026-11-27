# 样例报告

这三份报告由内置 `mock` 预设生成，**不调用任何 API、不需要 Key、不需要装 ffmpeg**。
目的是让访客在不配置环境的情况下，先看清「成品长什么样」。

| 文件 | 对应样例 | 说明 |
|---|---|---|
| `sample-report-1-pet-spray.md` | 宠物除臭喷雾（45 s，宠物赛道） | 六段完整，评分 100 A |
| `sample-report-2-safety-grab-bar.md` | 老人防滑扶手（52 s，养老赛道） | 六段完整，评分 100 A |
| `sample-report-3-cat-food.md` | 猫粮冻干双拼（38 s，宠物赛道） | 六段完整，评分 100 A |
| `sample-result.json` | 第 1 份的完整响应体 | 给二次开发者看数据结构 |

## 报告里有什么

1. **结构时间轴**：每段的时间区间、类型、台词/画面内容
2. **分镜表**：镜头编号、关键帧、画面文字、段落归类
3. **结构评分**：七个维度，逐项给「得分 / 满分 / 判定依据」
4. **为什么爆**：只从结构证据推导，不凭空生成
5. **可复用拍摄脚本**：每段「原片做法 + 你可以怎么套」

## 自己重新生成

```bash
python -c "from modules.module_1_video_deconstruct.api import video_deconstruct as v; print(v({'sample_index': 1}, mock=True)['markdown'])"
```

> ⚠️ 这些是**预设样例**，不是真实抓取或真实分析结果。真实链路的表现见
> [../docs/test-evidence.md](../docs/test-evidence.md)。
