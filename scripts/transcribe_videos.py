# -*- coding: utf-8 -*-
"""真视频 ASR 管线（Firefox + 自包含 faster-whisper）。

用法:
    python scripts/login_douyin.py                       # 首次：Firefox 自主扫码
    python scripts/transcribe_videos.py --check          # 环境自检
    python scripts/transcribe_videos.py --ids <id1,...> --out ./out [--state <state.json>] [--headless]

流程: 独立 Firefox 会话暖场 → 逐条等真流(douyinvod) → 只下 media-audio 音频流 →
      20 秒占位流冒烟检测 → 内置 faster-whisper 转写（不依赖外部 WorkBuddy 技能）。

环境变量（可选）:
    HF_ENDPOINT       默认 https://hf-mirror.com（国内下载模型镜像）
    HF_HUB_DISABLE_XET 默认 1
"""
import argparse
import os
import re
import subprocess
import sys
import time

os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")

from common import (  # noqa: E402
    DEFAULT_STATE,
    MEDIA_UA,
    has_douyin_login,
    launch_firefox,
    log,
    require_state,
    save_state_secure,
)

PLACEHOLDER_KEYWORDS = ("订阅", "点赞", "转发", "打赏", "关注")
PLACEHOLDER_MARK = "请订阅"
_MODEL = None


def get_model(model_size="small"):
    """懒加载并复用 faster-whisper 模型。"""
    global _MODEL
    if _MODEL is None:
        from faster_whisper import WhisperModel
        _MODEL = WhisperModel(model_size, device="cpu", compute_type="int8",
                              cpu_threads=4)
    return _MODEL


def check_env():
    """环境自检：Python 依赖、兼容性、模型缓存、ffmpeg。"""
    ok = True
    try:
        import av
        v = int(av.__version__.split(".")[0])
        log(f"  PyAV {av.__version__} {'[OK]' if v < 19 else '[ERROR] 需要 av<19（pip install \"av<19\"）'}")
        ok = ok and v < 19
    except ImportError:
        log("  [ERROR] 未安装 PyAV（pip install \"av<19\"）")
        ok = False
    for mod, label in (("faster_whisper", "faster-whisper"),
                       ("imageio_ffmpeg", "imageio-ffmpeg"),
                       ("httpx", "httpx"),
                       ("playwright", "playwright")):
        try:
            __import__(mod)
            log(f"  {label} [OK]")
        except ImportError:
            log(f"  [ERROR] 未安装 {label}（pip install -r requirements.txt）")
            ok = False
    try:
        import imageio_ffmpeg
        ff = imageio_ffmpeg.get_ffmpeg_exe()
        log(f"  ffmpeg [OK] {os.path.basename(ff)}")
    except Exception:
        log("  [ERROR] imageio-ffmpeg 不可用")
        ok = False
    hf_cache = os.environ.get("HF_HOME", os.path.join(
        os.path.expanduser("~"), ".cache", "huggingface"))
    found = False
    if os.path.isdir(hf_cache):
        for root, dirs, files in os.walk(hf_cache):
            if "models--Systran--faster-whisper-small" in root:
                log(f"  Whisper small 缓存 [OK] {root}")
                found = True
                break
    if not found:
        log("  [INFO] Whisper small 缓存未找到（首次识别会从 hf-mirror 下载约 460MB）")
    log("  ASR 实现：内置 faster-whisper（无需外部 WorkBuddy 技能）")
    log("自检" + ("通过 [OK]" if ok else "未通过 [ERROR]"))
    return ok


