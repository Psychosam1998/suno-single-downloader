#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
☩ Suno Single Song Downloader ☩
Based on suno_dl.py by zarigata · https://zarigata.com

Download individual public Suno songs to your computer —
no account, no login, no download quota.

Works with any *public* single-song link, e.g.:
    https://suno.com/s/<short-id>
    https://suno.com/song/<clip-uuid>
    <clip-uuid>

Usage
-----
Interactive (just run it, then paste links):
    python3 suno_single_dl.py

Command line:
    python3 suno_single_dl.py <song-url> [more urls...] [options]
"""

from __future__ import annotations

import argparse
import os
import random
import re
import shutil
import subprocess
import sys
import time
import unicodedata
import warnings
from pathlib import Path
from urllib.parse import urlparse

warnings.filterwarnings("ignore", message=".*urllib3 v2 only supports OpenSSL.*")

try:
    import requests
except ImportError:  # pragma: no cover
    print("Missing dependency: requests")
    print("Install it with:  pip install requests rich cryptography")
    sys.exit(3)

try:
    import base64
    import hashlib

    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
except ImportError:  # pragma: no cover
    print("Missing dependency: cryptography")
    print("Install it with:  pip install requests rich cryptography")
    sys.exit(3)

try:
    from rich.console import Console
    from rich.panel import Panel
    from rich.progress import (
        BarColumn,
        DownloadColumn,
        Progress,
        SpinnerColumn,
        TextColumn,
        TimeRemainingColumn,
        TransferSpeedColumn,
    )
    from rich.table import Table
    from rich.text import Text
except ImportError:  # pragma: no cover
    print("Missing dependency: rich")
    print("Install it with:  pip install requests rich cryptography")
    sys.exit(3)


__version__ = "1.2.0-single"

API_CLIP = "https://studio-api.prod.suno.com/api/clip/{cid}"
API_RIGHTS = "https://studio-api.prod.suno.com/api/mango/rights"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "en-US,en;q=0.9",
    "Origin": "https://suno.com",
}

CHUNK_SIZE = 64 * 1024
CONNECT_TIMEOUT, READ_TIMEOUT = 15, 60
MAX_RETRIES = 3
RETRY_DELAYS = (5, 15, 30)  # seconds, growing back-off

EXT_BY_TYPE = {
    "m4a-opus": ".m4a",
    "m4a": ".m4a",
    "mp3": ".mp3",
    "audio/mpeg": ".mp3",
    "wav": ".wav",
    "mp4": ".mp4",
}

UUID_RE = re.compile(
    r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"
)


class BlockedError(Exception):
    """Suno refused a request (403/429) — stop everything for safety."""


class SongNotFoundError(Exception):
    """Song link is wrong or the song is not public."""


# --------------------------------------------------------------------------- #
#  Helpers
# --------------------------------------------------------------------------- #

def extract_song_target(text: str) -> tuple[str, str]:
    """Parse a Suno song link or UUID into ('id', uuid) or ('short', url)."""
    raw = text.strip()
    if not raw:
        raise ValueError("empty link")

    if UUID_RE.fullmatch(raw):
        return ("id", raw.lower())

    m = re.search(r"suno\.com/song/([0-9a-fA-F-]{36})", raw, flags=re.IGNORECASE)
    if m and UUID_RE.fullmatch(m.group(1)):
        return ("id", m.group(1).lower())

    candidate = raw if "://" in raw else f"https://{raw}"
    parsed = urlparse(candidate)
    if parsed.netloc.lower() in ("suno.com", "www.suno.com"):
        m_short = re.match(r"^/s/([A-Za-z0-9_-]+)/?$", parsed.path)
        if m_short:
            return ("short", f"https://suno.com/s/{m_short.group(1)}")

    raise ValueError("not a Suno song link")


def sanitize_filename(name: str) -> str:
    """Make a string safe to use as a filename on macOS/Windows/Linux."""
    name = unicodedata.normalize("NFC", str(name or ""))
    name = re.sub(r'[\\/:*?"<>|\r\n\t]+', " ", name)
    name = re.sub(r"\s+", " ", name).strip(" .")
    return name[:120] or "untitled"


def human_duration(seconds) -> str:
    try:
        seconds = int(seconds)
    except (TypeError, ValueError):
        return "?"
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h:d}:{m:02d}:{s:02d}" if h else f"{m:d}:{s:02d}"


def human_size(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.1f} {unit}" if unit != "B" else f"{n} B"
        n /= 1024.0
    return f"{n:.1f} GB"


def find_ffmpeg() -> str:
    return shutil.which("ffmpeg") or ""


# --------------------------------------------------------------------------- #
#  Suno API + downloads
# --------------------------------------------------------------------------- #

def make_session(proxy: str) -> requests.Session:
    s = requests.Session()
    s.headers.update(HEADERS)
    if proxy:
        s.proxies.update({"http": proxy, "https": proxy})
    return s


def _get_json(session: requests.Session, url: str, referer: str) -> dict:
    headers = {"Referer": referer}
    last_err = None
    for attempt in range(MAX_RETRIES):
        try:
            r = session.get(url, headers=headers, timeout=(CONNECT_TIMEOUT, READ_TIMEOUT))
            if r.status_code in (403, 429):
                raise BlockedError(f"HTTP {r.status_code} while contacting Suno")
            if r.status_code == 404:
                raise SongNotFoundError(url)
            r.raise_for_status()
            return r.json()
        except (BlockedError, SongNotFoundError):
            raise
        except (requests.RequestException, ValueError) as e:
            last_err = e
            if attempt < MAX_RETRIES - 1:
                time.sleep(RETRY_DELAYS[attempt])
    raise RuntimeError(f"request failed after {MAX_RETRIES} tries: {last_err}")


def resolve_clip_id(session: requests.Session, target: tuple[str, str]) -> str:
    """Resolve a ('id', uuid) or ('short', url) target into a clip UUID."""
    kind, value = target
    if kind == "id":
        return value

    last_err = None
    for attempt in range(MAX_RETRIES):
        try:
            r = session.get(
                value,
                allow_redirects=True,
                timeout=(CONNECT_TIMEOUT, READ_TIMEOUT),
                headers={"Accept": "text/html,application/xhtml+xml,*/*;q=0.8"},
            )
            if r.status_code in (403, 429):
                raise BlockedError(f"HTTP {r.status_code} while resolving share link")
            if r.status_code == 404:
                raise SongNotFoundError(value)
            r.raise_for_status()

            m = re.search(r"/song/([0-9a-fA-F-]{36})", r.url, flags=re.IGNORECASE)
            if m and UUID_RE.fullmatch(m.group(1)):
                return m.group(1).lower()

            m_html = re.search(
                r"suno\.com/song/([0-9a-fA-F-]{36})", r.text, flags=re.IGNORECASE
            )
            if m_html and UUID_RE.fullmatch(m_html.group(1)):
                return m_html.group(1).lower()

            raise SongNotFoundError(value)
        except (BlockedError, SongNotFoundError):
            raise
        except requests.RequestException as e:
            last_err = e
            if attempt < MAX_RETRIES - 1:
                time.sleep(RETRY_DELAYS[attempt])
    raise RuntimeError(f"could not resolve share link after {MAX_RETRIES} tries: {last_err}")


def fetch_clip(session: requests.Session, clip_id: str) -> dict:
    """Fetch public metadata for a single clip."""
    referer = f"https://suno.com/song/{clip_id}"
    data = _get_json(session, API_CLIP.format(cid=clip_id), referer)
    if not isinstance(data, dict) or not data.get("id"):
        raise SongNotFoundError(clip_id)
    return data


def pick_media(clip: dict):
    """Return (url, extension) for the best progressive audio of a clip."""
    for m in clip.get("media_urls") or []:
        url = m.get("url")
        if not url:
            continue
        ctype = (m.get("content_type") or "").lower()
        delivery = (m.get("delivery") or "").lower()
        if delivery and delivery != "progressive":
            continue
        if ctype.startswith("video") or ctype == "mp4":
            continue  # video track — audio is what we want
        ext = EXT_BY_TYPE.get(ctype)
        if ext is None:
            ext = Path(url.split("?")[0]).suffix or ".m4a"
        return url, ext
    return None, None


# --------------------------------------------------------------------------- #
#  Content decryption ("Mango" scheme used by suno.com's own web player)
#  1. POST /api/mango/rights  →  {key, iv, glt}   (anonymous, per clip)
#  2. user key  = SHA-256(glt)
#  3. key/iv arrive AES-GCM-wrapped: nonce=bytes[0:12], tag=bytes[-16:],
#     additional data = the clip id string
#  4. the audio file itself is AES-CTR-128 with the unwrapped key/counter
# --------------------------------------------------------------------------- #

def fetch_rights(session: requests.Session, clip_id: str) -> dict:
    """Ask Suno's rights server for this clip's wrapped key + guest token."""
    body = {"content_params": {"content_id": clip_id, "content_type": "clip"}}
    last_err = None
    for attempt in range(MAX_RETRIES):
        try:
            r = session.post(API_RIGHTS, json=body,
                             timeout=(CONNECT_TIMEOUT, READ_TIMEOUT))
            if r.status_code in (403, 429):
                raise BlockedError(f"HTTP {r.status_code} from the rights server")
            r.raise_for_status()
            data = r.json()
            if not (data.get("key") and data.get("iv") and data.get("glt")):
                raise RuntimeError("rights response incomplete")
            return data
        except BlockedError:
            raise
        except (requests.RequestException, ValueError) as e:
            last_err = e
            if attempt < MAX_RETRIES - 1:
                time.sleep(RETRY_DELAYS[attempt])
    raise RuntimeError(f"rights request failed after {MAX_RETRIES} tries: {last_err}")


def _unwrap(wrapped_b64: str, clip_id: str, user_key: bytes) -> bytes:
    w = base64.b64decode(wrapped_b64)
    nonce, ct, tag = w[:12], w[12:-16], w[-16:]
    dec = Cipher(algorithms.AES(user_key), modes.GCM(nonce, tag)).decryptor()
    dec.authenticate_additional_data(clip_id.encode())
    return dec.update(ct) + dec.finalize()


def decrypt_bytes(data: bytes, clip_id: str, rights: dict) -> bytes:
    """Decrypt one downloaded (encrypted) audio file to playable bytes."""
    user_key = hashlib.sha256(rights["glt"].encode()).digest()
    key = _unwrap(rights["key"], clip_id, user_key)
    counter = _unwrap(rights["iv"], clip_id, user_key)
    dec = Cipher(algorithms.AES(key), modes.CTR(counter)).decryptor()
    return dec.update(data) + dec.finalize()


def is_playable_audio(path: Path) -> bool:
    """Cheap check: does the file start with a real MP4/WebM header?"""
    try:
        with open(path, "rb") as fh:
            head = fh.read(12)
    except OSError:
        return False
    if head[4:8] == b"ftyp":
        return True  # mp4 / m4a
    return head[:4] == bytes([0x1A, 0x45, 0xDF, 0xA3])  # webm


def download_file(session: requests.Session, url: str, dest: Path,
                  referer: str, progress: Progress, task_id) -> Path:
    """Stream one file to disk with retries; returns the final path."""
    tmp = dest.with_suffix(dest.suffix + ".part")
    headers = {"Referer": referer}
    last_err = None
    for attempt in range(MAX_RETRIES):
        try:
            with session.get(url, headers=headers, stream=True,
                             timeout=(CONNECT_TIMEOUT, READ_TIMEOUT)) as r:
                if r.status_code in (403, 429):
                    raise BlockedError(f"HTTP {r.status_code} from Suno's file server")
                r.raise_for_status()
                total = int(r.headers.get("Content-Length") or 0) or None
                progress.update(task_id, total=total, completed=0)
                done = 0
                with open(tmp, "wb") as fh:
                    for chunk in r.iter_content(chunk_size=CHUNK_SIZE):
                        if chunk:
                            fh.write(chunk)
                            done += len(chunk)
                            progress.update(task_id, completed=done)
            tmp.replace(dest)
            return dest
        except BlockedError:
            tmp.unlink(missing_ok=True)
            raise
        except requests.RequestException as e:
            last_err = e
            tmp.unlink(missing_ok=True)
            if attempt < MAX_RETRIES - 1:
                time.sleep(RETRY_DELAYS[attempt])
    raise RuntimeError(f"download failed after {MAX_RETRIES} tries: {last_err}")


def transcode_mp3(src: Path) -> Path:
    """Convert a downloaded file to .mp3 in place (requires ffmpeg)."""
    dst = src.with_suffix(".mp3")
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(src),
           "-codec:a", "libmp3lame", "-q:a", "2", str(dst)]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if proc.returncode != 0 or not dst.exists():
        raise RuntimeError(proc.stderr.decode(errors="replace").strip()[:200])
    src.unlink(missing_ok=True)
    return dst


def convert_if_wanted(dest: Path, want_mp3: bool, title: str,
                      console: Console) -> tuple:
    """Turn a finished audio file into .mp3 if asked; returns (path, converted)."""
    if not want_mp3:
        return dest, False
    try:
        return transcode_mp3(dest), True
    except RuntimeError as e:
        console.print(f"\n[yellow]mp3 conversion failed for '{title}': {e}[/]")
        return dest, False


# --------------------------------------------------------------------------- #
#  UI
# --------------------------------------------------------------------------- #

def banner(console: Console) -> None:
    console.print(Panel.fit(
        f"[bold]☩ Suno Single Song Downloader ☩[/]  v{__version__}\n"
        "[dim]Download public Suno single songs — "
        "no account, no quota.[/]\n"
        "[bright_black]based on suno_dl.py by zarigata · supports /s/ and /song/ links[/]",
        border_style="bright_magenta"))


def ask_targets(console: Console) -> list[tuple[str, str]]:
    """Interactive, paste-friendly single-song URL entry."""
    console.print(
        "Paste one or more [bold cyan]public song links[/] "
        "(e.g. [dim]https://suno.com/s/…[/] or [dim]https://suno.com/song/…[/]).\n"
        "Press [bold]Enter on an empty line[/] to start downloading.\n")
    targets: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    while True:
        try:
            line = console.input("[bold cyan]  song link> [/]")
        except (EOFError, KeyboardInterrupt):
            break
        if not line.strip():
            if targets:
                break
            console.print("[yellow]Nothing added yet — paste a song link first.[/]")
            continue
        try:
            target = extract_song_target(line)
        except ValueError:
            console.print("[red]  ✗ that doesn't look like a Suno song link[/]")
            continue
        if target not in seen:
            seen.add(target)
            targets.append(target)
            console.print(f"[green]  ✓ added[/] [dim]{target[1]}[/]")
    return targets


def summary_table(results: list) -> Table:
    table = Table(title="Single songs — results", header_style="bold")
    table.add_column("#", justify="right", style="dim")
    table.add_column("Track", overflow="ellipsis", max_width=46)
    table.add_column("Status")
    table.add_column("Size", justify="right")
    for row in results:
        num, title, status, size = row
        style = {"downloaded": "green", "converted": "green", "decrypted": "green",
                 "skipped": "dim", "failed": "red", "unavailable": "yellow",
                 "not found": "red"}.get(status, "")
        table.add_row(str(num), Text(title), Text(status, style=style), size)
    return table


def _print_blocked(console: Console) -> None:
    console.print(Panel(
        "[bold red]Suno refused the connection (403/429).[/]\n"
        "The tool stopped immediately to keep your connection safe.\n"
        "Wait a few hours and try again, or route through your VPN:\n"
        "[dim]    python3 suno_single_dl.py <link> --proxy socks5://127.0.0.1:1080[/]",
        title="Taking a break is safest", border_style="red"))


# --------------------------------------------------------------------------- #
#  Main
# --------------------------------------------------------------------------- #

def process_songs(targets: list[tuple[str, str]], args, console: Console) -> int:
    """Resolve, fetch, decrypt, and optionally transcode one or more songs."""
    outdir = Path(args.out) if args.out else Path("suno_downloads") / "Singles"
    outdir.mkdir(parents=True, exist_ok=True)

    ffmpeg = find_ffmpeg()
    if args.mp3 and not ffmpeg:
        console.print("[yellow]--mp3 needs ffmpeg, which wasn't found — "
                      "keeping original audio files instead.[/]\n")

    session = make_session(args.proxy)
    delay_base = max(0.0, args.delay)
    results = []
    failed = 0
    blocked = False
    width = len(str(len(targets)))

    console.print(f"\n  saving to  [underline]{outdir.resolve()}[/]\n")

    progress = Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(bar_width=None),
        TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
        DownloadColumn(),
        TransferSpeedColumn(),
        TimeRemainingColumn(),
        console=console,
    )
    overall = progress.add_task("[bold]overall[/]", total=len(targets))

    with progress:
        for i, target in enumerate(targets, 1):
            num = str(i).zfill(width)
            try:
                clip_id = resolve_clip_id(session, target)
                clip = fetch_clip(session, clip_id)
            except BlockedError:
                blocked = True
                break
            except SongNotFoundError:
                failed += 1
                results.append((num, target[1], "not found", "—"))
                console.print(
                    f"  [red]✗ {num} — song not found or not public: {target[1]}[/]"
                )
                progress.advance(overall)
                continue
            except RuntimeError as e:
                failed += 1
                results.append((num, target[1], "failed", "—"))
                console.print(f"  [red]✗ {num} — {target[1]}: {e}[/]")
                progress.advance(overall)
                continue

            title = (clip.get("title") or clip.get("id") or "untitled").strip()
            byline = (clip.get("display_name") or "").strip()
            handle = (clip.get("handle") or "").strip()
            if handle and not handle.startswith("@"):
                handle = "@" + handle
            duration = human_duration((clip.get("metadata") or {}).get("duration"))

            meta_bits = []
            if byline or handle:
                meta_bits.append(f"by {byline} {handle}".strip())
            if duration != "?":
                meta_bits.append(duration)
            meta_suffix = f" ({', '.join(meta_bits)})" if meta_bits else ""
            console.print(f"  [bold]{title}[/][dim]{meta_suffix}[/]")

            url, ext = pick_media(clip)
            if not url:
                progress.advance(overall)
                results.append((num, title, "unavailable", "—"))
                console.print(f"  [yellow]⚠ {num} — {title}: no audio file "
                              "available (skipped)[/]")
                continue

            dest = outdir / f"{sanitize_filename(title)}{ext}"
            want_mp3 = bool(args.mp3 and ffmpeg and ext != ".mp3")
            mp3_dest = dest.with_suffix(".mp3")

            if want_mp3 and mp3_dest.exists() and not args.overwrite:
                progress.advance(overall)
                size = human_size(mp3_dest.stat().st_size)
                results.append((num, title, "skipped", size))
                continue

            if dest.exists() and not args.overwrite:
                if is_playable_audio(dest):
                    dest, converted = convert_if_wanted(dest, want_mp3, title, console)
                    progress.advance(overall)
                    size = human_size(dest.stat().st_size)
                    results.append((num, title, "converted" if converted else "skipped", size))
                    continue

                # File exists but is still encrypted — decrypt in place.
                desc = f"{num} · {title} (decrypting)"
                fix_task = progress.add_task(desc[:52], total=None)
                try:
                    rights = fetch_rights(session, clip_id)
                    blob = dest.read_bytes()
                    dest.write_bytes(decrypt_bytes(blob, clip_id, rights))
                    if not is_playable_audio(dest):
                        raise RuntimeError("decrypted file still invalid")
                    dest, converted = convert_if_wanted(dest, want_mp3, title, console)
                    size = human_size(dest.stat().st_size)
                    results.append((num, title, "converted" if converted else "decrypted", size))
                except BlockedError:
                    progress.remove_task(fix_task)
                    blocked = True
                    break
                except (RuntimeError, ValueError) as e:
                    failed += 1
                    results.append((num, title, "failed", "—"))
                    console.print(f"\n[red]✗ {num} — {title}: {e}[/]")
                finally:
                    try:
                        progress.remove_task(fix_task)
                    except Exception:
                        pass
                    progress.advance(overall)
                if i < len(targets):
                    time.sleep(delay_base + random.uniform(0, delay_base))
                continue

            desc = f"{num} · {title}"
            if len(desc) > 52:
                desc = desc[:49] + "…"
            file_task = progress.add_task(desc, total=None)
            try:
                download_file(session, url, dest,
                              f"https://suno.com/song/{clip_id}",
                              progress, file_task)
                rights = fetch_rights(session, clip_id)
                blob = dest.read_bytes()
                dest.write_bytes(decrypt_bytes(blob, clip_id, rights))
                if not is_playable_audio(dest):
                    raise RuntimeError("decrypted file has no audio header")
                dest, converted = convert_if_wanted(dest, want_mp3, title, console)
                size = human_size(dest.stat().st_size)
                results.append((num, title, "converted" if converted else "downloaded", size))
            except BlockedError:
                progress.remove_task(file_task)
                blocked = True
                break
            except (RuntimeError, ValueError) as e:
                failed += 1
                results.append((num, title, "failed", "—"))
                console.print(f"\n[red]✗ {num} — {title}: {e}[/]")
            finally:
                try:
                    progress.remove_task(file_task)
                except Exception:
                    pass
                progress.advance(overall)

            if i < len(targets):
                time.sleep(delay_base + random.uniform(0, delay_base))

    console.print()
    console.print(summary_table(results))
    downloaded = sum(1 for r in results if r[2] in ("downloaded", "converted", "decrypted"))
    skipped = sum(1 for r in results if r[2] == "skipped")
    console.print(
        f"\n  [green]{downloaded} downloaded[/] · [dim]{skipped} already on disk[/]"
        f" · [red]{failed} failed[/]   →  [underline]{outdir.resolve()}[/]\n")
    if blocked:
        _print_blocked(console)
        return 2
    return 1 if failed else 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="suno_single_dl",
        description="Download public Suno single songs — no account needed.",
        epilog="Supports https://suno.com/s/..., https://suno.com/song/..., or bare clip UUIDs.")
    parser.add_argument("urls", nargs="*",
                        help="song link(s) or clip UUID(s)")
    parser.add_argument("--out", metavar="DIR",
                        help="output folder (default: suno_downloads/Singles)")
    parser.add_argument("--delay", type=float, default=2.0, metavar="SEC",
                        help="base pause between downloads in seconds "
                             "(randomly 1–2× this; default 2)")
    parser.add_argument("--overwrite", action="store_true",
                        help="re-download songs that already exist on disk")
    parser.add_argument("--proxy", metavar="URL",
                        help="route all traffic through a proxy/VPN, e.g. "
                             "socks5://127.0.0.1:1080 or http://host:8080")
    parser.add_argument("--mp3", action=argparse.BooleanOptionalAction, default=True,
                        help="convert downloads to .mp3 (default: on, needs ffmpeg); "
                             "use --no-mp3 to keep the original .m4a files")
    parser.add_argument("--verbose", action="store_true")
    parser.add_argument("--version", action="version",
                        version=f"%(prog)s {__version__}")
    args = parser.parse_args(argv)

    console = Console()
    banner(console)

    targets: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for u in args.urls:
        try:
            target = extract_song_target(u)
            if target not in seen:
                seen.add(target)
                targets.append(target)
        except ValueError:
            console.print(f"[red]'{u}' is not a Suno song link — skipping.[/]")

    if not targets:
        targets = ask_targets(console)
    if not targets:
        console.print("[dim]No song links given — bye![/]")
        return 0

    exit_code = process_songs(targets, args, console)

    # keep the window open when launched by double-click (skip for scripts/tests)
    if not os.environ.get("SUNODL_NO_PAUSE") and (
            not args.urls or not sys.stdin.isatty()):
        try:
            input("\nPress Enter to close…")
        except (EOFError, KeyboardInterrupt):
            pass
    return exit_code


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\nInterrupted — already-finished tracks are kept on disk. Bye!")
        sys.exit(130)
