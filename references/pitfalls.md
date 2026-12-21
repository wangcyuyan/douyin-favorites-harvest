# 走错全记录（2026-12-08 实战复盘，v2.0.0 已更新）

> 原任务：提取用户抖音收藏前 8 条中「数字生命卡兹克」的内容并分级总结。
> 旧版（Chromium + 读取 Firefox cookie 导出登录态）最终 8/8 成功，但走了大量弯路。
> 本文件保留错误→修正对照供避坑；**v2.0.0 起登录与全链路已改为「独立 Firefox 窗口自主扫码」**，不再复用旧登录态。

## 时间线与错误对照

| # | 走错 | 现象 | 修正 | 修正后结果 |
|---|---|---|---|---|
| 1 | 没先确认作者过滤 | 把司空震教学、宝可梦动漫等 5 条无关视频全下载转写 | Pre-flight 加"作者过滤"必问 | 目标精确为 8 条卡兹克 |
| 2 | 用 DOM 链接顺序当展示顺序 | 前 8 条和用户看到的收藏第一屏完全对不上 | 以接口 `aweme_list` 返回顺序为权威 | 顺序完全一致 |
| 3 | 链接选择器只匹配 `/video/` | 截图第一屏的图文卡片全漏掉 | 加 `/note/` `/shortvideo/` | 图文卡出现 |
| 4 | 误判卡兹克内容为视频 | 走 ASR：降级 PyAV、下载 460MB Whisper 模型，识别结果全是占位垃圾 | 判断出全是图文帖，改抓 DOM 正文 | 8 篇逐字全文到手 |
| 5 | 把占位音频当真音频 | transcript 只有"请订阅、点赞、转发、打赏" | 建 PLACEHOLDER 检测：识别结果含"请订阅"即判占位 | 垃圾产物自动拦截 |
| 6 | 抖音静态占位流误当真流 | 下载的 mp4 全来自 douyinstatic.com | URL 过滤 `douyinstatic`/`tos-cn-ve-2774` | 真流才放行 |
| 7 | 每条视频新开浏览器实例 | 反复无头访问后风控升级，连真视频也只发占位流 | 单会话暖场（首页→收藏页）后连续访问 | 内容恢复渲染 |
| 8 | evaluate 撞 SPA 导航 | "Execution context was destroyed" 全军覆没 | locator("body").inner_text + 渲染就绪判定 + 重试 | 稳定抓取 |
| 9 | 把"视频数据加载中"当已加载 | body 只有 104 字骨架 | 就绪判定：含"获赞"且不含"视频数据加载中"，或含"阅读需要" | 渲染完整 |
| 10 | 正文切片切到侧栏 | 抽出"下载客户端，桌面快捷访问" | 起点：`阅读需要\d+分钟` 之后；兜底锚点用"粉丝…获赞…已关注"整块 | 切片准确 |
| 11 | （旧版方案，v2 已移除）用 cookie 注入脚本读取系统 Firefox `cookies.sqlite` | cookie 的 `expires` 为毫秒，playwright 报 "Cookie should have a valid expires" | 旧版曾 `exp > 1e11` 时 `//1000` | v2 改为**自主扫码登录**，由 Playwright 自己写标准 `state.json`，不再有该问题 |
| 12 | pip 清华源 SSL 失败 | "No matching distribution found" | 用阿里云源（环境默认） | 1 分钟装完 |
| 13 | check_env --install 卡死 27 分钟 | 默认 PyPI 源零输出挂死 | 杀进程换源；HF 走 hf-mirror + `HF_HUB_DISABLE_XET=1` | 3 分钟下完模型 |
| 14 | av 19 与 faster-whisper 1.2.1 不兼容 | `open() got an unexpected keyword argument 'metadata_errors'` | `pip install "av<19"` | 识别可运行 |
| 15 | 独立抓取子命令间歇性反爬 | "没能拿到视频地址" | 重试 3 次 + 单会话暖场 | 全部拿到 |
| 16 | 保留了含 cookie 的登录态与脚本 | 用户指出要彻底清理降低占用 | 激进清理策略写入 Pre-flight 必问 | 5.9MB→0.1MB |
| 17 | 配图下载静默全失败 | URL 拦到了 48 个、下载 0 张，无任何报错 | `img_dir` 目录从未 makedirs，open() 抛 FileNotFoundError 被 except 吞掉 | ①写文件前先建目录 ②**except 里必须 log 异常，不许裸吞**（本次全靠插桩才发现） |
| 18 | 配图从 DOM `<img>` 抓取失败 | evaluate 撞导航 + 图片懒加载时序不稳 | 改从**网络层拦 douyinpic.com CDN URL**（与正文提取解耦），下载 100% 成功 | 网络拦截 > DOM 抓取 |
| 19 | 二跑只交提取产物，漏掉分析总结+重要性判断 | 验证关卡 8/8 全绿但用户要的核心产物不存在 | verify_results.py 加 `--summary` 机械检查（存在/≥500字/分级/行动建议），缺总结不放行 | 关卡对着验收标准写，不对流水线写 |
| 20 | 自作主张交付配图/OCR/HTML | 用户："收集的五花八门杂乱不堪"；配图 OCR 质量差污染交付 | 交付物定义节：提取产物一律中间产物，默认只留分析总结.md | 交付物 = 用户要的，不是流水线能产的 |

## v2.0.0 流程约定（自主扫码 + Firefox + 自包含 ASR）

- 登录**唯一入口**：`python scripts/login_douyin.py`。它用 Playwright 启动全新 Firefox 窗口，用户在窗口中用抖音 App 扫码确认；成功后仅保存本工具专属会话 `~/.douyin-favorites-harvest/state.json`（POSIX 600）。`export_login_state.py` 已删除。
- 禁止：读取系统 Firefox Profiles 的 `cookies.sqlite`、复用 Chrome/Chromium 已有登录态、使用 `~/.workbuddy/` 下的旧 state 路径。`tests/test_core.py` 含静态断言防止回退。
- 收藏采集 / 图文提取 / 音频抓取统一用 `p.firefox.launch(...)`；需要无头时仅在**扫码登录之后**的脚本加 `--headless`。
- ASR 内置 `faster-whisper`（默认 small），无需外部 `douyin-video-transcript` 技能；模型在首次转写时下载，之后复用。
- 如果页面改版导致登录按钮/二维码入口未自动点开，直接在已打开的 Firefox 窗口中手动点击登录并选择扫码即可，无需改代码。
- 收藏接口：登录会话下拦截任意 JSON 响应取 `aweme_list` 即可，无需构造签名请求（构造必被 302）。

## 环境结论（历史实战环境，供排障参考）

- 旧环境 pip 阿里云源快；清华源 SSL 失败；官方 PyPI 源大包可能挂起。新环境可直接用 `setup.ps1` / `setup.sh` 默认源，失败时再换源。
- Whisper small 默认缓存 `~/.cache/huggingface`（Windows `%USERPROFILE%\.cache\huggingface`）；v2 默认 `HF_ENDPOINT=https://hf-mirror.com`、`HF_HUB_DISABLE_XET=1`。
- **v2.0.0 未在本构建环境完成真实扫码、采集与 ASR 在线端到端实测**（仅静态检查与纯逻辑单元测试）；首次使用请小流量验证 1 条图文 + 1 条视频。
