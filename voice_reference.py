from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any


MIN_REFERENCE_SECONDS = 3.0


def _seconds(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        number = float(value)
        return number / 1000 if number > 1000 else number
    raw = str(value).strip().replace(",", ".")
    if not raw:
        return None
    try:
        if ":" not in raw:
            number = float(raw)
            return number / 1000 if number > 1000 else number
        hours, minutes, seconds = raw.split(":")
        return int(hours) * 3600 + int(minutes) * 60 + float(seconds)
    except (ValueError, TypeError):
        return None


def _interval(segment: dict[str, Any]) -> tuple[float, float] | None:
    start = _seconds(segment.get("startraw"))
    end = _seconds(segment.get("endraw"))
    if start is None:
        start = _seconds(segment.get("start_time"))
    if end is None:
        end = _seconds(segment.get("end_time"))
    if start is None or end is None or end <= start:
        return None
    return max(0.0, start), end


def _speaker_key(value: Any, index: int) -> str:
    label = str(value).strip() if value is not None else ""
    return label or f"unknown-line-{index + 1}"


def _join_reference_segments(
    ffmpeg: str,
    source_audio: Path,
    intervals: list[tuple[float, float]],
    output_path: Path,
) -> bool:
    if not intervals:
        return False
    command = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y"]
    for start, end in intervals:
        command.extend(["-ss", f"{start:.3f}", "-t", f"{end - start:.3f}", "-i", str(source_audio)])
    if len(intervals) == 1:
        command.extend(["-map", "0:a:0"])
    else:
        filters = [f"[{index}:a]asetpts=PTS-STARTPTS[a{index}]" for index in range(len(intervals))]
        inputs = "".join(f"[a{index}]" for index in range(len(intervals)))
        filters.append(f"{inputs}concat=n={len(intervals)}:v=0:a=1[out]")
        command.extend(["-filter_complex", ";".join(filters), "-map", "[out]"])
    command.extend(["-vn", "-ac", "1", "-ar", "24000", "-c:a", "pcm_s16le", str(output_path)])
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=180, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0 and output_path.is_file() and output_path.stat().st_size > 1024


def assign_speaker_references(
    queue_tts: list[dict[str, Any]],
    source_segments: list[dict[str, Any]],
    speaker_labels: list[Any],
    source_audio: Path,
    output_dir: Path,
    target_seconds: float,
    *,
    ffmpeg: str | None = None,
    minimum_seconds: float = MIN_REFERENCE_SECONDS,
) -> list[str]:
    """Give each diarized speaker one concatenated, speech-only Chatterbox reference."""
    if not queue_tts or not source_segments:
        for item in queue_tts:
            item["role"] = "default"
            item.pop("ref_wav", None)
        return ["__source_segments_missing__"]
    missing_diarization = not speaker_labels
    ffmpeg = ffmpeg or shutil.which("ffmpeg")
    if not ffmpeg or not source_audio.is_file():
        for item in queue_tts:
            item["role"] = "default"
            item.pop("ref_wav", None)
        return ["__diarization_missing__"] if missing_diarization else ["__reference_unavailable__"]

    groups: dict[str, list[tuple[float, float]]] = {}
    for index, segment in enumerate(source_segments):
        interval = _interval(segment)
        if not interval or interval[1] - interval[0] < 0.45:
            continue
        if not str(segment.get("text", "")).strip():
            continue
        label = _speaker_key(speaker_labels[index], index) if index < len(speaker_labels) else f"unknown-line-{index + 1}"
        groups.setdefault(label, []).append(interval)

    item_groups: dict[str, list[dict[str, Any]]] = {}
    for index, item in enumerate(queue_tts):
        try:
            source_index = max(0, int(item.get("line", index + 1)) - 1)
        except (TypeError, ValueError):
            source_index = index
        label = _speaker_key(speaker_labels[source_index], source_index) if source_index < len(speaker_labels) else f"unknown-line-{source_index + 1}"
        item_groups.setdefault(label, []).append(item)

    fallbacks: list[str] = ["__diarization_missing__"] if missing_diarization else []
    output_dir.mkdir(parents=True, exist_ok=True)
    for label, items in item_groups.items():
        candidates = sorted(groups.get(label, []))
        available = sum(end - start for start, end in candidates)
        if available < minimum_seconds:
            for item in items:
                item["role"] = "default"
                item.pop("ref_wav", None)
            fallbacks.append(label)
            continue

        remaining = min(target_seconds, available)
        selected: list[tuple[float, float]] = []
        for start, end in candidates:
            if remaining <= 0.05:
                break
            duration = min(end - start, remaining)
            if duration < end - start:
                start += ((end - start) - duration) / 2
            selected.append((start, start + duration))
            remaining -= duration

        safe_label = re.sub(r"[^A-Za-z0-9_-]+", "_", label).strip("_") or "speaker"
        reference_path = output_dir / f"speaker-reference-{safe_label}.wav"
        if not _join_reference_segments(ffmpeg, source_audio, selected, reference_path):
            for item in items:
                item["role"] = "default"
                item.pop("ref_wav", None)
            fallbacks.append(label)
            continue
        for item in items:
            item["role"] = "clone"
            item["ref_wav"] = str(reference_path)
    return fallbacks


def install_pyvideotrans_reference_patch(preset: str) -> None:
    """Patch pyVideoTrans cloning to share a per-speaker reference across that speaker's lines."""
    target_seconds = {"balanced": 5.0, "closer": 10.0}.get(preset)
    if target_seconds is None:
        return
    from videotrans.task._stage_recogn import RecognMixin

    if getattr(RecognMixin, "_dub_studio_reference_patch", False):
        return
    def create_speaker_references(self) -> None:
        speaker_path = Path(self.cfg.cache_folder) / "speaker.json"
        if not speaker_path.is_file():
            labels = []
        else:
            try:
                labels = json.loads(speaker_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                labels = []
        clone_ref = getattr(self, "clone_ref", None)
        source_wav = getattr(self.cfg, "source_wav", None)
        source_audio = Path(clone_ref) if clone_ref and Path(clone_ref).is_file() else Path(source_wav) if source_wav else Path()
        if not source_audio.is_file():
            source_name = getattr(self.cfg, "name", None)
            source_audio = Path(source_name) if source_name else Path()
        fallbacks = assign_speaker_references(
            self.queue_tts,
            list(self.source_srt_list or []),
            list(labels) if isinstance(labels, list) else [],
            source_audio,
            Path(self.cfg.cache_folder),
            target_seconds,
        )
        for speaker in fallbacks:
            if speaker == "__diarization_missing__":
                print("[DUB_STUDIO_DIARIZATION_MISSING] Preparing line-local references where long enough.", flush=True)
            elif speaker == "__source_segments_missing__":
                print("[DUB_STUDIO_REFERENCE_FALLBACK] speaker=all (source transcript timing unavailable)", flush=True)
            else:
                print(f"[DUB_STUDIO_REFERENCE_FALLBACK] speaker={speaker}", flush=True)

    RecognMixin._create_ref_from_vocal = create_speaker_references
    RecognMixin._dub_studio_reference_patch = True
