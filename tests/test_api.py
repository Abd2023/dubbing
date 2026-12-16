from __future__ import annotations

import unittest
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import PropertyMock, patch

from fastapi.testclient import TestClient

import app as dubbing_app
from pipeline import inspect_media


class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(dubbing_app.app)

    def tearDown(self) -> None:
        with dubbing_app.jobs_lock:
            dubbing_app.active_job_id = None

    def test_health_and_home_are_available_on_localhost(self) -> None:
        health = self.client.get("/api/health")
        self.assertEqual(health.status_code, 200)
        self.assertIn("cuda_available", health.json())
        self.assertEqual(self.client.get("/").status_code, 200)

    def test_remote_origin_is_rejected(self) -> None:
        response = self.client.get("/api/health", headers={"origin": "https://example.com"})
        self.assertEqual(response.status_code, 403)
        prefix = self.client.get("/api/health", headers={"origin": "http://localhost.attacker.test:8765"})
        self.assertEqual(prefix.status_code, 403)
        other_port = self.client.get("/api/health", headers={"origin": "http://localhost:8000"})
        self.assertEqual(other_port.status_code, 403)

    def test_app_origin_is_accepted(self) -> None:
        response = self.client.get("/api/health", headers={"origin": "http://127.0.0.1:8765"})
        self.assertEqual(response.status_code, 200)

    def test_unsupported_extension_is_rejected_before_job_creation(self) -> None:
        response = self.client.post("/api/jobs", files={"file": ("notes.txt", b"not a video", "text/plain")})
        self.assertEqual(response.status_code, 415)
        self.assertIsNone(dubbing_app.active_job_id)

    def test_invalid_video_upload_is_rejected_and_releases_job_slot(self) -> None:
        response = self.client.post("/api/jobs", files={"file": ("invalid.mp4", b"not a video", "video/mp4")})
        self.assertEqual(response.status_code, 415)
        self.assertIsNone(dubbing_app.active_job_id)

    def test_second_upload_is_rejected_while_slot_is_reserved(self) -> None:
        with dubbing_app.jobs_lock:
            dubbing_app.active_job_id = "already-running"
        response = self.client.post("/api/jobs", files={"file": ("video.mp4", b"data", "video/mp4")})
        self.assertEqual(response.status_code, 409)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg/FFprobe are not installed")
    def test_upload_returns_playable_mp4_and_srt(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / "sample.mp4"
            generated = subprocess.run(
                [
                    shutil.which("ffmpeg") or "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                    "-f", "lavfi", "-i", "color=c=black:s=320x240:r=12:d=1",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=1",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(source),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(generated.returncode, 0, generated.stderr)
            fake_engine = root / "fake-engine"
            fake_engine.mkdir()
            cli_path = fake_engine / "cli.exe"
            data_dir = root / "jobs"
            output_dir = root / "TurkishDubs"
            pipeline_finished = threading.Event()

            def fake_build(**kwargs):
                return [str(cli_path), "--output-dir", str(kwargs["output_dir"])]

            def fake_run(command, cwd, cancel_event, on_line, env=None):
                job_output = Path(command[command.index("--output-dir") + 1])
                job_output.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, job_output / "sample_tr.mp4")
                (job_output / "sample_tr.srt").write_text(
                    "1\n00:00:00,000 --> 00:00:00,800\nMerhaba dünya\n", encoding="utf-8"
                )
                on_line("Translation complete", "translating", 35, "Translating")
                pipeline_finished.set()
                return 0, ["Translation complete"]

            with (
                patch.object(dubbing_app, "DATA_DIR", data_dir),
                patch.object(dubbing_app, "OUTPUT_DIR", output_dir),
                patch.object(dubbing_app, "build_pipeline_command", side_effect=fake_build),
                patch.object(dubbing_app, "run_pipeline", side_effect=fake_run),
                patch.object(type(dubbing_app.engine), "cli_path", new_callable=PropertyMock, return_value=cli_path),
                patch.object(type(dubbing_app.engine), "installation_ready", new_callable=PropertyMock, return_value=True),
                patch.object(type(dubbing_app.engine), "cuda_available", new_callable=PropertyMock, return_value=False),
            ):
                with source.open("rb") as video:
                    response = self.client.post(
                        "/api/jobs",
                        files={"file": ("sample.mp4", video, "video/mp4")},
                        data={"voice_preset": "natural", "include_subtitles": "true"},
                    )
                self.assertEqual(response.status_code, 200, response.text)
                job_id = response.json()["id"]
                self.assertTrue(pipeline_finished.wait(3))
                deadline = time.monotonic() + 5
                while time.monotonic() < deadline:
                    job = self.client.get(f"/api/jobs/{job_id}").json()
                    if job["status"] in {"complete", "failed"}:
                        break
                    time.sleep(0.05)
                self.assertEqual(job["status"], "complete", job.get("error"))
                video_result = self.client.get(f"/api/jobs/{job_id}/result?kind=video")
                subtitle_result = self.client.get(f"/api/jobs/{job_id}/result?kind=subtitle")
                self.assertEqual(video_result.status_code, 200)
                self.assertEqual(subtitle_result.status_code, 200)
                streams = inspect_media(output_dir / job["output_name"])
                self.assertTrue(any(s.get("codec_type") == "video" and s.get("codec_name") == "h264" for s in streams))
                self.assertTrue(any(s.get("codec_type") == "audio" and s.get("codec_name") == "aac" for s in streams))
                self.assertTrue(any(s.get("codec_type") == "subtitle" for s in streams))
                with dubbing_app.jobs_lock:
                    dubbing_app.jobs.pop(job_id, None)


if __name__ == "__main__":
    unittest.main()
