"""Natural Turkish worker. All intermediate files belong to one job."""
from __future__ import annotations

import argparse
from contextlib import ExitStack
import asyncio
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import wave
from pathlib import Path

import numpy as np
import requests

ENGINE = Path(__file__).resolve().parent / "runtime" / "pyvideotrans"
MODELS = ENGINE / "models"
RATE = 24000
HASHES = {
    "vocals": "24cef84aedcd1fe87c0b743ef3370ad34dc1fabf6c9014d6128a75a538c7b668",
    "accompaniment": "d14cea55793cc531a5875f5f4da08207d1c5ab9292e8e0099a104eecb014fcc0",
}


def progress(stage, percent, message):
    print(f"STUDIO|{stage}|{percent}|{message}", flush=True)


def ffmpeg(*args, data=None):
    result = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", *map(str, args)],
                            input=data, capture_output=True)
    if result.returncode:
        raise RuntimeError(result.stderr.decode(errors="replace")[-500:])
    return result.stdout


def model_file(name):
    path = MODELS / "onnx" / f"{name}.fp16.onnx"
    if not path.exists() or hashlib.sha256(path.read_bytes()).hexdigest() != HASHES[name]:
        path.parent.mkdir(parents=True, exist_ok=True)
        url = f"https://huggingface.co/mortimerme/repocollect/resolve/main/onnx/{path.name}"
        response = requests.get(url, timeout=45)
        response.raise_for_status()
        if hashlib.sha256(response.content).hexdigest() != HASHES[name]:
            raise ValueError("Unexpected separation model checksum")
        path.write_bytes(response.content)
    return str(path)


def separate(source, folder, keep_vocals=False):
    import sherpa_onnx as so
    config = so.OfflineSourceSeparationConfig(model=so.OfflineSourceSeparationModelConfig(
        spleeter=so.OfflineSourceSeparationSpleeterModelConfig(
            vocals=model_file("vocals"), accompaniment=model_file("accompaniment")),
        num_threads=4, provider="cpu"))
    separator = so.OfflineSourceSeparation(config)
    pcm = folder / "original.pcm"
    ffmpeg("-i", source, "-vn", "-ac", 2, "-ar", 44100, "-f", "f32le", pcm)
    background = folder / "background.wav"
    with ExitStack() as stack, pcm.open("rb") as stream, wave.open(str(background), "wb") as out:
        out.setparams((2, 2, 44100, 0, "NONE", ""))
        if keep_vocals:
            vocals = stack.enter_context(wave.open(str(folder / "vocals.wav"), "wb"))
            vocals.setparams(out.getparams())
        while block := stream.read(44100 * 8 * 60):
            stereo = np.frombuffer(block, np.float32).reshape(-1, 2)
            result = separator.process(sample_rate=44100, samples=stereo.T.copy())
            if keep_vocals:
                voice = np.asarray(result.stems[0].data).T[:len(stereo)]
                vocals.writeframes((np.clip(voice, -1, 1) * 32767).astype("<i2").tobytes())
            music = np.asarray(result.stems[1].data).T[:len(stereo)]
            out.writeframes((np.clip(music, -1, 1) * 32767).astype("<i2").tobytes())
    pcm.unlink()
    return background


def transcribe(source):
    from faster_whisper import WhisperModel
    cached = MODELS / "models--mobiuslabsgmbh--faster-whisper-large-v3-turbo"
    gpu = shutil.which("nvidia-smi") and os.getenv("DUB_DEVICE") != "cpu"
    for device in (["cuda", "cpu"] if gpu else ["cpu"]):
        name = "turbo" if device == "cuda" else "small.en"
        model = str(cached) if name == "turbo" and (cached / "model.bin").exists() else name
        progress("transcribing", 15, f"Transcribing English with {name} on {device.upper()} (first use downloads the model)…")
        try:
            recognizer = WhisperModel(model, device=device, compute_type="float16" if device == "cuda" else "int8")
            segments, _ = recognizer.transcribe(str(source), language="en", vad_filter=True, word_timestamps=True)
            lines = []
            for s in segments:
                if s.text.strip() and s.end > s.start:
                    lines.append([s.start, s.end, s.text.strip()])
            if not lines:
                raise ValueError("No English speech was detected.")
            return lines
        except (RuntimeError, OSError, ImportError):
            if device == "cpu":
                raise
            print("WARNING|GPU transcription unavailable. Retrying on CPU.", flush=True)


def translate(lines):
    url = "https://edge.microsoft.com/translate/translatetext?from=en&to=tr&isEnterpriseClient=false"
    for i in range(0, len(lines), 20):
        group = lines[i:i+20]
        for attempt in range(3):
            try:
                response = requests.post(url, json=[s[2] for s in group], timeout=30)
                response.raise_for_status()
                texts = [item["translations"][0]["text"].strip() for item in response.json()]
                if len(texts) != len(group) or not all(texts):
                    raise ValueError("Incomplete translation")
                for line, text in zip(group, texts):
                    line.append(text)
                break
            except (requests.RequestException, ValueError, KeyError, IndexError, TypeError) as exc:
                if attempt == 2:
                    raise RuntimeError("Microsoft translation failed. Check your internet connection and retry.") from exc
                time.sleep(2 ** attempt)


