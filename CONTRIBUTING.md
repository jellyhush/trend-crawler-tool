# 贡献指南

## 环境

```bash
python 3.12+
pip install -r requirements.txt
python -m modules.module_1_video_deconstruct.selftest
```

自检覆盖 mock、异常入参；真实视频用例需要自备 `samples_media/test_12s.mp4` 与 `.srt`，
缺素材时会自动跳过，不影响通过。

## 提交前自查

1. `python -m modules.module_1_video_deconstruct.selftest` 全绿
2. `python -m compileall -q gateway modules run_all.py` 无报错
3. 确认没有把 `.env`、真实 Key、原始视频、日志提交上去

## 新增一个能力模块

不需要改网关代码。在 `modules/` 下新建目录，放两个文件：

```
modules/your_module/
├── manifest.json   # 元信息：id / name / input / produces / handler
└── plugin.py       # 提供 handle(payload) -> 统一响应包
```

网关启动时扫描 `modules/*/manifest.json` 自动挂载。规范细节见 `gateway/MODULE_GUIDE.md`，
可直接复制 `gateway/_template/` 作为骨架。

### 统一响应包

```python
{
    "ok": True,
    "code": "OK",
    "data": {...},
    "markdown": "渲染好的报告",
    "error": None,
    "meta": {"elapsed_ms": 123}
}
```

失败时 `ok=False`，并给出可读的 `error.code` / `error.msg`——**错误信息要让用户能自救**，
这是本项目的硬约定。

## 代码风格

- Python 3.12，尽量写类型标注
- 一个文件一件事，避免超大函数
- 新增能力请自带 `selftest.py` 与 `mock` 样例，方便别人无 Key 验证

## PR 说明

提交信息建议写清「改了什么 / 为什么」：

```
feat(module_1): 支持按镜头切分抽帧
fix(gateway): 短链失效时返回明确提示
docs(design): 补充评分降级的设计说明
```

## Issue

- Bug：附复现步骤、Python 版本、报错原文
- 需求：说明使用场景，不要求写实现方案
