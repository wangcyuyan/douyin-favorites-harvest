# -*- coding: utf-8 -*-
"""真视频 ASR 管线（音频流优先 + 占位流过滤 + 环境自检）。

用法:
    python transcribe_videos.py --check                 # 只做环境自检
    python transcribe_videos.py --ids <id1,...> --out ./out [--state <state.json>]

流程: 受信任会话暖场 → 逐条等真流(douyinvod) → 只下 media-audio 音频流 →
      调 douyin-video-transcript 技能 asr（HF 镜像 + av<19）。
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")
DEFAULT_STATE = os.path.join(os.path.expanduser("~"), ".workbuddy", ".cache",
                             "douyin-favorites-harvest", "state.json")
TRANSCRIPT_SKILL = os.path.join(os.path.expanduser("~"), ".workbuddy", "skills",
                                "douyin-video-transcript", "scripts",
                                "douyin_transcript.py")
PY = sys.executable


def log(m):
    print(m, flush=True)


def check_env():
    """环境自检：依赖版本、模型缓存、ffmpeg。"""
    ok = True
    try:
        import av
        v = int(av.__version__.split(".")[0])
        log(f"  PyAV {av.__version__} {'✅' if v < 19 else '❌ 需要 av<19（pip install \"av<19\"）'}")
        ok = ok and v < 19
    except ImportError:
        log("  ❌ 未安装 PyAV")
        ok = False
    try:
        import faster_whisper  # noqa
        log("  faster-whisper ✅")
    except ImportError:
        log("  ❌ 未安装 faster-whisper")
        ok = False
    try:
        import imageio_ffmpeg
        ff = imageio_ffmpeg.get_ffmpeg_exe()
        log(f"  ffmpeg ✅ {os.path.basename(ff)}")
    except Exception:
        log("  ❌ 未安装 imageio-ffmpeg")
        ok = False
    hf_cache = os.environ.get("HF_HOME", os.path.join(os.path.expanduser("~"), ".cache", "huggingface"))
    for root, dirs, files in os.walk(hf_cache):
        if "models--Systran--faster-whisper-small" in root:
            log(f"  Whisper small 缓存 ✅ {root}")
            break
    else:
        log(f"  ⚠️ Whisper small 缓存未找到（首次识别会从 hf-mirror 下载约 460MB）")
    if os.path.exists(TRANSCRIPT_SKILL):
        log("  douyin-video-transcript 技能 ✅")
    else:
        log("  ⚠️ 未找到 douyin-video-transcript 技能（asr 子命令不可用）")
    log("自检" + ("通过 ✅" if ok else "未通过 ❌"))
    return ok


def download(url, dest):
    import httpx
    with httpx.stream("GET", url, headers={
            "Referer": "https://www.douyin.com/", "User-Agent": UA},
            timeout=180, follow_redirects=True) as r:
        r.raise_for_status()
        with open(dest, "wb") as f:
            for chunk in r.iter_bytes(1 << 20):
                f.write(chunk)
    return os.path.getsize(dest)


def probe_audio(path):
    import imageio_ffmpeg
    p = subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-i", path],
                       capture_output=True, text=True, encoding="utf-8",
                       errors="replace")
    return "Audio:" in (p.stderr or "")


PLACEHOLDER_KEYWORDS = ("订阅", "点赞", "转发", "打赏", "关注")


def smoke_test_placeholder(audio_path, seconds=20):
    """占位流冒烟检测（前移）：只转写前 N 秒，命中占位关键词或空文本即判占位。

    抖音图文帖的播放器会循环播"请订阅、点赞、转发、打赏"占位音频，
    完整 ASR 一条长视频要几分钟，冒烟检测 20 秒内就能拦住。
    返回 (True=是占位, 说明文本)。
    """
    import imageio_ffmpeg
    ff = imageio_ffmpeg.get_ffmpeg_exe()
    clip = audio_path + ".smoke.wav"
    p = subprocess.run(
        [ff, "-y", "-i", audio_path, "-t", str(seconds), "-vn", "-ac", "1",
         "-ar", "16000", "-acodec", "pcm_s16le", clip],
        capture_output=True, text=True, encoding="utf-8", errors="replace")
    if p.returncode != 0 or not os.path.exists(clip):
        os.path.exists(clip) and os.remove(clip)
        return False, "clip 提取失败（按非占位继续）"
    text = ""
    try:
        from faster_whisper import WhisperModel
        model = WhisperModel("small", device="cpu", compute_type="int8",
                             cpu_threads=4)
        segments, _ = model.transcribe(clip, language="zh", beam_size=1,
                                       vad_filter=True)
        text = "".join(s.text for s in segments).strip()
    except Exception as e:
        text = ""
        log(f"  冒烟检测异常（按非占位继续）: {str(e)[:80]}")
    finally:
        os.path.exists(clip) and os.remove(clip)
    if not text:
        return True, "前 20 秒无有效语音"
    for kw in PLACEHOLDER_KEYWORDS:
        if kw in text[:60]:
            return True, f"命中占位关键词「{kw}」: {text[:40]}"
    return False, text[:40]


PLACEHOLDER_MARK = "请订阅"

def grab_real_audio(ctx_state, ids, out_root):
    """受信任会话内逐条等真流，下载音频。返回 {id: audio_path}。"""
    from playwright.sync_api import sync_playwright
    got = {}
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=True,
                                    args=["--disable-blink-features=AutomationControlled",
                                          "--no-sandbox", "--mute-audio"])
        ctx = browser.new_context(viewport={"width": 1440, "height": 900},
                                  locale="zh-CN", user_agent=UA,
                                  storage_state=ctx_state)
        ctx.add_init_script(
            "Object.defineProperty(navigator,'webdriver',{get:()=>undefined});")
        page = ctx.new_page()
        real_urls = []

        def on_resp(resp):
            u = resp.url
            if (re.search(r"douyinvod|/video/tos/", u) and "douyinstatic" not in u
                    and u not in real_urls):
                real_urls.append(u)

        page.on("response", on_resp)
        # 暖场
        page.goto("https://www.douyin.com/", wait_until="domcontentloaded",
                  timeout=60000)
        time.sleep(4)
        page.goto("https://www.douyin.com/user/self?showTab=favorite_collection",
                  wait_until="domcontentloaded", timeout=60000)
        time.sleep(5)

        for i, vid in enumerate(ids, 1):
            out_dir = os.path.join(out_root, f"{i:02d}_{vid}")
            os.makedirs(out_dir, exist_ok=True)
            log(f"[{i}/{len(ids)}] {vid} 等真流 …")
            before = len(real_urls)
            try:
                page.goto(f"https://www.douyin.com/video/{vid}",
                          wait_until="domcontentloaded", timeout=60000)
            except Exception:
                pass
            for _ in range(10):
                time.sleep(3)
                if len(real_urls) > before:
                    break
            audio_url = next((u for u in real_urls[before:]
                              if "media-audio" in u), None)
            if not audio_url:
                log("  ⚠️ 未拦到音频流（可能是图文帖，走 extract_notes.py）")
                continue
            dest = os.path.join(out_dir, "audio_src.m4a")
            size = download(audio_url, dest)
            log(f"  音频 {size/1e6:.1f} MB")
            got[vid] = dest
            time.sleep(4)

        ctx.storage_state(path=ctx_state)
        ctx.close()
        browser.close()
    return got


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="只做环境自检")
    ap.add_argument("--ids", default=None)
    ap.add_argument("--out", default="./douyin_favorites/videos")
    ap.add_argument("--state", default=DEFAULT_STATE)
    args = ap.parse_args()

    if args.check:
        raise SystemExit(0 if check_env() else 1)

    if not args.ids:
        log("❌ 未指定 --ids")
        raise SystemExit(2)
    ids = [x.strip() for x in args.ids.split(",") if x.strip()]
    if not os.path.exists(args.state):
        log("❌ 登录态不存在，先跑 export_login_state.py")
        raise SystemExit(2)

    os.makedirs(args.out, exist_ok=True)
    audios = grab_real_audio(args.state, ids, args.out)

    env = dict(os.environ)
    env["HF_ENDPOINT"] = "https://hf-mirror.com"
    env["HF_HUB_DISABLE_XET"] = "1"

    for vid, audio in audios.items():
        out_dir = os.path.dirname(audio)
        if not probe_audio(audio):
            log(f"[{vid}] ❌ 下载的文件无音轨（占位流?），跳过")
            continue
        # 冒烟检测前移：20 秒内拦住占位流，别等完整 ASR 才发现
        is_ph, why = smoke_test_placeholder(audio)
        if is_ph:
            log(f"[{vid}] ❌ 冒烟检测判占位（{why}）→ 改走 extract_notes.py 图文路线")
            os.remove(audio)
            continue
        log(f"[{vid}] 冒烟通过: {why}")
        r = subprocess.run(
            [PY, TRANSCRIPT_SKILL, "asr", audio, "-o", out_dir],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            env=env, timeout=2400)
        tp = os.path.join(out_dir, "transcript_plain.txt")
        if r.returncode == 0 and os.path.exists(tp):
            text = open(tp, encoding="utf-8").read()
            if PLACEHOLDER_MARK in text[:100]:
                log(f"[{vid}] ❌ 识别结果是占位音频，删除结果改走图文路线")
                os.remove(tp)
            else:
                log(f"[{vid}] ✅ 识别完成 {len(text)} 字")
        else:
            log(f"[{vid}] ❌ asr 失败: {(r.stderr or '')[-200:]}")

    log("完成")


if __name__ == "__main__":
    main()
