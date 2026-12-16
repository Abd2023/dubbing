"""GPU speech worker. This file runs under the separate Chatterbox interpreter."""
from __future__ import annotations

import json
import sys
import wave
from pathlib import Path

import numpy as np
import torch
from chatterbox.mtl_tts import ChatterboxMultilingualTTS

from voice_reference import assign_speaker_references


def generate(folder: Path, preset: str):
    if not torch.cuda.is_available():
        raise RuntimeError("CUDA unavailable in the cloning environment. Check the NVIDIA driver and CUDA PyTorch.")
    print(f"STUDIO|synthesizing|40|Loading Chatterbox on {torch.cuda.get_device_name(0)}…", flush=True)
    lines = json.loads((folder / "clone.json").read_text(encoding="utf-8"))
    # Explicit timestamps avoid ambiguity between seconds and milliseconds in long videos.
    def clock(seconds):
        minutes, seconds = divmod(seconds, 60)
        return f"{int(minutes // 60)}:{int(minutes % 60)}:{seconds:.3f}"

    segments = [dict(startraw=clock(start), endraw=clock(end), text=text) for start, end, text, _, _ in lines]
    queue = [{"line": n+1} for n in range(len(lines))]
    missing = assign_speaker_references(queue, segments, [row[4] for row in lines],
                                        folder / "vocals.wav", folder, 5 if preset == "balanced" else 10)
    if missing:
        raise ValueError("Need at least 3 seconds of clean speech per speaker. Check speaker assignments: "
                         + ", ".join(missing))
    torch.set_num_threads(4)
    torch.manual_seed(42)
    # Chatterbox 0.1.7 initializes a Chinese-only segmenter (and starts a
    # download) even for Turkish. Defer it in this single-purpose process.
    from chatterbox.models.tokenizers import tokenizer
    converter = tokenizer.ChineseCangjieConverter
    tokenizer.ChineseCangjieConverter = lambda path: lambda text: converter(path)(text)
    try:
        model = ChatterboxMultilingualTTS.from_local(Path(__file__).resolve().parent / "runtime" / "chatterbox", "cuda")
    finally:
        tokenizer.ChineseCangjieConverter = converter
    # Normalize after Chatterbox capitalizes sentence starts. Python's
    # default lower() maps Turkish I to i and adds a combining dot to İ.
    preprocess = model.tokenizer.preprocess_text

    def turkish_preprocess(text, *args, **kwargs):
        return preprocess(text.translate(str.maketrans("Iİ", "ıi")), *args, **kwargs)

    model.tokenizer.preprocess_text = turkish_preprocess
    if model.sr != 24000:
        raise ValueError("Unexpected Chatterbox sample rate.")
    last_reference = None
    for i, (item, row) in enumerate(zip(queue, lines)):
        print(f"STUDIO|synthesizing|{42+int(38*i/len(lines))}|Cloning Turkish speech {i+1} of {len(lines)} on CUDA…", flush=True)
        if item["ref_wav"] != last_reference:
            model.prepare_conditionals(item["ref_wav"])
            last_reference = item["ref_wav"]
        wav = model.generate(row[3], language_id="tr", cfg_weight=0.0 if preset == "balanced" else 0.25,
                             temperature=0.7).flatten().cpu().numpy()
        active = np.flatnonzero(np.abs(wav) > .005)
        if not len(active) or not np.isfinite(wav).all():
            raise ValueError(f"Chatterbox generated invalid speech for line {i+1}.")
        wav = wav[max(0, active[0]-720):active[-1]+1200]
        with wave.open(str(folder / f"clone-{i}.wav"), "wb") as out:
            out.setparams((1, 2, model.sr, 0, "NONE", ""))
            out.writeframes((np.clip(wav, -1, 1) * 32767).astype("<i2").tobytes())
    print(f"Peak CUDA allocation: {torch.cuda.max_memory_allocated()/1024**3:.2f} GiB", flush=True)


if __name__ == "__main__":
    generate(Path(sys.argv[1]), sys.argv[2])
