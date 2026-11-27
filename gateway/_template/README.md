# 模块模板 · 怎么接入别人的模块

> 四步：**放代码 → 写名片 → 写适配器 → 重启**。
> 不用改 `gateway/` 里任何一行。

---

## 第 1 步：把队友的代码放进来

```
modules\module_6_comment_intent\        ← 新建一个文件夹，名字随意（英文小写下划线）
├── core.py        队友原来的代码，原样放，不要改他的逻辑
└── ...
```

**原则：只包一层，不改他的代码。** 这样他以后更新代码，你直接覆盖 `core.py` 就行。

---

## 第 2 步：写 manifest.json（名片）

复制 `modules\_template\manifest.json`，改这几项：

```json
{
  "id": "comment_intent",                       // 英文唯一，和文件夹名一致最好
  "module_no": 6,                               // 决定左侧排序
  "name": "评论区采样与购买意向评级",              // 显示的名字
  "group": "多模态组",                           // 分组，决定放哪一类
  "icon": "💬",                                  // 一个 emoji
  "desc": "抓评论区，给每条评论打购买意向分",       // 显示在标题下
  "status": "ready",
  "owner": "张三",
  "handler": "modules.module_6_comment_intent.plugin:handle",   // ← 改成你的路径

  "input": {
    "type": "file",                             // file | text | none
    "key": "file",                              // 上传字段名，plugin 里按这个名字取
    "accept": "image/*",
    "hint": "支持 jpg / png",
    "fields": [
      { "key": "threshold", "label": "严格模式", "type": "checkbox", "default": false }
    ]
  },

  "produces": [{ "key": "intent", "name": "意向评级" }]
}
```

**`handler` 怎么写**：`包路径:函数名`
- 文件夹叫 `module_6_comment_intent`，里面 `plugin.py` 有 `handle` 函数
- 就写 `"modules.module_6_comment_intent.plugin:handle"`

---

## 第 3 步：写 plugin.py（适配器）

复制 `modules\_template\plugin.py`，只需要改第 4 步那一行：

```python
# 原来：自己造一个假结果
result = {"score": 88}

# 改成：调队友的函数
from modules.module_6_comment_intent.core import analyze
result = analyze(str(saved), threshold=threshold)
```

其他部分（取文件、取参数、返回）**基本不用动**。

---

## 第 4 步：重启，验证

```bash
# 1. 重启工作台
python run_all.py

# 2. 看模块列表里有没有它
curl http://127.0.0.1:8787/api/modules

# 3. 单独试跑
curl -F "file=@test.jpg" http://127.0.0.1:8787/api/modules/comment_intent/run
```

浏览器打开 http://127.0.0.1:8787，左侧分组里就会出现这一项。

---

## 不同形态的模块怎么接

| 队友的模块是… | 怎么改 |
|---|---|
| **纯计算**（输入文字，输出结果） | `input.type` 设 `"text"`，从 `payload["text"]` 取 |
| **处理文件**（图片/视频/文档） | `input.type` 设 `"file"`，从 `files["file"]` 取字节 |
| **无输入，直接跑** | `input.type` 设 `"none"`，右侧不显示输入区 |
| **要调外部 API** | 在 `handle` 里直接 requests，超时自己控制，失败返回 `ok: False` |
| **很慢（>30 秒）** | 先返回 `ok: True` + "处理中"，前端轮询（参考模块 1 的 `async_mode`） |
| **返回结果很长** | `html` 里自己拼表格；或用 `markdown` 字段 |

---

## 常见错误对照

| 现象 | 原因 | 怎么修 |
|---|---|---|
| 左侧没有这个模块 | manifest 没被扫到 | 确认文件名是 `manifest.json`、在 `modules/<名字>/` 下、没以 `_` 开头 |
| 显示了但标「待接入」 | `status` 不是 `ready` | 改成 `"ready"` |
| 点运行报「处理器缺失」 | `handler` 路径写错 | 格式必须是 `"包.路径:函数名"`，冒号是英文冒号 |
| 报 `ModuleNotFoundError` | 路径层级不对 | 包路径从 `modules` 开始写，例如 `modules.module_6_xxx.plugin` |
| 页面显示空白 | `html` 返回空 | `html` 必须是非空字符串 |
| 点运行没反应 | 模块抛异常被吞 | 看黑窗口里的报错，或先 `python -c "import 你的模块"` 单独试 |

---

## 两条铁律

1. **不要改 `gateway/`** —— 改了会影响所有人的模块
2. **不要写别人的目录** —— 临时文件只写 `work_dir`，它是每次运行独立的文件夹
