# video_frame

**跑法**：`python -m modules.video_frame.selftest --mock`（断网可跑）；真实抽帧加 `VIDEO_URL=<直链>`。
**依赖**：`pip install imageio-ffmpeg pillow httpx`；ffmpeg 只用 imageio-ffmpeg 自带二进制，不调用系统命令。
**失败表现**：拿不到数据一律 `ok=False` + 人话原因（≤60 字），画面字段缺失给 `None` 并标 `degraded`，绝不编造。
**真实取详情**：需要 `shared.browser.with_page` 的登录态；没有则 `degraded=["browser_unavailable"]`。
**产物位置**：临时文件、帧图、九宫格都写在 `TEMP` 常量下（本机兜底为模块内 `.tmp/`）。
