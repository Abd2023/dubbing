# Turkish Dub Studio

A Windows-only local browser app for English-to-Turkish video dubbing. The app binds to `127.0.0.1:8765`; it does not accept remote clients or upload video files to a cloud service. The Natural Turkish preset uses Microsoft Edge TTS online and sends Turkish text to Microsoft. Microsoft Translator receives transcript text. The Balanced and Closer presets use the local Chatterbox channel supplied by pyVideoTrans.

The launcher requires Python 3.10 or newer and FFmpeg/FFprobe on `PATH`. The engine bundle includes native CPython 3.10 dependencies, so setup also installs a matching portable Python 3.10 runtime under the ignored `runtime/` folder and runs the CLI locally with those dependencies.

## Run

1. Double-click `start.bat`.
2. On the first run, choose **Install engine**. It downloads the official Windows pyVideoTrans v4.20 full package (about 3 GB) and matching CLI source into the ignored `runtime/` folder.
3. Wait for its first-use speech and TTS model downloads to complete during the first job.
4. Choose a video and voice preset, then select **Make my Turkish video**.

Output videos and subtitle sidecars are saved under `%USERPROFILE%\Videos\TurkishDubs`. Set `TURKISH_DUB_OUTPUT_DIR` before launch to use a different output folder.

## Presets and limitations

- **Natural Turkish:** Microsoft Edge TTS (`tr-TR-EmelNeural`), no voice cloning.
- **Balanced:** pyVideoTrans local Chatterbox multilingual TTS using up to 5 seconds of diarized source speech for each speaker.
- **Closer to original:** the same local clone path using up to 10 seconds for each speaker. This is an audio-reference preset, not a measured similarity score.

Voice cloning can inherit an English accent when speaking Turkish. Speaker diarization and short reference clips can be imperfect. Speakers with less than 3 seconds of usable speech, or without diarization labels, fall back to a Turkish preset voice when a line reference cannot be prepared. The app enables diarization, vocal/background separation, GPU use when NVIDIA is present, and soft Turkish subtitles by default.

## Engine setup and logs

Engine download and extraction progress are shown in the app. If setup fails, retry from the page; the partially downloaded archive is retained for retry when valid. Job logs are available at `/api/jobs/{id}/logs` while the app is running. The app processes one job at a time and keeps its temporary files under `data/jobs/`.

See [PROJECT_STATUS.md](PROJECT_STATUS.md) for the current implementation status, known runtime issues, and the next verification steps.

The engine is distributed under its own license. Review the upstream notices before redistributing the runtime package: [pyVideoTrans releases](https://github.com/jianchang512/pyvideotrans/releases).

## Local endpoints

- `GET /api/health`
- `POST /api/setup`, `GET /api/setup/status`
- `POST /api/jobs` multipart form: `file`, `voice_preset` (`natural`, `balanced`, `closer`), `include_subtitles`
- `GET /api/jobs/{id}`
- `POST /api/jobs/{id}/cancel`
- `GET /api/jobs/{id}/result?kind=video|subtitle`
- `GET /api/jobs/{id}/logs`

## Development

```powershell
python -m pip install -r requirements.txt
python app.py
```

Open `http://127.0.0.1:8765/`.

Run the local API and media pipeline checks with:

```powershell
python -m unittest discover -s tests -v
```

The tests use generated sample media and a fake engine process for the API round trip. They verify upload validation, cancellation, subtitle handling, and the H.264/AAC delivery format without downloading speech models.
