---
name: douyin-favorites-harvest
description: 抖音收藏/主页内容提取与总结（图文帖+视频通吃）。当用户要求"提取我的抖音收藏""扒某博主内容做总结""分析我收藏的XX类视频"时使用。一句话调用即先走 Pre-flight 提问（交付物默认=分级分析总结.md，不要HTML）。复用 Firefox cookie 登录态免扫码，接口顺序采集收藏列表，自动识别图文帖/视频并分别提取（图文抓正文+配图、视频走语音识别），最终交付物=分级分析总结.md（🌟🌟🌟/🌟🌟/🌟+行动建议），提取产物均为中间产物。内嵌踩坑预检清单、断点续跑、风控退避、机械验证闭环。
agent_created: true
---

# 抖音收藏内容提取（douyin-favorites-harvest）

把用户抖音收藏（或指定博主内容）变成**一份分级分析总结**（提取方式说明 + 🌟🌟🌟/🌟🌟/🌟 分级 + 每篇核心提炼 + 内容画像与行动建议）。正文/配图提取只是手段，是中间产物。
2026-12-08 全流程实测验证：8/8 成功率，零扫码登录。

---

## ⛔ 第零步：任务开启前的必问清单（Pre-flight）

**触发方式：用户只需说「调用 douyin-favorites-harvest」+ 一句目标（如"提取我的抖音收藏"）。
agent 必须先一次列出下面全部问题请用户作答（允许用户直接回"都按默认"），答完先复述一遍理解再动手。**

### 默认约定（提问时先亮出来，用户确认或改）

- **交付物：只要一份《分析总结.md》**——首次样式：提取方式说明 + 🌟🌟🌟/🌟🌟/🌟
  三档分级 + 每篇核心提炼 + 内容画像与行动建议。**不要 HTML、不交正文/配图文件**（pitfalls #20）。
- **中间产物**：正文/配图/OCR/音频交付后移入回收区，只留总结（pitfalls #20）。
- **验证**：跑 `verify_results.py --summary 分析总结.md`，不过不许交付（pitfalls #19）。
- **登录态**：Firefox cookie 免扫码；任务结束**删除登录态文件**（含 cookie 防泄露）。

### 必问清单

| # | 必问 | 为什么（踩坑背景） |
|---|---|---|
| 0 | **交付物确认**：上面四条默认约定对吗？要 HTML / 要留提取物吗？ | ❌ 交付物形态没开工前钉死，导致只交提取产物漏总结、自加配图/HTML 被打回（#19 #20） |
| 1 | **提取范围**：收藏全部？前 N 条？还是"前 N 条中只要某作者"？ | ❌ 首跑没确认范围，把游戏教学、动漫等无关视频全抓了，整批白跑 |
| 2 | **作者过滤**：要不要按作者筛选？给作者昵称精确匹配 | ❌ DOM 顺序≠页面视觉顺序，凭"前几条"猜会漏掉目标作者 |
| 3 | **内容形态预判**：目标博主发的是图文帖还是口播视频？不确定就先采 1 条看页面（默认执行） | ❌ 卡兹克 8 条全是图文帖，语音识别整条链路白搭（PyAV 降级、模型下载全做了无用功） |
| 4 | **清理边界**：回收区是"确认后彻底清空"还是"先留着"？登录态文件删不删？ | ❌ 默认保留了脚本和含 cookie 的登录态文件，用户要求二次清理 |
| 5 | **磁盘预算**（仅走视频 ASR 路线时问）：先跑 `transcribe_videos.py --check` 自检依赖与模型缓存 | ❌ 首次跑依赖卡在默认 PyPI 源 27 分钟无输出 |

**用户确认完毕后，先复述一遍理解（一句话），再开工。**

---

## 流程总览（六阶段）

