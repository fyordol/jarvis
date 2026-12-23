import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
import sys

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from brain.router import route
from control.keyboard import VK_PAUSE, VK_SCROLL, ptt_label, ptt_vk, stop_label, stop_vk
from desktop.commands import execute


class PttTests(unittest.TestCase):
    def test_scroll_lock(self):
        self.assertEqual(ptt_vk(), VK_SCROLL)
        self.assertEqual(ptt_label(), "scroll lock")

    def test_stop_is_pause(self):
        self.assertEqual(stop_vk(), VK_PAUSE)
        self.assertEqual(stop_label(), "pause")
        self.assertNotEqual(stop_vk(), ptt_vk())


class LadderTests(unittest.TestCase):
    def test_trivial_kinds(self):
        self.assertEqual(route("что я скачал").kind, "downloads")
        self.assertEqual(route("найди файл билеты").kind, "filesearch")
        self.assertEqual(route("открой проводник").kind, "single")
        self.assertEqual(route("сделай дз").kind, "homework")

    def test_downloads_skips_composer_and_qwen(self):
        import brain.composer as composer
        import brain.qwen as qwen

        hits = []
        orig_c = composer.think
        orig_q = qwen.think
        composer.think = lambda *a, **k: hits.append("composer") or "COMPOSER"
        qwen.think = lambda *a, **k: hits.append("qwen") or ("QWEN", [])
        try:
            t0 = time.perf_counter()
            result = execute("что я скачал")
            dt = time.perf_counter() - t0
        finally:
            composer.think = orig_c
            qwen.think = orig_q
        self.assertFalse(hits, hits)
        self.assertNotIn(result, ("COMPOSER", "QWEN"))
        self.assertLess(dt, 4.0, dt)

    def test_find_file_skips_composer(self):
        import brain.composer as composer

        hits = []
        orig = composer.think
        composer.think = lambda *a, **k: hits.append("composer") or "COMPOSER"
        try:
            result = execute("найди файл jarvis_ladder_missing_xyz")
        finally:
            composer.think = orig
        self.assertFalse(hits, hits)
        self.assertNotEqual(result, "COMPOSER")
        self.assertIn("файл", (result or "").lower())


if __name__ == "__main__":
    unittest.main()
