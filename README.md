# Turkish Dub Studio

A Windows browser app for dubbing English video into Turkish. Use the Emel voice or clone a permitted speaker with Chatterbox Multilingual on NVIDIA CUDA. Both paths use local Faster-Whisper, Microsoft translation and FFmpeg. One job runs at a time.

## Run on Windows

1. Install 64-bit Python 3.13 and FFmpeg with ffprobe. Make sure all three commands work in a new terminal. The launcher can also use an existing runtime/pyvideotrans/ffmpeg directory if FFmpeg is missing.
2. Double-click **start.bat**. The launcher creates a virtual environment and installs requirements on first use. Keep the terminal open. Visit http://127.0.0.1:8765 if the browser does not open. Use start.bat --no-browser for a terminal-only launch.
3. Choose a video with English audio and select **Natural Turkish**. Enable **Review Turkish before dubbing** to edit the translation. Leave subtitles checked to get both a toggleable MP4 track and an SRT file.
4. Start dubbing. The first run may download models from Hugging Face. When reviewing, check tone, names and numbers. Shorten translations that take too long to read in their time window. Click **Generate Turkish speech** to continue.
5. Download the result or find it in %USERPROFILE%\Videos\TurkishDubs. Set TURKISH_DUB_OUTPUT_DIR before launching to change this folder.

## Stop Studio

- Click **Stop Studio** to cancel current work and exit, or double-click **stop.bat** in the project folder. The shortcut contacts only the local Studio server.
- Closing the last Studio tab normally shuts down the server after five seconds. A quick page refresh reconnects within that time. If the browser crashes or suppresses the close notification, the server times out after three minutes without a tab heartbeat. A browser that suspends every Studio tab for that long can interrupt an active job. Keep a tab active while dubbing.
- Ctrl+C in the launcher terminal also stops the server. Closing the terminal releases the Windows job handle for running dubbing processes. **Cancel job** alone leaves Studio open.
- A server started without a connected tab stays available until you stop it. Use stop.bat if the browser never opened.

## Voice cloning

1. Use a Windows x64 machine with a compatible NVIDIA GPU and driver. If the cloning presets are disabled, run **setup-cloning.bat** from the project folder. It uses the existing portable Chatterbox interpreter when available, otherwise it installs a separate CUDA PyTorch environment under runtime/clone-env. It downloads about 3.2 GB of model files. For a new installation allow additional space for Python packages and CUDA.
2. Open **start.bat** and select **Balanced** for a five-second reference with zero classifier-free guidance, or **Closer to original** for up to ten seconds with a guidance weight of 0.25. These are tuning options, with no guaranteed similarity score.
3. The default is one narrator. For dialogue enable **Review Turkish before dubbing** and assign a consistent speaker number to each line. Each number needs three seconds of usable speech. The app stops if it cannot isolate the reference and never silently switches a cloned speaker to Emel.
4. Review the text for pronunciation and duration, then generate speech. The reference is built from isolated vocals and the local model synthesizes Turkish. The output retains the model's watermarking step. Use only voices you have permission to clone.

**Privacy** — Microsoft receives the English transcript for translation and Turkish text for speech. The cloning worker runs locally. The app keeps source video, voice references, audio, intermediate files and results local. Internet access is required. External services can change or throttle requests.

## How it works

FastAPI reserves a single job slot and launches a cancellable Python worker. Natural Turkish runs independently of the pyVideoTrans desktop bundle.

- Spleeter via sherpa-onnx extracts the background in chunks. If separation fails the app reports a warning and delivers speech only. Some original speech can bleed into the background.
- Faster-Whisper reads the original soundtrack. The GPU path uses turbo and can reuse the existing local model and CUDA libraries. The CPU path uses small.en with int8. Set DUB_DEVICE=cpu to force CPU operation. A GPU needs compatible CUDA libraries. Driver detection alone does not guarantee acceleration.
- Microsoft translates batches of timed segments. Optional review pauses the worker until the local API receives one corrected line per segment. A paused job occupies the single slot. Refreshing the page restores it while the server runs.
- Edge TTS generates one Turkish voice or Chatterbox synthesizes local WAV clips with a reference per speaker. FFmpeg speeds up long lines to fit before the next segment, mixes the background and writes H.264/AAC. This aligns speech to cues and does not change lip movement.
- The app verifies the output streams and adds Turkish soft subtitles when requested.

## Troubleshooting

- Keep at least 5 GB free plus space for uploads, models, intermediate audio and exports. The upload limit is 8 GB. Long videos can require much more temporary storage.
- Job state is in memory. Restarting the server loses the job list. Finished exports remain on disk. Temporary files including transcripts remain under data/jobs until you remove them after processing.
- Check GET /api/health and GET /api/jobs/{id}/logs for diagnostics. For a GPU failure try setting DUB_DEVICE=cpu before running start.bat. For translation or speech failures, check connectivity to Microsoft.
- To run tests after setup, use the following command from the project root.

~~~powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
~~~

See [project status](PROJECT_STATUS.md) for the manual verification and next steps.
