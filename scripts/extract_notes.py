# -*- coding: utf-8 -*-
"""图文帖正文提取（断点续跑 + 风控自动退避 + 配图下载 + 可选OCR）。

用法:
    python extract_notes.py --ids <id1,id2,...> [--out ./out] [--state <state.json>]
    python extract_notes.py --from-list <收藏数据.json> --author 张三 [--limit 5]
    # 断点续跑：直接重跑同一命令，已提取条目自动跳过（.done.json）

产物: <out>/NN_<id>/transcript_plain.txt + NN_<id>/配图/ [+ 配图OCR.txt]
"""
import argparse
import json
import os
import re
import time

from playwright.sync_api import sync_playwright

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
DEFAULT_STATE = os.path.join(os.path.expanduser("~"), ".workbuddy", ".cache",
                             "douyin-favorites-harvest", "state.json")
COOLDOWN_SEC = 90       # 风控退避冷却时长
BACKOFF_AFTER = 2       # 连续失败 N 次触发冷却


def log(m):
    print(m, flush=True)


def is_real(u):
    return bool(re.search(r"douyinvod|/video/tos/", u)) and "douyinstatic" not in u


def slice_note(body):
    m = re.search(r"阅读需要\d+分钟", body)
    if m:
        text = body[m.end():]
    else:
        m2 = re.search(r"粉丝[\d.]+万获赞[\d.]+万\s*\|*\s*已关注", body)
        if not m2:
            return ""
        text = body[m2.end():]
    cuts = []
    for pat in [r"\d+[月天小时]前·", "条评论", "推荐视频", "热议",
                "全部评论", r"展开\d+条回复"]:
        mm = re.search(pat, text)
        if mm:
            cuts.append(mm.start())
    if cuts:
        text = text[:min(cuts)]
    lines = []
    for l in text.split("\n"):
        l = l.strip()
        if not l or l in ("|", "｜"):
            continue
        if re.fullmatch(r"[\d.]+万?", l):
            continue
        if re.fullmatch(r"[\d.]+万?\s*[\d.]+万?", l):
            continue
        lines.append(l)
    return "\n".join(lines)


def ocr_available():
    try:
        import rapidocr_onnxruntime  # noqa
        return True
    except ImportError:
        return False


def ocr_images(img_paths):
    """对配图做 OCR，返回文本；未安装 rapidocr 返回 None。"""
    if not img_paths or not ocr_available():
        return None
    try:
        from rapidocr_onnxruntime import RapidOCR
        engine = RapidOCR()
        parts = []
        for p in img_paths:
            try:
                result, _ = engine(p)
                if result:
                    parts.append(f"== {os.path.basename(p)} ==\n" +
                                 "\n".join(line[1] for line in result))
            except Exception:
                continue
        return "\n\n".join(parts) if parts else ""
    except Exception as e:
        log(f"  OCR 跳过: {str(e)[:80]}")
        return None


def warmup(page):
    """暖场：首页 → 收藏页（每次冷却后重新暖场）。"""
    log("  重新暖场 …")
    page.goto("https://www.douyin.com/", wait_until="domcontentloaded",
              timeout=60000)
    time.sleep(4)
    page.goto("https://www.douyin.com/user/self?showTab=favorite_collection",
              wait_until="domcontentloaded", timeout=60000)
    time.sleep(5)


IMG_CDN = re.compile(r"douyinpic\.com|/img/tos/", re.I)


def download_images(img_urls, out_dir):
    """从网络层拦到的图片 CDN URL 下载配图（去头像，最多15张）。"""
    imgs = []
    for u in img_urls:
        low = u.lower()
        if "avatar" in low or "logo" in low or ".svg" in low or "flag" in low:
            continue
        if u not in imgs:
            imgs.append(u)
    imgs = imgs[:15]
    if not imgs:
        return []
    import httpx
    img_dir = os.path.join(out_dir, "配图")
    os.makedirs(img_dir, exist_ok=True)
    paths = []
    for k, src in enumerate(imgs, 1):
        try:
            with httpx.stream("GET", src, headers={
                    "Referer": "https://www.douyin.com/", "User-Agent": UA},
                    timeout=60, follow_redirects=True) as r:
                r.raise_for_status()
                ctype = r.headers.get("content-type", "")
                if "image" not in ctype:
                    continue
                ext = ".jpg" if "jpeg" in ctype or "jpg" in ctype else ".webp"
                dest = os.path.join(img_dir, f"{k:02d}{ext}")
                with open(dest, "wb") as f:
                    for chunk in r.iter_bytes(1 << 18):
                        f.write(chunk)
                paths.append(dest)
        except Exception as e:
            log(f"  配图{k} 下载失败: {str(e)[:60]}")
            continue
    if paths:
        log(f"  配图 {len(paths)} 张")
    return paths


