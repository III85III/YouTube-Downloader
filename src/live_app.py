"""Animated desktop shell around the existing downloader worker."""

from __future__ import annotations

import base64
import json
import os
import queue
import re
import subprocess
import sys
import threading
import time
import urllib.request
from collections import deque
from pathlib import Path
from typing import Any

import webview
from PIL import Image, ImageOps

from youtube_downloader import Downloader, find_tool, valid_youtube_url


QUALITIES = {"Best", "1080p", "720p", "480p", "Audio Only"}


def resource(*parts: str) -> Path:
    root = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))
    return root.joinpath("live_ui", *parts)


def size_bytes(value: str) -> float | None:
    match = re.search(r"([\d.]+)\s*(TiB|GiB|MiB|KiB|TB|GB|MB|KB|B)", value)
    if not match:
        return None
    scale = {"B": 1, "KB": 1000, "MB": 1000**2, "GB": 1000**3, "TB": 1000**4,
             "KiB": 1024, "MiB": 1024**2, "GiB": 1024**3, "TiB": 1024**4}
    return float(match.group(1)) * scale[match.group(2)]


def speed_label(raw: str) -> str:
    amount = size_bytes(raw)
    if amount is None:
        return "—" if raw in {"", "NA"} else raw
    return f"{raw}  ·  {amount * 8 / 1_000_000:.1f} Mb/s"


def file_size_label(value: int | float | None) -> str:
    if not value:
        return "Size unavailable"
    number = float(value)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if number < 1024 or unit == "TiB":
            return f"~{number:.1f} {unit}"
        number /= 1024
    return "Size unavailable"


def duration_label(seconds: int | float | None) -> str:
    if seconds is None:
        return "Duration unavailable"
    total = int(seconds)
    hours, remainder = divmod(total, 3600)
    minutes, sec = divmod(remainder, 60)
    return f"{hours}:{minutes:02d}:{sec:02d}" if hours else f"{minutes}:{sec:02d}"


def format_selector(quality: str) -> str:
    if quality == "Audio Only":
        return "ba/b"
    if quality == "Best":
        return "bv*+ba/b"
    height = int(quality.removesuffix("p"))
    return f"bv*[height<={height}]+ba/b[height<={height}]/best[height<={height}]"


class StatusProxy:
    def __init__(self, api: "AppAPI") -> None:
        self.api = api

    def set(self, value: str) -> None:
        self.api._set(status=value)


class LegacyEngine:
    """The exact fields expected by Downloader._download and _cancel."""

    def __init__(self, api: "AppAPI") -> None:
        self.events: queue.Queue[tuple[str, object]] = queue.Queue()
        self.process: subprocess.Popen[str] | None = None
        self.status = StatusProxy(api)


