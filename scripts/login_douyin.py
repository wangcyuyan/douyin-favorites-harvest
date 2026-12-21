# -*- coding: utf-8 -*-
"""抖音自主扫码登录（Firefox）。

用法:
    python scripts/login_douyin.py [--out <state.json>] [--timeout 300]

流程:
  1. 启动 Playwright 的独立 Firefox 浏览器窗口（全新会话，不读取系统浏览器数据）；
  2. 打开抖音首页，必要时点击“登录 / 扫码登录”，让二维码显示在 Firefox 窗口中；
  3. 用户用抖音 App 亲自扫码确认；
  4. 检测到 sessionid / sessionid_ss 后，保存本地登录态到
     ~/.douyin-favorites-harvest/state.json（可用 DOUYIN_HARVEST_STATE 覆盖）。

说明:
  * 本脚本不会读取、导出或复用 Firefox Profile 的 cookies.sqlite / 旧登录态；
  * 需要图形桌面；服务器/纯终端环境无法展示二维码；
  * 登录态包含凭证，请仅保存在本机，勿提交 git、勿发给他人；不用时删除该文件。
"""
import argparse
import os
import time

from common import (
    DEFAULT_STATE,
    has_douyin_login,
    launch_firefox,
    log,
    save_state_secure,
)


def _click_first(page, selectors):
    """依次尝试选择器，点击第一个可见候选；找不到返回 False。"""
    for selector in selectors:
        try:
            loc = page.locator(selector)
            if loc.count() == 0:
                continue
            loc.first.click(timeout=3000)
            return True
        except Exception:
            continue
    return False


def open_login_entry(page):
    """打开抖音首页并尽量切到二维码登录视图。"""
    page.goto("https://www.douyin.com/", wait_until="domcontentloaded",
              timeout=60000)
    page.wait_for_timeout(4000)
    # 若已经登录，直接返回；否则尝试点击首页右上角“登录”
    _click_first(page, [
        '[data-e2e="login-button"]',
        'button:has-text("登录")',
        'header :text-is("登录")',
        'text="登录"',
    ])
    page.wait_for_timeout(2000)
    # 若登录弹层默认停留在手机号登录，尝试切到“扫码登录”
    _click_first(page, [
        'li:has-text("扫码登录")',
        'div[role="tab"]:has-text("扫码登录")',
        'span:has-text("扫码登录")',
        'button:has-text("扫码登录")',
    ])
    page.wait_for_timeout(1500)


def main():
    ap = argparse.ArgumentParser(
        description="启动 Firefox，用抖音 App 自主扫码登录（不复用已有登录态）"
    )
    ap.add_argument("--out", default=DEFAULT_STATE,
                    help="登录态保存路径（默认 ~/.douyin-favorites-harvest/state.json）")
    ap.add_argument("--timeout", type=int, default=300,
                    help="等待扫码的秒数（默认 300）")
    args = ap.parse_args()

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        log("[ERROR] 缺少 playwright。请先运行：pip install -r requirements.txt")
        log("        然后安装 Firefox：python -m playwright install firefox")
        raise SystemExit(2)

    log("[INFO] 正在启动独立 Firefox 浏览器（不使用系统浏览器配置、不导入旧登录态）…")
    with sync_playwright() as p:
        browser, ctx = launch_firefox(p, headless=False, state=None)
        try:
            page = ctx.new_page()
            open_login_entry(page)

            if has_douyin_login(ctx.cookies()):
                log("[OK] 当前浏览器已处于登录状态。")
            else:
                log("")
                log("============================================================")
                log(" 请在弹出的 Firefox 窗口中找到抖音登录二维码：")
                log(" 用抖音 App 扫一扫，并在手机上确认登录。")
                log(" 本工具不会读取你原有 Firefox/Chrome 的登录态或 cookie。")
                log("============================================================")
                log("")

            deadline = time.time() + max(10, args.timeout)
            last_hint = 0
            logged = has_douyin_login(ctx.cookies())
            while not logged and time.time() < deadline:
                page.wait_for_timeout(2000)
                logged = has_douyin_login(ctx.cookies())
                remain = int(deadline - time.time())
                if not logged and remain > 0 and remain // 30 != last_hint:
                    last_hint = remain // 30
                    log(f"[INFO] 等待扫码中…剩余 {remain}s（请在 Firefox 窗口完成扫码）")

            if not logged:
                log("[ERROR] 等待扫码超时。请重新运行本脚本，确保在 Firefox 窗口完成扫码。")
                raise SystemExit(3)

            # 给页面一点时间写完登录后的后续 cookie
            page.wait_for_timeout(3000)
            save_state_secure(ctx, args.out)
            log(f"[OK] 扫码登录成功，已保存本工具专属登录态：{os.path.abspath(args.out)}")
            log("[INFO] 该文件含登录凭证，仅存本机、请勿提交或外发；不用时可手动删除。")
        finally:
            try:
                ctx.close()
            finally:
                browser.close()


if __name__ == "__main__":
    main()
