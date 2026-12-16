from __future__ import annotations

import argparse
import importlib.util
import asyncio
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import uvicorn
from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from pipeline import EngineManager, build_pipeline_command, ensure_h264_aac, run_pipeline, validate_video_file

ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "static"
DATA_DIR = ROOT / "data" / "jobs"
OUTPUT_DIR = Path(
    os.environ.get("TURKISH_DUB_OUTPUT_DIR") or (Path.home() / "Videos" / "TurkishDubs")
).expanduser()
MAX_UPLOAD_BYTES = 8 * 1024 * 1024 * 1024
MIN_PROCESSING_FREE_BYTES = 5 * 1024 * 1024 * 1024
ALLOWED_EXTENSIONS = {".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v", ".mpeg", ".mpg"}
PRESETS = {"natural", "balanced", "closer"}

DATA_DIR.mkdir(parents=True, exist_ok=True)

engine = EngineManager(ROOT / "runtime")
jobs: dict[str, dict[str, Any]] = {}
jobs_lock = threading.RLock()
setup_lock = threading.RLock()
setup_state: dict[str, Any] = {"status": "ready" if engine.installation_ready else "missing", "progress": 0, "message": ""}
active_job_id: str | None = None


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def public_job(job: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": job["id"],
        "status": job["status"],
        "stage": job["stage"],
        "progress": job["progress"],
        "message": job["message"],
        "warnings": list(job["warnings"]),
        "error": job.get("error"),
        "created_at": job["created_at"],
        "updated_at": job["updated_at"],
        "result_ready": bool(job.get("result_path") and Path(job["result_path"]).is_file()),
        "subtitle_ready": bool(job.get("subtitle_path") and Path(job["subtitle_path"]).is_file()),
        "output_name": Path(job["result_path"]).name if job.get("result_path") else None,
        "voice_preset": job["voice_preset"],
    }


def update_job(job_id: str, **fields: Any) -> None:
    with jobs_lock:
        job = jobs.get(job_id)
        if not job:
            return
        job.update(fields)
        job["updated_at"] = utc_now()


def _record_engine_line(job_id: str, line: str, stage: str, progress: int, message: str) -> None:
    with jobs_lock:
        job = jobs.get(job_id)
        if not job:
            return
        lines = job["log_tail"]
        lines.append(line)
        if len(lines) > 120:
            del lines[:-120]
        if line.startswith("WARNING|"):
            _add_warning(job_id, line[8:])
        if not line.startswith("STUDIO|") and job["voice_preset"] == "natural":
            return
        job.update(stage=stage, progress=progress, message=message, updated_at=utc_now())


def _add_warning(job_id: str, warning: str) -> None:
    with jobs_lock:
        job = jobs.get(job_id)
        if job and warning not in job["warnings"]:
            job["warnings"].append(warning)
            job["updated_at"] = utc_now()


def _find_outputs(output_dir: Path, input_path: Path) -> tuple[Path | None, Path | None]:
    videos = [p for p in output_dir.rglob("*.mp4") if p.is_file() and p.resolve() != input_path.resolve()]
    videos.extend(p for p in output_dir.rglob("*.MP4") if p.is_file() and p.resolve() != input_path.resolve())
    video = max(videos, key=lambda p: p.stat().st_mtime, default=None)
    subtitles = [p for p in output_dir.rglob("*.srt") if p.is_file()]
    subtitle = max(subtitles, key=lambda p: p.stat().st_mtime, default=None)
    return video, subtitle


def _set_setup(**fields: Any) -> None:
    with setup_lock:
        setup_state.update(fields)


