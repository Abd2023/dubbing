from __future__ import annotations

import os
import queue
import json
import hashlib
import shutil
import subprocess
import sys
import threading
import urllib.request
from pathlib import Path
from typing import Callable


ENGINE_URL = "https://huggingface.co/mortimerme/repocollect/resolve/main/win-pyvideotrans-v4.20.7z?download=true"
ENGINE_SOURCE_URL = "https://github.com/jianchang512/pyvideotrans/archive/ef65380.zip"
ENGINE_PYTHON_URL = "https://github.com/astral-sh/python-build-standalone/releases/download/20261009/cpython-3.10.22%2B20261009-x86_64-pc-windows-msvc-install_only_stripped.tar.gz"
ENGINE_PYTHON_SHA256 = "f20288c45ff11e7fe026f40ddcfb2acfe695cec18860746639e289142a589745"
ENGINE_VERSION = "v4.20"
ENGINE_NUMPY_VERSION = "1.26.0"
ENGINE_HTTP_PACKAGES = (
    "requests==2.32.5",
    "certifi==2025.10.5",
    "charset-normalizer==3.4.4",
    "anyio==4.9.0",
    "exceptiongroup==1.2.2",
    "h11==0.14.0",
    "httpcore==1.0.6",
    "httpx==0.28.1",
    "idna==3.11",
    "nvidia-ml-py==13.615.71",
    "simplejson==3.19.3",
    "sniffio==1.3.1",
    "tenacity==9.1.2",
    "typing-extensions==4.15.0",
    "urllib3==2.5.0",
)
ENGINE_RUNTIME_PACKAGES = (
    "pydub==0.25.1",
    "soundfile==0.13.1",
    "edge-tts==7.3.1",
    "srt==3.5.2",
    "tabulate==0.9.0",
    "pyrubberband==0.4.0",
    "sounddevice==0.5.5",
    "attrs==25.3.0",
    "aiofiles==24.1.0",
    "aiohappyeyeballs==2.6.1",
    "aiosignal==1.3.2",
    "async-timeout==5.0.1",
    "filelock==3.13.1",
    "fsspec==2024.6.1",
    "sympy==1.14.0",
    "mpmath==1.3.0",
    "lazy-loader==0.4",
    "audioread==3.0.1",
    "joblib==1.5.1",
    "pooch==1.8.2",
    "threadpoolctl==3.6.0",
    "einops==0.8.2",
    "sortedcontainers==2.4.0",
    "hyperpyyaml==1.2.3",
    "ruamel-yaml==0.18.17",
    "ruamel-yaml-clib==0.2.15",
    "lightning-utilities==0.15.3",
    "omegaconf==2.3.0",
    "antlr4-python3-runtime==4.9.3",
    "julius==0.2.7",
    "pyloudnorm==0.2.0",
    "torch-audiomentations==0.12.0",
    "torch-pitch-shift==1.2.5",
    "primepy==1.3",
    "sqlalchemy==2.0.48",
    "mako==1.3.10",
    "colorlog==6.10.1",
    "optuna==4.7.0",
    "tensorboardx==2.6.4",
    "pykakasi==2.3.0",
    "jaconv==0.4.0",
    "coloredlogs==15.0.1",
    "humanfriendly==10.0",
    "flatbuffers==25.9.23",
    "annotated-types==0.6.0",
    "rich==14.2.0",
    "markdown-it-py==4.0.0",
    "mdurl==0.1.2",
    "click==8.1.7",
    "typer==0.19.2",
    "shellingham==1.5.4",
    "importlib-metadata==8.7.0",
    "zipp==3.23.0",
    "h2==3.2.0",
    "hpack==3.0.0",
    "hyperframe==5.2.0",
    "markupsafe==2.1.3",
    "pillow==12.1.1",
    "setuptools==80.9.0",
    "fonttools==4.43.1",
    "aiohttp==3.12.13",
    "av==16.0.1",
    "ctranslate2==4.8.0",
    "frozenlist==1.7.0",
    "multidict==6.7.1",
    "propcache==0.3.2",
    "yarl==1.20.1",
    "pandas==2.3.0",
    "psutil==6.0.0",
    "sentencepiece==0.2.0",
    "soxr==0.5.0.post1",
    "pyyaml==6.0.3",
    "cryptography==45.0.4",
    "pytorch-lightning==2.6.1",
    "tomli==2.4.0",
    "contourpy==1.1.1",
    "editdistance==0.8.1",
    "websockets==13.1",
    "xxhash==3.5.0",
    "msgpack==1.1.1",
    "jiter==0.11.1",
    "h5py==3.10.0",
    "jmespath==0.10.0",
    "pyarrow==20.0.0",
    "grpcio==1.60.0",
)
CHUNK_SIZE = 1024 * 1024


