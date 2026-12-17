import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
import sys

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from brain.router import route
from ui.pane import looks_like_document, preview_payload, publish_result, snapshot
from skills.files import cmd_read_file


class PaneTests(unittest.TestCase):
    def test_homework_untouched(self):
        r = route("сделай дз")
        self.assertEqual(r.kind, "homework")

    def test_read_file_skips_composer(self):
        r = route("прочитай файл tickets.md")
        self.assertIsNotNone(r)
        self.assertEqual(r.kind, "file")
        r2 = route("открой файл tickets.pdf")
        self.assertEqual(r2.kind, "file")

    def test_long_markdown_goes_left(self):
        body = "# Билеты\n\n" + "\n".join(
            f"### {i}. Мосты\n\n**Мост:** ребро `uv`.\n" for i in range(1, 16)
        )
        self.assertTrue(looks_like_document(body))
        chat = publish_result(body)
        self.assertNotIn("**Мост:**", chat)
        self.assertIn("слева", chat)
        snap = snapshot()
        self.assertTrue(any(x.get("name") == "ответ.md" for x in snap), snap)
        last = snap[-1]
        code, data, kind = preview_payload(file_id=str(last["id"]))
        self.assertEqual(code, 200)
        self.assertEqual(kind, "json")
        self.assertIn("### 1. Мосты", data["text"])

    def test_read_file_opens_pane_not_dump(self):
        folder = Path(tempfile.mkdtemp(prefix="jarvis-pane-"))
        path = Path.home() / "Documents" / f"jarvis_pane_{folder.name}.md"
        path.write_text("# ДЗ\n\n**Задание:** 1+1\n", encoding="utf-8")
        try:
            msg = cmd_read_file(f"прочитай файл {path}")
            self.assertIn("слева", msg)
            self.assertNotIn("**Задание:**", msg)
            snap = snapshot()
            self.assertTrue(any(Path(x.get("path") or "").resolve() == path.resolve() for x in snap), snap)
        finally:
            path.unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()
