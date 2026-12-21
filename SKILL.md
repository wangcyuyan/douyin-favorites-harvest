---
name: douyin-favorites-harvest
description: >-
  抖音收藏/主页内容提取与分级总结（图文帖+视频通吃）。当用户要求“提取我的抖音收藏”“扒某博主内容做总结”“分析我收藏的XX类视频”时使用。使用 Playwright 启动独立 Firefox 浏览器，由用户在 Firefox 窗口自主用抖音 App 扫码登录（不复用、不读取系统 Firefox/Chrome 的 cookies.sqlite 与旧登录态）；接口顺序采集收藏列表，自动识别图文帖/视频并分别提取（图文抓正文+配图、视频走 faster-whisper 语音识别），最终交付物为分级分析总结.md（🌟🌟🌟/🌟🌟/🌟 + 行动建议），提取产物均为中间产物。内嵌踩坑预检清单、断点续跑、风控退避与机械验证闭环。
agent_created: true
---

# 抖音收藏内容提取（douyin-favorites-harvest v2）

把用户抖音收藏（或指定博主内容）变成**一份分级分析总结**：提取方式说明 + 🌟🌟🌟/🌟🌟/🌟 分级 + 每篇核心提炼 + 内容画像与行动建议。正文/配图提取只是手段，是中间产物。

> 历史版本（2026-12-08）在旧版 Chrome 流程上记录过 8/8 成功率。**v2.0.0（2026-12-21）已切换为 Firefox 自主扫码登录与内置 faster-whisper ASR**；当前版本请以你的账号与实际网络环境实测为准，未实测前不要宣称成功率。

---

## ⛔ 第零步：任务开启前的必问清单（Pre-flight）

**触发方式：用户只需说「调用 douyin-favorites-harvest」+ 一句目标（如“提取我的抖音收藏”）。
agent 必须先一次列出下面全部问题请用户作答（允许用户直接回“都按默认”），答完先复述一遍理解再动手。**

### 默认约定（提问时先亮出来，用户确认或改）

- **交付物：只要一份《分析总结.md》**——首次样式：提取方式说明 + 🌟🌟🌟/🌟🌟/🌟 三档分级 + 每篇核心提炼 + 内容画像与行动建议。**不要 HTML、不交正文/配图文件**（pitfalls #19 #20）。
- **中间产物**：正文/配图/OCR/音频交付后移入回收区，只留总结（pitfalls #20）。
- **验证**：跑 `verify_results.py --summary 分析总结.md`，不过不许交付（pitfalls #19）。
- **登录方式**：运行 `login_douyin.py`，在**独立 Firefox 窗口**里用抖音 App 自主扫码；**绝不读取/导出/复用**用户系统浏览器里的 cookie 或旧登录态。任务结束按第 4 问决定是否删除登录态文件（含凭证，默认建议删）。

### 必问清单

| # | 必问 | 为什么（踩坑背景） |
|---|---|---|
| 0 | **交付物确认**：上面四条默认约定对吗？要 HTML / 要留提取物吗？ | ❌ 漏总结、自加配图/HTML 会被打回（#19 #20） |
| 1 | **提取范围**：收藏全部？前 N 条？还是“前 N 条中只要某作者”？ | ❌ 首跑没确认范围，把无关视频全抓了，整批白跑 |
| 2 | **作者过滤**：要不要按作者筛选？给作者昵称精确匹配 | ❌ DOM 顺序≠视觉顺序，凭“前几条”猜会漏目标作者 |
| 3 | **内容形态预判**：目标博主发的是图文帖还是口播视频？不确定就先采 1 条看页面（默认执行） | ❌ 卡兹克 8 条全是图文帖，ASR 整条链路白搭 |
| 4 | **清理边界**：回收区是“确认后彻底清空”还是“先留着”？登录态文件删不删？ | ❌ 默认保留含凭证的登录态文件，用户要求二次清理 |
| 5 | **磁盘预算**（仅走视频 ASR 路线时问）：先跑 `python scripts/transcribe_videos.py --check` 自检依赖与模型缓存（首次模型约 460MB） | ❌ 首次跑卡在默认源无输出 |

**用户确认完毕后，先复述一遍理解（一句话），再开工。**

---

## 流程总览（六阶段）

