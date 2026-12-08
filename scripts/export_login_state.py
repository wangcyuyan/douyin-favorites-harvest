# -*- coding: utf-8 -*-
"""从 Firefox 导出抖音登录态（免扫码）。

用法:
    python export_login_state.py [--out <state.json路径>]

默认输出: ~/.workbuddy/.cache/douyin-favorites-harvest/state.json
前提: Firefox 已登录过 douyin.com 网页版。
"""
import argparse
import json
import os
import shutil
import sqlite3
import tempfile
import time

FF_ROOT = os.path.join(os.environ.get("APPDATA", ""), "Mozilla", "Firefox", "Profiles")
DEFAULT_OUT = os.path.join(os.path.expanduser("~"), ".workbuddy", ".cache",
                           "douyin-favorites-harvest", "state.json")


def log(m):
    print(m, flush=True)


def export_profile(profile_dir, tmp_dir):
    """拷贝 cookies.sqlite（含 wal/shm）到临时目录并读取。"""
    src = os.path.join(profile_dir, "cookies.sqlite")
    if not os.path.exists(src):
        return []
    for suffix in ("", "-wal", "-shm"):
        s = src + suffix
        if os.path.exists(s):
            shutil.copy2(s, os.path.join(tmp_dir, "cookies.sqlite" + suffix))
    db = os.path.join(tmp_dir, "cookies.sqlite")
    con = sqlite3.connect(db)
    rows = con.execute(
        "SELECT name, value, host, path, expiry, isSecure, isHttpOnly, sameSite "
        "FROM moz_cookies WHERE host LIKE '%douyin.com' OR host LIKE '%bytedance.com'"
    ).fetchall()
    con.close()
    return rows


def build_state(rows):
    now = int(time.time())
    cookies = []
    for name, value, host, path, expiry, isSecure, isHttpOnly, sameSite in rows:
        if not value:
            continue
        exp = expiry or (now + 7 * 24 * 3600)
        if exp > 1e11:            # Firefox 新版毫秒时间戳 → 秒（关键修正）
            exp = int(exp // 1000)
        if exp <= now:
            exp = now + 7 * 24 * 3600
        c = {"name": name, "value": value, "domain": host,
             "path": path or "/", "expires": int(exp),
             "secure": bool(isSecure), "httpOnly": bool(isHttpOnly)}
        if sameSite == 0:
            c["sameSite"] = "Lax"
        elif sameSite == 1:
            c["sameSite"] = "Strict"
        elif sameSite == 2:
            c["sameSite"] = "None"
        cookies.append(c)
    return {"cookies": cookies, "origins": []}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=DEFAULT_OUT)
    args = ap.parse_args()

    if not os.path.isdir(FF_ROOT):
        log("❌ 未找到 Firefox Profiles 目录：" + FF_ROOT)
        raise SystemExit(2)

    best = None     # (cookie数, 是否有sessionid, state)
    for name in sorted(os.listdir(FF_ROOT)):
        pdir = os.path.join(FF_ROOT, name)
        if not os.path.isdir(pdir):
            continue
        with tempfile.TemporaryDirectory() as tmp:
            try:
                rows = export_profile(pdir, tmp)
            except Exception as e:
                log(f"  [{name}] 读取失败: {str(e)[:80]}")
                continue
        has_sess = any(r[0] in ("sessionid", "sessionid_ss") and r[1] for r in rows)
        log(f"  [{name}] douyin cookie {len(rows)} 条, 登录态={'✅' if has_sess else '—'}")
        score = (1 if has_sess else 0, len(rows))
        if best is None or score > best[0]:
            best = (score, name, build_state(rows))

    if not best or best[0][0] == 0:
        log("❌ 所有 Firefox 配置里都没有抖音登录态。请先在 Firefox 登录 douyin.com，"
            "或改用 douyin-video-transcript 技能的 login 扫码。")
        raise SystemExit(3)

    score, pname, state = best
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False)
    sess = [c["name"] for c in state["cookies"] if "session" in c["name"]]
    log(f"✅ 已导出 {len(state['cookies'])} 条 cookie（profile={pname}，含 {sess}）")
    log(f"   登录态文件: {args.out}")
    log("   ⚠️ 该文件含登录 cookie，仅存本机，请勿外发/提交仓库。")


if __name__ == "__main__":
    main()
