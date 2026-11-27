<div align="center">

# 爆款结构工作台 · Viral Structure Workbench

**把一条短视频按秒拆开，输出「六段结构 + 可解释评分 + 可复用拍摄脚本」**

[![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![License](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![PRs Welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)](CONTRIBUTING.md)

<!-- 录好演示 GIF 后，把下面这行取消注释即可显示在首屏：
![demo](docs/demo.gif)
-->

**不装环境、不填 Key，直接看成品报告：**
[样例一 · 宠物除臭喷雾](samples/sample-report-1-pet-spray.md) ·
[样例二 · 老人防滑扶手](samples/sample-report-2-safety-grab-bar.md) ·
[样例三 · 猫粮冻干双拼](samples/sample-report-3-cat-food.md)

</div>

---

看到一条爆款，只知道它火，**不知道为什么火，更复制不了**。

这个工具把视频按 3 秒抽帧，用「多模态画面理解 + 画面文字识别 + 台词」三路信号对齐到同一条时间轴，
归到 **钩子 / 痛点 / 卖点 / 证据 / 机制 / 催单** 六段结构，给出**带扣分原因**的评分，以及一段能照着拍的脚本。

> Turn a short video into a 6-part viral structure report — timeline, explainable score, and a reusable shooting script — in about a minute.

---

## 它解决什么问题

| 现在的做法 | 这个工具 |
|---|---|
| 拖进度条、截图、手记时间点，一条拆 1–2 小时 | 上传或贴链接，约 1 分钟出报告 |
| 凭感觉说「这个开头抓人」，没有统一标准 | 六段结构 + 七维评分，每条都写判定依据 |
| 拆完还是不知道怎么拍 | 每段附「原片怎么做的 / 你可以怎么套」 |

---

## 核心能力

- **三种输入**：上传本地视频 / 粘贴抖音链接或视频 ID / 输入品类词自动抓取（可选，受平台风控影响）
- **三路信号对齐**：画面理解（VLM）+ 画面文字（OCR）+ 台词（字幕或识别），统一落到时间轴
- **六段结构归纳**：不是自由发挥，按固定类型体系归类，输出可复用模板
- **可解释评分**：每个维度都带「得分 / 满分 / 判定依据」，不是黑盒打分
- **知情降级**：当结构只能按比例推断（而非按关键词定位）时，自动降级并在报告里标注，**不给假高分**
- **插件化网关**：往 `modules/` 丢一个 `manifest.json` + `plugin.py`，重启即自动挂载，网关代码零改动

### 六段结构体系

| 段 | 类型 | 权重 | 复用小提示（节选） |
|---|---|---|---|
| 钩子 | `hook` | 20 | 前 3 秒用「是不是 / 还在 / 别再」+ 具体场景开场，别自我介绍 |
| 钩子前置 | `hook_fast` | 15 | 钩子在 3 秒内完成，跨过流失线 |
| 痛点 | `pain` | 10 | 把痛点说成一个具体动作（铲屎、拖地、开柜门），别用抽象形容词 |
| 卖点 | `sellpoint` | 10 | 只讲 1 个核心卖点 + 1 个支撑参数 |
| 证据 | `proof` | 20 | 必须给可视化证据：前后对比 / 计时 / 称重 / 拆解 |
| 机制 | `offer` | 15 | 把价格换算成日常参照物（一杯奶茶钱）+ 组合机制 |
| 催单 | `cta` | 10 | 只给一个动作指令，不要同时点赞关注评论 |

满分 100。**证据和钩子是权重最高的两项**——这也是大量爆款视频真正砸钱的地方。

---

## 快速开始

```bash
git clone https://github.com/<your-name>/viral-structure-workbench.git
cd viral-structure-workbench

pip install -r requirements.txt
cp .env.example .env      # Windows: copy .env.example .env

# 编辑 .env，填入你的多模态模型 Key
# VLM_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
# VLM_MODEL=qwen3-vl-plus
# VLM_API_KEY=sk-xxxx

python run_all.py
```

打开 <http://127.0.0.1:8787>，看到统一工作台即可。

> 没有 Key 也能启动：画面理解会降级为「只抽帧不描述」，报告置信度标为「低」。

### Docker 一键跑

```bash
docker compose up --build
# 打开 http://127.0.0.1:8787
```

> 镜像基于 `python:3.12-slim`，只装核心依赖（不含 OCR/Playwright 等可选件），首次构建约 2–3 分钟。

---

## 三种用法

1. **上传视频**（最稳）：把 mp4 / mov / mkv 拖进虚线框 → 运行
2. **粘贴链接 / 视频 ID**：`https://www.douyin.com/video/xxx`、短链、纯 ID 都认
3. **输入品类词**（可选）：如「狗粮」「男裤」，自动抓一批进列表，只自动拆最爆的一条

> 第 3 种依赖平台，属于「尽力而为」，失败时会明说原因和替代路径，不会硬编一个结果糊弄你。

---

## 实测数据

| # | 来源 | 时长 | 抽帧 | 输出 | 耗时 |
|---|---|---|---|---|---|
| 1 | 本地样例 | 29 s | 10 张 | 六段 + 评分 65 C | ~25 s |
| 2 | 本地视频 | 93 s | 31 张 | 评分 75 B | ~56 s |
| 3 | 抖音链接 | 183 s | 61 张 | 评分 80 B | ~54 s |
| 4 | 短链解析 | 183 s | 61 张 | 评分 80 B | ~54 s |
| 5 | 关键词「狗粮」 | 90 s | 30 张 | 评分 65 C | ~66 s |
| 6 | 关键词「男裤」 | ~3 min | — | 抓到 9 条，拆 1 条 | ~95 s |

环境：Windows 10 / Python 3.12 / qwen3-vl-plus / imageio-ffmpeg / RapidOCR。
详细记录见 [docs/test-evidence.md](docs/test-evidence.md)。

---

## 架构

![架构图](docs/architecture.png)

```
视频（上传 / 链接 / 抓取）
        │
        ▼
  抽帧（ffmpeg，默认 3s 一帧，长视频自动降采样）
        │
        ├── 画面理解（VLM）
        ├── 画面文字（OCR）
        └── 台词（字幕 / 识别）
        │
        ▼  三路对齐到时间轴
  六段归类（keyword_position_v1，可降级）
        │
        ▼
  评分（七维加权，逐项给理由）+ 复用脚本
        │
        ▼
  HTML / Markdown 报告
```

- `gateway/`：统一界面 + 服务 + 模块注册（扫描 `modules/*/manifest.json` 自动挂载）
- `modules/module_1_video_deconstruct/`：核心模块（抽帧、对齐、归类、评分、渲染）
- `modules/video_frame/`：独立交付件，可单独当抽帧工具用
- 设计取舍见 [docs/design-notes.md](docs/design-notes.md)

---

## 已知限制（如实说明）

1. **自动抓取不稳定**：受平台风控影响，是「尽力而为」，不保证 100%
2. **没有内置语音识别**：口播依赖字幕或画面文字，未装 ASR 时台词列会出现「⋯」
3. **评分是规则加权**：可解释、可调参，但不是绝对真理
4. **单次只自动拆 1 条**：其余在列表里手动点，保证交互速度
5. **不存储、不分发原始视频**：分析结果仅本地留存

> 敢写清边界，是因为边界本身就是设计的一部分。见 [设计说明](docs/design-notes.md)。

---

## Roadmap

- [ ] 接入本地 ASR（Whisper.cpp），补齐口播信号
- [ ] 结构图谱：同一品类跑够 50 条，输出赛道级结构统计
- [ ] 报告导出 PDF / 飞书文档
- [ ] 模块 2：评论区购买意向评级
- [ ] 更多品类模板（美妆 / 3C / 母婴）

---

## 目录结构

```
viral-structure-workbench/
├── gateway/                      统一界面与服务、模块注册
├── modules/
│   ├── module_1_video_deconstruct/   核心：抽帧 + 六段拆解 + 评分 + 报告
│   └── video_frame/                  独立交付件：视频抽帧与解析
├── docs/                         架构图、流程图、设计说明、测试证据
├── samples/                      三份成品报告 + 结果 JSON（无需环境即可查看）
├── data-schema/                  字段说明、数据来源清单、脱敏样例
├── docker/                       容器启动入口
├── start.bat                     Windows 双击启动
├── run_all.py                    一键启动
└── requirements.txt
```

---

## 贡献

欢迎 Issue / PR。新增一个能力模块只需两个文件（`manifest.json` + `plugin.py`），
不用改网关代码，详见 [CONTRIBUTING.md](CONTRIBUTING.md) 与 `gateway/MODULE_GUIDE.md`。

## 合规与致谢

- 仓库**不含**任何 API Key，`.env` 已被 `.gitignore` 排除
- 自动抓取为可选能力，**不随仓库分发**任何第三方爬虫代码；使用者需自行确认授权与平台规则
- 抽帧依赖 [imageio-ffmpeg](https://github.com/imageio/imageio-ffmpeg)，OCR 依赖 [RapidOCR](https://github.com/RapidAI/RapidOCR)，模型接口走 OpenAI 兼容协议

## License

[MIT](LICENSE)
