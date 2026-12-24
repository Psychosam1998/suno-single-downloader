# SoundDrop Web App

This folder contains the public-facing SoundDrop website and its tiny HTTP service.

It uses the repository-level `suno_single_dl.py` directly for public Suno link resolution, clip metadata, anonymous rights/decryption, audio download, and optional MP3 conversion. No Suno account credentials, cookies, or session tokens are collected.

## Local run

From repository root:

```bash
python -m pip install -r requirements.txt
python webapp/app.py
```

Open `http://127.0.0.1:8765`.

## Public deploy

Use the root `render.yaml` as a Render Blueprint. A public host sets `PORT`, and the server binds to `0.0.0.0`. The site supports public /s/ and /song/ links. M4A is supported without FFmpeg; MP3 needs FFmpeg on the server.

Use only tracks you created or are authorized to download. A public link does not grant redistribution or commercial rights. Suno's undocumented endpoints may change.
