# 更新日志

本项目遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/) 风格。

## [2.0.0] - 2026-12-21

### 新增

- `scripts/login_douyin.py`：使用 Playwright 启动**独立 Firefox 窗口**，由用户用抖音 App 自主扫码登录；不读取、不复用系统浏览器已有 cookie 或旧登录态。
- `scripts/common.py`：统一 Firefox 启动（`launch_firefox`）、登录检测（`has_douyin_login`）、登录态安全保存（`save_state_secure`，POSIX 600）。
- `transcribe_videos.py` 内置 faster-whisper 完整转写，不再依赖外部 WorkBuddy `douyin-video-transcript` 技能；模型懒加载复用。
- `requirements.txt` / `requirements-ocr.txt`、`setup.ps1`、`setup.sh` 一键安装脚本。
- 完整 `README.md`、`LICENSE`（MIT）、`CHANGELOG.md`、`tests/test_core.py` 与 GitHub Actions CI。
- `--headless` 可选参数（采集/提取/视频脚本；首次扫码登录不支持无头）。

### 变更

- 全部浏览器自动化从 Chromium（`channel="chrome"`）切换为 **Playwright Firefox**；移除伪造 Chrome UA 与 Chrome 专用启动参数。
- 默认登录态路径迁移到 `~/.douyin-favorites-harvest/state.json`，支持 `--state` / `DOUYIN_HARVEST_STATE` 覆盖。
- 日志统一为 `[INFO]/[OK]/[ERROR]/[WARN]`，并配置 UTF-8 控制台输出，避免 Windows GBK 终端编码异常。
- `SKILL.md`、`references/pitfalls.md` 同步改为 Firefox 自主扫码流程，移除“免扫码 / 读取 cookies.sqlite”说明。
- `collect_favorites.py`、`extract_notes.py`、`transcribe_videos.py` 补充缺少登录态时指向 `login_douyin.py` 的提示，并在失效时不再静默覆盖 state。

### 移除

- 删除 `scripts/export_login_state.py`（旧版遍历 Firefox Profiles 读取 `cookies.sqlite` 导出登录态的逻辑）。
- 移除对 `~/.workbuddy/.cache/.../state.json`、`~/.workbuddy/skills/douyin-video-transcript` 的运行时依赖。

### 验证状态

- 已通过：`python -m compileall -q scripts tests`（全部脚本语法编译）、`python -m unittest discover -s tests -v`（纯逻辑单元测试）。
- 未在本构建环境执行：真实抖音账号扫码、收藏抓取、真实视频 ASR 在线端到端测试（环境无可用图形桌面与 Playwright 浏览器）；首次使用请小流量验证。
