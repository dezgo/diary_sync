"""Diary photo drop: the iPhone Shortcuts POST the day's selfie / photo-of-day here.

Replaces the iCloud Drive drop folders, which only reach Windows. The home PC's
5pm job pulls everything waiting (rsync --remove-source-files) into its local
drop folders, then sync.py files them into the diary exactly as before.

POST /upload/<selfie|potd>
    header  X-Drop-Key: <DROP_KEY>
    form    file = the photo, named after the diary day it's for (the Shortcut
            asks, defaulting to today, and Set Name uses it); an optional
            date field overrides the name. Most date formats are accepted.

Saved as PhotoOfDay/<date>.jpg (a re-share replaces it) or
Selfie/<date>_set.jpg (never overwritten; "_set" tells sync.py the day was
picked by hand, so its before-5pm catch-up shift doesn't apply).

GET / is a small manual upload form (same rules, key typed in).
"""
import hmac
import re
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


# Whatever the Shortcut's Format Date step is set to: ISO first, then the
# Australian day-first styles. Month-first (US) is never tried, so 01/11 is 1 Nov.
_DAY_FORMATS = ("%d/%m/%Y", "%d/%m/%y", "%d-%m-%Y", "%d %B %Y", "%d %b %Y",
                "%A, %d %B %Y", "%A %d %B %Y", "%a %d %b %Y", "%B %d, %Y", "%b %d, %Y")


def _parse_day(raw: str) -> date | None:
    try:
        return date.fromisoformat(raw[:10])
    except ValueError:
        pass
    # Drop a trailing time ("1 Nov 2026 at 5:12 pm", "01/11/2026, 17:12").
    text = re.split(r"\s+at\s+|,\s*\d{1,2}:\d{2}|\s+\d{1,2}:\d{2}", raw)[0].strip()
    text = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", text)
    for fmt in _DAY_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


@app.post("/upload/<kind>")
def upload(kind):
    given = request.headers.get("X-Drop-Key") or request.form.get("key") or ""
    if not hmac.compare_digest(given.encode(), KEY.encode()):
        abort(403)
    if kind not in FOLDERS:
        abort(404)
    # Shortcuts can send the photo under another field name or with no
    # filename, so take whichever file part arrived.
    # (A FileStorage with no filename is falsy, hence the `is None` checks.)
    f = request.files.get("file")
    if f is None:
        f = next((v for k, v in request.files.items() if k != "date"), None)
    if f is None:
        got = ", ".join([f"{k} (text)" for k in request.form if k != "key"]
                        + [f"{k} (file)" for k in request.files])
        return (f"❌ No photo received\n\nGot: {got or 'nothing'}. "
                f"The 'file' field must be a File set to the photo.\n"), 400

    # The day comes from the 'date' field if sent, else from the photo's own
    # name (the Shortcut's Set Name step names it after the picked date).
    # Log the shape of every request (names, sizes, types; never the key) so
    # a misbehaving Shortcut can be diagnosed from `docker compose logs`.
    print("upload", kind, {
        "form": {k: v[:80] for k, v in request.form.items() if k != "key"},
        "files": {k: (v.filename, v.mimetype, v.content_length) for k, v in request.files.items()},
        "ctype": request.content_type,
    }, flush=True)
    raw = (request.form.get("date") or "").strip()
    if not raw and "date" in request.files:
        # Shortcuts can send a Date variable as an attachment, not text.
        raw = request.files["date"].read(200).decode("utf-8", "replace").strip()
    fname = Path(f.filename or "").stem.strip()
    day = _parse_day(raw) if raw else (_parse_day(fname) if fname else None)
    if day is None:
        return (f"❌ Couldn't read the date\n\nDate field: {raw[:60]!r}\n"
                f"Photo name: {fname[:60]!r}\n"), 400
    today = datetime.now(timezone.utc).date()
    if not (today - timedelta(days=60) <= day <= today + timedelta(days=1)):
        return f"❌ {day:%a %-d %b %Y} is more than 60 days ago. Wrong date?\n", 400

    body = f.read()
    ext = _image_ext(body[:12])
    if not ext:
        return "❌ That file isn't a photo\n", 400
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
    label = "Selfie" if kind == "selfie" else "Photo of the day"
    return f"✅ {label} saved for {day:%a %-d %b}\n"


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


@app.after_request
def plain_text_replies(resp):
    # Upload replies are read by the Shortcut's alert: plain UTF-8 text so the
    # emoji and line breaks show as written.
    if request.path.startswith("/upload/"):
        resp.headers["Content-Type"] = "text/plain; charset=utf-8"
    return resp
