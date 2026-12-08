# -*- coding: utf-8 -*-
"""采集抖音收藏列表（接口顺序 = 页面展示顺序，带作者名）。

用法:
    python collect_favorites.py [--limit 8] [--out ./out] [--state <state.json>]

产物:
    <out>/收藏数据.json   全量结构化（id/标题/作者/链接，接口顺序）
    <out>/收藏清单.md     可读表格
"""
import argparse
import json
import os
import time

from playwright.sync_api import sync_playwright

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
FAV_URL = "https://www.douyin.com/user/self?showTab=favorite_collection"
DEFAULT_STATE = os.path.join(os.path.expanduser("~"), ".workbuddy", ".cache",
                             "douyin-favorites-harvest", "state.json")


def log(m):
    print(m, flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=8)
    ap.add_argument("--out", default="./douyin_favorites")
    ap.add_argument("--state", default=DEFAULT_STATE)
    ap.add_argument("--author", default=None, help="只保留该作者（精确匹配）")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)

    if not os.path.exists(args.state):
        log("❌ 登录态不存在，先跑 export_login_state.py")
        raise SystemExit(2)

    api_list, api_seen = [], set()

    def on_response(resp):
        try:
            if "json" not in resp.headers.get("content-type", ""):
                return
            for a in (resp.json().get("aweme_list") or []):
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
        browser = p.chromium.launch(channel="chrome", headless=True,
                                    args=["--disable-blink-features=AutomationControlled",
                                          "--no-sandbox", "--mute-audio"])
        ctx = browser.new_context(viewport={"width": 1440, "height": 900},
                                  locale="zh-CN", user_agent=UA,
                                  storage_state=args.state)
        ctx.add_init_script(
            "Object.defineProperty(navigator,'webdriver',{get:()=>undefined});")
        ctx.on("response", on_response)
        page = ctx.new_page()

        # 暖场（关键：冷启动直连会被风控空转）
        log("暖场 …")
        page.goto("https://www.douyin.com/", wait_until="domcontentloaded",
                  timeout=60000)
        time.sleep(4)
        page.goto(FAV_URL, wait_until="domcontentloaded", timeout=60000)
        time.sleep(5)

        logged = any(c.get("name") in ("sessionid", "sessionid_ss") and c.get("value")
                     for c in ctx.cookies())
        if not logged:
            log("❌ 登录态失效，重新导出登录态。")
            browser.close()
            raise SystemExit(3)
        log("✅ 登录态有效")

        rounds, stall, last_n = 0, 0, 0
        while rounds < 60 and stall < 10:
            page.mouse.wheel(0, 1600)
            time.sleep(2)
            rounds += 1
            if len(api_list) == last_n:
                stall += 1
            else:
                stall = 0
                last_n = len(api_list)
                log(f"  接口已返回 {last_n} 条（第 {rounds} 轮）")
            if last_n >= args.limit + 25:
                break

        ctx.storage_state(path=args.state)   # 续命登录态
        ctx.close()
        browser.close()

    items = api_list[:args.limit + 25]
    if args.author:
        items = [it for it in items if it["author"] == args.author]
    items = items[:args.limit]

    if not items:
        log("❌ 没有匹配条目")
        raise SystemExit(4)

    json.dump(items, open(os.path.join(args.out, "收藏数据.json"), "w",
                          encoding="utf-8"), ensure_ascii=False, indent=2)
    with open(os.path.join(args.out, "收藏清单.md"), "w", encoding="utf-8") as f:
        f.write("| # | 标题 | 作者 | 链接 |\n|---|---|---|---|\n")
        for i, it in enumerate(items, 1):
            f.write(f"| {i} | {it['title']} | {it['author']} | {it['link']} |\n")

    log(f"✅ {len(items)} 条 → {args.out}")
    for i, it in enumerate(items, 1):
        log(f"  {i}. [{it['author']}] {it['title'][:46]}")


if __name__ == "__main__":
    main()
