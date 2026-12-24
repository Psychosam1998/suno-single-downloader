# SoundDrop public web app

The SoundDrop website is in `webapp/`. It runs the Python downloader backend and the music-poster web UI from one Render web service.

## Repository

The app has been added to the existing public repository:
https://github.com/Psychosam1998/suno-single-downloader

## Deploy to Render

1. In Render, create a new **Blueprint** connected to this repository.
2. Render reads the root `render.yaml`.
3. The build installs the root `requirements.txt`; the start command runs `python webapp/app.py`.
4. Use the `onrender.com` address displayed on the Render service dashboard.

GitHub Pages cannot run this Python backend; Render hosts the dynamic web service. A working public downloader URL is available only after the Render service is deployed.

## Run locally

On Windows, double-click `webapp/Start_SoundDrop_Website.bat`. Or from the repository root:

```bash
python -m pip install -r requirements.txt
python webapp/app.py
```

Open `http://127.0.0.1:8765`.

## Notes

- No Suno password, cookies, or session token are requested.
- Supports public `/s/` and `/song/` URLs.
- M4A works without FFmpeg. MP3 needs FFmpeg on the host.
- Render's free service may sleep when idle.
- Rate limits and temporary-file cleanup are enabled. This is intended for small-scale personal use, not hardened for large public traffic.
- Use only tracks you created or are authorized to download. Public availability does not itself grant redistribution rights.
- The downloader engine is the existing repository-level `suno_single_dl.py`; no second copy is downloaded.
