# YouTube Downloader Studio

> **Unlimited YouTube video & archived livestream downloader for Windows — no artificial speed caps, no daily download limits, no paywalls, and optional `aria2c` multi-connection acceleration.**

[![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11-0078D6?style=flat-square&logo=windows)](#)
[![Limits](https://img.shields.io/badge/Limits-Unlimited%20Downloads-10B981?style=flat-square)](#)
[![Acceleration](https://img.shields.io/badge/Engine-aria2c%20Multi--Connection-38BDF8?style=flat-square)](#)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg?style=flat-square)](LICENSE)
[![Release](https://img.shields.io/github/v/release/III85III/YouTube-Downloader?style=flat-square)](https://github.com/III85III/YouTube-Downloader/releases/latest)

---

## Why YouTube Downloader Studio?

- **Unlimited YouTube Downloads:** Download as many videos as you want with no daily quota, no file-length cap, and no artificial speed throttling.
- **High-Resolution & Archived Livestreams:** Supports standard YouTube videos and archived livestreams at full available quality.
- **Multi-Connection `aria2c` Acceleration:** Ships with `aria2c.exe` right beside the app for faster parallel-connection downloads.
- **Standalone Windows App:** No Python, FFmpeg setup, or command-line knowledge required — extract and run.
- **100% Local & Private:** Runs entirely on your PC with zero telemetry, zero ads, and no login required.

---

## Quick Start (Windows)

1. Download **`YouTube.Downloader.zip`** from the [Latest Release](https://github.com/III85III/YouTube-Downloader/releases/latest).
2. *(Recommended)* Verify the SHA-256 checksum:
   ```powershell
   Get-FileHash .\YouTube.Downloader.zip -Algorithm SHA256
   ```
   Expected (`v1.0.0`): `7C538705355E3825E236B5C55FF10557F2A3EE85B846488385E1D997D40C57F2`
3. Extract the `.zip` archive into a folder.
4. Keep `aria2c.exe` in the same folder as **`YouTube Downloader.exe`** for multi-connection acceleration.
5. Double-click **`YouTube Downloader.exe`** and paste any YouTube URL to download without limits.

---

## Security & Open-Source Compliance

- See [SECURITY.md](SECURITY.md) for checksum verification and privacy guarantees.
- Bundled `aria2c.exe` is distributed under GNU GPLv2 with its full license (`aria2 license.txt`) and source archive (`aria2 source.tar.xz`) included inside the release ZIP.

---

## License

Repository documentation and packaging distributed under the [MIT License](LICENSE).
Built by [III85III](https://github.com/III85III).
