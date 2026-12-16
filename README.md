# Turkish Dub Studio

A Windows browser app for dubbing English video into Turkish. **Natural Turkish** is the tested path. It uses Faster-Whisper locally, Microsoft translation and the Emel voice, and FFmpeg for the final mix. One job runs at a time.

## Run on Windows

1. Install 64-bit Python 3.13 and FFmpeg with ffprobe. Make sure all three commands work in a new terminal. The launcher can also use an existing runtime/pyvideotrans/ffmpeg directory if FFmpeg is missing.
2. Double-click **start.bat**. The launcher creates a virtual environment and installs requirements on first use. Keep the terminal open. Visit http://127.0.0.1:8765 if the browser does not open. Use start.bat --no-browser for a terminal-only launch.
3. Choose a video with English audio and select **Natural Turkish**. Enable **Review Turkish before dubbing** to edit the translation. Leave subtitles checked to get both a toggleable MP4 track and an SRT file.
4. Start dubbing. The first run may download models from Hugging Face. When reviewing, check tone, names and numbers. Shorten translations that take too long to read in their time window. Click **Generate Turkish speech** to continue.
5. Download the result or find it in %USERPROFILE%\Videos\TurkishDubs. Set TURKISH_DUB_OUTPUT_DIR before launching to change this folder.

**Privacy** — Microsoft receives the English transcript for translation and Turkish text for speech. The app keeps source video, audio, intermediate files and results local. Internet access is required. External services can change or throttle requests.

## How it works

FastAPI reserves a single job slot and launches a cancellable Python worker. Natural Turkish runs independently of the pyVideoTrans desktop bundle.

- Spleeter via sherpa-onnx extracts the background in chunks. If separation fails the app reports a warning and delivers speech only. Some original speech can bleed into the background.
- Faster-Whisper reads the original soundtrack. The GPU path uses turbo and can reuse the existing local model and CUDA libraries. The CPU path uses small.en with int8. Set DUB_DEVICE=cpu to force CPU operation. A GPU needs compatible CUDA libraries. Driver detection alone does not guarantee acceleration.
- Microsoft translates batches of timed segments. Optional review pauses the worker until the local API receives one corrected line per segment. A paused job occupies the single slot. Refreshing the page restores it while the server runs.
- Edge TTS generates one Turkish voice. FFmpeg speeds up long lines to fit before the next segment, mixes the background and writes H.264/AAC. This aligns speech to cues and does not change lip movement.
- The app verifies the output streams and adds Turkish soft subtitles when requested.

**Cloning is experimental.** Balanced and Closer depend on the separate legacy pyVideoTrans/Chatterbox runtime. The UI disables them when key modules are missing. A fresh installation supports Natural Turkish. The legacy setup API alone cannot guarantee working cloning. Use only voices you have permission to clone.

## Troubleshooting

- Keep at least 5 GB free plus space for uploads, models, intermediate audio and exports. The upload limit is 8 GB. Long videos can require much more temporary storage.
- Job state is in memory. Restarting the server loses the job list. Finished exports remain on disk. Temporary files including transcripts remain under data/jobs until you remove them after processing.
- Check GET /api/health and GET /api/jobs/{id}/logs for diagnostics. For a GPU failure try setting DUB_DEVICE=cpu before running start.bat. For translation or speech failures, check connectivity to Microsoft.
- To run tests after setup, use the following command from the project root.

~~~powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
~~~

See [project status](PROJECT_STATUS.md) for the manual verification and next steps.