def _run_job(job_id: str) -> None:
    global active_job_id
    with jobs_lock:
        job = jobs.get(job_id)
        if not job:
            active_job_id = None
            return
        job["status"] = "processing"
        job["updated_at"] = utc_now()

    input_path = Path(job["input_path"])
    work_dir = Path(job["work_dir"])
    out_dir = Path(job["out_dir"])
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
        voice_preset = job["voice_preset"]
        include_subtitles = job["include_subtitles"]
        if voice_preset == "natural":
            command = [sys.executable, str(ROOT / "natural.py"), str(input_path), "--output-dir", str(out_dir)]
            if job.get("review"):
                command.append("--review")
            cwd = ROOT
            env = dict(os.environ, PYTHONIOENCODING="utf-8")
            libs = engine.engine_dir / "_internal" / "torch" / "lib"
            if libs.is_dir():
                env["PATH"] = str(libs) + os.pathsep + env.get("PATH", "")
        else:
            if not cloning_ready():
                raise RuntimeError("Cloning dependencies unavailable. Select Natural Turkish.")
            command = build_pipeline_command(
                cli_path=engine.cli_path, input_path=input_path, output_dir=out_dir,
                voice_preset=voice_preset, include_subtitles=include_subtitles,
                cuda=engine.cuda_available, python_executable=engine.python_executable,
                cli_runner_path=engine.cli_runner_path,
            )
            env = engine.cli_environment(voice_preset)
            cwd = engine.engine_root
        update_job(job_id, stage="starting", progress=3, message="Starting the local dubbing engine…")
        return_code, log_tail = run_pipeline(
            command,
            cwd=cwd,
            cancel_event=job["cancel_event"],
            on_line=lambda line, stage, percent, message: _record_engine_line(job_id, line, stage, percent, message),
            env=env,
        )
        update_job(job_id, log_tail=log_tail)
        if job["cancel_event"].is_set():
            update_job(job_id, status="cancelled", stage="cancelled", progress=0, message="Job cancelled.")
            return
        if return_code != 0:
            if voice_preset == "natural":
                reason = next((line[6:] for line in reversed(log_tail) if line.startswith("ERROR|")), None)
                raise RuntimeError(reason or f"Worker stopped ({return_code}). Check job logs and try DUB_DEVICE=cpu.")
            raise RuntimeError(_friendly_engine_error(log_tail, return_code))
        if voice_preset != "natural":
            log_text = "\n".join(log_tail).lower()
            reference_fallbacks = [
                line.split("speaker=", 1)[1].strip()
                for line in log_tail
                if "[dub_studio_reference_fallback]" in line.lower() and "speaker=" in line
            ]
            if reference_fallbacks:
                speakers = ", ".join(dict.fromkeys(reference_fallbacks))
                _add_warning(
                    job_id,
                    f"Used the preset Turkish voice for speaker(s) {speakers} because the reference was under 3 seconds or could not be prepared.",
                )
            if any("[dub_studio_diarization_missing]" in line.lower() for line in log_tail):
                _add_warning(job_id, "Speaker labels were unavailable; cloned references were prepared per transcript line where long enough.")
            if any(token in log_text for token in ("no reference audio", "no ref audio", "built-in voice", "无参考音频", "内置音色")):
                _add_warning(job_id, "At least one cloned voice had no usable speaker reference; the engine used its built-in fallback voice.")

        video_path, subtitle_path = _find_outputs(out_dir, input_path)
        if not video_path:
            raise RuntimeError("The dubbing engine finished but did not create an MP4. See the job log for details.")

        update_job(job_id, stage="rendering", progress=90, message="Checking and preparing the H.264/AAC MP4…")
        video_path, has_soft_subtitles = ensure_h264_aac(
            video_path,
            out_dir,
            include_subtitles=include_subtitles,
            subtitle_path=subtitle_path if include_subtitles else None,
        )

        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        safe_stem = re.sub(r"[^A-Za-z0-9._ -]", "_", Path(job.get("original_name") or input_path.name).stem[:100]).strip(" .") or "video"
        destination = OUTPUT_DIR / f"{safe_stem}_tr.mp4"
        suffix = 2
        while destination.exists():
            destination = OUTPUT_DIR / f"{safe_stem}_tr_{suffix}.mp4"
            suffix += 1
        shutil.copy2(video_path, destination)

        subtitle_destination = None
        if include_subtitles and subtitle_path:
            subtitle_destination = destination.with_suffix(".srt")
            shutil.copy2(subtitle_path, subtitle_destination)
        if include_subtitles and not subtitle_path:
            _add_warning(job_id, "No Turkish SRT sidecar was found in the engine output.")
        if include_subtitles and not has_soft_subtitles:
            _add_warning(job_id, "No soft subtitle track was found in the MP4; the SRT sidecar is available if one was generated.")

        update_job(
            job_id,
            status="complete",
            stage="complete",
            progress=100,
            message=f"Your Turkish video is ready. Voice preset: {voice_preset.replace('_', ' ').title()} (best-effort; similarity is not scored).",
            result_path=str(destination),
            subtitle_path=str(subtitle_destination) if subtitle_destination else None,
        )
    except Exception as exc:  # keep the message visible to the local user
        update_job(job_id, status="failed", stage="failed", progress=0, message="Dubbing failed.", error=str(exc))
    finally:
        with jobs_lock:
            if active_job_id == job_id:
                active_job_id = None


