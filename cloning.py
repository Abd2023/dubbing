"""Select a standalone Chatterbox environment or reuse an installed Windows bundle."""
import os
import subprocess
from pathlib import Path

from pipeline import EngineManager

ROOT = Path(__file__).resolve().parent
RUNTIME = ROOT / "runtime"
WEIGHTS = RUNTIME / "chatterbox"
FILES = {
    "ve.pt": 5698626,
    "t3_mtl23ls_v2.safetensors": 2143989752,
    "s3gen.pt": 1057165844,
    "grapheme_mtl_merged_expanded_v1.json": 69989,
    "Cangjie5_TC.json": 1920163,
}
REVISION = "5bb1f6ee58e50c3b8d408bc82a6d3740c2db6e18"
STANDALONE = RUNTIME / "clone-env" / "Scripts" / "python.exe"
BUNDLE = EngineManager(RUNTIME)


def interpreter():
    if STANDALONE.is_file() and (STANDALONE.parents[1] / "Lib/site-packages/chatterbox/mtl_tts.py").is_file():
        return STANDALONE
    if (BUNDLE.engine_dir / "_internal/chatterbox/mtl_tts.py").is_file() and BUNDLE.python_executable.is_file():
        return BUNDLE.python_executable
    return None


def ready():
    return bool(interpreter() and BUNDLE.cuda_available and all(
        (WEIGHTS / name).is_file() and (WEIGHTS / name).stat().st_size == size
        for name, size in FILES.items()))


def run(folder, preset):
    python = interpreter()
    if not python:
        raise RuntimeError("Run setup-cloning.bat before selecting a cloning preset.")
    env = os.environ.copy() if python == STANDALONE else BUNDLE.cli_environment(preset)
    env.update(PYTHONIOENCODING="utf-8", HF_HUB_OFFLINE="1", TQDM_DISABLE="1")
    subprocess.run([python, "-u", ROOT / "clone_worker.py", folder, preset], env=env, check=True)


if __name__ == "__main__":
    from huggingface_hub import snapshot_download
    snapshot_download("ResembleAI/chatterbox", revision=REVISION, allow_patterns=list(FILES), local_dir=WEIGHTS)
