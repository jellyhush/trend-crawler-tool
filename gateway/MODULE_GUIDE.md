# 模块接入规范（给协作者）

> 目标：任何人写完自己的模块，**不用改网关代码**，它就会自动出现在左侧列表里。

---

## 一、只要做两件事

在 `modules/你的模块名/` 下放：

1. `manifest.json` —— 告诉网关「我叫什么、要什么输入、产出什么」
2. `plugin.py` —— 提供 `handle()` 函数，干活

网关启动时会自动扫描 `modules/*/manifest.json`，扫到就挂上。

---

## 二、manifest.json 怎么写

```json
{
  "id": "comment_intent",
  "module_no": 6,
  "name": "评论区采样与购买意向评级",
  "group": "多模态组",
  "icon": "💬",
  "desc": "一句话说明这个模块干什么",
  "status": "ready",
  "owner": "张三",
  "handler": "modules.module_6_comment_intent.plugin:handle",

  "input": {
    "type": "file",
    "key": "file",
    "accept": "image/*",
    "hint": "支持 jpg / png",
    "fields": [
      { "key": "threshold", "label": "意向阈值", "type": "checkbox", "default": true }
    ]
  },

  "produces": [
    { "key": "intent", "name": "意向评级" }
  ],
  "consumes": ["structure"]
}
```

### 字段说明

| 字段 | 必填 | 说明 |
|---|---|---|
| `id` | ✅ | 唯一标识，英文小写 + 下划线 |
| `module_no` | ✅ | 模块编号，决定左侧排序 |
| `name` / `desc` / `icon` / `group` | ✅ | 界面上显示的名字、说明、图标、分组 |
| `status` | ✅ | `ready` 已接入 / `planned` 占位（显示「待接入」，点了不能运行） |
| `handler` | ✅（ready 时） | `"包路径:函数名"`，网关动态导入 |
| `input` | ✅ | 见下 |
| `produces` | 建议 | 产出的产物 key 和名字 |
| `consumes` | 选填 | 依赖哪些产物（文档用，网关不强制校验） |

### input 三种类型

```json
"input": { "type": "file",  "key": "file", "accept": "*", "fields": [...] }
"input": { "type": "text",  "fields": [...] }
"input": { "type": "none",  "fields": [...] }
```

- `type=file`：界面上出现拖拽框，`key` 是上传字段名
- `type=text`：出现文本框，字段名固定为 `text`
- `type=none`：不显示输入区，直接点运行

`fields` 里可以再挂附加控件，目前支持 `checkbox`（布尔）和 `file`（附加文件，例如字幕）。

---

## 三、plugin.py 怎么写

```python
from pathlib import Path

def handle(payload: dict, files: dict[str, tuple[str, bytes]], work_dir: Path) -> dict:
    """
    payload: 表单字段，值都是字符串（复选框是 "1"/"0"）
    files:   {字段名: (原始文件名, 文件字节)}
    work_dir: 本次运行的独立目录，临时文件写这里
    """
    f = files.get("file")
    if not f:
        return {"ok": False, "error": "没有收到文件"}

    name, data = f
    p = Path(work_dir) / ("input" + (Path(name).suffix or ".bin"))
    p.write_bytes(data)

    # …… 你的逻辑 ……

    return {
        "ok": True,
        "html": "<div>结果，直接渲染到页面右侧</div>",   # 必须
        "markdown": "",                                  # 可选
        "data": {"anything": 1},                         # 可选，结构化结果
        "artifacts": {"intent": {"score": 88}},          # 可选，产出给别的模块
    }
```

**唯一硬要求**：返回的 dict 里必须有 `ok`。`ok=False` 时带上 `error` 给前端显示。

不想写 HTML 也可以：`html` 里塞一段简单的 `<pre>` 或表格都行。

---

## 四、产物（模块之间传数据）

- 模块返回 `artifacts: {"structure": {...}}`，网关自动存起来
- 下次任意模块运行时，`payload["_artifacts"]` 里会有 `{"structure": "最新的产物ID"}`
- 按 ID 取内容：`GET /api/artifacts/<id>`
- 典型用法：模块 8 拿模块 1 的 `structure` 生成剪辑时间线

```python
def handle(payload, files, work_dir):
    aid = payload.get("_artifacts", {}).get("structure")
    if not aid:
        return {"ok": False, "error": "请先运行模块 1 产出结构表"}
    # GET /api/artifacts/<aid> 或在进程内调 artifacts.get(aid)
```

---

## 五、本地自测

```bash
# 启动网关（全部模块）
python run_all.py

# 只启动你自己的模块（8790 端口）
python modules/comment_intent/start.py
# 或者双击模块目录里的 run_module.bat

# 列出所有模块
curl http://127.0.0.1:8787/api/modules

# 单独跑你的模块接口
curl -F "file=@test.jpg" http://127.0.0.1:8787/api/modules/comment_intent/run
```

---

## 六、给你的模块加一个独立启动接口（推荐）

复制这两份文件到自己模块目录，**一个字都不用改**：

```
modules\module_1_video_deconstruct\start.py
modules\module_1_video_deconstruct\run_module.bat
```

它会读你自己目录里的 `manifest.json`，取 `id`，然后只加载你一个模块，
起在 `http://127.0.0.1:8790`。

好处：不用每次都启动别人的模块，调试快，演示时也干净。

---

## 七、注意

- 不要改 `gateway/` 里的代码，改了就影响所有人
- 临时文件只能写 `work_dir`，不要写别人模块的目录
- 模块要能「优雅降级」：缺依赖、缺模型时返回 `ok: False` + 明确原因，不要让网关崩
- 每个模块建议也提供 `mock=True` 的样例，答辩现场兜底
