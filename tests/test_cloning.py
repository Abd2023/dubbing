import asyncio
import json
import tempfile
import threading
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import app
import natural
import cloning


class CloneTests(unittest.TestCase):
    def test_incomplete_models_disable_cloning(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(cloning, "WEIGHTS", Path(folder)), \
             patch.object(cloning, "interpreter", return_value=Path("python.exe")), \
             patch.object(cloning, "FILES", {"ve.pt": 12}), patch.object(cloning, "BUNDLE") as bundle:
            bundle.cuda_available = True
            self.assertFalse(cloning.ready())
            (Path(folder) / "ve.pt").write_bytes(bytes(4))
            self.assertFalse(cloning.ready())
            (Path(folder) / "ve.pt").write_bytes(bytes(12))
            self.assertTrue(cloning.ready())

    def test_review_persists_distinct_speakers(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            rows = [[0, 4, "Hello", "Selam"], [4, 8, "How are you?", "Nasılsın?"]]
            (path / "transcript.json").write_text(json.dumps(rows))
            job = dict(stage="review", status="processing", cancel_event=threading.Event(), out_dir=folder)
            with patch.dict(app.jobs, {"sample": job}), TestClient(app.app) as client:
                url = "/api/jobs/sample/resume?speakers="
                texts = ["Merhaba", "Nasılsın?"]
                for invalid in ("1", "0,1", "1,100"):
                    self.assertEqual(client.post(url+invalid, json=texts).status_code, 422)
                self.assertEqual(client.post(url+"1,2", json=texts).status_code, 200)
                self.assertEqual(json.loads((path / "speakers.json").read_text()), ["1", "2"])

    def test_cloned_audio_uses_local_wav_and_preserves_silence(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(natural, "speak") as edge:
            path = Path(folder)
            with wave.open(str(path / "clone-0.wav"), "wb") as output:
                output.setparams((1, 2, 24000, 0, "NONE", ""))
                output.writeframes(b"\x10\x00" * 2400)
            asyncio.run(natural.synthesize([[.2, .9, "Hi", "Selam"]], path, 1, True))
            edge.assert_not_called()
            with wave.open(str(path / "speech.wav")) as audio:
                self.assertEqual(audio.getnframes(), 24000)
                self.assertEqual(audio.readframes(4800), bytes(9600))
                self.assertEqual(audio.readframes(1), b"\x10\x00")