class AppAPI:
    _EXPOSED = (
        "get_initial", "get_state", "get_activity", "get_preview", "save_preferences",
        "choose_folder", "open_folder", "paste_clipboard", "copy_activity",
        "choose_avatar", "reset_avatar", "save_profile", "clear_preview",
        "request_preview", "start_download", "cancel_download", "minimize_window",
        "toggle_maximize", "close_window",
    )

    def __dir__(self) -> list[str]:
        # pywebview recursively inspects public attributes in js_api. Expose
        # only these bridge methods, never the native window or worker state.
        return list(self._EXPOSED)

    def __init__(self) -> None:
        self.window: Any = None
        self.lock = threading.RLock()
        self.engine: LegacyEngine | None = None
        self.engines: list[LegacyEngine] = []
        self.pending_jobs: deque[tuple[str, Path, str, str, str, str | None]] = deque()
        self.active_jobs = 0
        self.failed_jobs = 0
        self.cancelled = False
        self.activity: list[str] = []
        self.settings_dir = Path(os.getenv("APPDATA") or Path.home() / ".config") / "YouTube Downloader"
        self.settings_file = self.settings_dir / "settings.json"
        self.avatar_file = self.settings_dir / "profile.png"
        self.settings = self._read_settings()
        self.preview: dict[str, Any] = {"phase": "hidden"}
        self.preview_revision = 0
        self.preview_generation = 0
        self.state: dict[str, Any] = {
            "phase": "idle", "status": "Ready for a link", "percent": 0.0,
            "received": "—", "speed": "—", "eta": "—", "error": "",
            "activity": "Activity log ready.", "running": False,
            "preview_revision": 0,
        }

    def _read_settings(self) -> dict[str, Any]:
        try:
            value = json.loads(self.settings_file.read_text(encoding="utf-8"))
            return value if isinstance(value, dict) else {}
        except (OSError, ValueError):
            return {}

    def _write_settings(self) -> None:
        try:
            self.settings_dir.mkdir(parents=True, exist_ok=True)
            self.settings_file.write_text(json.dumps(self.settings, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError as exc:
            self._log(f"Could not save preferences: {exc}")

    def _set(self, **changes: Any) -> None:
        with self.lock:
            self.state.update(changes)

    def _log(self, line: str) -> None:
        with self.lock:
            self.activity.append(line)
            self.activity = self.activity[-150:]
            self.state["activity"] = line[:180]

    def _avatar_data(self) -> str:
        path = self.avatar_file if self.avatar_file.is_file() else resource("assets", "avatar.png")
        try:
            return "data:image/png;base64," + base64.b64encode(path.read_bytes()).decode("ascii")
        except OSError:
            return ""

    def get_initial(self) -> dict[str, Any]:
        with self.lock:
            return {
                "profile": self.settings.get("name") or "parsa",
                "avatar": self._avatar_data(),
                "folder": self.settings.get("folder") or str(Path.home() / "Downloads"),
                "quality": self.settings.get("quality") if self.settings.get("quality") in QUALITIES else "720p",
                "fast": bool(self.settings.get("fast", True)),
                "engine_ready": bool(find_tool("yt-dlp") and find_tool("ffmpeg") and find_tool("node")),
                "state": dict(self.state),
            }

    def get_state(self) -> dict[str, Any]:
        with self.lock:
            return dict(self.state)

    def get_activity(self) -> list[str]:
        with self.lock:
            return list(self.activity)

    def get_preview(self) -> dict[str, Any]:
        with self.lock:
            return dict(self.preview)

    def save_preferences(self, folder: str, quality: str, fast: bool) -> bool:
        if quality not in QUALITIES:
            return False
        with self.lock:
            self.settings.update(folder=folder, quality=quality, fast=bool(fast))
            self._write_settings()
        return True

    def choose_folder(self, current: str) -> str | None:
        if not self.window:
            return None
        chosen = self.window.create_file_dialog(webview.FileDialog.FOLDER, directory=current or str(Path.home()))
        return chosen[0] if chosen else None

    def open_folder(self, folder: str) -> dict[str, Any]:
        path = Path(folder).expanduser()
        if not path.is_dir():
            return {"ok": False, "error": "Choose an existing folder first."}
        try:
            if os.name == "nt":
                os.startfile(path)  # type: ignore[attr-defined]
            else:
                subprocess.Popen(["xdg-open", str(path)])
            return {"ok": True}
        except OSError as exc:
            return {"ok": False, "error": str(exc)}

    def paste_clipboard(self) -> str:
        if os.name != "nt":
            return ""
        try:
            import win32clipboard
            win32clipboard.OpenClipboard()
            try:
                return str(win32clipboard.GetClipboardData(win32clipboard.CF_UNICODETEXT)).strip()
            finally:
                win32clipboard.CloseClipboard()
        except Exception:
            return ""

    def copy_activity(self) -> bool:
        if os.name != "nt":
            return False
        try:
            import win32clipboard
            win32clipboard.OpenClipboard()
            try:
                win32clipboard.EmptyClipboard()
                win32clipboard.SetClipboardText("\n".join(self.get_activity()), win32clipboard.CF_UNICODETEXT)
            finally:
                win32clipboard.CloseClipboard()
            return True
        except Exception:
            return False

    def choose_avatar(self) -> str | None:
        if not self.window:
            return None
        chosen = self.window.create_file_dialog(webview.FileDialog.OPEN,
                                                file_types=("Images (*.png;*.jpg;*.jpeg;*.webp;*.bmp)",))
        if not chosen:
            return None
        try:
            with Image.open(chosen[0]) as source:
                image = ImageOps.fit(source.convert("RGBA"), (320, 320), method=Image.Resampling.LANCZOS)
                self.settings_dir.mkdir(parents=True, exist_ok=True)
                image.save(self.avatar_file, format="PNG")
            return self._avatar_data()
        except (OSError, ValueError) as exc:
            self._log(f"Could not read profile image: {exc}")
            return None

    def reset_avatar(self) -> str:
        if self.avatar_file.is_file():
            self.avatar_file.unlink()
        return self._avatar_data()

    def save_profile(self, name: str) -> str:
        clean = name.strip()[:30] or "parsa"
        with self.lock:
            self.settings["name"] = clean
            self._write_settings()
        return clean

    def clear_preview(self) -> bool:
        with self.lock:
            self.preview_generation += 1
            self.preview = {"phase": "hidden"}
            self.preview_revision += 1
            self.state["preview_revision"] = self.preview_revision
        return True

    def request_preview(self, url: str, quality: str) -> dict[str, Any]:
        if not valid_youtube_url(url) or quality not in QUALITIES:
            self.clear_preview()
            return {"ok": False}
        with self.lock:
            self.preview_generation += 1
            generation = self.preview_generation
            self.preview = {"phase": "loading", "quality": quality}
            self.preview_revision += 1
            self.state["preview_revision"] = self.preview_revision
        threading.Thread(target=self._load_preview, args=(generation, url.strip(), quality), daemon=True).start()
        return {"ok": True}

    def _load_preview(self, generation: int, url: str, quality: str) -> None:
        yt_dlp = find_tool("yt-dlp")
        if not yt_dlp:
            self._finish_preview(generation, {"phase": "error", "message": "yt-dlp is unavailable."})
            return
        command = [yt_dlp, "--ignore-config", "--no-playlist", "--no-colors", "--no-warnings",
                   "--js-runtimes", "node", "--socket-timeout", "15", "--retries", "1",
                   "--skip-download", "--dump-single-json", "--format", format_selector(quality), url]
        try:
            result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace",
                                    timeout=90, creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
            if result.returncode:
                message = next((line for line in reversed(result.stderr.splitlines()) if "ERROR:" in line),
                               result.stderr.strip() or "Preview unavailable")
                self._finish_preview(generation, {"phase": "error", "message": message[:180]})
                return
            info = json.loads(result.stdout)
            selected = info.get("requested_formats") or [info]
            total_size = sum((item.get("filesize") or item.get("filesize_approx") or 0) for item in selected)
            if not total_size:
                total_size = info.get("filesize") or info.get("filesize_approx")
            thumbnail_data = ""
            thumb_url = info.get("thumbnail")
            if thumb_url:
                try:
                    request = urllib.request.Request(thumb_url, headers={"User-Agent": "Mozilla/5.0"})
                    with urllib.request.urlopen(request, timeout=8) as response:
                        mime = response.headers.get_content_type()
                        image = response.read(350_000)
                    if mime.startswith("image/"):
                        thumbnail_data = f"data:{mime};base64," + base64.b64encode(image).decode("ascii")
                except (OSError, ValueError):
                    pass
            preview = {
                "phase": "ready", "title": info.get("title") or "Untitled video",
                "channel": info.get("channel") or info.get("uploader") or "YouTube",
                "duration": duration_label(info.get("duration")),
                "size": file_size_label(total_size),
                "kind": "ARCHIVED LIVE" if info.get("was_live") or info.get("live_status") == "was_live" else "VIDEO",
                "thumbnail": thumbnail_data,
                "quality": quality,
            }
            self._finish_preview(generation, preview)
        except (OSError, subprocess.TimeoutExpired, ValueError, json.JSONDecodeError) as exc:
            self._finish_preview(generation, {"phase": "error", "message": str(exc)[:180]})

    def _finish_preview(self, generation: int, value: dict[str, Any]) -> None:
        with self.lock:
            if generation != self.preview_generation:
                return
            self.preview = value
            self.preview_revision += 1
            self.state["preview_revision"] = self.preview_revision

    def _start_next_locked(self) -> None:
        if not self.pending_jobs:
            return
        item, destination, quality, yt_dlp, ffmpeg, aria2c = self.pending_jobs.popleft()
        engine = LegacyEngine(self)
        self.engines = [engine]
        self.engine = engine
        self.state.update(phase="connecting", status="Connecting to YouTube…", percent=0.0,
                          received="—", speed="—", eta="—", error="", running=True)
        threading.Thread(target=Downloader._download,
                         args=(engine, item, destination, quality, yt_dlp, ffmpeg, aria2c), daemon=True).start()
        threading.Thread(target=self._consume_events, args=(engine,), daemon=True).start()

    def start_download(self, url: str, folder: str, quality: str, fast: bool) -> dict[str, Any]:
        urls = [item.strip() for item in re.split(r"[\s,]+", url) if item.strip()]
        if not urls or any(not valid_youtube_url(item) for item in urls):
            return {"ok": False, "error": "Enter valid YouTube links (one per line or space-separated)."}
        if quality not in QUALITIES:
            return {"ok": False, "error": "Choose a valid quality."}
        destination = Path(folder).expanduser()
        try:
            destination.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            return {"ok": False, "error": f"Cannot use that folder: {exc}"}
        yt_dlp, ffmpeg = find_tool("yt-dlp"), find_tool("ffmpeg")
        if not yt_dlp or not ffmpeg:
            missing = ", ".join(name for name, tool in (("yt-dlp", yt_dlp), ("ffmpeg", ffmpeg)) if not tool)
            return {"ok": False, "error": f"Missing tool: {missing}."}
        aria2c = find_tool("aria2c") if fast else None
        with self.lock:
            self.settings.update(folder=str(destination), quality=quality, fast=bool(fast))
            self._write_settings()
            for item in urls:
                self.pending_jobs.append((item, destination, quality, yt_dlp, ffmpeg, aria2c))
            if self.state["running"]:
                self.cancelled = False
                self.active_jobs += len(urls)
                self._log(f"Added {len(urls)} download{'s' if len(urls) != 1 else ''} to queue…")
                return {"ok": True}
            self.cancelled = False
            self.failed_jobs = 0
            self.activity.clear()
            self.active_jobs = len(urls)
            self.state.update(activity="Starting download…")
            self._start_next_locked()
        self._log(f"Starting {len(urls)} download{'s' if len(urls) != 1 else ''}…")
        if fast and not aria2c:
            self._log("aria2c is unavailable; using the standard connection.")
        return {"ok": True}

    def _consume_events(self, engine: LegacyEngine) -> None:
        while True:
            kind, payload = engine.events.get()
            if kind == "log":
                self._log(str(payload))
            elif kind == "progress":
                percent, speed, eta, downloaded, total = payload
                got, expected = size_bytes(downloaded), size_bytes(total)
                if got is not None and expected and expected > 0:
                    percent = min(100.0, got / expected * 100)
                self._set(phase="downloading", status="Downloading media…", percent=percent,
                          received=f"{downloaded} / {total}" if total not in {"", "NA"} else downloaded or "—",
                          speed=speed_label(speed), eta=eta if eta not in {"", "NA"} else "—")
            elif kind == "status":
                status = str(payload)
                phase = "merging" if "Finishing" in status else "info" if "Reading" in status else "downloading"
                self._set(phase=phase, status=status)
            elif kind == "file":
                self._log(f"Saved: {payload}")
            elif kind == "done":
                code, lines = payload
                with self.lock:
                    stopped = self.cancelled
                    if stopped:
                        self.pending_jobs.clear()
                        self.active_jobs = 0
                    else:
                        self.active_jobs = max(0, self.active_jobs - 1)
                        if code != 0:
                            self.failed_jobs += 1
                    remaining = self.active_jobs
                    failed = self.failed_jobs
                    has_next = bool(self.pending_jobs) and not stopped
                if stopped:
                    self._set(phase="stopped", status="Download stopped", running=False,
                              error="Download the same link again to resume where possible.")
                elif has_next:
                    if code == 0:
                        self._log(f"One download complete · {remaining} remaining")
                    else:
                        error = next((line for line in reversed(lines) if "ERROR:" in line), lines[-1] if lines else "Unknown error")
                        self._log(f"Download failed ({error[:160]}) · {remaining} remaining")
                    with self.lock:
                        self._start_next_locked()
                elif code == 0 and failed == 0:
                    self._set(phase="complete", status="Download complete", percent=100.0, eta="Done", running=False)
                    self._log("Download complete. Open the folder to view the file.")
                elif code == 0:
                    self._set(phase="complete", status=f"Completed with {failed} error(s)", percent=100.0, eta="Done", running=False)
                    self._log(f"Finished queue with {failed} failed download(s).")
                else:
                    error = next((line for line in reversed(lines) if "ERROR:" in line), lines[-1] if lines else "Unknown error")
                    self._set(phase="error", status="Download failed", running=False, error=error[:280])
                    self._log(error)
                break

    def cancel_download(self) -> dict[str, Any]:
        with self.lock:
            if not self.state["running"]:
                return {"ok": False}
            self.cancelled = True
            self.pending_jobs.clear()
            engines = list(self.engines or ([self.engine] if self.engine else []))
            self.state.update(phase="stopping", status="Stopping download…")
        for engine in engines:
            if engine and engine.process and engine.process.poll() is None:
                Downloader._cancel(engine)
            elif engine:
                threading.Thread(target=self._cancel_when_started, args=(engine,), daemon=True).start()
        return {"ok": True}

    def _cancel_when_started(self, engine: LegacyEngine) -> None:
        for _ in range(40):
            if engine.process and engine.process.poll() is None:
                Downloader._cancel(engine)
                return
            if not self.state["running"]:
                return
            time.sleep(0.05)

    def shutdown(self) -> None:
        if self.state["running"]:
            self.cancel_download()

    def minimize_window(self) -> None:
        if self.window:
            self.window.minimize()

    def toggle_maximize(self) -> None:
        if not self.window:
            return
        if getattr(self, "_maximized", False):
            self.window.restore()
            self._maximized = False
        else:
            self.window.maximize()
            self._maximized = True

    def close_window(self) -> None:
        if self.window:
            self.window.destroy()


def main() -> None:
    api = AppAPI()
    window = webview.create_window(
        "YouTube Downloader", str(resource("index.html")), js_api=api,
        width=980, height=710, min_size=(820, 620), background_color="#0B0B0E",
        frameless=True, easy_drag=False,
    )
    api.window = window
    window.events.closing += api.shutdown
    webview.start(icon=str(resource("assets", "avatar.ico")), private_mode=False,
                  storage_path=str(api.settings_dir / "webview"))


if __name__ == "__main__":
    main()