def extract_one(page_state, vid, out_dir, max_attempts=5):
    page = page_state["page"]
    os.makedirs(out_dir, exist_ok=True)
    for attempt in range(1, max_attempts + 1):
        before_imgs = len(page_state["img_urls"])
        try:
            page.goto(f"https://www.douyin.com/video/{vid}",
                      wait_until="domcontentloaded", timeout=60000)
        except Exception as e:
            log(f"  goto 警告 {str(e)[:60]}")
        body_text = ""
        for _ in range(6):
            time.sleep(4)
            try:
                body_text = page.locator("body").inner_text(timeout=5000)
            except Exception:
                body_text = ""
            if (("获赞" in body_text and "视频数据加载中" not in body_text)
                    or "阅读需要" in body_text):
                break
        if not (("获赞" in body_text and "视频数据加载中" not in body_text)
                or "阅读需要" in body_text):
            log(f"  第 {attempt} 次未渲染（{len(body_text)} 字）")
            continue
        text = slice_note(body_text)
        if len(text) < 50:
            log(f"  第 {attempt} 次正文过短（{len(text)} 字）")
            continue
        with open(os.path.join(out_dir, "transcript_plain.txt"), "w",
                  encoding="utf-8") as f:
            f.write(text)
        img_paths = download_images(page_state["img_urls"][before_imgs:], out_dir)
        ocr_text = ocr_images(img_paths)
        if ocr_text is not None and ocr_text.strip():
            with open(os.path.join(out_dir, "配图OCR.txt"), "w",
                      encoding="utf-8") as f:
                f.write(ocr_text)
            log(f"  OCR {len(ocr_text)} 字")
        elif img_paths and not ocr_available():
            log("  💡 想识别配图文字可安装: pip install rapidocr_onnxruntime")
        log(f"  ✅ 正文 {len(text)} 字（第 {attempt} 次）")
        return {"id": vid, "chars": len(text), "images": len(img_paths),
                "ok": True}
    return {"id": vid, "chars": 0, "images": 0, "ok": False}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ids", default=None)
    ap.add_argument("--from-list", default=None)
    ap.add_argument("--author", default=None)
    ap.add_argument("--limit", type=int, default=8)
    ap.add_argument("--out", default="./douyin_favorites/notes")
    ap.add_argument("--state", default=DEFAULT_STATE)
    args = ap.parse_args()

    ids = []
    if args.from_list:
        items = json.load(open(args.from_list, encoding="utf-8"))
        if args.author:
            items = [it for it in items if it.get("author") == args.author]
        ids = [it["id"] for it in items[:args.limit]]
    elif args.ids:
        ids = [x.strip() for x in args.ids.split(",") if x.strip()]
    if not ids:
        log("❌ 未指定 --ids 或 --from-list")
        raise SystemExit(2)
    if not os.path.exists(args.state):
        log("❌ 登录态不存在，先跑 export_login_state.py")
        raise SystemExit(2)

    os.makedirs(args.out, exist_ok=True)
    done_path = os.path.join(args.out, ".done.json")
    done = {}
    if os.path.exists(done_path):        # 断点续跑
        try:
            done = json.load(open(done_path, encoding="utf-8"))
            log(f"断点续跑：已完成 {len(done)} 条，自动跳过")
        except Exception:
            done = {}

    todo = [v for v in ids if v not in done]
    if not todo:
        log("全部条目已在缓存中，无需重跑")
        return

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True,
                                    args=["--disable-blink-features=AutomationControlled",
                                          "--no-sandbox", "--mute-audio"])
        ctx = browser.new_context(viewport={"width": 1440, "height": 900},
                                  locale="zh-CN", user_agent=UA,
                                  storage_state=args.state)
        ctx.add_init_script(
            "Object.defineProperty(navigator,'webdriver',{get:()=>undefined});")
        page = ctx.new_page()
        warmup(page)
        ps = {"page": page, "real_urls": [], "img_urls": []}

        def on_resp(resp):
            u = resp.url
            if is_real(u) and u not in ps["real_urls"]:
                ps["real_urls"].append(u)
            if IMG_CDN.search(u) and u not in ps["img_urls"]:
                ps["img_urls"].append(u)

        page.on("response", on_resp)

        consec_fail = 0
        results = []
        for i, vid in enumerate(todo, 1):
            log(f"[{i}/{len(todo)}] {vid}")
            r = extract_one(ps, vid, os.path.join(args.out, f"{i:02d}_{vid}"))
            results.append(r)
            if r["ok"]:
                consec_fail = 0
                done[vid] = r["chars"]
                json.dump(done, open(done_path, "w", encoding="utf-8"),
                          ensure_ascii=False, indent=1)
            else:
                consec_fail += 1
                # 风控自动退避：连续失败 2 次 → 冷却 + 重暖场
                if consec_fail >= BACKOFF_AFTER:
                    log(f"  ⏳ 连续 {consec_fail} 次失败，冷却 {COOLDOWN_SEC}s 后重暖场 …")
                    time.sleep(COOLDOWN_SEC)
                    warmup(page)
                    consec_fail = 0
                elif i < len(todo):
                    time.sleep(4)
        ctx.storage_state(path=args.state)
        ctx.close()
        browser.close()

    ok = sum(1 for r in results if r["ok"])
    log(f"本轮: 成功 {ok}/{len(results)}；累计完成 {len(done)}/{len(ids)}")
    for r in results:
        if not r["ok"]:
            log(f"  ❌ {r['id']} 失败（可能是视频帖，改走 transcribe_videos.py）")


if __name__ == "__main__":
    main()