```
[0] Pre-flight 必问清单（上表）
    ↓
[1] 登录态：Firefox cookie 导出（免扫码，首选）/ 技能 login 扫码（备选）
    ↓
[2] 收藏列表采集：暖场 → 收藏页 → 接口拦截（权威顺序+作者名）
    ↓
[3] 类型分流：图文帖 → 抓正文+配图（断点续跑）；真视频 → 音频流 → 冒烟检测 → ASR
    ↓                    ↘ 连续失败 2 次 → 自动冷却 90s 再换会话重试
[4] ★ 最终交付物只有一份：分析总结.md（首次样式：提取方式说明 + 重要性分级
    🌟🌟🌟/🌟🌟/🌟 + 每篇核心提炼 + 内容画像与行动建议），全程内容视角行文，
    **禁止出现流水线术语**（"机械化验证/阶段N/已内嵌HTML"这类工程话不许进总结）
    ↓
[4.5] ★ 验证闭环：verify_results.py --summary 分析总结.md（覆盖率/正文质量/
      占位词/编码/缓存一致 + ★分析总结分级+行动建议），不过关不许交付
      （--html 仅在用户明确要 HTML 时才用）
    ↓
[5] 清理：transcript_plain.txt、配图/、配图OCR.txt、HTML 全是**中间产物**，
    用户不要就移入回收区，只留分析总结.md（按 Pre-flight 第 4 问的约定执行）
```

### 交付物定义（2026-12-08 走偏修正，最高优先）

- **用户要的 = 分析总结 + 重要性判断**。提取（正文/配图/OCR）只是**手段**，
  提取产物永远是中间产物，不是交付物。
- 反例（已犯）：把"提取产物 + HTML 阅读版"当成交付物，总结反而漏交——
  根因是验证关卡对着流水线产出写，而不是对着用户验收标准写。
- 教训：**关卡清单必须来自"用户要什么"，不是"流水线能产什么"**。

### 三阶段阶梯（本 skill 的设计定位）

- **阶段一 · 提示词清单**：SKILL.md 写清"该怎么做"（菜谱层）。
- **阶段二 · 真实代码**：确定性步骤全部固化成脚本（料理机层）——登录态导出、
  列表采集、正文提取、ASR 都不靠 LLM 现场发挥。
- **阶段三 · 验证闭环**：执行完必须跑 `verify_results.py`，由机械规则判定
  通过与否并落盘 `验证报告.json`——**没有验证报告的任务不算完成**。
  用户要总结/分级时必须加 `--summary 分析总结.md`：检查存在性、≥500 字、
  含分级标记（🌟/重要+一般）、含行动建议——**只交提取产物会被机械关卡拦截**。

---

## 阶段 1：登录态（免扫码）

**首选：Firefox cookie 导出**（用户 Firefox 登录过抖音网页版时）：

```bash
python scripts/export_login_state.py --out <state.json>
```

1. 自动遍历 Firefox Profiles，选 douyin cookie 最多且含 sessionid 的那个。
2. 拷贝 cookies.sqlite（连同 -wal/-shm）到临时目录再读，避免锁冲突。
3. **⚠️ 坑：Firefox 新版 expiry 是毫秒时间戳**，playwright 只认秒。`exp > 1e11` 时必须 `//1000`。
4. sameSite 映射：0→Lax, 1→Strict, 2→None。

**备选：** douyin-video-transcript 技能的 `login` 子命令（弹 Chrome 扫码，5 分钟超时）。
**⚠️ 登录态文件含 cookie，任务结束按 Pre-flight 约定处理，绝不外发、绝不进 git。**

## 阶段 2：收藏列表采集

```bash
python scripts/collect_favorites.py --limit 8 [--author 某作者] --out ./out
```

1. **先暖场**：无头 Chrome（playwright，channel="chrome"）先访问 `douyin.com` 首页 → 再进收藏页。冷启动直连会被风控空转。
2. **接口拦截为权威**：监听所有 JSON 响应，取 `aweme_list` 的 `aweme_id / desc / author.nickname`。**接口返回顺序 = 页面展示顺序**，作者名只认接口。
3. DOM 兜底选择器必须含 `a[href*="/video/"], a[href*="/note/"], a[href*="/shortvideo/"]`（❌ 只匹配 /video/ 会漏掉全部图文帖）。
4. 滚动节流：每轮 `mouse.wheel(0,1600)` + 2 秒等待，连续 8~10 轮无新增即停。

