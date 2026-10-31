"""Diary photo drop: the iPhone Shortcuts POST the day's selfie / photo-of-day here.

Replaces the iCloud Drive drop folders, which only reach Windows. The home PC's
5pm job pulls everything waiting (rsync --remove-source-files) into its local
drop folders, then sync.py files them into the diary exactly as before.

POST /upload/<selfie|potd>
    header  X-Drop-Key: <DROP_KEY>
    form    file = the photo, date = the diary day it's for, yyyy-MM-dd
            (the Shortcut asks, defaulting to today)

Saved as PhotoOfDay/<date>.jpg (a re-share replaces it) or
Selfie/<date>_set.jpg (never overwritten; "_set" tells sync.py the day was
picked by hand, so its before-5pm catch-up shift doesn't apply).

GET / is a small manual upload form (same rules, key typed in).
"""
import hmac
import os
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from flask import Flask, abort, request

DATA = Path(os.environ.get("DROP_DATA", "/data"))
KEY = os.environ["DROP_KEY"]
FOLDERS = {"selfie": "Selfie", "potd": "PhotoOfDay"}

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 25 * 1024 * 1024


def _image_ext(head: bytes) -> str | None:
    """Extension from the file's own first bytes, so a renamed PDF is refused."""
    if head.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if head.startswith(b"\x89PNG"):
        return ".png"
    if head[4:8] == b"ftyp":
        return ".heic"
    return None


@app.post("/upload/<kind>")
def upload(kind):
    given = request.headers.get("X-Drop-Key") or request.form.get("key") or ""
    if not hmac.compare_digest(given.encode(), KEY.encode()):
        abort(403)
    if kind not in FOLDERS:
        abort(404)
    f = request.files.get("file")
    if not f or not f.filename:
        return "no file\n", 400

    try:
        day = date.fromisoformat((request.form.get("date") or "").strip()[:10])
    except ValueError:
        return "date must be yyyy-MM-dd\n", 400
    today = datetime.now(timezone.utc).date()
    if not (today - timedelta(days=60) <= day <= today + timedelta(days=1)):
        return f"{day} is outside the last 60 days - wrong date picked?\n", 400

    body = f.read()
    ext = _image_ext(body[:12])
    if not ext:
        return "that file isn't a photo\n", 400
    stem = day.isoformat() + ("_set" if kind == "selfie" else "")

    folder = DATA / FOLDERS[kind]
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / f"{stem}{ext}"
    if kind == "selfie":
        # Selfies never overwrite (same as the old Shortcut): keep both.
        n = 2
        while dest.exists():
            dest = folder / f"{stem}-{n}{ext}"
            n += 1
    # POTD overwrites on purpose: re-sharing a different photo replaces the pick.

    # Write outside the pulled folders, then move in, so the 5pm pull never
    # grabs half a file.
    incoming = DATA / ".incoming"
    incoming.mkdir(exist_ok=True)
    tmp = incoming / dest.name
    tmp.write_bytes(body)
    os.replace(tmp, dest)
    return f"saved {FOLDERS[kind]}/{dest.name}\n"


@app.get("/")
def form():
    return """<!doctype html><meta name=viewport content="width=device-width">
<title>Diary drop</title>
<style>body{font:16px system-ui;margin:2em auto;max-width:28em;padding:0 16px}
input,select,button{font:inherit;display:block;margin:.5em 0 1em;width:100%}</style>
<h1>Diary drop</h1>
<form method=post enctype=multipart/form-data
  onsubmit="this.action='/upload/'+this.kind.value">
<label>Key<input name=key type=password required></label>
<label>Which<select name=kind><option value=selfie>Selfie<option value=potd>Photo of the day</select></label>
<label>Diary day<input name=date type=date required></label>
<label>Photo<input name=file type=file accept="image/*" required></label>
<script>document.querySelector('[name=date]').valueAsDate=new Date(Date.now()-new Date().getTimezoneOffset()*6e4)</script>
<button>Upload</button></form>"""


@app.get("/health")
def health():
    return "ok\n"