def _friendly_engine_error(log_tail: list[str], return_code: int) -> str:
    log = "\n".join(log_tail[-20:])
    lowered = log.lower()
    if "numpy" in lowered and ("ndarray" in lowered or "no module named 'numpy'" in lowered):
        return "The engine’s NumPy files are incomplete. Choose Install engine on the home page to repair them, then retry the video."
    if "no module named 'requests'" in lowered:
        return "The engine’s HTTP packages are incomplete. Choose Install engine on the home page to repair them, then retry the video."
    if any(f"no module named '{name}'" in lowered for name in ("tenacity", "httpx", "httpcore", "anyio")):
        return "The engine’s runtime packages are incomplete. Choose Install engine on the home page to repair them, then retry the video."
    if any(
        f"no module named '{name}'" in lowered
        for name in (
            "pydub",
            "soundfile",
            "edge_tts",
            "srt",
            "tabulate",
            "pyrubberband",
            "attrs",
            "filelock",
            "fsspec",
            "lazy_loader",
            "einops",
            "markupsafe",
            "omegaconf",
            "rich",
            "aiohttp",
            "av",
            "ctranslate2",
            "yaml",
            "soxr",
            "psutil",
            "sentencepiece",
            "pandas",
            "frozenlist",
            "multidict",
            "yarl",
            "pytorch_lightning",
            "tomli",
            "jmespath",
            "pyarrow",
        )
    ):
        return "The engine’s audio and speech packages are incomplete. Choose Install engine on the home page to repair them, then retry the video."
    if "no module named 'pynvml'" in lowered:
        return "The engine’s NVIDIA monitoring package is incomplete. Choose Install engine on the home page to repair it, then retry the video."
    if "pyside6.qtcore" in lowered and ("dll load failed" in lowered or "module could not be found" in lowered):
        return "The engine’s Qt DLL search path is incomplete. Choose Install engine on the home page to repair it, then retry the video."
    if "__minimum_python_version__" in lowered or "__maximum_python_version__" in lowered:
        return "The engine’s Qt support files are incomplete. Choose Install engine on the home page to repair them, then retry the video."
    if "edge" in lowered and ("403" in lowered or "429" in lowered or "rate" in lowered):
        return "Microsoft speech service rejected or rate-limited the request. Wait a little and retry, or choose a local voice preset."
    if "cuda out of memory" in lowered or "out of memory" in lowered:
        return "The GPU ran out of memory. Close other GPU-heavy apps and retry with Natural Turkish or a smaller recognition model."
    if "no speech" in lowered or "not detect" in lowered:
        return "No English speech was detected. Check the input audio and try another video."
    if any(token in lowered for token in ("translation", "translate")) and any(token in lowered for token in ("network", "connection", "timeout", "http", "403", "429")):
        return "Translation could not reach Microsoft's free text translation service. Check your internet connection and retry. The video itself remains local."
    tail = "\n".join(log_tail[-8:]) or f"Engine exited with code {return_code}."
    return f"The engine exited with code {return_code}.\n{tail}"


def _install_engine() -> None:
    try:
        _set_setup(status="downloading", progress=0, message="Downloading pyVideoTrans v4.20 (about 2.7 GB)…", error=None)
        engine.install(progress_callback=lambda percent, message: _set_setup(progress=percent, message=message))
        if not engine.installation_ready:
            raise RuntimeError("The pyVideoTrans engine, matching Python runtime, or CLI entry point is missing after setup.")
        _set_setup(status="ready", progress=100, message="Engine installed and ready.", error=None)
    except Exception as exc:
        _set_setup(status="failed", progress=0, message="Engine setup failed.", error=str(exc))


@asynccontextmanager
async def lifespan(_: FastAPI):
    yield


