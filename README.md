# douyin-favorites-harvest · 抖音收藏内容提取与分级总结

> 用 **Firefox 自主扫码登录**，把自己的抖音收藏／指定博主内容，变成一份可以直接行动的分级分析总结。

[![Firefox](https://img.shields.io/badge/browser-Firefox-FF7139?style=flat-square&logo=firefoxbrowser&logoColor=white)](https://www.mozilla.org/firefox/)
[![Playwright](https://img.shields.io/badge/automation-Playwright-2EAD33?style=flat-square&logo=playwright&logoColor=white)](https://playwright.dev/python/)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![License](https://img.shields.io/badge/license-MIT-blue?style=flat-square)](LICENSE)

## 这个项目解决什么

抖音收藏越来越多，但“收藏了 = 学会了”往往是错觉。本项目把收藏夹（或某个博主的内容）自动化整理成：

**提取方式说明 + 🌟🌟🌟/🌟🌟/🌟 三档重要性分级 + 每篇核心提炼 + 内容画像与行动建议**

它不只会抓视频：会自动分流 **图文帖**（抓正文、配图、可选 OCR）和 **真视频**（抓音频流 → 20 秒占位流冒烟检测 → faster-whisper 转写），并在最后用机械验证关卡拦住“漏总结、占位音频、编码损坏、缓存不一致”等问题。

适合：个人知识管理、收藏夹大扫除、跟练某领域博主、备考/研究资料整理。

## v2.0.0 亮点

- **自主扫码登录，使用 Firefox 浏览器**
  - 新增 `scripts/login_douyin.py`：启动 Playwright 的**独立 Firefox 窗口**显示抖音登录二维码，用户用抖音 App 亲自扫码确认；
  - **已删除**旧版 `export_login_state.py`，不再读取系统 Firefox 的 `cookies.sqlite`，不导出、不复用你已有浏览器里的登录态；
  - 扫码成功后才保存本工具专属会话：`~/.douyin-favorites-harvest/state.json`（POSIX 权限 600，可用 `--state` / `DOUYIN_HARVEST_STATE` 覆盖）。
- **全链路 Firefox**
  - 收藏采集、图文提取、视频音频抓取全部改用 `p.firefox.launch(...)`，不再使用 Chromium/Chrome；不再伪造 Chrome UA。
- **ASR 自包含**
  - 视频转写改由脚本内置 `faster-whisper` 完成，**不再依赖外部 WorkBuddy 技能**或 `~/.workbuddy/` 路径；保留 PyAV<19 兼容检查、HF 镜像与占位音频检测。
- **可安装、可分发**
  - 提供 `requirements.txt`、`setup.ps1`、`setup.sh`，一条命令创建虚拟环境、安装依赖并下载 Playwright Firefox；
  - 新增完整 `README.md`、`LICENSE`、`CHANGELOG.md`、单元测试与 GitHub Actions CI；
  - `SKILL.md` 与 `references/pitfalls.md` 已同步更新为 Firefox 自主扫码流程。

## 工作流程

```text
用户运行 login_douyin.py
        │
        ▼
Playwright 启动独立 Firefox 窗口  ──▶  显示抖音二维码  ──▶  用户用抖音 App 扫码确认
        │                                                   （不读取系统浏览器 cookie）
        ▼
保存本工具专属会话 ~/.douyin-favorites-harvest/state.json
        │
        ▼
collect_favorites.py（Firefox 暖场 → 收藏页 → 拦截 aweme_list）
        │
        ├── 图文帖 ──▶ extract_notes.py：正文切片 + 配图下载 + 可选 OCR（断点续跑/退避）
        │
        └── 真视频 ──▶ transcribe_videos.py：抓 media-audio → 20s 占位冒烟 → faster-whisper 转写
        │
        ▼
agent 汇总为《分析总结.md》（三档分级 + 核心提炼 + 行动建议）
        │
        ▼
verify_results.py --src ./out --ids id1,id2 --summary 分析总结.md
        │
        ▼
验证报告.json（不过关不交付）
```

## 快速开始

### 环境要求

- Python **3.10+**
- 可联网的图形桌面（首次扫码必须在可见的 Firefox 窗口完成）
- 抖音 App（用于扫码）
- 仅建议处理**你自己的账号、自己的收藏或已获授权的公开内容**；请遵守抖音平台规则与所在地法律，合理控制访问频率。

### 一键安装

Windows PowerShell：

```powershell
.\setup.ps1
# 可选：指定 Python 解释器
.\setup.ps1 -Python "C:\Path\To\python.exe"
```

Linux / macOS：

```bash
bash setup.sh
# 可选：PYTHON=python3.12 bash setup.sh
```

脚本会：创建 `.venv` → 升级 pip → 安装 `requirements.txt` → 执行 `python -m playwright install firefox`。首次模型运行时会从 `hf-mirror.com` 下载 faster-whisper small（约 460MB）。

手动安装等价命令：

```bash
python -m venv .venv
# Windows: .\.venv\Scripts\Activate.ps1    Linux/macOS: source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m playwright install firefox
```

可选 OCR（识别配图里的文字）：

```bash
python -m pip install -r requirements-ocr.txt
```

### 1) Firefox 自主扫码登录

```powershell
.\.venv\Scripts\python.exe scripts\login_douyin.py
# 可调超时：--timeout 300；自定义保存路径：--out .\.state\state.json
```

- 程序会打开一个**独立的 Firefox 窗口**并进入抖音首页，必要时自动点击“登录 / 扫码登录”；
- 请在该 Firefox 窗口里用抖音 App 扫描二维码并确认；
- 成功后终端会提示 `[OK] 扫码登录成功`，登录态保存到 `~/.douyin-favorites-harvest/state.json`；
- **不会读取、导出或复用你系统中已有 Firefox / Chrome 的登录 cookie**；请勿在无图形界面的服务器上执行首次扫码。

### 2) 采集收藏列表

```powershell
.\.venv\Scripts\python.exe scripts\collect_favorites.py --limit 8 --out .\out
# 可选：--author "某作者" 精确过滤；--headless 登录后无头运行 Firefox
```

输出：

- `out/收藏数据.json`：`id / title / author / link`，按接口 `aweme_list` 返回顺序；
- `out/收藏清单.md`：可读表格。

### 3) 图文帖提取

```powershell
.\.venv\Scripts\python.exe scripts\extract_notes.py --from-list .\out\收藏数据.json --author "某作者" --out .\out\notes --limit 8
# 或指定 id：--ids id1,id2 --out .\out\notes
```

特性：同一 Firefox 会话暖场后逐条访问；正文就绪重试；`.done.json` 断点续跑；连续失败 2 次冷却 90s 并重新暖场；配图下载到 `NN_<id>/配图/`；安装可选 OCR 后写 `配图OCR.txt`。

### 4) 真视频转写

```powershell
.\.venv\Scripts\python.exe scripts\transcribe_videos.py --check
.\.venv\Scripts\python.exe scripts\transcribe_videos.py --ids id1,id2 --out .\out\videos
```

- 环境自检：PyAV<19、faster-whisper、imageio-ffmpeg、httpx、playwright、ffmpeg、模型缓存提示；
- 只下载 `media-audio` 音频流；先转写前 20 秒判断“请订阅/点赞/转发/打赏”等占位音频，命中即改走图文路线；
- 完整转写使用内置 faster-whisper `small`（可用 `--model` 更换），写 `NN_<id>/transcript_plain.txt`；
- 镜像变量默认 `HF_ENDPOINT=https://hf-mirror.com`、`HF_HUB_DISABLE_XET=1`，可自行覆盖。

### 5) 生成 HTML 阅读版（仅在明确需要时）

```powershell
.\.venv\Scripts\python.exe scripts\build_html_report.py --src .\out --title "我的抖音收藏分析" --summary .\分析总结.md
```

### 6) 验证闭环

```powershell
.\.venv\Scripts\python.exe scripts\verify_results.py --src .\out --ids id1,id2 --summary .\分析总结.md
```

输出 `out/验证报告.json`；覆盖目录/正文/占位词/编码/缓存/HTML（可选）/分析总结分级与行动建议。验证不通过时退出码为 1，不应交付。

## 命令速查

| 脚本 | 作用 | 关键参数 |
| --- | --- | --- |
| `scripts/login_douyin.py` | Firefox 自主扫码登录（唯一登录入口） | `--out`、`--timeout` |
| `scripts/collect_favorites.py` | 采集收藏列表 | `--limit`、`--author`、`--out`、`--state`、`--headless` |
| `scripts/extract_notes.py` | 图文帖正文/配图提取 | `--ids` / `--from-list`、`--author`、`--limit`、`--out`、`--headless` |
| `scripts/transcribe_videos.py` | 视频音频抓取 + 转写 | `--check`、`--ids`、`--out`、`--model`、`--headless` |
| `scripts/build_html_report.py` | 生成单文件 HTML 阅读版 | `--src`、`--title`、`--summary` |
| `scripts/verify_results.py` | 质量验证闭环 | `--src`、`--ids`、`--html`、`--summary` |

采集/提取/转写脚本默认启动**可见 Firefox**（登录后更稳）；确认当前扫码登录态有效时，可自行加 `--headless` 静默运行。首次登录脚本不提供无头模式。

## 数据与安全

| 路径 | 内容 | 是否应提交 |
| --- | --- | --- |
| `~/.douyin-favorites-harvest/state.json` | 本工具扫码后保存的会话（含 cookie 凭证） | ❌ 绝不；已加入 `.gitignore` 并提示 600 权限 |
| `out/` / `douyin_favorites/` | 采集结果、正文、配图、音频、验证报告 | ❌ 本地中间产物 |
| `.venv/` | 虚拟环境 | ❌ |
| `.env` | 预留本地配置 | ❌ |

- 本工具不会保存账号密码，也不会绕过扫码；二维码过期/登录态失效时重新运行 `login_douyin.py` 即可。
- 请勿把 `state.json` 发给他人或提交到仓库；不用时可直接删除该文件。
- 抓取到的内容可能受版权保护，仅供个人学习研究；由内容生成的分析总结请自行核实事实。

## 上架与分发

- **GitHub Release**：版本 `v2.0.0`，包含变更说明与源码归档，仓库已配置 topics（如 `douyin`、`firefox`、`asr`、`playwright`、`python`、`skill`、`automation` 等）。
- **作为 Agent Skill 分发**：仓库根目录的 `SKILL.md` 含 `name`、`description` 与完整操作流程，可直接导入支持 `SKILL.md` 的技能市场/客户端（如 WorkBuddy、Claude Code 等支持该约定的工具）；具体市场是否可收录以各平台审核规则为准。
- **二次开发**：脚本全部为普通 Python，核心逻辑在 `scripts/`；欢迎通过 Issue / PR 反馈。

## 测试与当前验证状态

单元测试不需要真实抖音账号或浏览器：

```bash
python -m unittest discover -s tests -v
# 或 python -m pytest -q
```

CI 还会执行全部脚本的 `compileall` 语法检查。

> **诚实说明**：v2.0.0 的改造已完成静态检查、纯逻辑单元测试与发布；由于构建环境没有可用图形桌面/Playwright 浏览器，**未在本机实际完成真实扫码登录、收藏抓取与 ASR 在线端到端验证**。首次使用时请先按“扫码登录 → 采集少量条目 → 图文/视频各测 1 条”的顺序小流量验证；如遇页面选择器变更导致二维码入口没自动点开，请直接在打开的 Firefox 窗口里手动点击登录并选择扫码即可。

## 目录结构

```text
douyin-favorites-harvest/
├── SKILL.md                     # Agent Skill 说明（Firefox 自主扫码流程）
├── README.md / LICENSE / CHANGELOG.md
├── requirements.txt / requirements-ocr.txt
├── setup.ps1 / setup.sh         # 一键安装
├── .github/workflows/ci.yml     # 单元测试 + 语法检查
├── scripts/
│   ├── common.py                # Firefox 启动 / 登录检测 / state 保存
│   ├── login_douyin.py          # Firefox 自主扫码登录
│   ├── collect_favorites.py
│   ├── extract_notes.py
│   ├── transcribe_videos.py
│   ├── build_html_report.py
│   └── verify_results.py
├── references/pitfalls.md       # 20 条实战踩坑记录（v2 已更新）
└── tests/test_core.py           # 纯逻辑单元测试
```

## License

[MIT](LICENSE) © 2026 wangcyuyan
