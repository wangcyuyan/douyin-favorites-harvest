# -*- coding: utf-8 -*-
"""公共工具：Firefox（Playwright）启动、登录态检测与安全保存。

v2 登录策略：
  * 只使用 Playwright 启动的独立 Firefox 浏览器实例；
  * 首次登录由用户在本机 Firefox 窗口里自主扫码；
  * **不读取、不导出、不复用**用户系统 Firefox / Chrome 的 cookies.sqlite 或旧 state；
  * 扫码成功后的会话保存在本机隐藏目录，权限尽量收紧，绝不写入仓库。
"""
import os
import stat
import sys

APP_DIR_NAME = ".douyin-favorites-harvest"
STATE_FILE_NAME = "state.json"
SESSION_COOKIE_NAMES = ("sessionid", "sessionid_ss")
# 仅用于下载媒体时的普通请求头；浏览器自动化不伪造 UA，真实使用 Firefox。
MEDIA_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:133.0) "
    "Gecko/20100101 Firefox/133.0"
)


def setup_console():
    """避免 Windows GBK 终端输出中文/符号时报 UnicodeEncodeError。"""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


setup_console()


def default_state_path():
    """默认登录态路径：~/.douyin-favorites-harvest/state.json（可用环境变量覆盖）。"""
    override = os.environ.get("DOUYIN_HARVEST_STATE")
    if override:
        return os.path.expanduser(override)
    return os.path.join(os.path.expanduser("~"), APP_DIR_NAME, STATE_FILE_NAME)


DEFAULT_STATE = default_state_path()


def log(msg):
    print(msg, flush=True)


def has_douyin_login(cookies):
    """判断 Playwright ctx.cookies() 是否含抖音有效会话 cookie。

    只检查名字/域名/非空，不记录、不打印任何 cookie 值。
    """
    for c in cookies or []:
        name = c.get("name")
        value = c.get("value")
        domain = (c.get("domain") or "").lower()
        if name in SESSION_COOKIE_NAMES and value and (
            "douyin.com" in domain or domain == ""
        ):
            return True
    return False


def require_state(path):
    """启动采集/提取前确认扫码登录态存在；不存在时给出明确指引。"""
    if not os.path.exists(path):
        log("[ERROR] 尚未扫码登录（找不到登录态文件）。")
        log("        请先运行：python scripts/login_douyin.py")
        log("        它会打开 Firefox 窗口，请用抖音 App 扫码；")
        log("        本工具不会读取或复用你已有浏览器里的登录态。")
        raise SystemExit(2)


def save_state_secure(ctx, path):
    """保存扫码后的本地会话；仅当前用户可读写（POSIX chmod 600）。"""
    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, exist_ok=True)
    ctx.storage_state(path=path)
    try:
        os.chmod(path, stat.S_IRUSR | stat.S_IWUSR)
    except OSError:
        pass
    return path


def launch_firefox(p, *, headless=False, state=None):
    """用 Playwright 自带 Firefox 启动独立浏览器上下文。

    - 固定使用 Firefox（绝不使用 Chromium/Chrome）；
    - 不传自定义 User-Agent，保持 Firefox 真实 UA；
    - 只在显式传入 state 路径时加载本工具自己保存的扫码会话；
    - 首次登录必须 headless=False，让用户在窗口中看到二维码。
    """
    browser = p.firefox.launch(
        headless=bool(headless),
        firefox_user_prefs={"media.volume_scale": 0.0},
    )
    ctx_kwargs = {
        "viewport": {"width": 1440, "height": 900},
        "locale": "zh-CN",
    }
    if state and os.path.exists(state):
        ctx_kwargs["storage_state"] = state
    ctx = browser.new_context(**ctx_kwargs)
    ctx.add_init_script(
        "Object.defineProperty(navigator,'webdriver',{get:()=>undefined});"
    )
    return browser, ctx