app = FastAPI(title="Turkish Dub Studio", version="0.1.0", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.middleware("http")
async def local_only(request, call_next):
    host = request.headers.get("host", "").split(":", 1)[0].lower()
    if host not in {"127.0.0.1", "localhost", "testserver"}:
        return JSONResponse({"detail": "This app only accepts requests from localhost."}, status_code=403)
    origin = request.headers.get("origin")
    if origin:
        try:
            parsed_origin = urlsplit(origin)
            origin_ok = (
                parsed_origin.scheme == "http"
                and parsed_origin.hostname in {"127.0.0.1", "localhost"}
                and parsed_origin.port == 8765
            )
        except ValueError:
            origin_ok = False
        if not origin_ok:
            return JSONResponse({"detail": "Cross-origin requests are disabled."}, status_code=403)
    return await call_next(request)


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    return (STATIC / "index.html").read_text(encoding="utf-8")


def cloning_ready():
    internal = engine.engine_dir / "_internal"
    return engine.installation_ready and all((internal / name / "__init__.py").is_file()
                                             for name in ("faster_whisper", "chatterbox"))


@app.get("/api/health")
def health() -> dict[str, Any]:
    return {
        "ok": True,
        "engine_ready": bool(shutil.which("ffmpeg") and shutil.which("ffprobe") and
                             all(importlib.util.find_spec(m) for m in ("edge_tts", "faster_whisper", "sherpa_onnx", "requests", "numpy"))),
        "cloning_ready": cloning_ready(),
        "engine_version": "Natural Turkish",
        "cuda_available": engine.cuda_available,
        "ffmpeg_available": shutil.which("ffmpeg") is not None,
        "ffprobe_available": shutil.which("ffprobe") is not None,
        "setup": dict(setup_state),
        "max_upload_bytes": MAX_UPLOAD_BYTES,
    }


@app.post("/api/setup")
def setup_engine(background_tasks: BackgroundTasks) -> dict[str, str]:
    if engine.installation_ready:
        return {"status": "ready", "message": "Engine is already installed."}
    if setup_state.get("status") in {"downloading", "extracting"}:
        return {"status": "busy", "message": "Engine setup is already running."}
    _set_setup(status="queued", progress=0, message="Preparing engine download…", error=None)
    background_tasks.add_task(_install_engine)
    return {"status": "queued", "message": "Engine setup started."}


@app.get("/api/setup/status")
def get_setup_status() -> dict[str, Any]:
    return dict(setup_state)


@app.post("/api/jobs")
async def create_job(
    file: UploadFile = File(...),
    voice_preset: str = Form("natural"),
    include_subtitles: bool = Form(True),
    review: bool = Form(False),
) -> dict[str, Any]:
    global active_job_id
    if voice_preset not in PRESETS:
        raise HTTPException(status_code=422, detail="voice_preset must be natural, balanced, or closer.")
    if voice_preset != "natural" and (review or not cloning_ready()):
        raise HTTPException(409, "Cloning or review with this preset is unavailable. Select Natural Turkish.")
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=415, detail="Choose a supported video file: MP4, MOV, MKV, AVI, WEBM, M4V, MPEG, or MPG.")
    job_id = uuid.uuid4().hex
    with jobs_lock:
        if active_job_id is not None:
            raise HTTPException(status_code=409, detail="A video is already processing. Wait for it to finish or cancel it first.")
        # Reserve the single processing slot while the upload is being validated.
        active_job_id = job_id

    work_dir = DATA_DIR / job_id
    input_dir = work_dir / "input"
    out_dir = work_dir / "output"
    input_path = input_dir / f"source{suffix}"
    size = 0
    try:
        input_dir.mkdir(parents=True, exist_ok=True)
        with input_path.open("wb") as target:
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > MAX_UPLOAD_BYTES:
                    raise HTTPException(status_code=413, detail="Video exceeds the 8 GB upload limit.")
                target.write(chunk)
        await file.close()
        if size == 0:
            raise HTTPException(status_code=400, detail="The uploaded file is empty.")
        if shutil.disk_usage(DATA_DIR).free < size * 2 + MIN_PROCESSING_FREE_BYTES:
            raise HTTPException(status_code=507, detail="There is not enough free space for model downloads, the upload, and temporary render files.")
        try:
            validate_video_file(input_path)
        except ValueError as exc:
            raise HTTPException(status_code=415, detail=str(exc)) from exc
    except Exception:
        await file.close()
        input_path.unlink(missing_ok=True)
        shutil.rmtree(work_dir, ignore_errors=True)
        with jobs_lock:
            if active_job_id == job_id:
                active_job_id = None
        raise

    job = {
        "id": job_id,
        "status": "queued",
        "stage": "queued",
        "progress": 0,
        "message": "Queued for processing.",
        "warnings": [],
        "error": None,
        "created_at": utc_now(),
        "updated_at": utc_now(),
        "original_name": file.filename,
        "review": review,
        "input_path": str(input_path),
        "work_dir": str(work_dir),
        "out_dir": str(out_dir),
        "voice_preset": voice_preset,
        "include_subtitles": include_subtitles,
        "cancel_event": threading.Event(),
        "result_path": None,
        "subtitle_path": None,
        "log_tail": [],
    }
    with jobs_lock:
        jobs[job_id] = job
    threading.Thread(target=_run_job, args=(job_id,), daemon=True, name=f"dub-{job_id[:8]}").start()
    return public_job(job)


