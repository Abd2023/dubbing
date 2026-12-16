from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pipeline import EngineManager
from voice_reference import assign_speaker_references


class VoiceReferenceTests(unittest.TestCase):
    def test_engine_reports_numpy_package_completeness(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            manager = EngineManager(Path(folder) / "runtime")
            self.assertFalse(manager.numpy_package_ready)
            numpy_dir = manager.engine_dir / "_internal" / "numpy"
            for relative in ("__init__.py", "core/__init__.py", "core/multiarray.py", "linalg/__init__.py"):
                package_file = numpy_dir / relative
                package_file.parent.mkdir(parents=True, exist_ok=True)
                package_file.write_text("", encoding="utf-8")
            self.assertTrue(manager.numpy_package_ready)

    def test_engine_reports_http_package_completeness(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            manager = EngineManager(Path(folder) / "runtime")
            self.assertFalse(manager.http_packages_ready)
            internal = manager.engine_dir / "_internal"
            for relative in (
                "requests/__init__.py",
                "certifi/__init__.py",
                "charset_normalizer/__init__.py",
                "anyio/__init__.py",
                "exceptiongroup/__init__.py",
                "h11/__init__.py",
                "httpcore/__init__.py",
                "httpx/__init__.py",
                "idna/__init__.py",
                "pynvml.py",
                "simplejson/__init__.py",
                "sniffio/__init__.py",
                "tenacity/__init__.py",
                "typing_extensions.py",
                "urllib3/__init__.py",
            ):
                package_file = internal / relative
                package_file.parent.mkdir(parents=True, exist_ok=True)
                package_file.write_text("", encoding="utf-8")
            self.assertTrue(manager.http_packages_ready)

    def test_engine_reports_runtime_package_completeness(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            manager = EngineManager(Path(folder) / "runtime")
            self.assertFalse(manager.runtime_packages_ready)
            internal = manager.engine_dir / "_internal"
            for relative in (
                "pydub/__init__.py",
                "soundfile.py",
                "edge_tts/__init__.py",
                "srt.py",
                "tabulate/__init__.py",
                "pyrubberband/__init__.py",
                "attrs/__init__.py",
                "aiofiles/__init__.py",
                "aiohappyeyeballs/__init__.py",
                "aiosignal/__init__.py",
                "async_timeout/__init__.py",
                "filelock/__init__.py",
                "fsspec/__init__.py",
                "sympy/__init__.py",
                "mpmath/__init__.py",
                "lazy_loader/__init__.py",
                "audioread/__init__.py",
                "joblib/__init__.py",
                "pooch/__init__.py",
                "threadpoolctl.py",
                "einops/__init__.py",
                "sortedcontainers/__init__.py",
                "hyperpyyaml/__init__.py",
                "ruamel/yaml/__init__.py",
                "lightning_utilities/__init__.py",
                "omegaconf/__init__.py",
                "antlr4/__init__.py",
                "coloredlogs/__init__.py",
                "humanfriendly/__init__.py",
                "flatbuffers/__init__.py",
                "rich/__init__.py",
                "click/__init__.py",
                "importlib_metadata/__init__.py",
                "zipp/__init__.py",
                "markupsafe/__init__.py",
                "pkg_resources/__init__.py",
                "PIL/_version.py",
                "aiohttp/__init__.py",
                "av/__init__.py",
                "ctranslate2/__init__.py",
                "frozenlist/__init__.py",
                "multidict/__init__.py",
                "propcache/__init__.py",
                "yarl/__init__.py",
                "pandas/__init__.py",
                "psutil/__init__.py",
                "sentencepiece/__init__.py",
                "soxr/__init__.py",
                "yaml/__init__.py",
                "cryptography/__init__.py",
                "pytorch_lightning/__init__.py",
                "tomli/__init__.py",
                "jmespath/__init__.py",
                "pyarrow/__init__.py",
                "grpc/__init__.py",
            ):
                package_file = internal / relative
                package_file.parent.mkdir(parents=True, exist_ok=True)
                content = '__version__ = "8.4.0"\n' if relative == "PIL/_version.py" else ""
                package_file.write_text(content, encoding="utf-8")
            self.assertFalse(manager.runtime_packages_ready)
            (internal / "PIL" / "_version.py").write_text('__version__ = "12.1.1"\n', encoding="utf-8")
            self.assertTrue(manager.runtime_packages_ready)

    def test_diarized_lines_share_one_reference_per_speaker(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / "vocal.wav"
            source.touch()
            queue = [
                {"line": 1, "role": "clone", "ref_wav": "old-1.wav"},
                {"line": 2, "role": "clone", "ref_wav": "old-2.wav"},
                {"line": 3, "role": "clone", "ref_wav": "old-3.wav"},
            ]
            segments = [
                {"startraw": 0, "endraw": 2, "text": "first"},
                {"startraw": 2, "endraw": 4, "text": "second"},
                {"startraw": 4, "endraw": 6.5, "text": "third"},
            ]
            with patch("voice_reference._join_reference_segments", return_value=True) as join:
                fallbacks = assign_speaker_references(
                    queue, segments, ["spk0", "spk0", "spk1"], source, root / "out", 5.0
                )

            self.assertEqual(queue[0]["role"], "clone")
            self.assertEqual(queue[1]["role"], "clone")
            self.assertEqual(queue[0]["ref_wav"], queue[1]["ref_wav"])
            self.assertEqual(queue[2]["role"], "default")
            self.assertNotIn("ref_wav", queue[2])
            self.assertEqual(fallbacks, ["spk1"])
            self.assertEqual(join.call_count, 1)
            intervals = join.call_args.args[2]
            self.assertAlmostEqual(sum(end - start for start, end in intervals), 4.0)

    def test_missing_diarization_uses_long_lines_and_falls_back_on_short_lines(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source = root / "vocal.wav"
            source.touch()
            queue = [
                {"line": 1, "role": "clone", "ref_wav": "old-1.wav"},
                {"line": 2, "role": "clone", "ref_wav": "old-2.wav"},
            ]
            segments = [
                {"startraw": 0, "endraw": 4, "text": "long line"},
                {"startraw": 4, "endraw": 5, "text": "short line"},
            ]
            with patch("voice_reference._join_reference_segments", return_value=True) as join:
                fallbacks = assign_speaker_references(queue, segments, [], source, root / "out", 5.0)

            self.assertEqual(queue[0]["role"], "clone")
            self.assertTrue(queue[0]["ref_wav"].endswith("speaker-reference-unknown-line-1.wav"))
            self.assertEqual(queue[1]["role"], "default")
            self.assertNotIn("ref_wav", queue[1])
            self.assertEqual(fallbacks, ["__diarization_missing__", "unknown-line-2"])
            self.assertEqual(join.call_count, 1)

    def test_engine_environment_carries_voice_preset_without_importing_models(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            manager = EngineManager(Path(folder) / "runtime")
            env = manager.cli_environment("closer")
            self.assertEqual(env["TURKISH_DUB_PRESET"], "closer")

            manager.engine_dir.mkdir(parents=True, exist_ok=True)
            manager._write_cli_runner()
            runner = manager.cli_runner_path.read_text(encoding="utf-8")
            self.assertIn("install_pyvideotrans_reference_patch", runner)
            self.assertIn("TURKISH_DUB_PRESET", runner)
            self.assertIn("internal / 'PySide6'", runner)
            self.assertIn("internal / 'shiboken6'", runner)

    def test_qt_runtime_repair_creates_package_initializers(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            manager = EngineManager(Path(folder) / "runtime")
            shiboken_init = manager.engine_dir / "_internal" / "shiboken6" / "__init__.py"
            shiboken_init.parent.mkdir(parents=True, exist_ok=True)
            shiboken_init.write_text("__version__ = '6.9.2'\n", encoding="utf-8")
            self.assertFalse(manager.qt_import_packages_ready)
            manager._ensure_qt_import_packages()
            self.assertTrue(manager.qt_import_packages_ready)
            self.assertIn("__minimum_python_version__", shiboken_init.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