```
[0] Pre-flight 必问清单（上表）
    ↓
[1] 登录：启动独立 Firefox 窗口 → 用户自主用抖音 App 扫码
    ↓
[2] 收藏列表采集：Firefox 暖场 → 收藏页 → 接口拦截（权威顺序+作者名）
    ↓
[3] 类型分流：图文帖 → 抓正文+配图（断点续跑）；真视频 → 音频流 → 冒烟检测 → 内置 faster-whisper ASR
    ↓                    ↘ 连续失败 2 次 → 自动冷却 90s 再暖场重试
[4] ★ 最终交付物只有一份：分析总结.md（提取方式说明 + 重要性分级
    🌟🌟🌟/🌟🌟/🌟 + 每篇核心提炼 + 内容画像与行动建议），全程内容视角行文，
    **禁止出现流水线术语**（“机械化验证/阶段N/已内嵌HTML”这类工程话不许进总结）
    ↓
[4.5] ★ 验证闭环：python scripts/verify_results.py --src ./out --ids id1,id2 --summary 分析总结.md
       （覆盖率/正文质量/占位词/编码/缓存一致 + ★分析总结分级+行动建议），不过关不许交付
       （--html 仅在用户明确要 HTML 时才用）
    ↓
[5] 清理：transcript_plain.txt、配图/、配图OCR.txt、HTML 全是中间产物，
    按 Pre-flight 第 4 问约定移入回收区或保留；登录态按约定删除
```

### 交付物定义（最高优先）

- **用户要的 = 分析总结 + 重要性判断**。提取（正文/配图/OCR）只是手段，提取产物永远是中间产物，不是交付物。
- 反例（已犯）：把“提取产物 + HTML 阅读版”当交付物，总结漏交——根因是验证关卡对着流水线产出写，而不是对着用户验收标准写。
- 教训：**关卡清单必须来自“用户要什么”，不是“流水线能产什么”**。

### 三阶段阶梯（设计定位）

- **阶段一 · 提示词清单**：SKILL.md 写清“该怎么做”（菜谱层）。
- **阶段二 · 真实代码**：确定性步骤固化为脚本（登录/采集/正文/ASR/验证）。
- **阶段三 · 验证闭环**：执行完必须跑 `verify_results.py`，由机械规则判定并落盘 `验证报告.json`——**没有验证报告的任务不算完成**；要总结时必须带 `--summary`。

---

## 阶段 1：登录（Firefox 自主扫码）

**唯一登录方式：**

```bash
# 首次运行前安装依赖（见 README 的 setup 脚本 / requirements.txt）
python -m playwright install firefox
python scripts/login_douyin.py                  # 打开 Firefox 窗口显示二维码
# 可选参数: --out <state.json> --timeout 300
```

1. `login_douyin.py` 用 Playwright 启动**独立 Firefox 浏览器窗口**（全新临时 Profile，不加载系统浏览器数据）。
2. 自动打开 `https://www.douyin.com/`，必要时点击“登录/扫码登录”，把二维码展示在 Firefox 窗口。
3. **用户用自己的抖音 App 扫码并在手机上确认**（工具不接触账号密码、不读取短信）。
4. 检测到 `sessionid` / `sessionid_ss` 后，保存会话到本机：
   `~/.douyin-favorites-harvest/state.json`（可用环境变量 `DOUYIN_HARVEST_STATE` 或 `--out` 覆盖），POSIX 下 `chmod 600`。
5. 默认等待 300 秒；需要图形桌面。**扫码必须在可见窗口完成**，不要加无头参数。

**明确禁止 / 已移除：**
- ❌ 不再提供、也不再调用 `export_login_state.py`；
- ❌ 不读取 `%APPDATA%/Mozilla/Firefox/Profiles/*/cookies.sqlite`，不复用用户已有 Firefox/Chrome 登录态；
- ❌ 不依赖外部 `douyin-video-transcript` 技能的 `login`（旧版弹 Chrome）；
- ⚠️ 登录态文件含凭证：仅存本机、绝不外发、绝不提交 git；任务结束按 Pre-flight 第 4 问删除。

## 阶段 2：收藏列表采集（Firefox）

```bash
python scripts/collect_favorites.py --limit 8 [--author 某作者] --out ./out [--headless]
```

