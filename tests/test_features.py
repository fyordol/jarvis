import json
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
import sys

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from brain.router import route
from core.cancel import Cancelled, clear, request, sleep as cancel_sleep
from control.keyboard import VK_PAUSE, ptt_vk, stop_vk
from skills.downloads import format_announce, poll_once, snapshot, telegram_dirs, watch_folders
from skills.exam import (
    extract_ticket,
    is_exam_command,
    is_ticket_draft_command,
    is_ticket_filename,
    parse_day,
    reminder_line,
    run_ticket_draft,
    set_exam,
)
from skills.files import cmd_read_file, _pdf_pages
from skills.homework import HomeworkTask, remember_diary
from ui.pane import preview_payload, snapshot as pane_snapshot


def _write_pdf(path: Path, text: str) -> None:
    safe = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    content = f"BT /F1 12 Tf 72 720 Td ({safe}) Tj ET"
    chunks = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        f"<< /Length {len(content)} >>\nstream\n{content}\nendstream".encode("latin-1"),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
    ]
    body = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for i, chunk in enumerate(chunks, 1):
        offsets.append(len(body))
        body.extend(f"{i} 0 obj\n".encode("ascii"))
        body.extend(chunk)
        body.extend(b"\nendobj\n")
    xref = len(body)
    body.extend(f"xref\n0 {len(chunks) + 1}\n".encode("ascii"))
    body.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        body.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    body.extend(
        f"trailer << /Size {len(chunks) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode("ascii")
    )
    path.write_bytes(bytes(body))


class MemoryGuard(unittest.TestCase):
    def setUp(self):
        from core.paths import MEMORY_FILE

        self._mem = MEMORY_FILE
        self._backup = None
        if MEMORY_FILE.is_file():
            self._backup = MEMORY_FILE.read_bytes()

    def tearDown(self):
        if self._backup is None:
            self._mem.unlink(missing_ok=True)
        else:
            self._mem.write_bytes(self._backup)


class ExamTests(MemoryGuard):
    def test_ticket_name(self):
        self.assertTrue(is_ticket_filename("tickets.pdf"))
        self.assertTrue(is_ticket_filename("bilety-inf.docx"))
        self.assertTrue(is_ticket_filename("экзамен информатика.pdf"))
        self.assertFalse(is_ticket_filename("photo.jpg"))

    def test_parse_day_and_reminder(self):
        today = date(2026, 12, 24)
        self.assertEqual(parse_day("завтра", today), date(2026, 12, 25))
        self.assertEqual(parse_day("15 января", today), date(2027, 1, 15))
        self.assertEqual(parse_day("26.12", today), date(2026, 12, 26))
        set_exam("информатика", today + timedelta(days=1))
        line = reminder_line(today)
        self.assertIsNotNone(line)
        self.assertIn("информатика", line.lower())
        self.assertIn("завтра", line.lower())

    def test_route_exam_and_ticket(self):
        self.assertTrue(is_exam_command("экзамен информатика 15 января"))
        self.assertEqual(route("экзамен информатика 15 января").kind, "exam")
        self.assertTrue(is_ticket_draft_command("напиши ответ на билет 3"))
        self.assertEqual(route("напиши ответ на билет 3").kind, "ticket")
        self.assertEqual(route("сделай дз").kind, "homework")
        self.assertEqual(route("найди файл билеты").kind, "filesearch")

    def test_extract_ticket(self):
        blob = "Билет 1. Массивы.\n\nБилет 3. Мосты и рёбра.\n\nБилет 4. Деревья."
        self.assertIn("Мосты", extract_ticket(blob, 3))
        self.assertNotIn("Деревья", extract_ticket(blob, 3))

    def test_draft_opens_left(self):
        folder = Path.home() / "Downloads"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / "jarvis_test_tickets.md"
        path.write_text("Билет 3.\nЧто такое мост в графе?\n", encoding="utf-8")
        try:
            msg = run_ticket_draft("напиши ответ на билет 3")
            self.assertIn("слева", msg.lower())
            self.assertIn("3", msg)
            snap = pane_snapshot()
            self.assertTrue(any("билет-3" in (x.get("name") or "") for x in snap), snap)
            last = next(x for x in reversed(snap) if "билет-3" in (x.get("name") or ""))
            code, data, kind = preview_payload(file_id=str(last["id"]))
            self.assertEqual(code, 200)
            self.assertEqual(kind, "json")
            low = data["text"].lower()
            self.assertTrue(len(data["text"]) > 40)
            self.assertTrue(
                any(w in low for w in ("билет", "мост", "черновик", "план")),
                data["text"][:240],
            )
        finally:
            path.unlink(missing_ok=True)