def review_folder(job_id: str) -> Path:
    job = jobs.get(job_id)
    if not job:
        raise HTTPException(404, "Job not found.")
    if job["stage"] != "review" or job["status"] != "processing" or job["cancel_event"].is_set():
        raise HTTPException(409, "This job is not waiting for review.")
    return Path(job["out_dir"])


@app.get("/api/jobs/{job_id}/review")
def review_lines(job_id: str):
    with jobs_lock:
        return json.loads((review_folder(job_id) / "transcript.json").read_text(encoding="utf-8"))


@app.post("/api/jobs/{job_id}/resume")
def resume(job_id: str, texts: list[str]):
    with jobs_lock:
        folder = review_folder(job_id)
        if len(texts) != len(review_lines(job_id)) or any(not t.strip() or len(t) > 2000 for t in texts):
            raise HTTPException(422, "Provide one Turkish translation per line (1–2000 characters).")
        pending = folder / "approved.tmp"
        pending.write_text(json.dumps([" ".join(t.split()) for t in texts]), encoding="utf-8")
        pending.replace(folder / "approved.json")
        update_job(job_id, stage="synthesizing", message="Preparing Turkish speech…")
        return {"status": "processing"}


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str) -> dict[str, Any]:
    with jobs_lock:
        job = jobs.get(job_id)
        if not job:
            raise HTTPException(status_code=404, detail="Job not found.")
        return public_job(job)


@app.post("/api/jobs/{job_id}/cancel")
def cancel_job(job_id: str) -> dict[str, str]:
    with jobs_lock:
        job = jobs.get(job_id)
        if not job:
            raise HTTPException(status_code=404, detail="Job not found.")
        if job["status"] not in {"queued", "processing"}:
            raise HTTPException(status_code=409, detail="This job is no longer running.")
        job["cancel_event"].set()
        job["updated_at"] = utc_now()
        return {"status": "cancelling"}


@app.get("/api/jobs/{job_id}/result")
def get_result(job_id: str, kind: str = "video") -> FileResponse:
    with jobs_lock:
        job = jobs.get(job_id)
        if not job:
            raise HTTPException(status_code=404, detail="Job not found.")
        key = "result_path" if kind == "video" else "subtitle_path" if kind == "subtitle" else None
        if key is None:
            raise HTTPException(status_code=422, detail="kind must be video or subtitle.")
        path = Path(job[key]) if job.get(key) else None
    if not path or not path.is_file():
        raise HTTPException(status_code=404, detail="This output is not available yet.")
    return FileResponse(path, filename=path.name)


@app.get("/api/jobs/{job_id}/logs")
def get_logs(job_id: str) -> dict[str, list[str]]:
    with jobs_lock:
        job = jobs.get(job_id)
        if not job:
            raise HTTPException(status_code=404, detail="Job not found.")
        return {"lines": list(job["log_tail"][-80:])}


def _open_browser_when_ready(url: str) -> None:
    import webbrowser

    for _ in range(50):
        try:
            import urllib.request
            urllib.request.urlopen(url + "api/health", timeout=0.5).close()
            break
        except Exception:
            time.sleep(0.2)
    webbrowser.open(url)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--open-browser", action="store_true")
    args = parser.parse_args()
    url = "http://127.0.0.1:8765/"
    # Double-clicking the launcher again should reopen the current session.
    import urllib.request
    try:
        with urllib.request.urlopen(url + "api/health", timeout=1) as response:
            state = json.load(response)
        if isinstance(state, dict) and "cloning_ready" in state and "engine_ready" in state:
            print(f"Turkish Dub Studio is already running at {url}")
            if args.open_browser:
                import webbrowser
                webbrowser.open(url)
            return
    except (OSError, ValueError):
        pass
    if args.open_browser:
        threading.Thread(target=_open_browser_when_ready, args=(url,), daemon=True).start()
    uvicorn.run(app, host="127.0.0.1", port=8765, log_level="info", access_log=False)


if __name__ == "__main__":
    main()