1. **先暖场**：通过共享模块 `scripts/common.py` 的 `launch_firefox()` 启动**独立 Firefox**（默认可见；登录后可加 `--headless` 可选无头），先访问 `douyin.com` 首页 → 再进收藏页。冷启动直连会被风控空转。
2. 若提示登录失效，重新运行 `python scripts/login_douyin.py` 扫码；不要尝试从系统浏览器导 cookie。
3. **接口拦截为权威**：监听 JSON 响应，取 `aweme_list` 的 `aweme_id / desc / author.nickname`。接口返回顺序 = 页面展示顺序，作者名只认接口。
4. DOM 兜底选择器必须含 `a[href*="/video/"], a[href*="/note/"], a[href*="/shortvideo/"]`（❌ 只匹配 `/video/` 会漏图文帖）。
5. 滚动节流：每轮 `mouse.wheel(0,1600)` + 2 秒等待，连续 8~10 轮无新增即停。
6. 输出：`<out>/收藏数据.json`、`<out>/收藏清单.md`。

## 阶段 3：类型分流（关键决策点）

**判断标准（按优先级）：**
- 详情页 20 秒内拦到 `douyinvod` / `/video/tos/` 真流（且不含 `douyinstatic`）→ **视频**
- 页面出现「阅读需要X分钟」或正文远长于标题 → **图文帖**
- 拿不准 → 截图给用户看一眼

**❌ 致命坑：抖音对图文帖只发占位音频**（“请订阅、点赞、转发、打赏”循环 TTS）。
识别到文案只有这句 → 占位流，立刻切图文路线，**不要继续调 ASR**。

### 3a. 图文帖路线（extract_notes.py，Firefox）

```bash
python scripts/extract_notes.py --from-list ./out/收藏数据.json --author 某作者 --out ./out/notes [--headless]
python scripts/extract_notes.py --ids id1,id2 --out ./out/notes [--headless]
```

1. **同一个受信任的 Firefox 会话连续访问**（暖场后逐条 goto），不要每条新开浏览器实例——❌ 每条新开实例会被风控只发占位流。
2. 渲染就绪判定：body 含「获赞」且**不含**「视频数据加载中」，或出现「阅读需要」；不就绪就重试（最多 5 次）。
3. **断点续跑**：输出目录下 `.done.json` 记录已提取条目（id→字数），重跑自动跳过。
4. **风控自动退避**：连续 2 次提取失败 → 冷却 90 秒并重暖场（首页→收藏页）再继续；单条最多 5 次尝试。
5. **配图下载**：图文帖的图片抓进 `NN_<id>/配图/`（关键信息常在配图截图里：表格/代码/对比图）。
6. **OCR（可选增强）**：装了 `rapidocr_onnxruntime` 时自动识别配图文字存 `配图OCR.txt`；未装跳过并提示，不强制安装。
7. 正文切片：起点=`阅读需要\d+分钟` 之后（兜底 `粉丝…获赞…已关注` 整块，❌ 别切到侧栏下载横幅）；终点=最早出现的评论区标记（`\d+[月天小时]前·` / `条评论` / `推荐视频` / `展开\d+条回复`）。
8. **页面 evaluate 会撞 SPA 导航**（`Execution context was destroyed`）→ 用 `locator("body").inner_text` + 重试循环包住，不要裸调 evaluate。

### 3b. 真视频路线（transcribe_videos.py，Firefox + 内置 ASR）

```bash
python scripts/transcribe_videos.py --check                # 环境自检（首次必跑）
python scripts/transcribe_videos.py --ids id1,id2 --out ./out/videos [--headless] [--model small]
```

1. **环境自检**：
   - **PyAV 必须 `av<19`**（faster-whisper 1.2.x 与 av 19 不兼容，❌ `metadata_errors` TypeError）。
   - 模型走国内镜像：脚本默认 `HF_ENDPOINT=https://hf-mirror.com` + `HF_HUB_DISABLE_XET=1`。
   - 依赖全部在 `requirements.txt`（Playwright、httpx、imageio-ffmpeg、faster-whisper、av<19）；**不再需要外部 WorkBuddy 技能**，ASR 由脚本内 `faster-whisper` 直接完成。
2. **占位流检测前移（冒烟测试）**：下载音频后，先只转写**前 20 秒**——出现“订阅/点赞/转发/打赏/关注”任一关键词或空文本 → 判占位，直接跳过整段 ASR 并提示改走图文路线。
3. 音频流优先：候选里找 `media-audio` 地址单独下载（ASR 只需要声音）；需要画面时 ffmpeg `-map 0:v:0 -map 1:a:0 -c copy` 合并。
4. URL 过滤：含 `douyinstatic` / `tos-cn-ve-2774` 一律跳过。
5. grab 被反爬拦截 → 确认已扫码登录、Firefox 会话暖场后重试；首次下载模型需网络。

## 阶段 4：产出（唯一交付物 = 分析总结.md）

**分析总结.md 是本 skill 的最终交付物**：

