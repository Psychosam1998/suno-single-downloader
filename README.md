# Suno Downloader (Playlist & Single Song)

Download **public Suno playlists** and **single Suno songs** directly to your computer as `.mp3` or `.m4a` — **no login, no cookies, no session token, and no browser required.**

> Modified fork based on [`zarigata/sudodownloader`](https://github.com/zarigata/sudodownloader) (MIT License).
> The original repo only supported playlists — this version adds **`suno_single_dl.py`** to download individual songs from `/s/`, `/song/`, or bare clip UUID links.

---

## Features

- **Single songs & playlists** — two standalone scripts, no account needed
- **All public song link formats** — supports `https://suno.com/s/...`, `https://suno.com/song/<uuid>`, and bare clip UUIDs
- **Batch downloading** — paste one or multiple links in interactive mode or pass them via CLI
- **Real audio files** — downloads Suno's progressive `.m4a` stream, decrypts locally via `/api/mango/rights`, and converts to `.mp3` by default (needs [FFmpeg](https://ffmpeg.org))
- **Resume & duplicate handling** — skips tracks already on disk (unless `--overwrite`), converts existing `.m4a` files to `.mp3`, and cleans up `.part` files on errors
- **Polite by design** — sequential downloads, randomized pauses between tracks, and immediate stop on HTTP `403`/`429`

---

## Project Files

| File | Purpose |
|---|---|
| `suno_single_dl.py` | Download one or more **single public Suno songs** (standalone) |
| `suno_dl.py` | Download all tracks from **public Suno playlists** |
| `Start Suno Downloader.bat` | Double-click Windows launcher for playlists |
| `Start Suno Downloader.command` | Double-click macOS launcher for playlists |
| `start-linux.sh` | Linux launcher for playlists |
| `requirements.txt` | Python dependencies (`requests`, `rich`, `cryptography`) |

---

## Setup

### 1. Requirements
- **Python 3.9+**
- **FFmpeg** *(optional, recommended)* — required for automatic `.mp3` conversion. Without FFmpeg, files are saved as the original `.m4a`.

### 2. Install Python packages
```bash
pip install -r requirements.txt
```

---

## How to Use

### Single Song Downloader (`suno_single_dl.py`)

Saves downloaded tracks to `suno_downloads/Singles/<Song Title>.mp3` by default.

**Interactive mode (paste one or more links):**
```bash
python suno_single_dl.py
```
Paste your link(s) (`https://suno.com/s/...` or `https://suno.com/song/...`), press **Enter**, then press **Enter** on an empty line to start.

**Direct CLI mode:**
```bash
# Download a single song as MP3 (default)
python suno_single_dl.py "https://suno.com/s/F12yREjoNd3jQjYv"

# Download multiple songs at once
python suno_single_dl.py "https://suno.com/s/ID1" "https://suno.com/song/<uuid>"

# Keep original .m4a without converting to .mp3
python suno_single_dl.py "https://suno.com/s/F12yREjoNd3jQjYv" --no-mp3

# Save to a custom folder
python suno_single_dl.py "https://suno.com/s/F12yREjoNd3jQjYv" --out "D:\Music"

# Force re-download if the file already exists
python suno_single_dl.py "https://suno.com/s/F12yREjoNd3jQjYv" --overwrite
```

### Playlist Downloader (`suno_dl.py`)

Saves downloaded tracks to `suno_downloads/<Playlist Name>/01 - <Song Title>.mp3` by default.

**Windows / macOS / Linux launchers:**
- **Windows:** Double-click `Start Suno Downloader.bat`
- **macOS:** Double-click `Start Suno Downloader.command` (first time: right-click → Open → Open)
- **Linux:** `./start-linux.sh "https://suno.com/playlist/<playlist-id>"`

**Python CLI:**
```bash
# Interactive mode
python suno_dl.py

# Direct CLI mode
python suno_dl.py "https://suno.com/playlist/<playlist-id>"

# Keep original .m4a files
python suno_dl.py "https://suno.com/playlist/<playlist-id>" --no-mp3
```

---

## Command-Line Options

Both `suno_single_dl.py` and `suno_dl.py` support:

| Option | Description |
|---|---|
| `urls…` | One or more public Suno links or bare UUIDs |
| `--out DIR` | Custom output directory |
| `--delay SEC` | Base pause between downloads in seconds (randomized 1–2×; default `2`) |
| `--overwrite` | Re-download tracks that already exist on disk |
| `--proxy URL` | Route traffic through a proxy/VPN (e.g. `socks5://127.0.0.1:1080`) |
| `--mp3` / `--no-mp3` | Convert downloads to `.mp3` (**on by default**; `--no-mp3` keeps `.m4a`) |
| `--version` | Show version and exit |

---

## How It Works

1. **Resolve link:**
   - For playlists (`suno_dl.py`): calls `GET studio-api.prod.suno.com/api/playlist/<id>`.
   - For single songs (`suno_single_dl.py`): resolves `/s/<short-id>` redirects to a clip UUID and calls `GET studio-api.prod.suno.com/api/clip/<id>`.
2. **Download & decrypt:** Streams the progressive `.m4a` file, requests the public per-clip decryption keys from `POST /api/mango/rights`, and decrypts locally using AES-GCM + AES-CTR.
3. **Verify & convert:** Checks the audio file header, optionally converts to `.mp3` via FFmpeg, and saves to disk.

No credentials, cookies, or login sessions are used.

---

## Credits & License

- Original playlist downloader: [`zarigata/sudodownloader`](https://github.com/zarigata/sudodownloader) by **zarigata**
- Single-song downloader (`suno_single_dl.py`) and updated documentation: modified for this repository
- Licensed under the [MIT License](LICENSE). Use only for public tracks you own or are authorized to download.


---

## SoundDrop Web App

The repository now includes a browser-based single-song downloader in `webapp/`, using the same public-link downloader logic as `suno_single_dl.py`.

### Run locally

Install the existing requirements once, then run:

```bash
python -m pip install -r requirements.txt
python webapp/app.py
```

Open `http://127.0.0.1:8765`.

### Deploy as a public website

The root `render.yaml` is a Render Blueprint. Connect this repository to Render and create a Blueprint deployment. Render runs `webapp/app.py` and serves the UI and API from one URL. GitHub Pages alone cannot run the Python download backend.

- The website accepts public Suno `/s/` and `/song/` links.
- No Suno password, cookies, or session token are requested.
- M4A is available without FFmpeg; MP3 requires FFmpeg on the host.
- The free Render service may sleep when idle.
- Basic per-IP throttling is included; this is intended for personal/small-scale use, not high-traffic public service.

The SoundDrop UI is in `webapp/templates/` and `webapp/static/`. See [webapp/README.md](webapp/README.md) for details.
