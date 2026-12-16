# Turkish Dub Studio — Project Status

Updated: 10 December 2026

## What this project is for

Turkish Dub Studio is a Windows local browser app for turning an English video into a Turkish dubbed MP4. The intended workflow is: choose a video, choose a voice preset, and download the finished video and (optionally) Turkish subtitles. It is designed to handle multiple speakers and retain background audio when separation works.

The app runs on `127.0.0.1:8765`. The video and generated files stay on this PC. Microsoft Translator and the Natural Turkish Microsoft voice receive text over the internet; the video itself is not uploaded. The app offers three qualitative voice presets—Natural Turkish, Balanced, and Closer to original. They are not calibrated similarity measurements, so the app must not report a numeric speaker-similarity percentage.

## Intended result

The completed workflow should produce a playable, synchronized H.264/AAC Turkish MP4, an SRT sidecar, and an optional soft-subtitle track in the video. Different speakers should use separate source references when enough clean speech is available; otherwise the app should report when it falls back to a Turkish preset voice. Background audio should be retained when separation succeeds. Results go in the configured `TurkishDubs` output directory.

## Work completed so far

- Built the FastAPI browser app, upload/job/result APIs, progress display, cancellation path, Windows launcher, and the Natural/Balanced/Closer preset flow.
- Added a private portable Python 3.10 runtime and the pyVideoTrans CLI startup path. The app checks that the engine bundle is ready before accepting a job.
- Repaired missing files in the bundled runtime using package versions pinned by pyVideoTrans. The repair currently covers NumPy, Qt support initialization, requests and its HTTP dependencies, NVIDIA monitoring, tenacity, and the HTTPX dependency chain. The setup readiness check verifies these files so a broken bundle can be repaired from the app.
- Added a Windows worker bootstrap that retains native DLL search handles in `sitecustomize.py` and puts the bundled DLL directories on the child-process PATH. This targets the QtCore failure found in the first real worker run; a spawned-worker import check is now included, but still needs to pass on this machine.
- Improved the engine error messages for missing runtime packages and added `TURKISH_DUB_OUTPUT_DIR` so output can be redirected without changing the normal user default.
- Confirmed the supplied MP4 is a valid 92.9-second H.264/AAC video at 720×1280. The private engine can import its CLI and detect the RTX 4060 CUDA device; its hardware check also reported Vulkan devices.
- Earlier focused voice-reference checks passed (6 tests), and Python compilation checks passed for the app and pipeline files.

## Errors encountered and what was tried

The first user run exposed `numpy` without `ndarray`. After that was repaired, startup reported a missing QtCore DLL, followed by the user-reported missing `requests` module. Subsequent engine runs exposed missing `pynvml`, `tenacity`, and `httpx`. Those packages were added at the exact versions in the engine lockfile and the engine setup check now repairs them.

The first manual test-runner invocation had a local import-path mistake and stopped before processing the video; that runner path was corrected. Later attempts successfully passed hardware detection and loaded the video.

## Current test on the supplied video

Input: `data/test_video/test_video.mp4`  
Preset: Natural Turkish  
Subtitles: enabled  
Output for this diagnostic run: `data/video_check_output` (working files are under ignored `data/jobs/` and `runtime/`).

The engine read the video, extracted its audio, created an intermediate video, and entered pyVideoTrans's vocal/background separation stage using Spleeter. It then stalled for roughly eight minutes. The traceback confirmed that a spawned Windows worker could not import `PySide6.QtCore` because the DLL search setup from the parent process was not carried into the worker. The diagnostic runner cancelled the stalled job cleanly. The fix described above is in the source, but the spawned-worker import check and a rerun of the video are still pending. Free space stayed above 20 GB throughout the stopped run.

No finished dubbed MP4 has been verified yet. Once the separation issue is resolved, continue the same test, then inspect the resulting MP4 and SRT and confirm the streams and duration with FFprobe.

## Next steps

1. Verify the QtCore worker-bootstrap fix with the new lightweight spawned-worker check.
2. Rerun the supplied clip with the existing disk and time limits.
3. Confirm Turkish speech, synchronization, background audio behavior, subtitles, and the final H.264/AAC MP4 with FFprobe. Record any speaker-reference fallback or other limitation.
4. Keep the setup repair list and readiness checks aligned with the exact pinned engine dependencies.

## Repository

The user identified the project repository as [Abd2023/dubbing](https://github.com/Abd2023/dubbing). The shared local folder contains the source files but has no `.git` metadata; the GitHub repository was empty when checked, so this update is preparing its initial source commit. The generated video, model runtime, and temporary diagnostic runner are ignored and must not be uploaded.
