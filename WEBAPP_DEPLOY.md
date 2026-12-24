# SoundDrop public web app

The SoundDrop website is in `webapp/`. It runs the Python downloader backend and the music-poster web UI from one Render web service.

## Deploy

1. Connect this GitHub repository to Render.
2. Choose **New → Blueprint** and select this repository.
3. Render reads `render.yaml`, installs the existing root `requirements.txt`, fetches the pinned helper into `webapp/suno_dl.py`, and starts `webapp/app.py`.
4. Use the `onrender.com` address displayed by Render.

GitHub Pages cannot run this Python backend; Render hosts the dynamic web service.

## Local run

On Windows, run `webapp/Start_SoundDrop_Website.bat`. It fetches the pinned helper when missing and opens `http://127.0.0.1:8765`.

## Notes

- No Suno password, cookies, or session token are requested.
- Supports public `/s/`, `/song/`, and `/hook/` URLs.
- M4A works without FFmpeg. MP3 needs FFmpeg on the host.
- Render's free service may sleep when idle.
- Rate limits and temporary-file cleanup are enabled. This is a personal-use project, not hardened for large public traffic.
- Use only tracks you created or are authorized to download. Public availability does not itself grant redistribution rights.
- The helper is fetched from zarigata/sudodownloader at pinned MIT-licensed commit `6c12e8d51b198e79014429c912441ad82fb90681`; see `webapp/THIRD_PARTY_NOTICES.md`.
