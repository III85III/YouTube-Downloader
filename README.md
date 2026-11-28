# YouTube Downloader

A dark, reactive Windows desktop downloader for YouTube videos and archived livestreams. It supports multiple active downloads, live progress telemetry, quality presets, audio-only extraction, and a download history drawer.

## Use the Windows release

Download the latest ZIP from **Releases**, extract the whole folder, and open `YouTube Downloader.exe`. Keep `aria2c.exe` beside the executable for the optional multi-connection mode.

The release uses the system `yt-dlp` and `ffmpeg` tools. Install them and make sure they are available on `PATH` if the app reports a missing tool.

## Run from source

```powershell
python -m pip install pywebview pillow yt-dlp
python src/live_app.py
```

The app does not include credentials, cookies, tokens, or private configuration. Use it only for media you are allowed to download and follow the applicable platform terms.

