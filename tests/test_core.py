# -*- coding: utf-8 -*-
"""纯逻辑单元测试：不依赖真实抖音账号、网络或 Playwright 浏览器。"""
import ast
import json
import shutil
import sys
import unittest
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

import common  # noqa: E402
import verify_results  # noqa: E402


class DummyContext:
    def __init__(self, **kwargs):
        self.kwargs = kwargs
        self.script = None

    def add_init_script(self, script):
        self.script = script


class DummyBrowser:
    def __init__(self):
        self.context = None

    def new_context(self, **kwargs):
        self.context = DummyContext(**kwargs)
        return self.context


class DummyFirefox:
    def __init__(self):
        self.kwargs = None
        self.browser = DummyBrowser()

    def launch(self, **kwargs):
        self.kwargs = kwargs
        return self.browser


class DummyPlaywright:
    def __init__(self):
        self.firefox = DummyFirefox()


class TestLoginHelpers(unittest.TestCase):
    def test_has_douyin_login_requires_nonempty_session_cookie(self):
        self.assertTrue(common.has_douyin_login(
            [{"name": "sessionid", "value": "x", "domain": ".douyin.com"}]))
        self.assertTrue(common.has_douyin_login(
            [{"name": "sessionid_ss", "value": "x", "domain": "www.douyin.com"}]))
        self.assertFalse(common.has_douyin_login(
            [{"name": "sessionid", "value": "", "domain": ".douyin.com"}]))
        self.assertFalse(common.has_douyin_login(
            [{"name": "sessionid", "value": "x", "domain": ".example.com"}]))
        self.assertFalse(common.has_douyin_login(
            [{"name": "other", "value": "x", "domain": ".douyin.com"}]))
        self.assertFalse(common.has_douyin_login([]))

    def test_default_state_is_own_hidden_dir(self):
        path = common.default_state_path()
        self.assertIn(common.APP_DIR_NAME, path)
        self.assertTrue(path.endswith("state.json"))
        self.assertNotIn(".workbuddy", path)

    def test_launch_firefox_is_fresh_and_real_firefox(self):
        p = DummyPlaywright()
        browser, ctx = common.launch_firefox(p, headless=False, state=None)
        self.assertIsInstance(browser, DummyBrowser)
        self.assertIs(p.firefox.kwargs["headless"], False)
        self.assertIn("firefox_user_prefs", p.firefox.kwargs)
        self.assertNotIn("storage_state", ctx.kwargs)
        self.assertNotIn("user_agent", ctx.kwargs)
        self.assertEqual(ctx.kwargs["locale"], "zh-CN")
        self.assertIn("webdriver", ctx.script)

    def test_launch_firefox_loads_only_explicit_state(self):
        work = ROOT / "tests" / "_work" / uuid.uuid4().hex
        work.mkdir(parents=True)
        try:
            state = work / "state.json"
            state.write_text('{"cookies": [], "origins": []}', encoding="utf-8")
            p = DummyPlaywright()
            _browser, ctx = common.launch_firefox(p, headless=True, state=str(state))
            self.assertEqual(ctx.kwargs["storage_state"], str(state))
            self.assertIs(p.firefox.kwargs["headless"], True)
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def test_static_no_legacy_chrome_or_cookie_extraction(self):
        self.assertFalse((SCRIPTS / "export_login_state.py").exists())
        for path in sorted(SCRIPTS.glob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            docstrings = set()
            for node in ast.walk(tree):
                if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef,
                                     ast.AsyncFunctionDef)):
                    body = getattr(node, "body", [])
                    if (body and isinstance(body[0], ast.Expr)
                            and isinstance(body[0].value, ast.Constant)
                            and isinstance(body[0].value.value, str)):
                        docstrings.add(id(body[0].value))
            for node in ast.walk(tree):
                if isinstance(node, ast.Name):
                    self.assertNotIn(node.id.lower(), ("chromium", "export_login_state"), path.name)
                elif isinstance(node, ast.Attribute):
                    self.assertNotIn(node.attr.lower(), ("chromium", "export_login_state"), path.name)
                elif (isinstance(node, ast.Constant) and isinstance(node.value, str)
                      and id(node) not in docstrings):
                    low = node.value.lower()
                    self.assertNotIn("cookies.sqlite", low, path.name)
                    self.assertNotIn(".workbuddy", low, path.name)
                    self.assertNotEqual(low, "chrome", path.name)


class TestVerifyResults(unittest.TestCase):
    def setUp(self):
        self.work = ROOT / "tests" / "_work" / uuid.uuid4().hex
        self.item = self.work / "01_demo123"
        self.item.mkdir(parents=True)

    def tearDown(self):
        shutil.rmtree(self.work, ignore_errors=True)

    def test_check_item_passes_for_real_text(self):
        (self.item / "transcript_plain.txt").write_text(
            "这是一段真实提取的正文内容，用来验证字符数、编码与占位词检测是否正常工作。" * 3,
            encoding="utf-8")
        ok, checks = verify_results.check_item(str(self.item))
        self.assertTrue(ok)
        self.assertTrue(all(checks.values()))

    def test_check_item_blocks_placeholder_audio_text(self):
        (self.item / "transcript_plain.txt").write_text(
            "请订阅、点赞、转发、打赏，我们下期再见。" * 6, encoding="utf-8")
        ok, checks = verify_results.check_item(str(self.item))
        self.assertFalse(ok)
        self.assertFalse(checks["not_placeholder"])

    def test_check_summary_requires_tiers_length_and_action(self):
        summary = self.work / "分析总结.md"
        summary.write_text("🌟 重要\n一般\n行动建议\n" + "内容" * 300, encoding="utf-8")
        ok, checks = verify_results.check_summary(str(summary))
        self.assertTrue(ok)
        bad = self.work / "短总结.md"
        bad.write_text("太短", encoding="utf-8")
        ok2, checks2 = verify_results.check_summary(str(bad))
        self.assertFalse(ok2)
        self.assertFalse(checks2["min_chars"])

    def test_verify_pass_and_report_written(self):
        (self.item / "transcript_plain.txt").write_text(
            "这是一段真实提取的正文内容，用来验证整条验证闭环与验证报告输出是否正常。" * 4,
            encoding="utf-8")
        (self.work / ".done.json").write_text(
            json.dumps({"demo123": 10}), encoding="utf-8")
        ok = verify_results.verify(str(self.work), ["demo123"])
        self.assertTrue(ok)
        report = json.loads((self.work / "验证报告.json").read_text(encoding="utf-8"))
        self.assertTrue(report["pass"])
        self.assertTrue(report["cache_consistent"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
