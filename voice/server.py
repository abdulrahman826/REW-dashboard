"""JARVIS voice: turns a few seconds of speech into text, on this computer only.

The dashboard records, posts the clip here and gets the words back. This program has no database, no RINAAZ
password and no network access; audio is read from memory and never written to disk. It listens on 127.0.0.1 only
and answers only the dashboard's own page.

    <voice venv>\\Scripts\\python.exe -I voice\\server.py [--origin http://127.0.0.1:8000 ...]
"""
import argparse
import io
import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

PORT = 8765
DASHBOARD = ["http://127.0.0.1:8000", "http://localhost:8000"]
MAX_BYTES = 2_000_000  # a couple of minutes of the browser's audio
MODEL = Path.home() / ".venvs" / "jarvis-voice" / "models" / "faster-whisper-small"


def language_of(probabilities):
    """"en" or "hi". Spoken Urdu and Hindi are one language; Hindi's script is the one the dashboard can read."""
    heard = dict(probabilities)
    return "en" if heard.get("en", 0) >= heard.get("hi", 0) + heard.get("ur", 0) else "hi"


def decode(data):
    """The browser's clip as 16 kHz mono samples. Done here because faster-whisper 1.2.1's own reader fails on PyAV 19."""
    import av
    import numpy

    resampler = av.AudioResampler(format="s16", layout="mono", rate=16000)
    with av.open(io.BytesIO(data)) as container:
        frames = [part for frame in container.decode(audio=0) for part in resampler.resample(frame)]
    frames += resampler.resample(None)
    samples = numpy.concatenate([frame.to_ndarray() for frame in frames], axis=1)
    return samples.reshape(-1).astype(numpy.float32) / 32768.0


def load(model_dir):
    """The real transcriber. Imported here so the tests need no model and no packages."""
    from faster_whisper import WhisperModel

    model = WhisperModel(str(model_dir), device="cpu", compute_type="int8", local_files_only=True)

    def transcribe(data, language=None):
        audio = decode(data)
        # working the language out costs about as long again as writing the sentence down
        language = language or language_of(model.detect_language(audio)[2])
        segments, _ = model.transcribe(
            audio, language=language, vad_filter=True, condition_on_previous_text=False, hotwords="Jarvis"
        )
        return " ".join(segment.text.strip() for segment in segments).strip()

    return transcribe


def make_server(transcribe, origins, port=PORT):
    one_at_a_time = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        timeout = 20

        def allowed(self):
            here = self.server.server_address[1]
            return self.headers.get("Origin") in origins and self.headers.get("Host") in (
                f"127.0.0.1:{here}",
                f"localhost:{here}",
            )

        def reply(self, status, body=None):
            data = b"" if body is None else json.dumps(body).encode()
            self.send_response(status)
            if self.allowed():
                self.send_header("Access-Control-Allow-Origin", self.headers["Origin"])
                self.send_header("Access-Control-Allow-Methods", "GET, POST")
                self.send_header("Access-Control-Allow-Headers", "Content-Type")
                self.send_header("Vary", "Origin")
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def do_OPTIONS(self):
            self.reply(204 if self.allowed() else 403)

        def do_GET(self):
            if not self.allowed():
                return self.reply(403)
            self.reply(200, {"ok": True}) if self.path == "/health" else self.reply(404)

        def do_POST(self):
            length = self.headers.get("Content-Length", "")
            length = int(length) if length.isdigit() else 0
            # read before answering, or Windows drops the connection instead of delivering the refusal
            data = self.rfile.read(length) if length <= MAX_BYTES + 1 else b""
            if not self.allowed():
                return self.reply(403)
            url = urlsplit(self.path)
            if url.path != "/transcribe":
                return self.reply(404)
            if not self.headers.get("Content-Type", "").startswith("audio/"):
                return self.reply(415)
            if not 0 < length <= MAX_BYTES:
                return self.reply(413)
            try:
                asked = parse_qs(url.query).get("language", [""])[0]
                with one_at_a_time:
                    text = transcribe(data, asked if asked in ("en", "hi") else None)
            except Exception as error:  # whatever the decoder or model raises, the page gets a plain answer
                print(f"could not transcribe: {type(error).__name__}: {error}")
                return self.reply(400, {"error": "Could not read that audio."})
            self.reply(200, {"text": text})

        def log_message(self, *args):
            pass  # nothing about what was said is logged

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--origin", action="append", help="dashboard address allowed to use this (repeatable)")
    parser.add_argument("--model", type=Path, default=MODEL)
    parser.add_argument("--port", type=int, default=PORT)
    args = parser.parse_args()
    os.environ["HF_HUB_OFFLINE"] = "1"  # the model is on disk; never fetch anything while running
    if not (args.model / "model.bin").is_file():
        raise SystemExit(f"Speech model not found in {args.model}. See voice/README.md.")
    server = make_server(load(args.model), args.origin or DASHBOARD, args.port)
    print(f"JARVIS voice is ready on 127.0.0.1:{args.port}. Close this window to stop it.", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