def download(url, dest):
    import httpx
    with httpx.stream("GET", url, headers={
            "Referer": "https://www.douyin.com/", "User-Agent": MEDIA_UA},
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


def smoke_test_placeholder(audio_path, seconds=20):
    """占位流冒烟检测（前移）：只转写前 N 秒，命中占位关键词或空文本即判占位。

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
        if os.path.exists(clip):
            os.remove(clip)
        return False, "clip 提取失败（按非占位继续）"
    text = ""
    try:
        model = get_model()
        segments, _ = model.transcribe(clip, language="zh", beam_size=1,
                                       vad_filter=True)
        text = "".join(s.text for s in segments).strip()
    except Exception as e:
        text = ""
        log(f"  冒烟检测异常（按非占位继续）: {str(e)[:80]}")
    finally:
        if os.path.exists(clip):
            os.remove(clip)
    if not text:
        return True, "前 20 秒无有效语音"
    for kw in PLACEHOLDER_KEYWORDS:
        if kw in text[:60]:
            return True, f"命中占位关键词「{kw}」: {text[:40]}"
    return False, text[:40]


def transcribe_file(audio_path, out_dir, model_size="small"):
    """用内置 faster-whisper 转写完整音频，写 transcript_plain.txt，返回字数。"""
    model = get_model(model_size)
    segments, _info = model.transcribe(audio_path, language="zh", beam_size=5,
                                       vad_filter=True)
    lines = []
    for seg in segments:
        text = (seg.text or "").strip()
        if text:
            lines.append(text)
    text = "\n".join(lines).strip()
    if not text:
        return 0
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "transcript_plain.txt"), "w",
              encoding="utf-8") as f:
        f.write(text + "\n")
    return len(text)


def grab_real_audio(ctx_state, ids, out_root, headless=False):
    """独立 Firefox 会话内逐条等真流，下载音频。返回 {id: audio_path}。"""
    from playwright.sync_api import sync_playwright
    got = {}
    with sync_playwright() as p:
        browser, ctx = launch_firefox(p, headless=headless, state=ctx_state)
        try:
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
            page.wait_for_timeout(4000)
            page.goto("https://www.douyin.com/user/self?showTab=favorite_collection",
                      wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(5000)
            if not has_douyin_login(ctx.cookies()):
                log("[ERROR] 扫码登录态已失效，请先运行：python scripts/login_douyin.py")
                raise SystemExit(3)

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
                    page.wait_for_timeout(3000)
                    if len(real_urls) > before:
                        break
                audio_url = next((u for u in real_urls[before:]
                                  if "media-audio" in u), None)
                if not audio_url:
                    log("  [WARN] 未拦到音频流（可能是图文帖，走 extract_notes.py）")
                    continue
                dest = os.path.join(out_dir, "audio_src.m4a")
                size = download(audio_url, dest)
                log(f"  音频 {size/1e6:.1f} MB")
                got[vid] = dest
                page.wait_for_timeout(4000)

            save_state_secure(ctx, ctx_state)
        finally:
            try:
                ctx.close()
            finally:
                browser.close()
    return got


def main():
    ap = argparse.ArgumentParser(description="抖音视频 ASR（Firefox + faster-whisper）")
    ap.add_argument("--check", action="store_true", help="只做环境自检")
    ap.add_argument("--ids", default=None)
    ap.add_argument("--out", default="./douyin_favorites/videos")
    ap.add_argument("--state", default=DEFAULT_STATE)
    ap.add_argument("--model", default="small", help="Whisper 模型名（默认 small）")
    ap.add_argument("--headless", action="store_true",
                    help="可选：登录后无头运行 Firefox（首次扫码必须不带此参数）")
    args = ap.parse_args()

    if args.check:
        raise SystemExit(0 if check_env() else 1)

    if not args.ids:
        log("[ERROR] 未指定 --ids")
        raise SystemExit(2)
    ids = [x.strip() for x in args.ids.split(",") if x.strip()]
    require_state(args.state)

    os.makedirs(args.out, exist_ok=True)
    audios = grab_real_audio(args.state, ids, args.out, headless=args.headless)

    for vid, audio in audios.items():
        out_dir = os.path.dirname(audio)
        if not probe_audio(audio):
            log(f"[{vid}] [ERROR] 下载的文件无音轨（占位流?），跳过")
            continue
        # 冒烟检测前移：20 秒内拦住占位流，别等完整 ASR 才发现
        is_ph, why = smoke_test_placeholder(audio)
        if is_ph:
            log(f"[{vid}] [ERROR] 冒烟检测判占位（{why}）→ 改走 extract_notes.py 图文路线")
            try:
                os.remove(audio)
            except OSError:
                pass
            continue
        log(f"[{vid}] 冒烟通过: {why}")
        try:
            chars = transcribe_file(audio, out_dir, args.model)
        except Exception as e:
            log(f"[{vid}] [ERROR] ASR 失败: {str(e)[:200]}")
            continue
        tp = os.path.join(out_dir, "transcript_plain.txt")
        if chars and os.path.exists(tp):
            with open(tp, encoding="utf-8") as f:
                text = f.read()
            if PLACEHOLDER_MARK in text[:100]:
                log(f"[{vid}] [ERROR] 识别结果是占位音频，删除结果改走图文路线")
                try:
                    os.remove(tp)
                except OSError:
                    pass
            else:
                log(f"[{vid}] [OK] 识别完成 {len(text)} 字")
        else:
            log(f"[{vid}] [ERROR] ASR 未得到有效文本")

    log("完成")


if __name__ == "__main__":
    main()