class EngineManager:
    def __init__(self, runtime_dir: Path):
        self.runtime_dir = runtime_dir
        self.engine_dir = runtime_dir / "pyvideotrans"
        self.archive_path = runtime_dir / "win-pyvideotrans-v4.20.7z"
        self.source_archive_path = runtime_dir / "pyvideotrans-source-ef65380.zip"
        self.python_archive_path = runtime_dir / "python-3.10.22-standalone.tar.gz"

    @property
    def cli_path(self) -> Path | None:
        if not self.engine_dir.exists():
            return None
        candidates = (
            self.engine_dir / "cli.exe",
            self.engine_dir / "cli.py",
            self.engine_dir / "videotrans" / "cli.py",
        )
        for candidate in candidates:
            if candidate.is_file():
                return candidate
        return None

    @property
    def bundled_engine_ready(self) -> bool:
        return all(
            path.is_file()
            for path in (
                self.engine_dir / "sp.exe",
                self.engine_dir / "_internal" / "python310.dll",
                self.engine_dir / "ffmpeg" / "ffmpeg.exe",
            )
        )

    @property
    def installation_ready(self) -> bool:
        return bool(
            self.cli_path
            and self.python_executable.is_file()
            and self.cli_runner_path.is_file()
            and self.numpy_package_ready
            and self.qt_import_packages_ready
            and self.http_packages_ready
            and self.runtime_packages_ready
        )

    @property
    def python_executable(self) -> Path:
        python_dir = self.engine_dir / "python310"
        expected = (
            python_dir / "python.exe",
            python_dir / "python" / "install" / "python.exe",
            python_dir / "python" / "install" / "bin" / "python.exe",
        )
        for candidate in expected:
            if candidate.is_file():
                return candidate
        return next(python_dir.rglob("python.exe"), expected[0]) if python_dir.exists() else expected[0]

    @property
    def cli_runner_path(self) -> Path:
        return self.engine_dir / "cli_runner.py"

    @property
    def version(self) -> str | None:
        return ENGINE_VERSION if self.installation_ready else None

    @property
    def engine_root(self) -> Path:
        cli = self.cli_path
        return cli.parent if cli else self.engine_dir

    def native_dll_directories(self) -> list[Path]:
        internal = self.engine_dir / "_internal"
        directories = [
            internal,
            internal / "torch" / "lib",
            internal / "onnxruntime" / "capi",
            internal / "PySide6",
            internal / "shiboken6",
        ]
        if internal.is_dir():
            directories.extend(path for path in internal.iterdir() if path.is_dir() and path.name.endswith(".libs"))
        nvidia = internal / "nvidia"
        if nvidia.is_dir():
            for package in nvidia.iterdir():
                directories.extend(package / leaf for leaf in ("bin", "lib"))

        unique: dict[str, Path] = {}
        for path in directories:
            if path.is_dir():
                normalized = os.path.normcase(str(path.resolve()))
                unique.setdefault(normalized, path)
        return list(unique.values())

    def cli_environment(self, voice_preset: str = "natural") -> dict[str, str]:
        self._write_worker_sitecustomize()
        env = os.environ.copy()
        internal = self.engine_dir / "_internal"
        env["PYTHONPATH"] = os.pathsep.join(
            [str(self.engine_dir), str(internal), env.get("PYTHONPATH", "")]
        ).rstrip(os.pathsep)
        extra_paths = [str(path) for path in self.native_dll_directories()]
        env["PATH"] = os.pathsep.join(extra_paths + [env.get("PATH", "")]).rstrip(os.pathsep)
        env["TURKISH_DUB_PRESET"] = voice_preset
        return env

    @property
    def cuda_available(self) -> bool:
        return shutil.which("nvidia-smi") is not None

    @property
    def numpy_package_ready(self) -> bool:
        numpy_dir = self.engine_dir / "_internal" / "numpy"
        return all(
            (numpy_dir / relative).is_file()
            for relative in ("__init__.py", "core/__init__.py", "core/multiarray.py", "linalg/__init__.py")
        )

    @property
    def qt_import_packages_ready(self) -> bool:
        internal = self.engine_dir / "_internal"
        pyside_init = internal / "PySide6" / "__init__.py"
        shiboken_init = internal / "shiboken6" / "__init__.py"
        try:
            pyside_text = pyside_init.read_text(encoding="utf-8")
            shiboken_text = shiboken_init.read_text(encoding="utf-8")
        except OSError:
            return False
        return (
            "__version__" in pyside_text
            and "__minimum_python_version__" in shiboken_text
            and "__maximum_python_version__" in shiboken_text
        )

    @property
    def http_packages_ready(self) -> bool:
        internal = self.engine_dir / "_internal"
        return all(
            (internal / relative).is_file()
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
            )
        )

    @property
    def runtime_packages_ready(self) -> bool:
        internal = self.engine_dir / "_internal"
        required_files = (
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
        )
        if not all((internal / relative).is_file() for relative in required_files):
            return False
        try:
            pil_version = (internal / "PIL" / "_version.py").read_text(encoding="utf-8")
        except OSError:
            return False
        return "12.1.1" in pil_version

    def _ensure_qt_import_packages(self) -> None:
        internal = self.engine_dir / "_internal"
        pyside_dir = internal / "PySide6"
        shiboken_dir = internal / "shiboken6"
        pyside_dir.mkdir(parents=True, exist_ok=True)
        shiboken_dir.mkdir(parents=True, exist_ok=True)
        pyside_init = pyside_dir / "__init__.py"
        shiboken_init = shiboken_dir / "__init__.py"
        pyside_text = pyside_init.read_text(encoding="utf-8") if pyside_init.is_file() else ""
        if "__version__" not in pyside_text:
            pyside_init.write_text(
                "from __future__ import annotations\n"
                "import os\n"
                "from pathlib import Path\n"
                "_package_dir = Path(__file__).resolve().parent\n"
                "__version__ = '6.9.2'\n"
                "__version_info__ = (6, 9, 2)\n"
                "os.environ.setdefault('QT_PLUGIN_PATH', str(_package_dir / 'plugins'))\n"
                "os.environ.setdefault('QT_QPA_PLATFORM_PLUGIN_PATH', str(_package_dir / 'plugins' / 'platforms'))\n",
                encoding="utf-8",
            )
        shiboken_text = shiboken_init.read_text(encoding="utf-8") if shiboken_init.is_file() else ""
        if not all(token in shiboken_text for token in ("__minimum_python_version__", "__maximum_python_version__")):
            shiboken_init.write_text(
                "from __future__ import annotations\n"
                "from . import Shiboken\n"
                "__version__ = '6.9.2'\n"
                "__version_info__ = (6, 9, 2)\n"
                "__minimum_python_version__ = (3, 10)\n"
                "__maximum_python_version__ = (3, 13)\n",
                encoding="utf-8",
            )

    def _install_pinned_packages(
        self,
        packages: tuple[str, ...],
        label: str,
        *,
        only_binary: bool = True,
        timeout: int = 180,
    ) -> None:
        if not self.python_executable.is_file():
            raise RuntimeError(f"The matching Python runtime is required to repair {label}.")
        command = [
            str(self.python_executable), "-m", "pip", "install",
            "--disable-pip-version-check", "--no-input", "--no-deps", "--upgrade",
            "--target", str(self.engine_dir / "_internal"),
        ]
        if only_binary:
            command.append("--only-binary=:all:")
        command.extend(packages)
        try:
            result = subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=False)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise RuntimeError(f"Could not complete {label}: {exc}") from exc
        if result.returncode != 0:
            details = (result.stderr or result.stdout or "").strip().splitlines()
            tail = " ".join(details[-3:])
            raise RuntimeError(
                f"Could not install {label}. Check the internet connection and retry."
                + (f" Details: {tail}" if tail else "")
            )

    def _ensure_numpy_package(self, callback: Callable[[int, str], None]) -> None:
        if self.numpy_package_ready:
            return
        callback(97, f"Completing the bundled NumPy {ENGINE_NUMPY_VERSION} package…")
        self._install_pinned_packages((f"numpy=={ENGINE_NUMPY_VERSION}",), "the bundled NumPy package")
        if not self.numpy_package_ready:
            raise RuntimeError("Could not install the matching NumPy package. Check the internet connection and retry.")

    def _ensure_http_packages(self, callback: Callable[[int, str], None]) -> None:
        if self.http_packages_ready:
            return
        callback(98, "Completing the engine’s pinned HTTP packages…")
        self._install_pinned_packages(ENGINE_HTTP_PACKAGES, "the engine’s pinned HTTP packages")
        if not self.http_packages_ready:
            raise RuntimeError("Could not install the engine’s pinned HTTP packages. Check the internet connection and retry.")

    def _ensure_runtime_packages(self, callback: Callable[[int, str], None]) -> None:
        if self.runtime_packages_ready:
            return
        callback(99, "Completing the engine’s pinned audio and speech packages…")
        self._install_pinned_packages(
            ENGINE_RUNTIME_PACKAGES,
            "the engine’s pinned audio and speech packages",
            only_binary=False,
            timeout=300,
        )
        if not self.runtime_packages_ready:
            raise RuntimeError("Could not install the engine’s pinned audio and speech packages. Check the internet connection and retry.")

    def _write_cli_runner(self) -> None:
        self._write_worker_sitecustomize()
        self.cli_runner_path.write_text(
            "from __future__ import annotations\n"
            "import os, runpy, sys\n"
            "from pathlib import Path\n"
            "_DLL_DIRECTORY_HANDLES = []\n"
            "root = Path(__file__).resolve().parent\n"
            "internal = root / '_internal'\n"
            "sys.path.insert(0, str(internal))\n"
            "sys.path.insert(0, str(root))\n"
            "sys.path.insert(0, str(root.parent.parent))\n"
            "if hasattr(os, 'add_dll_directory'):\n"
            "    dll_dirs = [internal, internal / 'torch' / 'lib', internal / 'onnxruntime' / 'capi', internal / 'PySide6', internal / 'shiboken6']\n"
            "    dll_dirs.extend(p for p in internal.iterdir() if p.is_dir() and p.name.endswith('.libs'))\n"
            "    nvidia = internal / 'nvidia'\n"
            "    if nvidia.is_dir():\n"
            "        for package in nvidia.iterdir():\n"
            "            for leaf in ('bin', 'lib'):\n"
            "                dll_dirs.append(package / leaf)\n"
            "    for directory in dll_dirs:\n"
            "        if directory.is_dir():\n"
            "            try:\n"
            "                _DLL_DIRECTORY_HANDLES.append(os.add_dll_directory(str(directory)))\n"
            "            except OSError:\n"
            "                pass\n"
            "from voice_reference import install_pyvideotrans_reference_patch\n"
            "install_pyvideotrans_reference_patch(os.environ.get('TURKISH_DUB_PRESET', 'natural'))\n"
            "target = Path(sys.argv[1]).resolve()\n"
            "sys.argv = [str(target), *sys.argv[2:]]\n"
            "runpy.run_path(str(target), run_name='__main__')\n",
            encoding="utf-8",
        )

    def _write_worker_sitecustomize(self) -> None:
        internal = self.engine_dir / "_internal"
        internal.mkdir(parents=True, exist_ok=True)
        path = internal / "sitecustomize.py"
        content = (
            "from __future__ import annotations\n"
            "import os\n"
            "from pathlib import Path\n"
            "_DLL_DIRECTORY_HANDLES = []\n"
            "if os.name == 'nt' and hasattr(os, 'add_dll_directory'):\n"
            "    _internal = Path(__file__).resolve().parent\n"
            "    _dll_dirs = [_internal, _internal / 'torch' / 'lib', _internal / 'onnxruntime' / 'capi', _internal / 'PySide6', _internal / 'shiboken6']\n"
            "    _dll_dirs.extend(p for p in _internal.iterdir() if p.is_dir() and p.name.endswith('.libs'))\n"
            "    _nvidia = _internal / 'nvidia'\n"
            "    if _nvidia.is_dir():\n"
            "        for _package in _nvidia.iterdir():\n"
            "            _dll_dirs.extend(_package / _leaf for _leaf in ('bin', 'lib'))\n"
            "    for _directory in _dll_dirs:\n"
            "        if _directory.is_dir():\n"
            "            try:\n"
            "                _DLL_DIRECTORY_HANDLES.append(os.add_dll_directory(str(_directory)))\n"
            "            except OSError:\n"
            "                pass\n"
        )
        if not path.is_file() or path.read_text(encoding="utf-8") != content:
            path.write_text(content, encoding="utf-8")

    def install(self, progress_callback: Callable[[int, str], None] | None = None) -> None:
        self.runtime_dir.mkdir(parents=True, exist_ok=True)
        self.engine_dir.mkdir(parents=True, exist_ok=True)
        callback = progress_callback or (lambda _p, _m: None)
        self._write_cli_runner()

        if self.installation_ready:
            self._ensure_qt_import_packages()
            self._ensure_numpy_package(callback)
            self._ensure_http_packages(callback)
            self._ensure_runtime_packages(callback)
            callback(100, "Engine is already installed.")
            return

        if not self.bundled_engine_ready and (not self.archive_path.exists() or self.archive_path.stat().st_size < 1024 * 1024):
            request = urllib.request.Request(
                ENGINE_URL,
                headers={"User-Agent": "TurkishDubStudio/0.1"},
            )
            with urllib.request.urlopen(request, timeout=60) as response:
                total = int(response.headers.get("Content-Length", "0") or 0)
                received = 0
                temp_path = self.archive_path.with_suffix(".7z.partial")
                with temp_path.open("wb") as output:
                    while block := response.read(CHUNK_SIZE):
                        output.write(block)
                        received += len(block)
                        if total:
                            pct = min(79, int(received * 79 / total))
                            callback(pct, f"Downloading engine: {received / (1024**3):.2f} GB")
                if total and received != total:
                    temp_path.unlink(missing_ok=True)
                    raise RuntimeError(f"Engine download ended early ({received} of {total} bytes). Retry setup.")
                if received < 1024 * 1024:
                    temp_path.unlink(missing_ok=True)
                    raise RuntimeError("The engine download was unexpectedly small. Check the download link and retry.")
                temp_path.replace(self.archive_path)

        if not self.bundled_engine_ready:
            callback(80, "Extracting engine files…")
            if os.name == "nt":
                tar = shutil.which("tar")
                if not tar:
                    raise RuntimeError("Windows tar.exe is required to extract the engine archive. Ensure the Windows system tar utility is on PATH.")
                result = subprocess.run(
                    [tar, "-xf", str(self.archive_path), "-C", str(self.engine_dir)],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                if result.returncode != 0:
                    detail = (result.stderr or "").strip().splitlines()
                    raise RuntimeError("Windows tar could not extract the engine archive. " + (detail[-1] if detail else "Check available disk space and retry."))
            else:
                try:
                    import py7zr
                except ImportError as exc:
                    raise RuntimeError("Install the optional py7zr package to extract the engine archive.") from exc
                with py7zr.SevenZipFile(self.archive_path, mode="r") as archive:
                    archive.extractall(path=self.engine_dir)
        else:
            callback(80, "Engine files are already extracted; preparing the command-line entry point…")

        if not (self.engine_dir / "cli.py").is_file():
            callback(94, "Adding the pinned pyVideoTrans command-line entry point…")
            if not self.source_archive_path.exists() or self.source_archive_path.stat().st_size < 1024 * 1024:
                request = urllib.request.Request(
                    ENGINE_SOURCE_URL,
                    headers={"User-Agent": "TurkishDubStudio/0.1"},
                )
                with urllib.request.urlopen(request, timeout=60) as response:
                    total = int(response.headers.get("Content-Length", "0") or 0)
                    received = 0
                    temp_path = self.source_archive_path.with_suffix(".zip.partial")
                    with temp_path.open("wb") as output:
                        while block := response.read(CHUNK_SIZE):
                            output.write(block)
                            received += len(block)
                    if total and received != total:
                        temp_path.unlink(missing_ok=True)
                        raise RuntimeError(f"The CLI source download ended early ({received} of {total} bytes). Retry setup.")
                    if received < 1024 * 1024:
                        temp_path.unlink(missing_ok=True)
                        raise RuntimeError("The pinned pyVideoTrans CLI source download was unexpectedly small.")
                    temp_path.replace(self.source_archive_path)
            tar = shutil.which("tar")
            if not tar:
                raise RuntimeError("Windows tar.exe is required to unpack the pyVideoTrans CLI source.")
            result = subprocess.run(
                [tar, "-xf", str(self.source_archive_path), "-C", str(self.engine_dir), "--strip-components=1"],
                capture_output=True,
                text=True,
                check=False,
            )
            if result.returncode != 0:
                detail = (result.stderr or "").strip().splitlines()
                raise RuntimeError("Windows tar could not unpack the CLI source. " + (detail[-1] if detail else "Retry engine setup."))
        if not self.python_executable.is_file():
            callback(95, "Adding the matching portable Python 3.10 runtime…")
            if not self.python_archive_path.exists() or self.python_archive_path.stat().st_size < 1024 * 1024:
                request = urllib.request.Request(
                    ENGINE_PYTHON_URL,
                    headers={"User-Agent": "TurkishDubStudio/0.1"},
                )
                with urllib.request.urlopen(request, timeout=60) as response:
                    total = int(response.headers.get("Content-Length", "0") or 0)
                    received = 0
                    temp_path = self.python_archive_path.with_suffix(".tar.gz.partial")
                    with temp_path.open("wb") as output:
                        while block := response.read(CHUNK_SIZE):
                            output.write(block)
                            received += len(block)
                    if total and received != total:
                        temp_path.unlink(missing_ok=True)
                        raise RuntimeError(f"The Python runtime download ended early ({received} of {total} bytes). Retry setup.")
                    if received < 10 * 1024 * 1024:
                        temp_path.unlink(missing_ok=True)
                        raise RuntimeError("The matching Python runtime download was unexpectedly small.")
                    digest = hashlib.sha256(temp_path.read_bytes()).hexdigest()
                    if digest != ENGINE_PYTHON_SHA256:
                        temp_path.unlink(missing_ok=True)
                        raise RuntimeError("The matching Python runtime checksum did not match the pinned release.")
                    temp_path.replace(self.python_archive_path)
            tar = shutil.which("tar")
            if not tar:
                raise RuntimeError("Windows tar.exe is required to unpack the matching Python runtime.")
            python_dir = self.python_executable.parent
            python_dir.mkdir(parents=True, exist_ok=True)
            result = subprocess.run(
                [tar, "-xf", str(self.python_archive_path), "-C", str(python_dir)],
                capture_output=True,
                text=True,
                check=False,
            )
            if result.returncode != 0 or not self.python_executable.is_file():
                detail = (result.stderr or "").strip().splitlines()
                raise RuntimeError("Could not unpack the matching Python runtime. " + (detail[-1] if detail else "Retry engine setup."))
        self._ensure_qt_import_packages()
        self._ensure_numpy_package(callback)
        self._ensure_http_packages(callback)
        self._ensure_runtime_packages(callback)
        self._write_cli_runner()
        callback(96, "Checking the engine installation…")
        if not self.cli_path:
            raise RuntimeError("The engine was extracted, but pyVideoTrans cli.py was not found.")
        self.archive_path.unlink(missing_ok=True)
        self.source_archive_path.unlink(missing_ok=True)
        callback(100, "Engine installed.")


def validate_video_file(path: Path) -> None:
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        raise ValueError("FFprobe is required to check the video. Install FFmpeg and retry.")
    try:
        result = subprocess.run(
            [ffprobe, "-v", "error", "-show_entries", "stream=codec_type", "-of", "csv=p=0", str(path)],
            capture_output=True,
            text=True,
            timeout=45,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise ValueError("The video could not be inspected in time. Try a smaller or different file.") from exc
    stream_types = result.stdout.lower().splitlines()
    if result.returncode != 0 or "video" not in stream_types:
        raise ValueError("This file does not contain a readable video stream. Try an MP4, MOV, MKV, AVI, or WEBM file.")
    if "audio" not in stream_types:
        raise ValueError("This video has no audio stream to transcribe. Choose a video with English speech audio.")


def inspect_media(path: Path) -> list[dict[str, object]]:
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        raise RuntimeError("FFprobe is required to verify the rendered video. Install FFmpeg and retry.")
    result = subprocess.run(
        [ffprobe, "-v", "error", "-show_entries", "stream=codec_type,codec_name", "-of", "json", str(path)],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError("The dubbing engine created a file that FFprobe could not read.")
    try:
        return json.loads(result.stdout).get("streams", [])
    except (json.JSONDecodeError, AttributeError) as exc:
        raise RuntimeError("FFprobe returned unreadable media information for the rendered video.") from exc


def ensure_h264_aac(
    path: Path,
    output_dir: Path,
    include_subtitles: bool,
    subtitle_path: Path | None,
) -> tuple[Path, bool]:
    """Verify playable video/audio streams and normalize the delivery format when needed."""
    streams = inspect_media(path)
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if not video or not audio:
        raise RuntimeError("The rendered file is missing a video or audio stream, so it cannot be delivered as a dubbed MP4.")

    has_soft_subtitles = any(s.get("codec_type") == "subtitle" for s in streams)
    needs_subtitle = include_subtitles and subtitle_path is not None and not has_soft_subtitles
    has_unwanted_subtitles = not include_subtitles and has_soft_subtitles
    needs_video_encode = video.get("codec_name") != "h264"
    needs_audio_encode = audio.get("codec_name") != "aac"
    if not (needs_video_encode or needs_audio_encode or needs_subtitle or has_unwanted_subtitles):
        return path, has_soft_subtitles

    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("FFmpeg is required to prepare the final H.264/AAC MP4. Install FFmpeg and retry.")
    rendered = output_dir / "delivery.mp4"
    command = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", str(path)]
    if needs_subtitle:
        command.extend(["-i", str(subtitle_path)])
    command.extend(["-map", "0:v:0", "-map", "0:a:0"])
    if needs_video_encode:
        command.extend(["-c:v", "libx264", "-preset", "medium", "-crf", "20"])
    else:
        command.extend(["-c:v", "copy"])
    if needs_audio_encode:
        command.extend(["-c:a", "aac", "-b:a", "192k"])
    else:
        command.extend(["-c:a", "copy"])
    if needs_subtitle:
        command.extend(["-map", "1:0", "-c:s", "mov_text", "-metadata:s:s:0", "language=tur"])
    command.extend(["-movflags", "+faststart", str(rendered)])
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=None, check=False)
    except OSError as exc:
        raise RuntimeError(f"Could not start FFmpeg to prepare the final MP4: {exc}") from exc
    if result.returncode != 0 or not rendered.is_file():
        detail = (result.stderr or "").strip().splitlines()
        raise RuntimeError("FFmpeg could not prepare the final H.264/AAC MP4. " + (detail[-1] if detail else "Check the FFmpeg installation."))
    verified = inspect_media(rendered)
    if not any(s.get("codec_type") == "video" and s.get("codec_name") == "h264" for s in verified):
        raise RuntimeError("The final MP4 could not be encoded as H.264.")
    if not any(s.get("codec_type") == "audio" and s.get("codec_name") == "aac" for s in verified):
        raise RuntimeError("The final MP4 could not be encoded as AAC audio.")
    return rendered, any(s.get("codec_type") == "subtitle" for s in verified)


def build_pipeline_command(
    cli_path: Path,
    input_path: Path,
    output_dir: Path,
    voice_preset: str,
    include_subtitles: bool,
    cuda: bool,
    python_executable: Path | None = None,
    cli_runner_path: Path | None = None,
) -> list[str]:
    if voice_preset not in {"natural", "balanced", "closer"}:
        raise ValueError("Unknown voice preset.")
    if voice_preset == "natural":
        tts_type = "0"
        voice_role = "tr-TR-EmelNeural"
    else:
        # pyVideoTrans v4.20 maps its local Chatterbox multilingual channel to 7.
        tts_type = "7"
        voice_role = "clone"

    if cli_path.suffix.lower() == ".py" and python_executable and cli_runner_path:
        command = [str(python_executable), str(cli_runner_path), str(cli_path)]
    elif cli_path.suffix.lower() == ".py":
        command = [sys.executable, str(cli_path)]
    else:
        command = [str(cli_path)]
    command.extend([
        "--task", "vtv",
        "--name", str(input_path),
        "--source_language_code", "en",
        "--target_language_code", "tr",
        "--recogn_type", "0",
        "--model_name", "large-v3-turbo",
        "--translate_type", "1",
        "--tts_type", tts_type,
        "--voice_role", voice_role,
        "--voice_autorate",
        "--enable_diariz",
        "--nums_diariz", "-1",
        "--is_separate",
        "--subtitle_type", "2" if include_subtitles else "0",
        "--output-dir", str(output_dir),
        "--verbose",
    ])
    if cuda:
        command.append("--cuda")
    return command


def run_pipeline(
    command: list[str],
    cwd: Path,
    cancel_event: threading.Event,
    on_line: Callable[[str, str, int, str], None],
    env: dict[str, str] | None = None,
) -> tuple[int, list[str]]:
    creationflags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    process = subprocess.Popen(
        command,
        cwd=str(cwd),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
        creationflags=creationflags,
        env=env,
    )
    from lifecycle import contain_worker, close_worker
    job = contain_worker(process)
    try:
        return _read_worker(process, cancel_event, on_line)
    finally:
        close_worker(job)


def _read_worker(process, cancel_event, on_line):
    tail: list[str] = []
    assert process.stdout is not None
    lines: queue.Queue[str | None] = queue.Queue()

    def read_output() -> None:
        try:
            for raw_line in process.stdout:
                lines.put(raw_line.rstrip())
        finally:
            lines.put(None)

    reader = threading.Thread(target=read_output, daemon=True, name="dub-log-reader")
    reader.start()
    reader_done = False
    terminated = False
    while not reader_done:
        if cancel_event.is_set() and process.poll() is None and not terminated:
            _terminate_process_tree(process)
            terminated = True
        try:
            line = lines.get(timeout=0.2)
        except queue.Empty:
            if process.poll() is not None and not reader.is_alive():
                break
            continue
        if line is None:
            reader_done = True
            continue
        if not line:
            continue
        tail.append(line)
        if len(tail) > 120:
            tail.pop(0)
        stage, percent, message = infer_progress(line)
        on_line(line, stage, percent, message)
    reader.join(timeout=1)
    try:
        code = process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        _terminate_process_tree(process)
        code = process.wait(timeout=10)
    process.stdout.close()
    return code, tail


def _terminate_process_tree(process: subprocess.Popen) -> None:
    if process.poll() is not None:
        return
    if os.name == "nt":
        try:
            subprocess.run(
                ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=2,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            pass
        if process.poll() is None:
            process.kill()
    else:
        process.terminate()


def infer_progress(line: str) -> tuple[str, int, str]:
    if line.startswith("STUDIO|"):
        _, stage, percent, message = line.split("|", 3)
        return stage, int(percent), message
    lowered = line.lower()
    if any(token in lowered for token in ("speech recognition", "transcription", "recognizing", "asr")):
        return "transcribing", 15, "Transcribing English and detecting speakers…"
    if any(token in lowered for token in ("translation", "translate", "translating")):
        return "translating", 35, "Translating the transcript into Turkish…"
    if any(token in lowered for token in ("dubbing", "synthes", "tts", "voice")):
        return "synthesizing", 60, "Generating Turkish speech…"
    if any(token in lowered for token in ("merge", "mux", "composit", "video")):
        return "rendering", 85, "Mixing audio and rendering the MP4…"
    return "processing", 10, "Processing your video locally…"
