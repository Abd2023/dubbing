import asyncio
import json
import shutil
import subprocess
import tempfile
import threading
import unittest
import wave
from pathlib import Path
from unittest.mock import AsyncMock, patch

import numpy as np
from fastapi.testclient import TestClient

import app
import natural
from pipeline import infer_progress, inspect_media


class NaturalTests(unittest.TestCase):
    def test_review_only_accepts_complete_translation_once(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            rows = [[0, 1, "Hello", "Selam"]]
            (path / "transcript.json").write_text(json.dumps(rows))
            job = dict(stage="review", status="processing", cancel_event=threading.Event(), out_dir=folder)
            with patch.dict(app.jobs, {"sample": job}), TestClient(app.app) as client:
                url = "/api/jobs/sample"
                self.assertEqual(client.get(url + "/review").json(), rows)
                for invalid in ([], ["  "], ["one", "two"]):
                    self.assertEqual(client.post(url + "/resume", json=invalid).status_code, 422)
                self.assertFalse((path / "approved.json").exists())
                self.assertEqual(client.post(url + "/resume", json=["Merhaba"]).status_code, 200)
                self.assertEqual(json.loads((path / "approved.json").read_text()), ["Merhaba"])
                self.assertEqual(client.post(url + "/resume", json=["new"]).status_code, 409)

    def test_structured_progress(self):
        self.assertEqual(infer_progress("STUDIO|review|38|Check text"), ("review", 38, "Check text"))
        self.assertEqual(natural.stamp(59.9999), "00:01:00,000")

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "Needs FFmpeg")
    def test_mix_background_and_fit_speech(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            source = path / "input.mp4"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=320x240:d=2",
                            "-c:v", "libx264", str(source)], check=True)
            rows = [[0, .6, "Hello", "Selam"], [.8, 1.2, "World", "Dünya"]]
            samples = (10000 * np.sin(np.arange(natural.RATE) * 0.1)).astype("<i2")
            with patch.object(natural, "speak", AsyncMock(return_value=samples)):
                asyncio.run(natural.synthesize(rows, path, 2))
            with wave.open(str(path / "speech.wav")) as speech:
                self.assertEqual(speech.getnframes(), natural.RATE * 2)
            self.assertIn("Dünya", (path / "tr.srt").read_text(encoding="utf8"))
            for background in (None, path / "speech.wav"):
                natural.render(source, path, background)
                self.assertEqual([s["codec_name"] for s in inspect_media(path / "dub.mp4")], ["h264", "aac"])
