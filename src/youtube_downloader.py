"""A small Windows desktop app for downloading YouTube videos and saved lives."""

from __future__ import annotations

import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, ttk
from urllib.parse import urlparse


BG = "#F5F6F8"
CARD = "#FFFFFF"
TEXT = "#17212B"
MUTED = "#697586"
ACCENT = "#146C5C"
BORDER = "#DDE2E8"


def valid_youtube_url(value: str) -> bool:
    try:
        parsed = urlparse(value.strip())
        host = (parsed.hostname or "").lower()
        return parsed.scheme in {"http", "https"} and (
            host in {"youtu.be", "youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com"}
        ) and bool(parsed.path and parsed.path != "/" or parsed.query)
    except ValueError:
        return False


def find_tool(name: str) -> str | None:
    base = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).parent
    local = base / (name + (".exe" if os.name == "nt" else ""))
    return str(local) if local.is_file() else shutil.which(name)


def build_command(url: str, folder: Path, quality: str, yt_dlp: str, ffmpeg: str,
                  aria2c: str | None = None) -> list[str]:
    height = {"Best": None, "1080p": 1080, "720p": 720, "480p": 480, "Audio Only": None}[quality]
    formats = "ba/b" if quality == "Audio Only" else (
        "bv*+ba/b" if height is None else f"bv*[height<={height}]+ba/b[height<={height}]/best[height<={height}]"
    )
    command = [
        yt_dlp,
        "--ignore-config", "--no-playlist", "--no-colors", "--newline",
        "--windows-filenames", "--no-mtime", "--continue", "--retries", "10",
        "--fragment-retries", "10", "--concurrent-fragments", "8",
        "--socket-timeout", "20", "--progress-delta", "0.5",
        "--js-runtimes", "node",
        "--ffmpeg-location", ffmpeg,
        "--format", formats, "--merge-output-format", "mp4",
        "--output", str(folder / "%(title).180B [%(id)s].%(ext)s"),
        "--progress-template", "download:PROGRESS:%(progress._percent_str)s|%(progress._speed_str)s|%(progress._eta_str)s|%(progress._downloaded_bytes_str)s|%(progress._total_bytes_str)s",
        url,
    ]
    if aria2c:
        command[1:1] = ["--downloader", "http:aria2c", "--downloader-args",
                        "aria2c:-x8 -s8 -k1M --file-allocation=none"]
    if quality == "Audio Only":
        command[1:1] = ["--extract-audio", "--audio-format", "mp3", "--audio-quality", "0"]
    return command


