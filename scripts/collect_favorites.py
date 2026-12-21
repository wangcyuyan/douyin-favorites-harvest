# -*- coding: utf-8 -*-
"""采集抖音收藏列表（Firefox；接口顺序 = 页面展示顺序，带作者名）。

用法:
    python scripts/login_douyin.py                    # 首次：Firefox 自主扫码
    python scripts/collect_favorites.py [--limit 8] [--out ./out] [--state <state.json>] [--headless]

产物:
    <out>/收藏数据.json   全量结构化（id/标题/作者/链接，接口顺序）
    <out>/收藏清单.md     可读表格
"""
import argparse
import json
import os
import time

from common import (
    DEFAULT_STATE,
    has_douyin_login,
    launch_firefox,
    log,
    require_state,
    save_state_secure,
)

FAV_URL = "https://www.douyin.com/user/self?showTab=favorite_collection"


def main():
    ap = argparse.ArgumentParser(description="采集抖音收藏列表（Firefox）")
    ap.add_argument("--limit", type=int, default=8)
    ap.add_argument("--out", default="./douyin_favorites")
    ap.add_argument("--state", default=DEFAULT_STATE,
                    help="本工具扫码登录态路径（默认 ~/.douyin-favorites-harvest/state.json）")
    ap.add_argument("--author", default=None, help="只保留该作者（精确匹配）")
    ap.add_argument("--headless", action="store_true",
                    help="可选：登录后无头运行 Firefox（首次扫码必须不带此参数）")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    require_state(args.state)

    from playwright.sync_api import sync_playwright

    api_list, api_seen = [], set()

    def on_response(resp):
        try:
            if "json" not in resp.headers.get("content-type", ""):
                return
            data = resp.json()
            aweme_list = (data or {}).get("aweme_list") or []
            for a in aweme_list:
                aid = a.get("aweme_id")
                if not aid or aid in api_seen:
                    continue
                api_seen.add(aid)
                api_list.append({
                    "id": aid,
                    "title": (a.get("desc") or "").strip()[:80] or "（无标题）",
                    "author": ((a.get("author") or {}).get("nickname")
                               or "").strip()[:40],
                    "link": f"https://www.douyin.com/video/{aid}",
                })
        except Exception:
            pass

    with sync_playwright() as p:
        browser, ctx = launch_firefox(p, headless=args.headless, state=args.state)
        try:
            ctx.on("response", on_response)
            page = ctx.new_page()

            # 暖场（关键：冷启动直连会被风控空转）
            log("暖场 …（Firefox，独立扫码会话）")
            page.goto("https://www.douyin.com/", wait_until="domcontentloaded",
                      timeout=60000)
            page.wait_for_timeout(4000)
            page.goto(FAV_URL, wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(5000)

            if not has_douyin_login(ctx.cookies()):
                log("[ERROR] 扫码登录态已失效或未登录。")
                log("        请先运行：python scripts/login_douyin.py")
                log("        在 Firefox 窗口中用抖音 App 重新扫码。")
                raise SystemExit(3)
            log("[OK] 扫码登录态有效（Firefox）")

            rounds, stall, last_n = 0, 0, 0
            while rounds < 60 and stall < 10:
                page.mouse.wheel(0, 1600)
                page.wait_for_timeout(2000)
                rounds += 1
                if len(api_list) == last_n:
                    stall += 1
                else:
                    stall = 0
                    last_n = len(api_list)
                    log(f"  接口已返回 {last_n} 条（第 {rounds} 轮）")
                if last_n >= args.limit + 25:
                    break

            save_state_secure(ctx, args.state)   # 续期本工具专属登录态
        finally:
            try:
                ctx.close()
            finally:
                browser.close()

    items = api_list[:args.limit + 25]
    if args.author:
        items = [it for it in items if it["author"] == args.author]
    items = items[:args.limit]

    if not items:
        log("[ERROR] 没有匹配条目")
        raise SystemExit(4)

    with open(os.path.join(args.out, "收藏数据.json"), "w", encoding="utf-8") as f:
        json.dump(items, f, ensure_ascii=False, indent=2)
    with open(os.path.join(args.out, "收藏清单.md"), "w", encoding="utf-8") as f:
        f.write("| # | 标题 | 作者 | 链接 |\n|---|---|---|---|\n")
        for i, it in enumerate(items, 1):
            f.write(f"| {i} | {it['title']} | {it['author']} | {it['link']} |\n")

    log(f"[OK] {len(items)} 条 → {args.out}")
    for i, it in enumerate(items, 1):
        log(f"  {i}. [{it['author']}] {it['title'][:46]}")


if __name__ == "__main__":
    main()