def stamp(seconds):
    minutes, ms = divmod(round(seconds * 1000), 60000)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02}:{minutes:02}:{ms // 1000:02},{ms % 1000:03}"


async def speak(text, path):
    import edge_tts
    for attempt in range(3):
        try:
            await asyncio.wait_for(edge_tts.Communicate(text, "tr-TR-EmelNeural").save(str(path)), 45)
            audio = ffmpeg("-i", path, "-ac", 1, "-ar", RATE, "-f", "s16le", "-")
            samples = np.frombuffer(audio, "<i2")
            active = np.flatnonzero(np.abs(samples.astype(np.int32)) > 100)
            if not len(active):
                raise ValueError("Empty speech")
            return samples[max(0, active[0]-480):active[-1]+960]
        except Exception as exc:
            if attempt == 2:
                raise RuntimeError("Microsoft speech generation failed. Check your internet connection and retry.") from exc
            await asyncio.sleep(2 ** attempt)


def fit(samples, space):
    if len(samples) <= space:
        return samples
    speed = len(samples) / space
    filters = []
    while speed > 2:
        filters.append("atempo=2")
        speed /= 2
    filters.append(f"atempo={speed}")
    audio = ffmpeg("-f", "s16le", "-ar", RATE, "-ac", 1, "-i", "-", "-af", ",".join(filters),
                   "-f", "s16le", "-", data=samples.tobytes())
    return np.frombuffer(audio, "<i2")[:space]


async def synthesize(lines, folder, duration, cloned=False):
    total = round(duration * RATE)
    subtitles = []
    with wave.open(str(folder / "speech.wav"), "wb") as out:
        out.setparams((1, 2, RATE, 0, "NONE", ""))
        for i, (start, end, _, text) in enumerate(lines):
            if not cloned:
                progress("synthesizing", 40 + int(40*i/len(lines)), f"Generating Turkish speech {i+1} of {len(lines)}…")
            begin = max(out.tell(), round(start * RATE))
            stop = min(total, round(lines[i+1][0] * RATE) if i+1 < len(lines) else total)
            if stop <= begin:
                raise ValueError("Overlapping transcript timestamps. Try a clip with clearer speech.")
            if cloned:
                with wave.open(str(folder / f"clone-{i}.wav")) as clip:
                    samples = np.frombuffer(clip.readframes(clip.getnframes()), "<i2")
            else:
                if i % 3 == 0:
                    batch = await asyncio.gather(*(speak(row[3], folder / f"line-{j}.mp3")
                                                   for j, row in enumerate(lines[i:i+3])))
                samples = batch[i % 3]
            out.writeframes(bytes(2 * (begin - out.tell())))
            out.writeframes(fit(samples, stop-begin).tobytes())
            finish = min(stop/RATE, max(end, out.tell()/RATE))
            subtitles.append(f"{i+1}\n{stamp(begin/RATE)} --> {stamp(finish)}\n{text}\n\n")
        out.writeframes(bytes(2 * (total - out.tell())))
    (folder / "tr.srt").write_text("".join(subtitles), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--review", action="store_true")
    parser.add_argument("--preset", choices=["natural", "closer", "balanced"], default="natural")
    args = parser.parse_args()
    cloned = args.preset != "natural"
    source, folder = args.source, args.output_dir
    folder.mkdir(exist_ok=True, parents=True)
    duration = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                              "-of", "csv=p=0", source]))
    progress("separating", 6, "Separating music and effects…")
    try:
        background = separate(source, folder, cloned)
    except Exception as exc:
        if cloned:
            raise RuntimeError(f"Cloning needs isolated speech. Separation failed: {exc}") from exc
        print(f"WARNING|Background separation failed ({type(exc).__name__}). Using Turkish speech only.", flush=True)
        background = None
    lines = transcribe(source)
    progress("translating", 35, "Translating English into Turkish…")
    translate(lines)
    (folder / "transcript.json").write_text(json.dumps(lines, ensure_ascii=False), encoding="utf-8")
    if args.review:
        progress("review", 38, "Check the Turkish wording before generating speech.")
        approved = folder / "approved.json"
        while not approved.exists():
            time.sleep(0.4)
        for line, text in zip(lines, json.loads(approved.read_text(encoding="utf-8")), strict=True):
            line[3] = text
    if cloned:
        import cloning
        labels_file = folder / "speakers.json"
        labels = json.loads(labels_file.read_text()) if labels_file.exists() else ["1"] * len(lines)
        script = [row + [speaker] for row, speaker in zip(lines, labels, strict=True)]
        (folder / "clone.json").write_text(json.dumps(script), encoding="utf-8")
        progress("synthesizing", 39, "Starting the CUDA voice model…")
        cloning.run(folder, args.preset)
        progress("synthesizing", 81, "Aligning cloned speech with the video…")
    asyncio.run(synthesize(lines, folder, duration, cloned))
    render(source, folder, background)


def render(source, folder, background):
    progress("rendering", 85, "Mixing Turkish speech and rendering video…")
    mix = ["-map", "0:v:0", "-map", "1:a"]
    if background:
        mix = ["-i", background, "-filter_complex",
               "[2:a]volume=0.45[bg];[1:a][bg]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95:latency=1[a]",
               "-map", "0:v:0", "-map", "[a]"]
    from pipeline import inspect_media
    codec = next(s["codec_name"] for s in inspect_media(source) if s["codec_type"] == "video")
    ffmpeg("-i", source, "-i", folder / "speech.wav", *mix,
           "-c:v", "copy" if codec == "h264" else "libx264", "-c:a", "aac", "-b:a", "192k",
           "-metadata:s:a:0", "language=tur", "-movflags", "+faststart", folder / "dub.mp4")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError:
        print("ERROR|Voice worker stopped. See the previous error in the job log.", flush=True)
        sys.exit(1)
    except Exception as error:
        print(f"ERROR|{error}", flush=True)
        sys.exit(1)