class Downloader(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("YouTube Downloader")
        self.geometry("690x560")
        self.minsize(620, 510)
        self.configure(bg=BG)
        self.events: queue.Queue[tuple[str, object]] = queue.Queue()
        self.process: subprocess.Popen[str] | None = None
        self.running = False
        self.folder = tk.StringVar(value=str(Path.home() / "Downloads"))
        self.url = tk.StringVar()
        self.quality = tk.StringVar(value="720p")
        self.use_fast = tk.BooleanVar(value=True)
        self.status = tk.StringVar(value="Paste a YouTube video or saved live link to begin.")
        self.detail = tk.StringVar(value="")
        self._draw()
        self.after(100, self._drain)

    def _draw(self) -> None:
        wrap = tk.Frame(self, bg=BG)
        wrap.pack(fill="both", expand=True, padx=32, pady=24)
        tk.Label(wrap, text="YouTube Downloader", font=("Segoe UI Semibold", 23), fg=TEXT, bg=BG).pack(anchor="w")
        tk.Label(wrap, text="Videos and saved live streams, in a few clicks.", font=("Segoe UI", 10), fg=MUTED, bg=BG).pack(anchor="w", pady=(3, 23))

        card = tk.Frame(wrap, bg=CARD, highlightbackground=BORDER, highlightthickness=1)
        card.pack(fill="both", expand=True)
        inner = tk.Frame(card, bg=CARD)
        inner.pack(fill="both", expand=True, padx=23, pady=20)

        self._label(inner, "VIDEO LINK")
        self.url_entry = tk.Entry(inner, textvariable=self.url, font=("Segoe UI", 11), bg="white", fg=TEXT,
                                  insertbackground=TEXT, relief="flat", highlightthickness=1,
                                  highlightbackground=BORDER, highlightcolor=ACCENT)
        self.url_entry.pack(fill="x", ipady=10, pady=(7, 18))
        self.url_entry.focus_set()

        row = tk.Frame(inner, bg=CARD)
        row.pack(fill="x")
        left = tk.Frame(row, bg=CARD)
        left.pack(side="left", fill="x", expand=True, padx=(0, 12))
        self._label(left, "QUALITY")
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("Quality.TCombobox", font=("Segoe UI", 10), padding=7)
        self.quality_menu = ttk.Combobox(left, textvariable=self.quality, values=("Best", "1080p", "720p", "480p"),
                                         state="readonly", style="Quality.TCombobox")
        self.quality_menu.pack(fill="x", pady=(7, 0))
        right = tk.Frame(row, bg=CARD)
        right.pack(side="left", fill="x", expand=True)
        self._label(right, "SAVE TO")
        folder_row = tk.Frame(right, bg=CARD)
        folder_row.pack(fill="x", pady=(7, 0))
        tk.Entry(folder_row, textvariable=self.folder, font=("Segoe UI", 9), fg=TEXT, relief="flat",
                 highlightthickness=1, highlightbackground=BORDER, highlightcolor=ACCENT).pack(side="left", fill="x", expand=True, ipady=9)
        tk.Button(folder_row, text="Browse", command=self._browse, font=("Segoe UI", 9), fg=ACCENT,
                  bg="#EAF4F1", activebackground="#DDEFE9", relief="flat", cursor="hand2", padx=11, pady=7).pack(side="left", padx=(5, 0))

        self.fast_checkbox = tk.Checkbutton(inner, text="Use 8 connections for large video files", variable=self.use_fast,
                                            font=("Segoe UI", 9), fg=TEXT, bg=CARD, activebackground=CARD,
                                            selectcolor=CARD, cursor="hand2", anchor="w")
        self.fast_checkbox.pack(fill="x", pady=(14, 0))

        action_row = tk.Frame(inner, bg=CARD)
        action_row.pack(fill="x", pady=(16, 0))
        self.download_button = tk.Button(action_row, text="Download", command=self._start,
                                         font=("Segoe UI Semibold", 11), bg=ACCENT, fg="white",
                                         activebackground="#0F574A", activeforeground="white",
                                         relief="flat", cursor="hand2", padx=28, pady=11)
        self.download_button.pack(side="left")
        self.cancel_button = tk.Button(action_row, text="Cancel", command=self._cancel, font=("Segoe UI", 10),
                                       fg=MUTED, bg=CARD, activebackground=CARD, relief="flat", cursor="hand2",
                                       padx=14, pady=11, state="disabled")
        self.cancel_button.pack(side="left", padx=(9, 0))
        tk.Button(action_row, text="Open folder", command=self._open_folder, font=("Segoe UI", 9),
                  fg=ACCENT, bg=CARD, activebackground=CARD, relief="flat", cursor="hand2").pack(side="right")

        self.progress = ttk.Progressbar(inner, mode="determinate", maximum=100)
        self.progress.pack(fill="x", pady=(22, 10))
        self._label(inner, "STATUS")
        tk.Label(inner, textvariable=self.status, font=("Segoe UI", 10), fg=TEXT, bg=CARD,
                 anchor="w", justify="left", wraplength=555).pack(fill="x", pady=(5, 0))
        tk.Label(inner, textvariable=self.detail, font=("Segoe UI", 9), fg=MUTED, bg=CARD,
                 anchor="w", justify="left", wraplength=555).pack(fill="x", pady=(2, 0))
        self._label(inner, "ACTIVITY")
        self.log = tk.Text(inner, height=5, bg="#F7F9FA", fg=MUTED, font=("Consolas", 9),
                           relief="flat", wrap="word", padx=10, pady=8, state="disabled")
        self.log.pack(fill="both", expand=True, pady=(7, 0))

    @staticmethod
    def _label(parent: tk.Widget, value: str) -> None:
        tk.Label(parent, text=value, font=("Segoe UI Semibold", 8), fg=MUTED, bg=CARD).pack(anchor="w")

    def _browse(self) -> None:
        chosen = filedialog.askdirectory(initialdir=self.folder.get() or str(Path.home()))
        if chosen:
            self.folder.set(chosen)

    def _open_folder(self) -> None:
        folder = Path(self.folder.get()).expanduser()
        if folder.is_dir():
            if os.name == "nt":
                os.startfile(folder)  # type: ignore[attr-defined]
            else:
                subprocess.Popen(["xdg-open", str(folder)])
        else:
            self.status.set("Choose an existing folder first.")

    def _start(self) -> None:
        url = self.url.get().strip()
        if not valid_youtube_url(url):
            self.status.set("Enter a valid YouTube video or saved live URL.")
            return
        folder = Path(self.folder.get()).expanduser()
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            self.status.set(f"Cannot create the download folder: {exc}")
            return
        yt_dlp, ffmpeg = find_tool("yt-dlp"), find_tool("ffmpeg")
        if not yt_dlp or not ffmpeg:
            missing = ", ".join(name for name, path in (("yt-dlp", yt_dlp), ("ffmpeg", ffmpeg)) if not path)
            self.status.set(f"Missing tool: {missing}. Install it and restart the app.")
            return
        self.running = True
        self.progress["value"] = 0
        self.status.set("Connecting to YouTube…")
        self.detail.set("")
        aria2c = find_tool("aria2c") if self.use_fast.get() else None
        self._log("Starting download" + (" with 8 connections…" if aria2c else "…"))
        if self.use_fast.get() and not aria2c:
            self._log("aria2c is unavailable; using the standard connection.")
        self.download_button.configure(state="disabled")
        self.cancel_button.configure(state="normal")
        self.url_entry.configure(state="disabled")
        self.quality_menu.configure(state="disabled")
        self.fast_checkbox.configure(state="disabled")
        threading.Thread(target=self._download, args=(url, folder, self.quality.get(), yt_dlp, ffmpeg, aria2c), daemon=True).start()

    def _download(self, url: str, folder: Path, quality: str, yt_dlp: str, ffmpeg: str,
                  aria2c: str | None) -> None:
        command = build_command(url, folder, quality, yt_dlp, ffmpeg, aria2c)
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        env = os.environ.copy()
        if aria2c:
            env["PATH"] = str(Path(aria2c).parent) + os.pathsep + env.get("PATH", "")
            for key in ("ALL_PROXY", "all_proxy"):
                if env.get(key, "").lower().startswith("socks"):
                    env.pop(key, None)
        recent: list[str] = []
        try:
            self.process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                            text=True, encoding="utf-8", errors="replace", bufsize=1,
                                            creationflags=flags, env=env)
            assert self.process.stdout is not None
            for raw in self.process.stdout:
                line = raw.strip()
                if not line:
                    continue
                recent.append(line)
                recent = recent[-6:]
                aria_progress = re.search(r"\[#\w+\s+(\S+)/(\S+)\((\d+)%\)\s+CN:\d+\s+DL:(\S+)(?:\s+ETA:(\S+))?\]", line)
                if aria_progress:
                    downloaded, total, percent, speed, eta = aria_progress.groups()
                    self.events.put(("progress", (float(percent), speed + "/s", eta or "", downloaded, total)))
                elif "PROGRESS:" in line:
                    fields = line.split("PROGRESS:", 1)[1].split("|", 2)
                    match = re.search(r"(\d+(?:\.\d+)?)%", fields[0])
                    if match:
                        speed = fields[1].strip() if len(fields) > 1 else ""
                        extras = fields[2].split("|") if len(fields) > 2 else []
                        eta, downloaded, total = (extras + ["", "", ""])[:3]
                        self.events.put(("progress", (float(match.group(1)), speed, eta.strip(), downloaded.strip(), total.strip())))
                elif "[Merger]" in line or "[Fixup" in line:
                    self.events.put(("log", line))
                    self.events.put(("status", "Finishing the video file…"))
                elif line.startswith("[download] Destination:"):
                    self.events.put(("log", line))
                    self.events.put(("status", "Downloading…"))
                elif line.startswith("[youtube]"):
                    self.events.put(("log", line))
                    self.events.put(("status", "Reading video information…"))
                elif line.startswith("FILE:"):
                    self.events.put(("file", line.removeprefix("FILE:")))
                elif not line.startswith("[#"):
                    self.events.put(("log", line))
            code = self.process.wait()
            self.events.put(("done", (code, recent)))
        except OSError as exc:
            self.events.put(("done", (-1, [str(exc)])))
        finally:
            self.process = None

    def _cancel(self) -> None:
        process = self.process
        if process and process.poll() is None:
            if os.name == "nt":
                subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
            else:
                process.terminate()
            self.status.set("Stopping download…")

    def _drain(self) -> None:
        try:
            while True:
                kind, payload = self.events.get_nowait()
                if kind == "log":
                    self._log(str(payload))
                elif kind == "progress":
                    percent, speed, eta, downloaded, total = payload
                    self.progress["value"] = percent
                    self.status.set(f"Downloading… {percent:.2f}%")
                    amount = f"{downloaded} / {total}" if total not in {"", "NA"} else downloaded
                    self.detail.set("  •  ".join(part for part in (amount, speed, f"ETA {eta}" if eta not in {"", "NA"} else "") if part and part != "NA"))
                elif kind == "status":
                    self.status.set(str(payload))
                elif kind == "file":
                    self._log(f"Saved: {payload}")
                elif kind == "done":
                    code, lines = payload
                    self.running = False
                    self.download_button.configure(state="normal")
                    self.cancel_button.configure(state="disabled")
                    self.url_entry.configure(state="normal")
                    self.quality_menu.configure(state="readonly")
                    self.fast_checkbox.configure(state="normal")
                    if code == 0:
                        self.progress["value"] = 100
                        self.status.set("Download complete. Your file is in the selected folder.")
                        self.detail.set("")
                    elif self.status.get() == "Stopping download…":
                        self.status.set("Download stopped. You can resume by downloading the same link.")
                        self.detail.set("")
                    else:
                        error = next((line for line in reversed(lines) if "ERROR:" in line), lines[-1] if lines else "Unknown error")
                        self.status.set("Download failed.")
                        self.detail.set(error[:220])
        except queue.Empty:
            pass
        self.after(100, self._drain)

    def _log(self, line: str) -> None:
        if line.startswith("PROGRESS:"):
            return
        self.log.configure(state="normal")
        self.log.insert("end", line + "\n")
        if int(self.log.index("end-1c").split(".")[0]) > 100:
            self.log.delete("1.0", "21.0")
        self.log.see("end")
        self.log.configure(state="disabled")


if __name__ == "__main__":
    Downloader().mainloop()