class PdfReadTests(unittest.TestCase):
    def test_pdf_text_in_chat(self):
        path = Path.home() / "Documents" / "jarvis_test_read.pdf"
        _write_pdf(path, "Hello bridge ticket")
        try:
            blob, _note = _pdf_pages(path)
            self.assertIn("Hello", blob)
            msg = cmd_read_file(f"прочитай файл {path}")
            self.assertTrue(msg.startswith("Прочитал"), msg)
            self.assertIn("Hello", msg)
            self.assertEqual(route(f"прочитай файл {path}").kind, "file")
        finally:
            path.unlink(missing_ok=True)


class DownloadsAnnounceTests(unittest.TestCase):
    def test_announce_pdf(self):
        msg = format_announce({"name": "notes.pdf", "path": r"C:\Users\PC\Downloads\notes.pdf"})
        self.assertIsNotNone(msg)
        self.assertIn("notes.pdf", msg)

    def test_announce_ticket(self):
        msg = format_announce({"name": "tickets.pdf", "path": r"C:\Users\PC\Downloads\tickets.pdf"})
        self.assertIsNotNone(msg)
        self.assertIn("билет", msg.lower())

    def test_telegram_dir_listed_if_exists(self):
        folders = watch_folders()
        self.assertTrue(any("Downloads" in str(f) for f in folders))
        tg = Path.home() / "Downloads" / "Telegram Desktop"
        if tg.is_dir():
            self.assertTrue(any(f.resolve() == tg.resolve() for f in telegram_dirs() + folders))

    def test_poll_stays_silent(self):
        folder = Path(tempfile.mkdtemp(prefix="jarvis-dl-"))
        snapshot(folder)
        path = folder / "quiet.txt"
        path.write_text("x", encoding="utf-8")
        fresh = poll_once(folder)
        self.assertTrue(any(x["name"] == "quiet.txt" for x in fresh))
        self.assertIsNone(format_announce(fresh[0]))


class DiaryWatchTests(MemoryGuard):
    def test_new_task_after_prime(self):
        a = [HomeworkTask("алгебра", "упр. 12")]
        self.assertIsNone(remember_diary(a, silent=False))
        b = [HomeworkTask("алгебра", "упр. 12"), HomeworkTask("информатика", "билет 3")]
        msg = remember_diary(b, silent=False)
        self.assertIsNotNone(msg)
        self.assertIn("информатика", msg.lower())
        self.assertIsNone(remember_diary(b, silent=False))


class StopKeyTests(unittest.TestCase):
    def test_pause_aborts_sleep(self):
        self.assertEqual(stop_vk(), VK_PAUSE)
        self.assertNotEqual(stop_vk(), ptt_vk())
        clear()
        request()
        with self.assertRaises(Cancelled):
            cancel_sleep(5)
        clear()


class TtsFlagTests(unittest.TestCase):
    def test_enabled(self):
        from core.config import get

        self.assertTrue(get("voice.tts_enabled", False))


class HomeworkUntouched(unittest.TestCase):
    def test_homework_still_local(self):
        self.assertEqual(route("сделай дз").kind, "homework")
        self.assertEqual(route("что я скачал").kind, "downloads")
        self.assertEqual(route("найди файл билеты").kind, "filesearch")


if __name__ == "__main__":
    unittest.main()
