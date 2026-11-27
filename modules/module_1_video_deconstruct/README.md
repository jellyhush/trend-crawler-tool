# 模块 1 · 视频抽帧与爆款结构自动拆解

> **一句话**：现有工具告诉你「卖了多少」，本模块告诉你「为什么卖得动、你该怎么抄」。
> 输入一条短视频，输出**结构时间轴 + 分镜表 + 结构分 + 可复用拍摄脚本**。

---

## 一、解决的痛点（答辩口径）

| 版本 | 表述 | 问题 |
|---|---|---|
| ❌ 原表述 | 蝉妈妈分析浅层，无法逐帧拆解内容逻辑 | 蝉妈妈是数据工具，本来就不做内容拆解，容易被反问 |
| ✅ 建议表述 | **现有工具只到「数据层」，到不了「内容层」——知道卖了多少，不知道为什么卖动。** | 把对手从单一产品换成整个品类，格局更大 |

本模块补的就是「数据层 → 内容层」这段断层。

---

## 二、输出长什么样

一条 45s 宠物除臭喷雾视频的拆解结果：

```
钩子 00:00–00:03   「你家猫砂盆是不是一开门就想吐？」      痛点提问
痛点 00:03–00:11   「铲完还是臭，喷香薰治标不治本…」        素人自述
卖点 00:11–00:23   「生物酶分解，不是用香味盖住」            技术/成分
证据 00:23–00:33   「喷完计时 30 秒，前后对比」              实测计时
机制 00:33–00:40   「日常价 89，今天 49，买一送一」          买赠
催单 00:40–00:45   「点左下角购物车」                        购物车
```

结构分 **100/100 · A（结构完整）**，并给出「为什么爆」的三条证据与逐段「你可以怎么套」。

---

## 三、快速开始

### 方式一：统一工作台（推荐，答辩就用这个）

```bash
python run_all.py
# 或双击根目录的 启动.bat
# 浏览器打开 http://127.0.0.1:8787
```

进入后左侧点「视频爆款结构拆解」，拖视频进去 → 运行 → 出报告。

- 左侧列表由 `gateway/registry.py` 扫描 `modules/*/manifest.json` 自动生成
- 画面理解需要先在左下角「⚙ 模型配置」里配好模型
- 视频不出本机，产物存在 `gateway/store/`

### 方式二：命令行

```bash
# 0) 依赖：只要 ffmpeg（系统装，或用下面这条自带二进制）
pip install imageio-ffmpeg

# 1) 看样例（不跑真实视频，答辩兜底用）
python -m modules.module_1_video_deconstruct.cli mock
python -m modules.module_1_video_deconstruct.cli mock --index 1   # 养老赛道
python -m modules.module_1_video_deconstruct.cli mock --index 2   # 宠物猫粮

# 2) 拆真实视频（有字幕文件时最准，且不必装 ASR）
python -m modules.module_1_video_deconstruct.cli run  D:\video.mp4 --srt D:\video.srt

# 3) 只抽帧（轻量，不调大模型）
python -m modules.module_1_video_deconstruct.cli frames D:\video.mp4

# 4) 自检（28 项）
python -m modules.module_1_video_deconstruct.selftest
```

---

## 四、接口契约

### 4.1 顶层函数

```python
from modules.module_1_video_deconstruct import video_deconstruct

resp = video_deconstruct(payload: dict, mock: bool = False) -> dict
md: str = video_deconstruct_md(payload, mock=False)        # 严格按团队规范的纯 Markdown
task = get_task(task_id: str) -> dict                       # 异步轮询
```

### 4.2 入参

| 字段 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `video_path` | str | 必填 | 本地视频路径。**不接受 URL**（合规） |
| `subtitle_path` | str | — | `.srt` / `.json` / `.txt`，传了就不跑 ASR |
| `transcript` | list | — | 直接给字幕 `[{start,end,text}]`，优先级最高 |
| `enable_vision` | bool | True | 关掉可省调用成本 |
| `enable_ocr` | bool | False | 需要 pytesseract/paddleocr |
| `enable_asr` | bool | True | 没装 faster-whisper 会自动跳过 |
| `async_mode` | bool | False | True 时返回 `task_id` |
| `fps` | float | 1.0 | 镜头检测失败时的保底抽帧频率 |
| `scene_threshold` | float | 0.30 | 镜头切换灵敏度，越大切得越少 |
| `max_duration` | float | 180 | 超过直接拒绝，防成本失控 |
| `sample_index` | int | 0 | 仅 `mock=True` 时生效（0/1/2） |

### 4.3 出参（统一响应包）

