# -*- coding: utf-8 -*-
"""验证闭环（阶段三）：机械化质量关卡，执行完自动检验结果对不对。

不靠 agent 自称"完成了"，而是用可复现的检查规则判定，输出验证报告：
    python verify_results.py --src ./out --ids id1,id2 \
        [--html 阅读版.html] [--summary 分析总结.md]

检查项（全部机械化，任何一项不过即 exit 1）：
  1. 覆盖率     —— 请求的每个 id 都有 NN_<id>/ 目录
  2. 正文存在   —— transcript_plain.txt 存在且非空
  3. 正文质量   —— 长度 >= min-chars；不含占位关键词（订阅/点赞/转发/打赏）
  4. 编码合法   —— UTF-8 可读、无替换字符乱码
  5. 缓存一致   —— .done.json 与磁盘文件一一对应（无幽灵记录/漏记）
  6. HTML 完整  —— （可选）存在、>10KB、含 <article 数量 == 条目数
  7. 分析总结   —— （可选）存在、>=500字、含分级标记（🌟/重要+一般）、
                   含行动建议。只交提取产物不算完成任务——本项就是
                   用来拦"漏掉分析总结+重要性判断"的机械关卡。

产物: <src>/验证报告.json（机器可读）+ 控制台逐项结果
"""
import argparse
import json
import os
import re
import sys

PLACEHOLDER_KW = ("请订阅", "订阅、", "点赞、", "转发", "打赏")
MIN_CHARS = 50


def log(m):
    print(m, flush=True)


def check_item(item_dir):
    """单条目检查。返回 (ok, checks dict)。"""
    checks = {}
    tp = os.path.join(item_dir, "transcript_plain.txt")
    checks["transcript_exists"] = os.path.exists(tp)
    if not checks["transcript_exists"]:
        return False, checks
    try:
        with open(tp, encoding="utf-8") as f:
            text = f.read()
        checks["utf8_ok"] = "\ufffd" not in text      # 无替换字符乱码
    except Exception:
        checks["utf8_ok"] = False
        text = ""
    checks["not_empty"] = len(text.strip()) > 0
    checks["min_chars"] = len(text.strip()) >= MIN_CHARS
    head = text[:100]
    checks["not_placeholder"] = not any(kw in head for kw in PLACEHOLDER_KW)
    ok = all(checks.values())
    return ok, checks


def check_summary(path):
    """分析总结机械化检查：存在、够长、含分级标记。返回 (ok, dict)。"""
    h = {"exists": os.path.exists(path)}
    if not h["exists"]:
        return False, h
    with open(path, encoding="utf-8") as f:
        text = f.read()
    h["size_bytes"] = os.path.getsize(path)
    h["min_chars"] = len(text) >= 500
    h["has_tiers"] = ("🌟" in text or "重要" in text) and "一般" in text
    h["has_action"] = ("行动" in text or "建议" in text)
    h["ok"] = h["min_chars"] and h["has_tiers"] and h["has_action"]
    return h["ok"], h


def verify(src, ids, html_path=None, summary_path=None):
    results = {"pass": True, "items": [], "html": None}
    covered = {}
    for d in sorted(os.listdir(src)):
        full = os.path.join(src, d)
        if os.path.isdir(full) and re.match(r"^\d+_", d):
            covered[d.split("_", 1)[-1]] = full

    table = []
    for vid in ids:
        d = covered.get(vid)
        if not d:
            results["items"].append({"id": vid, "ok": False,
                                     "error": "目录缺失（未提取）"})
            table.append((vid, "❌", "目录缺失"))
            results["pass"] = False
            continue
        ok, checks = check_item(d)
        fails = [k for k, v in checks.items() if not v]
        results["items"].append({"id": vid, "ok": ok, "checks": checks,
                                 "dir": d})
        table.append((vid, "✅" if ok else "❌", ",".join(fails) or "全部通过"))
        if not ok:
            results["pass"] = False

    # 缓存一致性
    done_path = os.path.join(src, ".done.json")
    cache_issues = []
    if os.path.exists(done_path):
        with open(done_path, encoding="utf-8") as f:
            done = json.load(f)
        for vid in done:
            if vid not in covered:
                cache_issues.append(f"幽灵缓存记录: {vid}")
        for vid in covered:
            if vid not in done:
                cache_issues.append(f"文件存在但未入缓存: {vid}")
    results["cache_consistent"] = not cache_issues
    for c in cache_issues:
        table.append(("缓存", "❌", c))
    if cache_issues:
        results["pass"] = False

    # HTML 检查（可选）
    if html_path:
        h = {"exists": os.path.exists(html_path)}
        if h["exists"]:
            h["size_bytes"] = os.path.getsize(html_path)
            with open(html_path, encoding="utf-8") as f:
                content = f.read()
            h["articles"] = content.count("<article")
            h["size_ok"] = h["size_bytes"] > 10240
            h["articles_match"] = h["articles"] >= len(ids)
            h["ok"] = h["size_ok"] and h["articles_match"]
        else:
            h["ok"] = False
        results["html"] = h
        table.append(("HTML", "✅" if h["ok"] else "❌",
                      f"{h.get('size_bytes', 0)//1024}KB / "
                      f"{h.get('articles', 0)} 篇" if h["exists"] else "文件缺失"))
        if not h["ok"]:
            results["pass"] = False

    # 分析总结检查（可选但强烈建议：只交提取产物不算完成任务）
    if summary_path:
        s_ok, s = check_summary(summary_path)
        results["summary"] = s
        if not s["exists"]:
            note = "文件缺失"
        elif s_ok:
            note = f"{s['size_bytes']} 字节 / 分级✓ / 行动建议✓"
        else:
            parts = [f"{s['size_bytes']} 字节"]
            if not s["has_tiers"]:
                parts.append("缺分级(🌟/重要/一般)")
            if not s["has_action"]:
                parts.append("缺行动建议")
            if not s["min_chars"]:
                parts.append("内容过短(<500字)")
            note = " / ".join(parts)
        table.append(("分析总结", "✅" if s_ok else "❌", note))
        if not s_ok:
            results["pass"] = False

    results["report_path"] = os.path.join(src, "验证报告.json")
    with open(results["report_path"], "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=1)

    log("=" * 56)
    log("验证闭环（机械化质量关卡）")
    log("=" * 56)
    for vid, mark, note in table:
        log(f"  {mark} {vid[:24]:<24} {note}")
    log("-" * 56)
    log(("✅ 验证通过" if results["pass"] else "❌ 验证未通过")
        + f" → {results['report_path']}")
    return results["pass"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--ids", required=True, help="逗号分隔的请求条目 id")
    ap.add_argument("--html", default=None)
    ap.add_argument("--summary", default=None,
                    help="分析总结 md 路径（检查分级/行动建议，缺了不给过）")
    args = ap.parse_args()
    ids = [x.strip() for x in args.ids.split(",") if x.strip()]
    ok = verify(args.src, ids, args.html, summary_path=args.summary)
    raise SystemExit(0 if ok else 1)


if __name__ == "__main__":
    main()
