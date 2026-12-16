from __future__ import annotations

import shutil
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

from pipeline import EngineManager, build_pipeline_command, ensure_h264_aac, inspect_media, run_pipeline, validate_video_file


class PipelineTests(unittest.TestCase):
    @unittest.skipUnless(os.name == "nt", "The bundled engine uses Windows DLL search rules")
    def test_spawned_engine_worker_can_import_qtcore(self) -> None:
        engine = EngineManager(Path(__file__).resolve().parents[1] / "runtime")
        qt_core = engine.engine_dir / "_internal" / "PySide6" / "QtCore.pyd"
        if not engine.python_executable.is_file() or not qt_core.is_file():
            self.skipTest("The bundled Windows engine is not installed")

        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder) / "qt_spawn_check.py"
            script.write_text(
                "import multiprocessing\n"
                "def import_qtcore():\n"
                "    from PySide6.QtCore import QLocale\n"
                "    return QLocale.system().name()\n"
                "if __name__ == '__main__':\n"
                "    with multiprocessing.get_context('spawn').Pool(1) as pool:\n"
                "        print('QtCore worker ok:', pool.apply(import_qtcore))\n",
                encoding="utf-8",
            )
            result = subprocess.run(
                [str(engine.python_executable), str(script)],
                env=engine.cli_environment(),
                capture_output=True,
                text=True,
                timeout=45,
                check=False,
            )

        self.assertEqual(result.returncode, 0, result.stderr or result.stdout)
        self.assertIn("QtCore worker ok:", result.stdout)

    def test_engine_environment_prepares_dll_search_for_spawned_workers(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            engine_dir = Path(folder) / "pyvideotrans"
            internal = engine_dir / "_internal"
            required_dirs = (
                internal / "PySide6",
                internal / "shiboken6",
                internal / "torch" / "lib",
                internal / "onnxruntime" / "capi",
                internal / "vendor.libs",
                internal / "nvidia" / "cuda_runtime" / "bin",
            )
            for directory in required_dirs:
                directory.mkdir(parents=True, exist_ok=True)

            engine = EngineManager(Path(folder))
            environment = engine.cli_environment()
            sitecustomize = (internal / "sitecustomize.py").read_text(encoding="utf-8")

            self.assertTrue(sitecustomize.startswith("from __future__ import annotations"))
            self.assertIn("_DLL_DIRECTORY_HANDLES.append(os.add_dll_directory", sitecustomize)
            self.assertTrue(all(str(directory) in environment["PATH"] for directory in required_dirs))

    def test_voice_preset_commands_keep_the_selected_tts_path(self) -> None:
        natural = build_pipeline_command(Path("cli.exe"), Path("input.mp4"), Path("out"), "natural", True, False)
        balanced = build_pipeline_command(Path("cli.exe"), Path("input.mp4"), Path("out"), "balanced", True, True)
        closer = build_pipeline_command(Path("cli.exe"), Path("input.mp4"), Path("out"), "closer", False, True)

        self.assertIn("tr-TR-EmelNeural", natural)
        self.assertIn("clone", balanced)
        self.assertIn("clone", closer)
        self.assertEqual(natural[natural.index("--tts_type") + 1], "0")
        self.assertEqual(balanced[balanced.index("--tts_type") + 1], "7")
        self.assertEqual(closer[closer.index("--tts_type") + 1], "7")
        self.assertEqual(balanced[balanced.index("--translate_type") + 1], "1")
        self.assertEqual(balanced[balanced.index("--model_name") + 1], "large-v3-turbo")
        self.assertIn("--enable_diariz", balanced)
        self.assertIn("--is_separate", closer)
        self.assertIn("--cuda", balanced)
        self.assertNotIn("--cuda", natural)
        self.assertEqual(natural[natural.index("--subtitle_type") + 1], "2")
        self.assertEqual(closer[closer.index("--subtitle_type") + 1], "0")
        python_cli = build_pipeline_command(Path("cli.py"), Path("input.mp4"), Path("out"), "natural", True, False)
        self.assertEqual(python_cli[:2], [sys.executable, "cli.py"])

    @unittest.skipUnless(shutil.which("ffprobe"), "FFprobe is not installed")
    def test_invalid_media_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "not-a-video.mp4"
            source.write_text("not a video", encoding="utf-8")
            with self.assertRaises(ValueError):
                validate_video_file(source)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg/FFprobe are not installed")
    def test_video_without_audio_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "silent.mp4"
            built = subprocess.run(
                [
                    shutil.which("ffmpeg") or "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                    "-f", "lavfi", "-i", "color=c=black:s=320x240:r=12:d=1",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", str(source),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(built.returncode, 0, built.stderr)
            with self.assertRaisesRegex(ValueError, "no audio stream"):
                validate_video_file(source)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg/FFprobe are not installed")
    def test_delivery_is_h264_aac_and_can_embed_soft_subtitles(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / "source.mp4"
            srt = root / "source.srt"
            srt.write_text("1\n00:00:00,000 --> 00:00:00,800\nMerhaba dünya\n", encoding="utf-8")
            built = subprocess.run(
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
            self.assertEqual(built.returncode, 0, built.stderr)

            final, has_subtitles = ensure_h264_aac(source, root, True, srt)
            self.assertTrue(final.is_file())
            self.assertTrue(has_subtitles)
            streams = inspect_media(final)
            self.assertTrue(any(s.get("codec_type") == "video" and s.get("codec_name") == "h264" for s in streams))
            self.assertTrue(any(s.get("codec_type") == "audio" and s.get("codec_name") == "aac" for s in streams))
            self.assertTrue(any(s.get("codec_type") == "subtitle" and s.get("codec_name") == "mov_text" for s in streams))

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg/FFprobe are not installed")
    def test_delivery_removes_soft_subtitles_when_disabled(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / "source.mp4"
            srt = root / "source.srt"
            srt.write_text("1\n00:00:00,000 --> 00:00:00,800\nMerhaba\n", encoding="utf-8")
            built = subprocess.run(
                [
                    shutil.which("ffmpeg") or "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                    "-f", "lavfi", "-i", "color=c=black:s=320x240:r=12:d=1",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=1",
                    "-i", str(srt), "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
                    "-c:s", "mov_text", "-shortest", str(source),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(built.returncode, 0, built.stderr)

            final, has_subtitles = ensure_h264_aac(source, root, False, None)
            self.assertFalse(has_subtitles)
            self.assertFalse(any(s.get("codec_type") == "subtitle" for s in inspect_media(final)))

    @unittest.skipUnless(sys.executable, "Python is unavailable")
    def test_cancellation_interrupts_process_without_waiting_for_output(self) -> None:
        cancel = threading.Event()
        threading.Timer(0.35, cancel.set).start()
        started = time.monotonic()
        command = [sys.executable, "-c", "import time; time.sleep(20)"]
        code, _ = run_pipeline(command, Path.cwd(), cancel, lambda *_args: None)
        self.assertNotEqual(code, 0)
        self.assertLess(time.monotonic() - started, 5)


if __name__ == "__main__":
    unittest.main()