```json
{
  "ok": true,
  "code": "OK",
  "data": {
    "video":    { "duration": 45.0, "width": 1080, "height": 1920, "keyframes": 20, "job_id": "v1_..." },
    "shots":    [ { "idx": 0, "start": 0.0, "end": 1.5, "keyframe": "...jpg" } ],
    "transcript": [ { "start": 0.2, "end": 3.0, "text": "..." } ],
    "captions": [ { "shot_idx": 0, "scene": "...", "action": "...", "on_screen_text": "..." } ],
    "segments": [
      { "id": 1, "type": "hook", "type_cn": "钩子", "start": 0.0, "end": 3.0,
        "text": "...", "shot_ids": [0,1], "tags": {"hook_type": "痛点提问"}, "confidence": 0.9 }
    ],
    "structure": {
      "sequence": ["hook","pain","sellpoint","proof","offer","cta"],
      "template_name": "钩子 · 痛点 · 卖点 · 证据 · 机制 · 催单",
      "confidence": "high",
      "rhythm": { "avg_shot_sec": 2.25, "cut_density": 0.44, "level": "中速" },
      "score": { "total": 100, "grade": "A（结构完整，可直接套用）", "breakdown": [...] },
      "why_viral": ["前 3.0s 完成钩子…", "…"],
      "reusable": [ { "段": "钩子", "时长": "3.0s", "原片做法": "...", "你可以怎么套": "..." } ]
    },
    "diagnostics": { "method": "keyword_position_v1", "warnings": [] }
  },
  "markdown": "# 视频结构拆解报告\n...",
  "error": null,
  "meta": { "elapsed_ms": 4210, "mock": false }
}
```

### 4.4 错误码

| code | 含义 | 前端处理 |
|---|---|---|
| `INVALID_ARGUMENT` | 参数不合法 / 传了 URL / 格式不支持 | 提示用户换文件 |
| `VIDEO_NOT_FOUND` | 文件不存在 | 提示重新选择 |
| `TIMEOUT` | 处理超时 | 建议裁剪后重试 |
| `INTERNAL_ERROR` | 模块内部错误 | 提示重试，并记录 request_id |
| `TASK_NOT_FOUND` | 异步任务 ID 不存在 | 重新提交 |

### 4.5 异步

```python
r = video_deconstruct({"video_path": "...", "async_mode": True})
tid = r["data"]["task_id"]
while True:
    t = get_task(tid)
    if t["meta"]["status"] != "running":
        break
# t["meta"]["status"] == "done" 时，t["data"] 与同步返回的 data 完全一致
```

---

## 五、目录结构

```
modules/module_1_video_deconstruct/
├── __init__.py            # 对外只暴露 4 个符号
├── api.py                 # 响应包 / Mock / 异步 / Agent 工具注册
├── pipeline.py            # 流水线编排
├── config.py              # 配置（payload 与环境变量都可覆盖）
├── render.py              # Markdown 渲染
├── utils.py               # 路径/日志/ffmpeg 定位（零第三方依赖）
├── selftest.py            # 28 项自检
├── stages/
│   ├── media.py           # 探测 / 镜头切分 / 关键帧
│   ├── speech.py          # 字幕解析 / ASR / OCR
│   ├── vision.py          # 多模态关键帧描述
│   ├── segment.py         # 结构切分 + 四层标签（核心资产）
│   └── template.py        # 结构分 / 归因 / 可复用模板
├── mock/samples.py        # 3 组预设样例（与真实输出同结构）
├── manifest.json          # 模块名片（网关靠它注册）
├── plugin.py              # 网关适配器（handle 函数）
├── web/
│   └── render_html.py     # 结果转 HTML（统一工作台用它渲染报告）
├── outputs/               # 每次运行的 frames / result.json / report.md
└── logs/                  # 只写自己目录
```

---

## 六、降级策略（很重要的设计）

**任何一环缺失都不阻断主流程，但必须如实降级，不能给假高分。**

| 缺什么 | 退化成什么 | 对结果的影响 | 前端表现 |
|---|---|---|---|
| 没有 ffmpeg | 直接报错 | 无法处理 | `INTERNAL_ERROR` |
| 没有字幕 / 没装 ASR | **比例骨架切分** | 结构是推断的，`confidence=low`，结构分封顶 45 | 顶部出现「低置信度」警示 |
| 没配多模态模型 | 只用台词文本判定 | 画面无描述，分镜表「画面」列显示关键帧编号 | 无 |
| 没装 OCR | 跳过花字识别 | 少一路文本信号 | 无 |
| 视频超 180s | 拒绝 | 提示先裁剪 | `INVALID_ARGUMENT` |

