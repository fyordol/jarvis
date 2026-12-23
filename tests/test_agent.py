"""python -m unittest tests.test_agent"""
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

from brain import agent, composer, confirm, local, reflex, tools
from core import cancel, memory, schedule, watch
from desktop import files


class TempHome(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        for name in ("Desktop", "Documents", "Downloads"):
            (self.home / name).mkdir()
        for patcher in (
            mock.patch.object(Path, "home", return_value=self.home),
            mock.patch.object(memory, "MEMORY_FILE", self.home / "memory.json"),
            mock.patch.object(memory, "LEGACY_MEMORY", self.home / "legacy.json"),
            mock.patch.object(tools, "BUS_DIR", self.home / "bus"),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        confirm._pending = None
        cancel.clear()


class Memory(TempHome):
    def test_old_macros_become_notes(self):
        (self.home / "memory.json").write_text(json.dumps({"patterns": [
            {"kind": "macro", "phrase": "работаем", "action": ["открой cursor", "открой discord"]},
            {"kind": "vision", "phrase": "кнопка", "action": {"x": 1}},
        ]}), encoding="utf-8")
        notes = memory.notes()
        self.assertIn("Когда говорю «работаем», делай: открой cursor, открой discord", notes)
        self.assertEqual(len(notes), len(memory.SEED_NOTES) + 1)

    def test_remember_and_forget(self):
        memory.remember("экзамен по информатике 12.01")
        self.assertIn("экзамен по информатике 12.01", agent.context())
        memory.forget("информатике")
        self.assertNotIn("информатике", agent.context())


class Schedule(TempHome):
    def test_one_off_fires_once(self):
        schedule.add("напомни про экзамен", in_minutes=1)
        later = datetime.now().timestamp() + 120
        self.assertEqual(schedule.pop_due(later)["prompt"], "напомни про экзамен")
        self.assertIsNone(schedule.pop_due(later))

    def test_repeating_job_moves_forward(self):
        schedule.add("проверь дневник", every_minutes=60)
        later = datetime.now().timestamp() + 3700
        self.assertTrue(schedule.pop_due(later))
        self.assertIsNone(schedule.pop_due(later + 60))
        self.assertTrue(schedule.pop_due(later + 3600))

    def test_past_clock_time_means_tomorrow(self):
        earlier = datetime.now() - timedelta(minutes=5)
        schedule.add("x", at=f"{earlier:%H:%M}")
        self.assertGreater(memory.load()["jobs"][0]["next"], datetime.now().timestamp() + 3600)

    def test_slow_model_does_not_push_reminder_to_tomorrow(self):
        asked = datetime.now() - timedelta(minutes=2)
        schedule.add("x", at=f"{asked + timedelta(minutes=1):%H:%M}", asked=asked)
        self.assertEqual(schedule.pop_due()["prompt"], "x")


class Watch(TempHome):
    def test_reports_finished_file_once(self):
        folder = self.home / "Downloads"
        seen: dict = {}
        (folder / "a.crdownload").write_text("x")
        (folder / "билеты.pdf").write_text("x")
        self.assertEqual(watch.poll(seen, [folder]), [])
        self.assertEqual([p.name for p in watch.poll(seen, [folder])], ["билеты.pdf"])
        self.assertEqual(watch.poll(seen, [folder]), [])

    def test_reports_a_file_downloaded_again(self):
        folder = self.home / "Downloads"
        seen: dict = {}
        ticket = folder / "билеты.pdf"
        for _ in range(2):
            ticket.write_text("x")
            watch.poll(seen, [folder])
            self.assertEqual([p.name for p in watch.poll(seen, [folder])], ["билеты.pdf"])
            ticket.unlink()
            watch.poll(seen, [folder])

    def test_interesting_files(self):
        self.assertTrue(watch.is_interesting(Path("x.docx")))
        self.assertTrue(watch.is_interesting(Path("Ticket_5.jpg")))
        self.assertFalse(watch.is_interesting(Path("setup.exe")))


class Reflex(TempHome):
    def test_simple_commands_skip_the_model(self):
        with mock.patch.object(reflex.apps, "open_target", return_value="открыл ютуб") as opened:
            self.assertEqual(reflex.try_reflex("Джарвис, открой мне ютуб пожалуйста"), "открыл ютуб")
        opened.assert_called_once_with("ютуб")

    def test_compound_requests_go_to_agent(self):
        with mock.patch.object(reflex.apps, "open_target") as opened:
            self.assertIsNone(reflex.try_reflex("открой телеграм и напиши маме"))
            self.assertIsNone(reflex.try_reflex("напиши ему тише будь"))
        opened.assert_not_called()

    def test_single_stop_word(self):
        self.assertEqual(reflex.try_reflex("стоп"), "остановил")
        self.assertIsNone(reflex.try_reflex("отмени напоминание про экзамен"))


class Tools(TempHome):
    def test_risky_python_waits_for_yes(self):
        tools.begin_turn("удали старое", grid=False)
        target = self.home / "Documents" / "old.txt"
        target.write_text("x")
        code = f"import os; os.remove(r'{target}')"
        with self.assertRaises(confirm.Hold):
            tools.call("python", {"code": code})
        self.assertTrue(target.exists())
        reflex.try_reflex("да, выполни")
        self.assertFalse(target.exists())

    def test_background_job_cannot_delete(self):
        tools.begin_turn("почисти", grid=False, background=True)
        self.assertIn("нельзя", tools.call("python", {"code": "import os; os.remove('x')"}))
        self.assertEqual(confirm.question(), "")

    def test_message_send_needs_confirmation(self):
        tools.begin_turn("напиши маме в телеграм привет", grid=False)
        with mock.patch("control.keyboard.hotkey") as hotkey:
            tools.call("keys", {"combo": "ctrl+k"})
            tools.call("keys", {"combo": "enter"})
            with self.assertRaises(confirm.Hold):
                tools.call("keys", {"combo": "enter"})
        self.assertEqual(hotkey.call_count, 2)

    def test_show_new_draft_and_guard_foreign_file(self):
        tools.begin_turn("черновик", grid=False)
        self.assertIn("Билет 3.md", tools.call("show", {"text": "# ответ", "title": "Билет 3"}))
        foreign = self.home / "Documents" / "диплом.md"
        foreign.write_text("старое", encoding="utf-8")
        with self.assertRaises(confirm.Hold):
            tools.call("show", {"path": str(foreign), "text": "новое"})
        self.assertEqual(foreign.read_text(encoding="utf-8"), "старое")

    def test_screenshot_coordinates_scale_to_screen(self):
        tools.begin_turn("кликни", grid=True)
        with mock.patch.object(tools.screen, "capture", return_value=("aGk=", 1280, 720, 1920, 1080)):
            tools.call("screenshot", {})
        with mock.patch("control.mouse.move_and_click") as click:
            tools.call("click", {"x": 500, "y": 500})
        click.assert_called_once_with(960, 540)

    def test_find_files_knows_synonyms(self):
        (self.home / "Downloads" / "tickets_2027.pdf").write_text("x")
        self.assertIn("tickets_2027.pdf", tools.call("find_files", {"query": "билеты"}))

    def test_every_tool_has_a_valid_schema(self):
        for spec in tools.TOOLS.values():
            self.assertTrue(set(spec.required) <= set(spec.args), spec.name)


def reply_with(*answers):
    queue = list(answers)
    seen = []

    def fake(messages, **_):
        seen.append(json.loads(json.dumps(messages)))
        return queue.pop(0)

    return fake, seen


class LocalBrain(TempHome):
    def test_question_takes_one_model_call(self):
        fake, seen = reply_with('{"actions":[],"reply":"Париж","done":true}')
        with mock.patch.object(local, "chat_completion", fake):
            self.assertEqual(local.run("столица франции", "s", "c"), "Париж")
        self.assertEqual(len(seen), 1)

    def test_looking_tool_feeds_result_back(self):
        (self.home / "Documents" / "a.txt").write_text("сорок два", encoding="utf-8")
        tools.begin_turn("прочитай a.txt", grid=True)
        fake, seen = reply_with(
            '{"actions":[{"tool":"read_file","path":"a.txt"}],"done":true}',
            '{"actions":[],"reply":"там сорок два","done":true}',
        )
        with mock.patch.object(local, "chat_completion", fake):
            self.assertEqual(local.run("прочитай a.txt", "s", "c"), "там сорок два")
        self.assertIn("сорок два", seen[1][-1]["content"])

    def test_scheduling_ends_the_turn_even_without_done(self):
        tools.begin_turn("напомни через минуту", grid=True)
        fake, seen = reply_with(
            '{"actions":[{"tool":"schedule","task":"напоминание","in_minutes":1}],"reply":"напомню","done":false}',
        )
        with mock.patch.object(local, "chat_completion", fake):
            self.assertEqual(local.run("напомни через минуту", "s", "c"), "напомню")
        self.assertEqual(len(memory.load()["jobs"]), 1)

    def test_scheduled_job_cannot_reschedule_itself(self):
        tools.begin_turn("напоминание", grid=True, background=True)
        tools.call("schedule", {"task": "напоминание", "in_minutes": 1})
        self.assertEqual(memory.load()["jobs"], [])

    def test_screenshot_goes_to_the_model_as_image(self):
        tools.begin_turn("что на экране", grid=True)
        fake, seen = reply_with(
            '{"actions":[{"tool":"screenshot"}],"done":false}',
            '{"actions":[],"reply":"рабочий стол","done":true}',
        )
        with mock.patch.object(local, "chat_completion", fake), \
                mock.patch.object(tools.screen, "capture", return_value=("aGk=", 10, 10, 10, 10)):
            local.run("что на экране", "s", "c")
        self.assertEqual(seen[1][-1]["content"][1]["type"], "image_url")


class Agent(TempHome):
    def test_reflex_then_history(self):
        with mock.patch.object(reflex.apps, "open_target", return_value="открыл ютуб"):
            self.assertEqual(agent.execute("открой ютуб"), "открыл ютуб")
        self.assertEqual(memory.history()[-1]["assistant"], "открыл ютуб")

    def test_quiet_background_job_says_nothing(self):
        with mock.patch.object(agent, "_think", return_value="Тихо."):
            self.assertEqual(agent.run_job("проверь дневник"), "")

    def test_reminder_fires_without_the_model(self):
        with mock.patch.object(agent, "_think") as think:
            self.assertEqual(agent.run_job("позвонить маме", do=False), "Напоминание: позвонить маме")
        think.assert_not_called()

    def test_only_tasks_and_repeats_go_back_to_the_agent(self):
        schedule.add("вода", in_minutes=1)
        schedule.add("проверь почту", in_minutes=1, do=True)
        schedule.add("следи за дневником", every_minutes=60)
        self.assertEqual([j["do"] for j in memory.load()["jobs"]], [False, True, True])

    def test_backend_follows_cursor_key(self):
        with mock.patch.object(composer, "api_key", return_value="k"):
            self.assertEqual(agent.backend(), "cursor")
        with mock.patch.object(composer, "api_key", return_value=""):
            self.assertEqual(agent.backend(), "local")

    def test_shot_reaches_composer_as_image(self):
        result = composer.tool_result(tools.Shot("см.", "aGk="))
        self.assertEqual(result["content"][1], {"type": "image", "data": "aGk=", "mimeType": "image/jpeg"})


class Files(TempHome):
    def test_relative_and_russian_paths(self):
        self.assertEqual(files.resolve("загрузки/x.pdf"), self.home / "Downloads" / "x.pdf")
        self.assertEqual(files.resolve("x.md"), self.home / "Documents" / "x.md")


class Http(TempHome):
    def setUp(self):
        super().setUp()
        from http.server import ThreadingHTTPServer

        from ui import app, pane

        self.pane = pane
        server = ThreadingHTTPServer(("127.0.0.1", 0), app._Handler)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        port = server.server_address[1]
        patcher = mock.patch.object(app, "ui_host_port", return_value=("127.0.0.1", port))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.url = f"http://127.0.0.1:{port}"

    def post(self, path, payload, headers=None):
        request = urllib.request.Request(self.url + path, json.dumps(payload).encode(), headers or {})
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                return response.status, json.load(response)
        except urllib.error.HTTPError as error:
            return error.code, json.load(error)

    def test_foreign_site_is_rejected(self):
        with mock.patch.object(agent, "execute") as execute:
            code, _ = self.post("/api/command", {"text": "привет"}, {"Origin": "https://evil.example"})
            rebound, _ = self.post("/api/command", {"text": "привет"}, {"Host": "evil.example"})
        self.assertEqual((code, rebound), (403, 403))
        execute.assert_not_called()

    def test_edit_in_left_pane_saves_file(self):
        draft = self.home / "Documents" / "билет.md"
        draft.write_text("черновик", encoding="utf-8")
        item = self.pane.offer_file(draft)
        code, _ = self.post("/api/file", {"id": str(item["id"]), "text": "готово"})
        self.assertEqual((code, draft.read_text(encoding="utf-8")), (200, "готово"))
        self.assertEqual(self.post("/api/file", {"id": "999", "text": "x"})[0], 400)


if __name__ == "__main__":
    unittest.main()
