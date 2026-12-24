#!/usr/bin/env python3
"""SoundDrop public web app; delegates all Suno work to this repo's suno_single_dl.py."""
from __future__ import annotations
import argparse, io, json, mimetypes, os, re, sys, tempfile, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, urlparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import suno_single_dl as downloader

APP = Path(__file__).resolve().parent
PORT = int(os.environ.get("PORT", "8765"))
HOST = "0.0.0.0" if os.environ.get("PORT") or os.environ.get("SOUNDDROP_PUBLIC") == "true" else "127.0.0.1"
WINDOW = 600
LIMITS = {"/api/analyze": 20, "/api/download": 5}
hits: dict[tuple[str, str], list[float]] = {}
hits_lock = threading.Lock()
download_lock = threading.Lock()
UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)
AUDIO_EXT = {".mp3", ".m4a", ".wav", ".ogg", ".opus", ".mp4"}

class ClientError(Exception): pass

def json_bytes(value):
    return json.dumps(value, ensure_ascii=False).encode("utf-8")

def get_clip_from_link(link: str):
    if len(link) > 2048:
        raise ClientError("Link is too long.")
    try:
        target = downloader.extract_song_target(link)
    except ValueError as exc:
        raise ClientError("Paste a public Suno /s/ or /song/ link.") from exc
    session = downloader.make_session("")
    try:
        clip_id = downloader.resolve_clip_id(session, target)
        clip = downloader.fetch_clip(session, clip_id)
    except downloader.BlockedError as exc:
        raise ClientError(f"Suno refused the request: {exc}") from exc
    except downloader.SongNotFoundError as exc:
        raise ClientError("Song not found. Make sure the Suno link is public.") from exc
    return session, clip_id, clip

def track_info(clip):
    meta = clip.get("metadata") if isinstance(clip.get("metadata"), dict) else {}
    url, ext = downloader.pick_media(clip)
    if not url:
        raise ClientError("This public song has no downloadable audio source.")
    duration = downloader.human_duration(meta.get("duration"))
    image = clip.get("image_large_url") or clip.get("image_url") or ""
    image = image if isinstance(image, str) and image.startswith("https://") else ""
    return {
        "id": str(clip.get("id") or ""),
        "title": str(clip.get("title") or "Untitled Suno track"),
        "artist": str(clip.get("display_name") or clip.get("handle") or "Suno creator"),
        "duration": duration if duration != "?" else "",
        "cover": image,
        "source_format": ext or ".m4a",
        "mp3_available": bool(downloader.find_ffmpeg()),
    }

class Handler(BaseHTTPRequestHandler):
    server_version = "SoundDrop/1.0"

    def log_message(self, fmt, *args):
        print("SoundDrop:", fmt % args)

    def send_bytes(self, status, body, content_type, headers=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def send_json(self, status, value):
        self.send_bytes(status, json_bytes(value), "application/json; charset=utf-8")

    def read_json(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            raise ClientError("Invalid request.")
        if length < 1 or length > 8192:
            raise ClientError("Invalid request size.")
        try:
            data = json.loads(self.rfile.read(length))
        except (ValueError, UnicodeDecodeError) as exc:
            raise ClientError("Invalid JSON request.") from exc
        if not isinstance(data, dict):
            raise ClientError("Invalid request.")
        return data

    def client_ip(self):
        return self.headers.get("X-Forwarded-For", "").split(",", 1)[0].strip() or self.client_address[0]

    def limited(self, route):
        max_hits = LIMITS.get(route)
        if not max_hits:
            return False
        now = time.time()
        key = (self.client_ip(), route)
        with hits_lock:
            recent = [t for t in hits.get(key, []) if now - t < WINDOW]
            if len(recent) >= max_hits:
                hits[key] = recent
                return True
            recent.append(now)
            hits[key] = recent
        return False

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/api/health":
            self.send_json(200, {"ok": True, "ffmpeg": bool(downloader.find_ffmpeg())})
            return
        assets = {
            "/": (APP / "templates" / "index.html", "text/html; charset=utf-8"),
            "/static/styles.css": (APP / "static" / "styles.css", "text/css; charset=utf-8"),
            "/static/app.js": (APP / "static" / "app.js", "application/javascript; charset=utf-8"),
        }
        item = assets.get(path)
        if not item:
            self.send_json(404, {"error": "Not found."})
            return
        try:
            self.send_bytes(200, item[0].read_bytes(), item[1])
        except OSError:
            self.send_json(500, {"error": "Website file is missing."})

    def do_POST(self):
        route = urlparse(self.path).path
        if route not in ("/api/analyze", "/api/download"):
            self.send_json(404, {"error": "Not found."})
            return
        if self.limited(route):
            self.send_json(429, {"error": "Too many requests. Wait a few minutes and try again."})
            return
        try:
            data = self.read_json()
            if route == "/api/analyze":
                self.analyze(data)
            else:
                self.download(data)
        except ClientError as exc:
            self.send_json(400, {"error": str(exc)})
        except downloader.BlockedError as exc:
            self.send_json(429, {"error": str(exc)})
        except Exception as exc:
            print("SoundDrop request error:", type(exc).__name__, str(exc)[:240])
            self.send_json(502, {"error": "Could not complete the Suno request. The public endpoint may be unavailable."})

    def analyze(self, data):
        link = str(data.get("url") or "").strip()
        _session, clip_id, clip = get_clip_from_link(link)
        info = track_info(clip)
        info["id"] = clip_id
        self.send_json(200, {"track": info})

    def download(self, data):
        clip_id = str(data.get("id") or "").lower()
        fmt = str(data.get("format") or "m4a").lower()
        if not UUID_RE.fullmatch(clip_id):
            raise ClientError("Analyze a track first.")
        if fmt not in ("mp3", "m4a"):
            raise ClientError("Choose MP3 or M4A.")
        if fmt == "mp3" and not downloader.find_ffmpeg():
            raise ClientError("MP3 conversion is unavailable on this host. Choose M4A.")
        if not download_lock.acquire(blocking=False):
            self.send_json(429, {"error": "Another download is in progress. Try again shortly."})
            return
        try:
            # Reuse the standalone, tokenless single-song downloader in this repo.
            with tempfile.TemporaryDirectory(prefix="sounddrop-") as folder:
                args = argparse.Namespace(
                    out=folder, mp3=(fmt == "mp3"), proxy="", delay=0.0, overwrite=True
                )
                console = downloader.Console(file=io.StringIO(), no_color=True)
                exit_code = downloader.process_songs([("id", clip_id)], args, console)
                files = sorted(
                    (p for p in Path(folder).iterdir() if p.is_file() and p.suffix.lower() in AUDIO_EXT),
                    key=lambda p: p.stat().st_mtime,
                    reverse=True,
                )
                if exit_code != 0 or not files:
                    detail = console.file.getvalue().strip()[-400:]
                    raise ClientError(detail or "Suno could not provide this track for download.")
                path = files[0]
                name = quote(path.name)
                mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
                self.send_response(200)
                self.send_header("Content-Type", mime)
                self.send_header("Content-Length", str(path.stat().st_size))
                self.send_header("Content-Disposition", f"attachment; filename*=UTF-8''{name}")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                with path.open("rb") as audio:
                    while True:
                        chunk = audio.read(128 * 1024)
                        if not chunk:
                            break
                        self.wfile.write(chunk)
        finally:
            download_lock.release()

def main():
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    server.daemon_threads = True
    print(f"SoundDrop listening on {HOST}:{PORT}")
    server.serve_forever()

if __name__ == "__main__":
    main()
