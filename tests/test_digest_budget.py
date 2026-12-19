"""Локально, без сети и публикаций: python -m unittest discover -s tests."""
import io
import threading
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from bot import calendar_future as cal, main


class DigestBudget(unittest.TestCase):
    def test_stalled_day_does_not_block_ready_days(self):
        release = threading.Event()

        def fetch(day):
            if day == 1:
                release.wait(5)
            if day == 3:
                raise TimeoutError
            return [day]

        try:
            start = time.monotonic()
            self.assertEqual(cal._calendar_rows([1, 2, 3, 4], fetch, 0.2), [(2, [2]), (4, [4])])
            self.assertLess(time.monotonic() - start, 2)
        finally:
            release.set()

    @patch.dict(main.os.environ, {"GEMINI_API_KEY": "test", "GEMINI_MODEL": "a,b,c"}, clear=True)
    @patch.dict(main.AI_BUSY, clear=True)
    @patch.dict(main.AI_PAUSES, left=2)
    @patch.object(main.time, "sleep")
    @patch.object(main, "_ai_left", return_value=20)
    def test_no_retry_beyond_budget(self, left, pause):
        def fail(req, timeout):
            self.assertEqual(timeout, 20)
            model = req.full_url.split("/")[-1].split(":")[0]
            if model == "c":
                raise TimeoutError
            raise HTTPError(req.full_url, 429 if model == "a" else 503, "", {}, io.BytesIO(b"retry in 40s"))

        with patch.object(main.urllib.request, "urlopen", side_effect=fail) as request:
            with self.assertRaises(RuntimeError):
                main.ask_ai("", "")
        self.assertEqual(request.call_count, 3)
        self.assertEqual(set(main.AI_BUSY), {"b", "c"})
        pause.assert_not_called()

    @patch.object(main, "_ai_left", return_value=4)
    @patch.dict(main.os.environ, {"GEMINI_API_KEY": "test", "OPENROUTER_API_KEY": "sk-or-test"}, clear=True)
    def test_exhausted_budget_applies_to_both_providers(self, left):
        with patch.object(main, "_fetch_json") as fetch:
            with self.assertRaisesRegex(RuntimeError, "время на ИИ"):
                main.ask_ai("", "")
            fetch.assert_not_called()
