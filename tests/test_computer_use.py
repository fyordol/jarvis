"""Парсеры и цикл write→run→fix / патч+diff / fetch URL — без живого GUI."""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from brain.router import route
from desktop.click_path import click_target_of, is_click_command
from skills.code import is_code_command, run_python_file, write_run_fix
from skills.fetch import extract_url, html_to_text, is_fetch_command
from skills.patch import apply_patch, git_diff, is_patch_command, unified_diff


class RouteTests(unittest.TestCase):
    def test_code_kind(self):
        r = route("напиши скрипт primes.py решето до 50")
        self.assertIsNotNone(r)
        self.assertEqual(r.kind, "code")

    def test_patch_kind(self):
        r = route("поправь файл greeter.py: hello на Hello")
        self.assertIsNotNone(r)
        self.assertEqual(r.kind, "patch")

    def test_fetch_kind(self):
        r = route("скачай страницу https://example.com/")
        self.assertIsNotNone(r)
        self.assertEqual(r.kind, "fetch")

    def test_click_kind(self):
        r = route("кликни Learn more")
        self.assertIsNotNone(r)
        self.assertEqual(r.kind, "click")

    def test_homework_untouched(self):
        r = route("сделай дз")
        self.assertIsNotNone(r)
        self.assertEqual(r.kind, "homework")


class CodeTests(unittest.TestCase):
    def test_is_code_command(self):
        self.assertTrue(is_code_command("напиши скрипт foo.py печать 1"))
        self.assertTrue(is_code_command("прогони скрипт foo.py"))
        self.assertFalse(is_code_command("напиши привет"))

    def test_write_run_fix_inline(self):
        folder = Path(tempfile.mkdtemp(prefix="jarvis-code-"))
        path = folder / "primes.py"
        broken = "print(primes)\n"
        good = (
            "def sieve(n):\n"
            "    a = [True] * (n + 1)\n"
            "    a[0] = a[1] = False\n"
            "    p = 2\n"
            "    while p * p <= n:\n"
            "        if a[p]:\n"
            "            for i in range(p * p, n + 1, p):\n"
            "                a[i] = False\n"
            "        p += 1\n"
            "    return [i for i, ok in enumerate(a) if ok]\n"
            "primes = sieve(50)\n"
            "assert len(primes) == 15\n"
            "print('count=' + str(len(primes)))\n"
            "print(primes)\n"
        )
        path.write_text(broken, encoding="utf-8")
        rc, out = run_python_file(path)
        self.assertNotEqual(rc, 0)
        self.assertIn("ОШИБКА", out)
        msg = write_run_fix("решето до 50, assert 15 простых", filename=str(path), code=good, path=path)
        self.assertIn("count=15", msg)
        self.assertIn("прогнал", msg.lower())


class PatchTests(unittest.TestCase):
    def test_unified_and_git_diff(self):
        from core.proc import run as run_hidden

        folder = Path(tempfile.mkdtemp(prefix="jarvis-patch-"))
        run_hidden(["git", "init"], cwd=str(folder), capture_output=True, timeout=10)
        run_hidden(["git", "-C", str(folder), "config", "user.email", "jarvis@local"], capture_output=True, timeout=10)
        run_hidden(["git", "-C", str(folder), "config", "user.name", "Jarvis"], capture_output=True, timeout=10)
        path = folder / "greeter.py"
        path.write_text("print('hello fyordol')\n", encoding="utf-8")
        run_hidden(["git", "-C", str(folder), "add", "greeter.py"], capture_output=True, timeout=10)
        run_hidden(["git", "-C", str(folder), "commit", "-m", "init"], capture_output=True, timeout=10)
        before = path.read_text(encoding="utf-8")
        msg = apply_patch(path, find="hello fyordol", replace="Hello, fyordol!")
        self.assertIn("Hello, fyordol!", path.read_text(encoding="utf-8"))
        self.assertIn("Hello, fyordol!", msg)
        gd = git_diff(path)
        self.assertTrue(gd)
        self.assertIn("Hello, fyordol!", gd)
        ud = unified_diff(before, path.read_text(encoding="utf-8"), path)
        self.assertIn("-print('hello fyordol')", ud.replace("\r", ""))

    def test_is_patch_command(self):
        self.assertTrue(is_patch_command("покажи diff greeter.py"))
        self.assertTrue(is_patch_command("замени в файле a.py x на y"))
        self.assertFalse(is_patch_command("поправь discord"))

    def test_keeps_replace_case(self):
        from skills.registry import fold_command

        cmd = "замени в файле greeter.py hello fyordol на Hello, fyordol!"
        self.assertEqual(fold_command(cmd), cmd)


class FetchTests(unittest.TestCase):
    def test_extract_url(self):
        self.assertEqual(extract_url("скачай страницу https://example.com/"), "https://example.com/")
        self.assertEqual(extract_url("что на сайте example.com"), "https://example.com")
        self.assertTrue(is_fetch_command("суммаризируй https://example.com"))
        self.assertFalse(is_fetch_command("прочитай файл notes.txt"))

    def test_html_to_text(self):
        text = html_to_text("<html><head><title>Ex</title></head><body><h1>Example Domain</h1><p>Hi</p></body></html>")
        self.assertIn("Example Domain", text)
        self.assertNotIn("<h1>", text)


class ClickParseTests(unittest.TestCase):
    def test_target(self):
        self.assertTrue(is_click_command("кликни Learn more"))
        self.assertEqual(click_target_of("кликни Learn more"), "learn more")
        self.assertFalse(is_click_command("кликни поле и напиши привет"))
        self.assertFalse(is_click_command("открой discord"))

    def test_recover_find_enter_when_pixel_misses(self):
        from unittest.mock import patch

        from desktop.click_path import click_with_recovery

        with patch("desktop.ui_tree.find_ui_element", return_value=None), patch(
            "desktop.click_path._pixel_click", return_value=None
        ), patch("desktop.click_path._find_enter", return_value=True):
            hit = click_with_recovery("Learn more")
        self.assertTrue(hit["ok"])
        self.assertEqual(hit["method"], "find_enter")

    def test_recover_tab_then_screen(self):
        from unittest.mock import patch

        from desktop.click_path import click_with_recovery

        with patch("desktop.ui_tree.find_ui_element", return_value=None), patch(
            "desktop.click_path._pixel_click", return_value=None
        ), patch("desktop.click_path._find_enter", return_value=False), patch(
            "desktop.click_path._tab_enter", return_value=False
        ):
            hit = click_with_recovery("Learn more")
        self.assertFalse(hit["ok"])
        self.assertTrue(hit["need_screen"])
        self.assertEqual(hit["method"], "screen")


if __name__ == "__main__":
    unittest.main()