## 阶段 3：类型分流（关键决策点）

**判断标准（按优先级）：**
- 详情页 20 秒内拦到 `douyinvod` / `/video/tos/` 真流（且不含 `douyinstatic`）→ **视频**
- 页面出现「阅读需要X分钟」或正文远长于标题 → **图文帖**
- 拿不准 → 截图给用户看一眼

**❌ 致命坑：抖音对图文帖只发占位音频**（"请订阅、点赞、转发、打赏"循环 TTS）。
识别到文案只有这句 → 占位流，立刻切图文路线，**不要继续调 ASR**。

### 3a. 图文帖路线（extract_notes.py）

```bash
python scripts/extract_notes.py --from-list ./out/收藏数据.json --author 某作者 --out ./out/notes
python scripts/extract_notes.py --ids id1,id2 --out ./out/notes
```

1. **同一个受信任会话连续访问**（暖场后逐条 goto），不要每条新开浏览器实例——❌ 每条新开实例会被风控只发占位流。
2. 渲染就绪判定：body 含「获赞」且**不含**「视频数据加载中」，或出现「阅读需要」；不就绪就重试（最多 5 次）。
3. **断点续跑**：输出目录下 `.done.json` 记录已提取条目（id→字数），重跑自动跳过。
4. **风控自动退避**：连续 2 次提取失败 → 冷却 90 秒并重暖场（首页→收藏页）再继续；单条最多 5 次尝试。
5. **配图下载**：图文帖的图片抓进 `NN_<id>/配图/`（关键信息常在配图截图里：表格/代码/对比图）。
6. **OCR（可选增强）**：装了 `rapidocr_onnxruntime` 时自动识别配图文字存 `配图OCR.txt`；未装则跳过并提示。不强制安装。
7. 正文切片：起点=`阅读需要\d+分钟` 之后（兜底 `粉丝…获赞…已关注` 整块，❌ 别切到侧栏下载横幅）；终点=最早出现的评论区标记（`\d+[月天小时]前·` / `条评论` / `推荐视频` / `展开\d+条回复`）。
8. **页面 evaluate 会撞 SPA 导航**（"Execution context was destroyed"）→ 用 `locator("body").inner_text` + 重试循环包住，不要裸调 evaluate。

### 3b. 真视频路线（transcribe_videos.py）

```bash
python scripts/transcribe_videos.py --check                # 环境自检（首次必跑）
python scripts/transcribe_videos.py --ids id1,id2 --out ./out/videos
```

1. **环境自检三件套**：
   - **PyAV 必须 `av<19`**（faster-whisper 1.2.1 与 av 19 不兼容，❌ `metadata_errors` TypeError）。
   - 模型走国内镜像：`HF_ENDPOINT=https://hf-mirror.com` + `HF_HUB_DISABLE_XET=1`（❌ 默认源 27 分钟卡死）。
   - pip 用**阿里云源**（❌ 清华源本机 SSL 失败）。
2. **占位流检测前移（冒烟测试）**：下载音频后，先只转写**前 20 秒**——出现"订阅/点赞/转发/打赏"任一关键词或空文本 → 判占位，直接跳过整段 ASR 并提示改走图文路线。不要等完整识别完才发现。
3. 音频流优先：候选里找 `media-audio` 地址单独下载（ASR 只需要声音）；需要画面时 ffmpeg `-map 0:v:0 -map 1:a:0 -c copy` 合并。
4. URL 过滤：含 `douyinstatic` / `tos-cn-ve-2774` 的一律跳过。
5. grab 被反爬拦截 → 登录态会话 + 收藏页暖场重试 3 次。

## 阶段 4：产出（唯一交付物 = 分析总结.md）

