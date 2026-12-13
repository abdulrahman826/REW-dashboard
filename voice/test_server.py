"""Checks the voice service without the speech model: `python voice/test_server.py` (standard library only)."""
import http.client
import importlib.util
import io
import json
import threading
import unittest
import wave

from server import decode, language_of, make_server

PAGE = "http://127.0.0.1:8000"


class ServiceTest(unittest.TestCase):
    def setUp(self):
        self.heard = []
        self.languages = []

        def transcribe(data, language=None):
            if data == b"broken":
                raise ValueError("not audio")
            self.heard.append(data)
            self.languages.append(language)
            return "Ahmed paid 500"

        self.server = make_server(transcribe, [PAGE], port=0)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def ask(self, method="POST", path="/transcribe", body=b"abc", origin=PAGE, kind="audio/webm", host=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        self.addCleanup(connection.close)
        headers = {"Content-Type": kind}
        if origin:
            headers["Origin"] = origin
        if host:
            headers["Host"] = host
        connection.request(method, path, body if method == "POST" else None, headers)
        response = connection.getresponse()
        text = response.read()
        return response.status, dict(response.headers), json.loads(text) if text else None

    def test_turns_the_dashboards_audio_into_text(self):
        status, headers, body = self.ask()
        self.assertEqual((status, body), (200, {"text": "Ahmed paid 500"}))
        self.assertEqual(headers["Access-Control-Allow-Origin"], PAGE)
        self.assertEqual(self.heard, [b"abc"])

    def test_skips_working_out_the_language_when_told_it(self):
        self.assertEqual(self.ask(path="/transcribe?language=hi")[0], 200)
        self.ask()
        self.ask(path="/transcribe?language=fr")  # not one the dashboard can read: work it out instead
        self.assertEqual(self.languages, ["hi", None, None])

    def test_answers_no_other_web_page(self):
        for origin in ("http://evil.example", "http://127.0.0.1:9999", None):
            status, headers, _ = self.ask(origin=origin)
            self.assertEqual(status, 403, origin)
            self.assertNotIn("Access-Control-Allow-Origin", headers)
        self.assertEqual(self.heard, [])

    def test_refuses_another_name_for_this_computer(self):
        # a web page that points its own domain at 127.0.0.1 still sends that domain as Host
        self.assertEqual(self.ask(host=f"evil.example:{self.port}")[0], 403)

    def test_takes_only_audio_of_a_sensible_size(self):
        self.assertEqual(self.ask(kind="text/plain")[0], 415)
        self.assertEqual(self.ask(body=b"")[0], 413)
        self.assertEqual(self.ask(body=b"x" * 2_000_001)[0], 413)
        self.assertEqual(self.heard, [])

    def test_says_so_when_the_audio_cannot_be_read(self):
        self.assertEqual(self.ask(body=b"broken")[0], 400)

    def test_health_and_the_browsers_permission_check(self):
        self.assertEqual(self.ask("GET", "/health")[::2], (200, {"ok": True}))
        status, headers, _ = self.ask("OPTIONS")
        self.assertEqual(status, 204)
        self.assertEqual(headers["Access-Control-Allow-Headers"], "Content-Type")
        self.assertEqual(self.ask("GET", "/health", origin="http://evil.example")[0], 403)


class LanguageTest(unittest.TestCase):
    def test_hindi_and_urdu_are_one_spoken_language(self):
        self.assertEqual(language_of([("en", 0.4), ("hi", 0.3), ("ur", 0.25)]), "hi")
        self.assertEqual(language_of([("en", 0.6), ("hi", 0.3)]), "en")


@unittest.skipUnless(importlib.util.find_spec("av"), "needs the voice packages: run with the voice venv's python")
class DecodeTest(unittest.TestCase):
    def test_gives_the_model_16_kHz_mono_whatever_came_in(self):
        clip = io.BytesIO()
        with wave.open(clip, "wb") as out:
            out.setnchannels(2)
            out.setsampwidth(2)
            out.setframerate(48000)
            out.writeframes(b"\x00\x40" * 2 * 48000)  # one second, both channels at half volume
        audio = decode(clip.getvalue())
        self.assertAlmostEqual(len(audio), 16000, delta=200)
        self.assertAlmostEqual(float(audio[8000]), 0.5, delta=0.01)


if __name__ == "__main__":
    unittest.main()
