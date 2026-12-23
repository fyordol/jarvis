import tempfile
import unittest
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
import sys

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from brain.router import route
from skills.downloads import is_downloads_command, poll_once, snapshot
from skills.files import is_find_file_command, name_variants, search_files
from skills.files import _is_allowed


class DownloadsTests(unittest.TestCase):
    def test_route(self):
        r = route("что я скачал")
        self.assertIsNotNone(r)
        self.assertEqual(r.kind, "downloads")
        r2 = route("новые загрузки")
        self.assertEqual(r2.kind, "downloads")
        self.assertTrue(is_downloads_command("последние загрузки"))

    def test_poll_new_file(self):
        import skills.downloads as dl

        folder = Path(tempfile.mkdtemp(prefix="jarvis-dl-"))
        snapshot(folder)
        name = f"jarvis_dl_smoke_{uuid.uuid4().hex[:8]}.txt"
        path = folder / name
        path.write_text("ticket", encoding="utf-8")
        fresh = poll_once(folder)
        self.assertTrue(any(x["name"] == name for x in fresh), fresh)
        self.assertTrue(any(x["path"] == str(path.resolve()) for x in fresh))
        self.assertIn("time", fresh[0])
        again = poll_once(folder)
        self.assertFalse(any(x["name"] == name for x in again))


class FileSearchTests(unittest.TestCase):
    def test_route_find(self):
        r = route("найди файл билеты")
        self.assertIsNotNone(r)
        self.assertEqual(r.kind, "filesearch")
        self.assertTrue(is_find_file_command("найди в файлах экзамен"))

    def test_homework_untouched(self):
        r = route("сделай дз")
        self.assertEqual(r.kind, "homework")

    def test_name_outside_four_roots(self):
        name = f"jarvis_smoke_find_{uuid.uuid4().hex[:8]}.txt"
        path = Path.home() / name
        path.write_text("hello", encoding="utf-8")
        try:
            self.assertFalse(_is_allowed(path))
            hits, _notes, _to = search_files(name, content=False)
            self.assertTrue(any(p.resolve() == path.resolve() for p in hits), hits)
        finally:
            path.unlink(missing_ok=True)

    def test_name_variants_tickets(self):
        vars_ = set(name_variants("билеты"))
        for word in ("билет", "ticket", "tickets", "exam", "bilety", "задания", "вариант"):
            self.assertIn(word, vars_, vars_)

    def test_synonym_filename_not_exact_query(self):
        name = f"jarvis_syn_ticket_{uuid.uuid4().hex[:8]}.txt"
        path = Path.home() / "Downloads" / name
        path.write_text("not the query", encoding="utf-8")
        try:
            self.assertNotIn("билет", name.lower())
            hits, _notes, _to = search_files("билеты", content=False)
            self.assertTrue(any(p.resolve() == path.resolve() for p in hits), hits)
        finally:
            path.unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()