**分析总结.md 是本 skill 的最终交付物**，样式对齐首跑（模板见交付物定义节）：

1. 开头引用块：提取方式说明（图文帖逐字提取/视频 ASR）+ 原文存放路径 + 提取日期。
2. `## 📊 重要性分级`：🌟🌟🌟 重要（方法/系统级）→ 🌟🌟 一般重要（资源/生态级）→ 🌟 娱乐/个人向。
3. 每篇：`**NN《标题》（日期）**` + 核心一句话 + 关键细节，结合用户背景给"对你的价值"。
4. `## 🧭 内容画像与阅读建议`：收藏结构一句话 + 建议动作顺序。
5. **全程内容视角行文**，禁止流水线术语（"机械化验证/阶段N/OCR挖出"这类工程话不进总结）；配图/OCR 里挖到的有价值内容（如 Prompt 全文、实测数据）直接作为内容写进去。

HTML 阅读版：**仅在用户明确要时**才产出（`build_html_report.py`，可加 `--summary`）。

## 阶段 5：清理（中间产物按 Pre-flight 第 4 问的约定处理）

**默认（用户没要提取物时）**：只留 `分析总结.md`，`transcript_plain.txt`、`配图/`、`配图OCR.txt`、HTML、`收藏清单.md` 全部移入回收区。
**用户要留提取物时**：保留 `transcript_plain.txt` × N、`分析总结.md`、`收藏清单.md`。
两种情况都删：page.png / meta.json / 音视频中间产物 / 提取脚本 / **登录态 json（含 cookie，防泄露，必须删）**。
可选大项（需用户点头才删）：Whisper 模型缓存 ~460MB、本任务 pip 安装的依赖包。

---

## 依赖与工具清单

| 用途 | 工具 | 关键参数 |
|---|---|---|
| 浏览器自动化 | playwright（channel="chrome"，无头） | `--disable-blink-features=AutomationControlled` |
| 登录态 | Firefox cookies.sqlite → storage_state | expiry 毫秒转秒 |
| 媒体下载 | httpx stream | Header 必带 `Referer: https://www.douyin.com/` |
| 音视频处理 | imageio_ffmpeg 自带 ffmpeg | 合并 `-c copy` |
| 语音识别 | faster-whisper small（或 douyin-video-transcript 技能） | `av<19`、`HF_ENDPOINT=hf-mirror` |
| OCR（可选） | rapidocr_onnxruntime | 未安装自动跳过，只存原图 |
| 依赖安装 | pip 阿里云源 | 环境默认，勿换清华源 |

## 已证伪路径（不要再试）

| 方法 | 结果 |
|---|---|
| 未登录采集收藏/博主全量 | 硬截断 ~28 条 |
| 冷启动直连视频页/主页 | 不渲染、不发接口请求 |
| 每条视频新开浏览器实例 | 风控只发 douyinstatic 占位流 |
| 图文帖走 ASR | 只能得到"请订阅点赞转发"占位音频 |
| pip 清华源 | 本机 SSL 失败 |
| av 19.x + faster-whisper | `metadata_errors` TypeError |

## 捆绑资源

```
douyin-favorites-harvest/
├── SKILL.md                     ← 本文件
├── scripts/
│   ├── export_login_state.py    # Firefox cookie → storage_state（含毫秒修正、自动挑 profile）
│   ├── collect_favorites.py     # 收藏列表采集（接口顺序+作者名+--author 过滤）
│   ├── extract_notes.py         # 图文提取（断点续跑+风控退避+配图下载+可选OCR）
│   ├── transcribe_videos.py     # 视频 ASR（环境自检+冒烟占位检测+音频流优先）
│   ├── build_html_report.py     # 暗色主题单文件 HTML 阅读版
│   └── verify_results.py        # ★ 验证闭环：机械化质量关卡 + 验证报告.json
└── references/
    └── pitfalls.md              # 走错全记录（18 条错误→现象→修正→结果）
```