> ⚠️ 答辩现场如果 ASR 没跑起来，**不要硬解释**，直接说「本片走了降级路径，置信度为 low」——这反而证明工程严谨。

---

## 七、怎么证明它有效（答辩必答题）

1. **人工标注 20 条同品类爆款**作为 ground truth（段边界 + 类型 + 标签）
2. **双人标注一致性**：Cohen's kappa，> 0.6 视为可用
3. **机器 vs 人工**：段边界命中率（IoU > 0.5 算命中）、类型准确率
4. **杀手级验证**：同品类 20 条爆款是否收敛到 2–3 种结构模板？
   - 如果收敛 → 结论是「**爆款有可复用结构**」，这是整个产品的立论基础
   - 如果不收敛 → 说明该品类靠投流，结构不是决定因素（也是有效结论）

跑评测的脚本还没写，需要时在 `selftest.py` 旁加 `eval.py`。

---

## 八、合规声明（写进答辩材料）

- ✅ 只处理**用户上传或已获授权**的本地视频
- ✅ 做**结构与文本分析**，不存储、不分发原始视频
- ✅ 不提供在线解析接口、不做批量抓取
- 🔴 不绕过任何平台的登录 / 付费墙 / 反爬机制
- 依据：《个人信息保护法》《反不正当竞争法》第十二条、《刑法》285 条

---

## 九、与团队规范的对应关系

| 团队规范 | 本模块实现 |
|---|---|
| 对外一个顶层 Python 函数 | `video_deconstruct(payload, mock=False)` |
| 输入 dict、输出 Markdown | 主接口返回统一响应包（`data` 为 JSON、`markdown` 供渲染）；另提供 `video_deconstruct_md()` 返回纯 Markdown |
| 按「模块名_动作」注册 | `video_deconstruct` / `video_extract_frames` / `video_get_task`，见 `register_tools()` |
| 独立子目录 | `modules/module_1_video_deconstruct/` |
| `mock=True` 返回 3 组样例 | `sample_index` 0/1/2，结构与真实输出完全一致 |
| 不改 core / 不写别人目录 | 代码只读自身目录，产物写 `outputs/`、日志写 `logs/` |
| 日志不打 print | 统一 `utils.get_logger()`，写 `logs/*.log` |

---

## 十、已知限制 / 待办

- [ ] 镜头检测对**快剪**（<0.5s/镜）不准，需引入 PySceneDetect 做二次校验
- [ ] 关键词词典目前覆盖宠物/养老两个赛道，换赛道要补词表
- [ ] 结构分权重是经验值，需用 20 条标注数据做校准
- [ ] 多模态只做「描述」，暂未做「画面—台词」对齐校验
- [ ] `eval.py` 评测脚本未写（见第七节）

---

## 十一、答辩演示脚本（90 秒版）

**开场前**：提前跑好 `run_all.py`，浏览器停在 `http://127.0.0.1:8787`，左侧点「视频爆款结构拆解」。

1. **（10s）** 「这是同一个赛道的爆款，蝉妈妈能告诉你它卖了 4.8 万单，但告诉不了你为什么。」
2. **（15s）** 指时间轴：「钩子 3 秒、痛点 8 秒、卖点、证据、机制、催单——结构是完整的，所以它能爆。」
3. **（15s）** 指分镜表：「每 2 秒一个镜头，台词挂在对应结构段上，这张表可以直接转成拍摄脚本。」
4. **（15s）** 指评分表：「缺哪项扣哪分，全部可追溯——这不是一个黑盒打分。」
5. **（20s）** 指「为什么爆」：「三条结论，每条都带时间戳证据，评委会问『依据呢』，依据就在这。」
6. **（15s）** 现场拖一个真实视频进去：「换一条没见过的，30 秒出结果。」

**收尾金句**：**「别人给你销量，我们给你结构——因为能被复制的不是商品，是结构。」**

### 三个必被问到的问题，提前背好

| 问题 | 怎么答 |
|---|---|
| 数据哪来的？ | 「只处理用户上传/授权的视频，做结构与文本分析，不存储不分发原片，不碰任何平台的登录态和付费墙。」 |
| 准确率多少？ | 「还没做大样本评测。当前是规则+关键词的 v1，下一步用 20 条人工标注算段边界命中率和双人 kappa。」**不要编数字** |
| 这和蝉妈妈什么关系？ | 「互补。它给数据层，我们给内容层；它的数据结构化程度高，正好省掉我们采集的活。」 |

