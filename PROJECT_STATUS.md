# Project status

## Verified on 16 December 2026

The previous Windows bundle separated audio but failed to import WhisperModel from its incomplete faster_whisper package. A fresh dependency install also exposed an incompatible PyAV 19 API. The Natural Turkish worker now uses an isolated Python environment with PyAV 18.1.1. Existing local model files can be reused without importing the packaged desktop application.

The Windows launcher served the homepage and health endpoint on port 8765. A local FastAPI integration run processed a 92.9-second English video on an RTX 4060 Laptop GPU. The test used local source separation and transcription, Microsoft translation, 33 manually edited Turkish cues submitted through the review API, Edge TTS, mixing and export. Both download endpoints returned HTTP 200. Processing took about 33 seconds with cached models and prewritten corrections.

FFprobe reported 720×1280 H.264, Turkish AAC and a Turkish mov_text stream. The SRT contained 33 cues. The MP4 decoded without errors. A second Faster-Whisper pass identified Turkish and recovered the reviewed narration with minor transcription differences. This checks intelligibility, not subjective sound quality or lip sync.

The 31 automated tests include upload validation, cancellation, review validation, timing and rendering with and without background audio. They do not depend on live speech services. The manual test used existing GPU libraries and cached models. First-time model downloading on a clean PC, CPU-only performance, multi-speaker identity and long-form content remain unverified.

## CUDA voice cloning

The two cloning presets share the same media and subtitle pipeline as Natural Turkish. After transcription the separate Chatterbox Multilingual process loads the weights locally on CUDA and uses the separated vocal track to prepare each speaker reference. The local test used the existing portable interpreter. A fresh standalone CUDA environment install has not been verified.

Balanced was exercised on four lines with a five-second reference. Closer to original processed all 33 reviewed lines from the same 92.9-second video with a ten-second reference. The first full pass took 142 seconds, including transcription, translation and export. Peak allocated CUDA tensor memory during synthesis was 3.48 GiB. Total GPU usage includes additional runtime memory.

The first transcription check exposed an issue with Turkish dotted and dotless I. The worker now handles these letters before the tokenizer lowercases the input. Speaker assignment is manual in review mode. Tests use a single narrator and do not establish a speaker similarity score.

## Startup and shutdown

The last-tab event and stop.bat each shut down a live local server. The Stop Studio endpoint also stopped a separate job during source separation. The Windows process test verified that closing the job handle terminates both the worker and its child. Session tests cover refresh and multiple tabs. Browser close events were simulated over HTTP.

## Recommended next work

1. Add a translation option that uses surrounding sentences and a glossary. Compare it with the current output on the same timed script. Check for shifts in pronouns, idioms and overly long lines.
2. Persist job checkpoints and per-line speech so a translation edit or network failure only requires regenerating affected lines. Add a retention control for local working files.
3. Test automatic diarization and reference selection with consented multi-speaker material before enabling it by default. Compare blind listening samples for pronunciation, timing, speaker consistency and background leakage.
