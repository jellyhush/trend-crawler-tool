# 代码地图 —— 每个文件负责什么

> 项目根目录 `default-workspace` 只放了 4 个入口文件，真正的代码在 `modules/module_1_video_deconstruct/` 里。
> Python 文件 20 个，共 1931 行。

---

## 一、先看全景

```
default-workspace\                          ← PyCharm 打开的项目根
├── run_all.py                唯一启动入口（统一工作台）
├── 启动.bat                        双击等价于 run_all.py
├── 怎么用.txt                        大白话说明书
├── .env                            多模态模型的配置（base_url / model / key）
├── .pylibs\                        ffmpeg 组件（程序依赖）
├── gateway\                  ← 统一工作台（左侧模块列表 + 路由分发）
│   ├── shell.html                  界面本体
│   ├── server.py                   路由：/api/modules、/api/settings、/api/agent/chat
│   ├── registry.py                 扫 manifest 自动注册模块（支持只启动一个）
│   ├── agent.py              ★智能助手：自然语言 → 调工具 → 整理结论
│   ├── integrations.py       ★外对接：本地榜单库取链接 + 调截图软件
│   ├── artifacts.py                模块之间的产物传递
│   ├── settings.py                 模型配置读写 + 连通性测试
│   ├── multipart.py                文件上传解析
│   ├── planned.json                待接入模块（现在是空的）
│   └── MODULE_GUIDE.md              给协作者看的接入文档
└── modules\
    └── module_1_video_deconstruct\   ← 模块 1 的全部代码
        ├── manifest.json             模块名片（网关靠它认识这个模块）
        ├── start.py          45 行   ★本模块自己的启动接口（只跑自己，端口 8790）
        ├── run_module.bat               双击等价于 start.py
        ├── plugin.py         43 行  ★网关适配器（视频文件 → 拆解 → HTML）
        ├── api.py           193 行   ★对外接口（别人接你的模块只认这个）
        ├── pipeline.py       90 行   ★主流程编排（从头到尾串一遍）
        ├── render.py        112 行   结果 → Markdown 报告
        ├── config.py         62 行   参数配置
        ├── utils.py          73 行   路径/日志/找 ffmpeg/读 .env
        ├── selftest.py       89 行   28 项自检
        ├── cli.py            81 行   命令行入口
        ├── README.md                 接口文档 + 答辩脚本
        ├── requirements.txt          依赖清单
        ├── stages\          ← 核心算法，五步流水线
        │   ├── media.py     103 行   ① 探测 + 镜头切分 + 抽关键帧
        │   ├── speech.py    112 行   ② 字幕解析 / 语音转写 / OCR
        │   ├── vision.py     87 行   ③ 关键帧画面理解（多模态）
        │   ├── segment.py   271 行   ④ ★结构切分 + 标签体系（最重要）
        │   └── template.py  130 行   ⑤ 打分 + 归因 + 可复用模板
        ├── mock\
        │   └── samples.py   188 行   3 组假数据（答辩兜底）
        ├── web\
        │   └── render_html.py 111 行 拆解结果 → 网页 HTML（工作台用它渲染报告）
        ├── samples\                  3 份样例报告（md + json）
        ├── samples_media\            测试视频和字幕
        ├── outputs\                  每次运行的结果（自动生成）
        └── logs\                     日志（自动生成）
```

---

## 二、一次「拆解」到底经过谁

```
你在网页上传视频
        ↓
gateway/server.py      收文件、按模块 id 路由、存临时目录
        ↓
plugin.py              适配器：把文件交给 video_deconstruct，把结果转 HTML
        ↓
api.py                 校验参数、包统一响应、兜异常
        ↓
pipeline.py            总调度，按顺序调下面 5 个
        ↓
stages/media.py        ① ffmpeg 探测时长 → 找镜头切换点 → 每个镜头抽一张图
stages/speech.py       ② 读字幕文件 / 跑语音转写（没有就跳过）
stages/vision.py       ③ 把关键帧发给多模态模型，让它描述画面（没配就跳过）
stages/segment.py      ④ 把时间轴切成 钩子/痛点/卖点/证据/机制/催单 + 打标签
stages/template.py     ⑤ 算结构分、写「为什么爆」、生成可复用脚本
        ↓
render.py              拼成 Markdown
web/render_html.py     拼成网页
        ↓
返回给浏览器 → 你看到报告
```

**关键点**：中间任何一步失败都不会让整个流程崩，只会降级（比如没有字幕 → 结构分封顶 45 并标「低置信度」）。

---

## 三、想改什么，去哪个文件

| 你想改 | 改这里 |
|---|---|
| 报告长什么样（网页） | `web/render_html.py`（样式在 `gateway/shell.html` 的 `.rp-*`） |
| 报告长什么样（Markdown） | `render.py` |
| 六段结构的判定词（比如加「美妆」品类） | `stages/segment.py` 顶部的 `KEYWORDS` |
| 结构分的权重（哪项算多少分） | `stages/template.py` 顶部的 `WEIGHTS` |
| 「你可以怎么套」的建议文案 | `stages/template.py` 的 `REUSE_HINT` |
| 镜头切得细还是粗 | `config.py` 的 `scene_threshold` |
| 视频时长上限（默认 180 秒） | `config.py` 的 `max_duration` |
| 接哪个多模态模型 | 界面左下角「⚙ 模型配置」，或直接改 `.env` |
| 返回给前端的字段 | `api.py` 的 `_ok()` + `pipeline.py` 的 `result` 字典 |

---

## 四、在 PyCharm 里怎么看代码

1. 左侧文件树，`modules` 文件夹**左边有个小三角 `>`**，点一下展开
2. 再展开 `module_1_video_deconstruct`，就能看到 `api.py`、`stages\`、`web\` 等全部文件
3. 双击任意文件打开；按 **Ctrl+F12** 能看这个文件里所有函数（快速跳转）

> 之前那一屏「api.py / cli.py / pipeline.py…」就是**展开之后**的样子，文件一直都在。

---

## 五、代码质量的证据

- 每个文件顶部都有中文说明，写清「这个文件负责什么」
- 关键函数有注释解释「为什么这么写」，比如：
  - `segment.py` 为什么用「镜头边界 ∪ 字幕边界」切单元
  - `template.py` 为什么没文本信号时要把分数封顶
- `selftest.py` 有 28 项断言，覆盖正常流程、降级、异常、异步

跑一遍就能看到：

```bash
python -m modules.module_1_video_deconstruct.selftest
```