1. 开头引用块：提取方式说明（图文帖逐字提取/视频 ASR）+ 原文存放路径 + 提取日期。
2. `## 📊 重要性分级`：🌟🌟🌟 重要（方法/系统级）→ 🌟🌟 一般重要（资源/生态级）→ 🌟 娱乐/个人向。
3. 每篇：`**NN《标题》（日期）**` + 核心一句话 + 关键细节，结合用户背景给“对你的价值”。
4. `## 🧭 内容画像与阅读建议`：收藏结构一句话 + 建议动作顺序。
5. **全程内容视角行文**，禁止流水线术语（“机械化验证/阶段N/OCR挖出”这类工程话不进总结）；配图/OCR 里有价值的内容直接写进总结。

HTML 阅读版：**仅在用户明确要时**才产出（`build_html_report.py`，可加 `--summary`）。

## 阶段 5：清理（中间产物按 Pre-flight 第 4 问处理）

**默认（用户没要提取物时）**：只留 `分析总结.md`，`transcript_plain.txt`、`配图/`、`配图OCR.txt`、HTML、`收藏清单.md` 全部移入回收区。
**用户要留提取物时**：保留 `transcript_plain.txt` × N、`分析总结.md`、`收藏清单.md`。
按约定处理：page.png / meta.json / 音视频中间产物 / **登录态 json（含凭证，防泄露，建议必须删）**。
可选大项（需用户点头才删）：Whisper 模型缓存 ~460MB、本任务 pip 安装的依赖包。

---

## 依赖与工具清单

| 用途 | 工具 | 关键参数 |
|---|---|---|
| 浏览器自动化 | **Playwright Firefox**（`p.firefox.launch`） | 首次登录可见窗口；登录后采集可用 `--headless` 可选 |
| 登录方式 | **独立 Firefox 自主扫码**（`login_douyin.py`） | 保存 storage_state；不读取 cookies.sqlite / 旧登录态 |
| 媒体下载 | httpx stream | Header 必带 `Referer: https://www.douyin.com/`、Firefox UA |
| 音视频处理 | imageio_ffmpeg 自带 ffmpeg | 合并 `-c copy` |
| 语音识别 | **faster-whisper small（脚本内置）** | `av<19`、`HF_ENDPOINT=hf-mirror`、`HF_HUB_DISABLE_XET=1` |
| OCR（可选） | rapidocr_onnxruntime | 未安装自动跳过，只存原图 |
| 安装 | `setup.ps1` / `setup.sh` 或 `pip install -r requirements.txt` | 安装后 `python -m playwright install firefox` |

## 已证伪路径（不要再试）

| 方法 | 结果 |
|---|---|
| 未登录采集收藏/博主全量 | 硬截断 ~28 条 |
| 冷启动直连视频页/主页 | 不渲染、不发接口请求 |
| 每条视频新开浏览器实例 | 风控只发 douyinstatic 占位流 |
| 图文帖走 ASR | 只能得到“请订阅点赞转发”占位音频 |
| av 19.x + faster-whisper | `metadata_errors` TypeError |
| 读取系统 Firefox cookies.sqlite / 复用旧登录态（v2 已移除） | 违反本工具登录约定；统一改用 Firefox 自主扫码 |

## 捆绑资源

```
douyin-favorites-harvest/
├── SKILL.md                     ← 本文件
├── README.md / LICENSE / CHANGELOG.md
├── requirements.txt / requirements-ocr.txt
├── setup.ps1 / setup.sh         ← 一键建 venv + 装依赖 + 装 Playwright Firefox
├── scripts/
│   ├── common.py                # Firefox 启动、登录检测、state 安全保存
│   ├── login_douyin.py          # ★ Firefox 自主扫码登录（唯一登录入口）
│   ├── collect_favorites.py     # 收藏列表采集（Firefox；接口顺序+作者名+--author）
│   ├── extract_notes.py         # 图文提取（Firefox；断点续跑+风控退避+配图下载+可选OCR）
│   ├── transcribe_videos.py     # 视频 ASR（Firefox；自检+占位冒烟+内置 faster-whisper）
│   ├── build_html_report.py     # 暗色主题单文件 HTML 阅读版（仅在用户要求时）
│   └── verify_results.py        # ★ 验证闭环：质量关卡 + 验证报告.json
├── references/
│   └── pitfalls.md              # 走错全记录（20 条错误→现象→修正→结果）
└── tests/
    └── test_core.py             # 纯逻辑单元测试（无需真实浏览器/账号）
```
