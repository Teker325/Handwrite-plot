"""PERO web server - a small, dependency-light local application.

Run:
    python server.py --port 8765

The server serves the static UI, accepts DOCX/PDF uploads, generates previews
and runs export jobs in a background thread.  Everything is stored locally in
the ``data`` folder next to this file.
"""

from __future__ import annotations

import base64
import json
import mimetypes
import os
import re
import shutil
import sys
import threading
import time
import traceback
import uuid
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import quote, unquote, urlparse
import urllib.request


def _ensure_utf8_stdio():
    """Keep Russian console output from crashing on legacy Windows code pages.

    The PyInstaller sidecar is started without a console by the Electron shell.
    Frozen Python may then pick the ANSI code page (cp1251/cp1252) for stdout,
    and printing the startup banner raises UnicodeEncodeError.  Python env
    options are not reliable in a frozen build, so configure the streams here.
    """
    for stream in (sys.stdout, sys.stderr):
        if stream is None:
            continue
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, OSError, ValueError):
            pass


_ensure_utf8_stdio()


def _resource_root():
    if getattr(sys, "frozen", False):
        return getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def _app_dir():
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


BASE = _resource_root()
APP_DIR = _app_dir()
# The DSH bundled Python keeps fontTools / PyMuPDF / pyphen in a sibling folder.
_PYLIBS = os.path.abspath(os.path.join(APP_DIR, "..", ".pylibs"))
if os.path.isdir(_PYLIBS) and _PYLIBS not in sys.path:
    sys.path.insert(0, _PYLIBS)
# pyphen is vendored so hyphenation also works when the app is copied to a
# folder that has no sibling .pylibs (the usual "extract zip and run" case).
_VENDOR = os.path.join(BASE, "vendor")
if os.path.isdir(_VENDOR) and _VENDOR not in sys.path:
    sys.path.insert(0, _VENDOR)
sys.path.insert(0, BASE)

import engine  # noqa: E402

WEB = os.path.join(BASE, "web")
ASSETS = os.path.join(BASE, "assets")
SAMPLES = os.path.join(BASE, "samples")
# Portable data lives next to the executable. The Electron shell can point it
# at the application root with HANDWRITE_DATA.
DATA = os.environ.get("HANDWRITE_DATA") or os.path.join(APP_DIR, "data")
UPLOADS = os.path.join(DATA, "uploads")
CUSTOM_FONTS = os.path.join(DATA, "fonts")
JOBS = os.path.join(DATA, "jobs")
CACHE = os.path.join(DATA, "cache")
for _d in (UPLOADS, CUSTOM_FONTS, JOBS, CACHE):
    os.makedirs(_d, exist_ok=True)

APP_VERSION = "1.0.4"
GITHUB_REPO = "Teker325/Handwrite-plot"
GITHUB_RELEASE_API = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
GITHUB_RELEASES_URL = f"https://github.com/{GITHUB_REPO}/releases/latest"
_UPDATE_CACHE: dict = {"ts": 0.0, "data": None}
_UPDATE_TTL = 1800.0

MAX_BODY = 64 * 1024 * 1024
# Uploaded documents and finished jobs older than this are removed at start-up.
# HANDWRITE_KEEP_DAYS=0 keeps everything forever.
try:
    KEEP_DAYS = max(0.0, float(os.environ.get("HANDWRITE_KEEP_DAYS", "30")))
except ValueError:
    KEEP_DAYS = 30.0
# Keep at most this many finished jobs in data/jobs (0 = unlimited).
try:
    MAX_JOBS = max(0, int(os.environ.get("HANDWRITE_MAX_JOBS", "5")))
except ValueError:
    MAX_JOBS = 5
LOOPBACK = {"127.0.0.1", "localhost", "::1"}
ID_RE = re.compile(r"^[a-f0-9]{32}$")
PAGE_FILE_RE = re.compile(r"^page[_-]\d{1,3}(?:-inv-(?:X|Y|X-Y))?\.(svg|gcode|pdf|png)$")
JOB_FILE_RE = re.compile(r"^(archive\.zip|all_pages\.pdf|manifest\.json|settings\.json)$")

BUILTINS = [
    {
        "id": "czizh",
        "name": "Czizh Pen",
        "family": "Czizh Pen",
        "desc": "Рукописный однолинейный шрифт. Латиница, кириллица, цифры и знаки.",
        "file": "Czizh Pen.svg",
        "tag": "основной",
    },
    {
        "id": "czizh2",
        "name": "Czizh Pen 2",
        "family": "Czizh Pen 2",
        "desc": "Обновлённый рукописный шрифт Czizh Pen с расширенными вариантами букв.",
        "file": "Czizh Pen 2.svg",
        "tag": "основной",
    },
    {
        "id": "hershey",
        "name": "Hershey Sans",
        "family": "Hershey Sans",
        "desc": "Инженерный однолинейный шрифт для латиницы и цифр. Без кириллицы.",
        "file": "HersheySans.svg",
        "tag": "технический",
    },
]

LOCK = threading.Lock()
FONT_CACHE: dict[str, tuple[float, dict]] = {}


# ------------------------------------------------------------------ utilities


def uid():
    return uuid.uuid4().hex


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def read_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def write_json(path, data):
    # Direct write, not tmp + os.replace: the DSH workspace ACL denies
    # DeleteSubdirectoriesAndFiles for Everyone, and os.replace needs that
    # right on the destination.  The manifests are small; a truncated write is
    # safe enough for a local single-user app and never leaves .tmp litter.
    blob = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
    with open(path, "wb") as f:
        f.write(blob)
        f.flush()
        os.fsync(f.fileno())


def safe_name(name: str) -> str:
    name = os.path.basename(name or "document")
    name = re.sub(r"[^\w\-. ()\[\]А-Яа-яЁё]", "_", name, flags=re.UNICODE)
    return name[:120] or "document"


def path_in(base, *parts):
    p = os.path.abspath(os.path.join(base, *parts))
    if not p.startswith(os.path.abspath(base) + os.sep) and p != os.path.abspath(base):
        raise PermissionError("path outside data directory")
    return p


def content_type(path):
    ext = os.path.splitext(path)[1].lower()
    return {
        ".html": "text/html; charset=utf-8",
        ".css": "text/css; charset=utf-8",
        ".js": "application/javascript; charset=utf-8",
        ".json": "application/json; charset=utf-8",
        ".svg": "image/svg+xml; charset=utf-8",
        ".png": "image/png",
        ".ico": "image/x-icon",
        ".pdf": "application/pdf",
        ".gcode": "text/plain; charset=utf-8",
        ".zip": "application/zip",
        ".txt": "text/plain; charset=utf-8",
        ".woff2": "font/woff2",
    }.get(ext, mimetypes.guess_type(path)[0] or "application/octet-stream")


def font_path(font_id: str):
    for b in BUILTINS:
        if b["id"] == font_id:
            p = os.path.join(ASSETS, "fonts", b["file"])
            return p if os.path.exists(p) else None
    if ID_RE.match(font_id or ""):
        p = path_in(CUSTOM_FONTS, font_id + ".svg")
        return p if os.path.exists(p) else None
    return None


def font_meta(font_id: str):
    if not ID_RE.match(font_id or ""):
        return {}
    meta_path = os.path.join(CUSTOM_FONTS, font_id + ".json")
    return read_json(meta_path, {}) or {}


def font_mtime_key(font_id: str, svg_path: str):
    """Cache key: the SVG and its variants file can change independently."""
    key = os.path.getmtime(svg_path)
    vp = os.path.splitext(svg_path)[0] + ".variants.json"
    if os.path.exists(vp):
        key = max(key, os.path.getmtime(vp))
    if ID_RE.match(font_id or ""):
        mp = os.path.join(CUSTOM_FONTS, font_id + ".json")
        if os.path.exists(mp):
            key = max(key, os.path.getmtime(mp))
    return key


def validate_variants_payload(obj):
    """Validate the shape consumed by engine.Font._load_variants."""
    if not isinstance(obj, dict) or not isinstance(obj.get("chars"), dict):
        raise engine.EngineError("В JSON вариантов должен быть объект chars.")
    chars = {}
    for ch, info in obj["chars"].items():
        if not isinstance(ch, str) or len(ch) != 1:
            raise engine.EngineError("Ключ варианта должен быть одним символом.")
        if not isinstance(info, dict) or not isinstance(info.get("paths"), list):
            raise engine.EngineError(f"У варианта «{ch}» нет массива paths.")
        paths = []
        for d in info["paths"][:40]:
            if not isinstance(d, str):
                raise engine.EngineError(f"Путь варианта «{ch}» должен быть строкой.")
            strokes, dots = engine.parse_svg_path(d)
            if not strokes and not dots:
                raise engine.EngineError(f"Путь варианта «{ch}» не содержит штрихов.")
            paths.append(d)
        if paths:
            chars[ch] = {"paths": paths}
    if not chars:
        raise engine.EngineError("В файле нет ни одного варианта.")
    return {"chars": chars}


def font_info(font_id: str, with_specimen=True):
    p = font_path(font_id)
    if not p:
        return None
    mtime = font_mtime_key(font_id, p)
    with LOCK:
        cached = FONT_CACHE.get(font_id)
        if cached and cached[0] == mtime:
            info = dict(cached[1])
        else:
            try:
                font = engine.Font(p)
            except Exception as exc:  # noqa: BLE001
                raise engine.EngineError(f"Шрифт не читается: {exc}") from exc
            base = next((b for b in BUILTINS if b["id"] == font_id), None)
            meta = font_meta(font_id)
            info = {
                "id": font_id,
                "name": base["name"] if base else (meta.get("name") or font.family),
                "family": font.family,
                "desc": base["desc"] if base else (meta.get("desc") or "Собственный SVG-шрифт."),
                "tag": base["tag"] if base else (meta.get("tag") or "свой"),
                "builtin": bool(base),
                **font.stats(),
            }
            FONT_CACHE[font_id] = (mtime, dict(info))
    if with_specimen:
        info["specimen"] = f"/api/fonts/{font_id}/specimen.svg?v={int(mtime)}"
    return info


def list_fonts():
    out = []
    for b in BUILTINS:
        if os.path.exists(os.path.join(ASSETS, "fonts", b["file"])):
            try:
                out.append(font_info(b["id"]))
            except Exception:
                pass
    for fn in sorted(os.listdir(CUSTOM_FONTS)):
        if not fn.endswith(".json"):
            continue
        fid = fn[:-5]
        if not ID_RE.match(fid):
            continue
        try:
            info = font_info(fid)
            if info:
                out.append(info)
        except Exception:
            pass
    return [x for x in out if x]


def doc_meta(doc_id):
    d = path_in(UPLOADS, doc_id)
    meta = read_json(os.path.join(d, "meta.json"), {}) or {}
    src = None
    for ext in (".docx", ".pdf", ".odt", ".md", ".txt"):
        p = os.path.join(d, "source" + ext)
        if os.path.exists(p):
            src = p
            break
    if not src:
        return None
    meta["id"] = doc_id
    meta["exists"] = True
    return meta


def store_document(filename: str, blob: bytes):
    ext = os.path.splitext(filename)[1].lower()
    if ext not in (".docx", ".pdf", ".odt", ".md", ".txt"):
        raise engine.EngineError("Поддерживаются файлы DOCX, PDF, ODT, MD и TXT.")
    if ext == ".docx" and not blob.startswith(b"PK"):
        raise engine.EngineError("Файл не похож на DOCX (нет ZIP-сигнатуры).")
    if ext == ".odt" and not blob.startswith(b"PK"):
        raise engine.EngineError("Файл не похож на ODT (нет ZIP-сигнатуры).")
    if ext == ".pdf" and not blob.startswith(b"%PDF"):
        raise engine.EngineError("Файл не похож на PDF (нет сигнатуры %PDF).")
    doc_id = uid()
    d = os.path.join(UPLOADS, doc_id)
    os.makedirs(d, exist_ok=True)
    src = os.path.join(d, "source" + ext)
    with open(src, "wb") as f:
        f.write(blob)
    try:
        cfg = engine.Config()
        blocks = engine.read_document(src, cfg)
        text = " ".join(b.text for b in blocks)
        if not text.strip():
            raise engine.NoTextError("В документе нет текста.")
        meta = engine.document_meta(src)
        meta.update({
            "id": doc_id,
            "filename": safe_name(filename),
            "size": len(blob),
            "chars": len(re.sub(r"\s", "", text)),
            "words": len(re.findall(r"\S+", text)),
            "blocks": len(blocks),
            "created": now(),
        })
    except Exception:
        shutil.rmtree(d, ignore_errors=True)
        raise
    write_json(os.path.join(d, "meta.json"), meta)
    return meta


def store_text_document(text: str, title: str = "", doc_id: str | None = None):
    """Store or update a direct-input text document as source.txt."""
    raw_text = str(text or "")
    if not raw_text.strip():
        raise engine.NoTextError("Введите текст.")
    blob = raw_text.encode("utf-8")
    if len(blob) > 2 * 1024 * 1024:
        raise engine.EngineError("Текст слишком большой (лимит 2 МБ).")
    reuse = bool(doc_id and ID_RE.match(doc_id) and os.path.isfile(os.path.join(UPLOADS, doc_id, "source.txt")))
    jid = doc_id if reuse else uid()
    d = os.path.join(UPLOADS, jid)
    os.makedirs(d, exist_ok=True)
    src = os.path.join(d, "source.txt")
    with open(src, "wb") as f:
        f.write(blob)
    try:
        cfg = engine.Config()
        blocks = engine.read_text(src)
        joined = " ".join(b.text for b in blocks)
        clean_title = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", str(title or "")).strip(" .")
        fname = (clean_title[:80] if clean_title else "Текст") + ".txt"
        meta = engine.document_meta(src)
        meta.update({
            "id": jid,
            "filename": safe_name(fname),
            "source_mode": "text",
            "title": clean_title[:80],
            "size": len(blob),
            "chars": len(re.sub(r"\s", "", joined)),
            "words": len(re.findall(r"\S+", joined)),
            "blocks": len(blocks),
            "created": now(),
        })
    except Exception:
        if not reuse:
            shutil.rmtree(d, ignore_errors=True)
        raise
    write_json(os.path.join(d, "meta.json"), meta)
    return meta


def py_escape(s: str):
    return (s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


def safe_doc_stem(filename: str | None) -> str:
    """Turn a source document filename into a safe, readable stem for archive names."""
    base = os.path.basename(str(filename or "").replace("\\", "/"))
    stem = os.path.splitext(base)[0]
    stem = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", stem)
    stem = re.sub(r"\s+", " ", stem).strip(" .-_")
    if len(stem) > 80:
        stem = stem[:80].rstrip(" .-_")
    return stem or "document"


def archive_filename(doc_filename: str | None) -> str:
    return f"handwrite-{safe_doc_stem(doc_filename)}-archive.zip"


def all_pdf_filename(doc_filename: str | None) -> str:
    return f"handwrite-{safe_doc_stem(doc_filename)}-all-pages.pdf"


def page_filename_base(page_no: int, transform: dict | None = None) -> str:
    """Build page file stem, tagging inverted plotter axes (e.g. page-01-inv-X-Y)."""
    inv = []
    if transform and transform.get("flip_x"):
        inv.append("X")
    if transform and transform.get("flip_y"):
        inv.append("Y")
    base = f"page-{page_no:02d}"
    if inv:
        base += "-inv-" + "-".join(inv)
    return base


def _dir_size(path: str) -> int:
    total = 0
    for root, _dirs, files in os.walk(path):
        for fn in files:
            try:
                total += os.path.getsize(os.path.join(root, fn))
            except OSError:
                pass
    return total


def prune_job_buffer(max_jobs=None, keep_ids=None) -> int:
    """Keep at most ``max_jobs`` finished jobs in data/jobs, deleting oldest ones."""
    limit = MAX_JOBS if max_jobs is None else max(0, int(max_jobs))
    if not limit:
        return 0
    keep = set(keep_ids or ())
    candidates = []
    try:
        names = os.listdir(JOBS)
    except OSError:
        return 0
    for name in names:
        if not ID_RE.match(name):
            continue
        d = os.path.join(JOBS, name)
        if not os.path.isdir(d):
            continue
        job = load_job(name)
        status = (job or {}).get("status")
        if status in ("queued", "running") or name in keep:
            continue
        try:
            mtime = os.path.getmtime(d)
        except OSError:
            mtime = 0.0
        candidates.append((mtime, name, d))
    candidates.sort(key=lambda item: item[0], reverse=True)
    removed = 0
    for _mtime, _name, d in candidates[limit:]:
        shutil.rmtree(d, ignore_errors=True)
        removed += 1
    return removed


def list_jobs() -> list[dict]:
    """List saved jobs in data/jobs, newest first."""
    items = []
    try:
        names = os.listdir(JOBS)
    except OSError:
        return items
    for name in names:
        if not ID_RE.match(name):
            continue
        d = os.path.join(JOBS, name)
        if not os.path.isdir(d):
            continue
        job = load_job(name)
        if not job:
            continue
        try:
            mtime = os.path.getmtime(d)
        except OSError:
            mtime = 0.0
        doc = job.get("doc") or {}
        font = job.get("font") or {}
        archive_file = job.get("archive_file") or "archive.zip"
        has_zip = os.path.isfile(os.path.join(d, archive_file)) or os.path.isfile(os.path.join(d, "archive.zip"))
        items.append((mtime, {
            "id": name,
            "status": job.get("status") or "done",
            "created": job.get("created") or "",
            "finished": job.get("finished") or "",
            "doc_name": doc.get("filename") or "",
            "font_name": font.get("name") or "",
            "pages_count": len(job.get("pages") or []),
            "archive": f"/api/jobs/{name}/archive.zip" if has_zip else None,
            "archive_name": job.get("archive_name") or archive_filename(doc.get("filename")),
            "size_bytes": _dir_size(d),
        }))
    items.sort(key=lambda item: item[0], reverse=True)
    return [item[1] for item in items]


def delete_job(jid: str) -> bool:
    if not ID_RE.match(jid or ""):
        raise engine.EngineError("Недопустимый идентификатор работы.")
    d = job_dir(jid)
    if not os.path.isdir(d):
        raise engine.EngineError("Работа не найдена.")
    job = load_job(jid)
    if job and job.get("status") in ("queued", "running"):
        raise engine.EngineError("Нельзя удалить работу, пока она выполняется.")
    shutil.rmtree(d, ignore_errors=True)
    return True


def clear_jobs() -> int:
    removed = 0
    try:
        names = os.listdir(JOBS)
    except OSError:
        return 0
    for name in names:
        if not ID_RE.match(name):
            continue
        d = os.path.join(JOBS, name)
        if not os.path.isdir(d):
            continue
        job = load_job(name)
        if job and job.get("status") in ("queued", "running"):
            continue
        shutil.rmtree(d, ignore_errors=True)
        removed += 1
    return removed


def parse_version(ver: str | None) -> tuple[int, ...]:
    """Parse a version tag like 'v1.0.3' or '1.0.3' into an integer tuple."""
    nums = re.findall(r"\d+", str(ver or ""))
    return tuple(int(n) for n in nums) if nums else (0,)


def is_newer_version(latest: str | None, current: str | None = None) -> bool:
    cur = parse_version(APP_VERSION if current is None else current)
    lat = parse_version(latest)
    n = max(len(cur), len(lat))
    return lat + (0,) * (n - len(lat)) > cur + (0,) * (n - len(cur))


def detect_edition() -> str:
    """Return 'personal' if personal marker or seeded personal fonts are present."""
    for base in (DATA, APP_DIR):
        marker = read_json(os.path.join(base, "edition.json"), None)
        if isinstance(marker, dict) and str(marker.get("edition") or "").lower() == "personal":
            return "personal"
    try:
        for fn in os.listdir(CUSTOM_FONTS):
            if not fn.endswith(".json") or fn.endswith(".variants.json"):
                continue
            meta = read_json(os.path.join(CUSTOM_FONTS, fn), None)
            if isinstance(meta, dict) and str(meta.get("tag") or "").strip().lower() == "личный":
                return "personal"
    except OSError:
        pass
    return "public"


def check_for_update(timeout: float = 4.0, force: bool = False) -> dict:
    """Compare current APP_VERSION against the latest GitHub release tag."""
    edition = detect_edition()
    base = {
        "checked": False,
        "current": APP_VERSION,
        "latest": APP_VERSION,
        "update_available": False,
        "edition": edition,
        "url": GITHUB_RELEASES_URL,
    }
    if os.environ.get("HANDWRITE_NO_UPDATE_CHECK") in ("1", "true", "yes"):
        return base
    now_ts = time.time()
    cached = _UPDATE_CACHE.get("data")
    if not force and cached and (now_ts - float(_UPDATE_CACHE.get("ts") or 0.0)) < _UPDATE_TTL:
        out = dict(cached)
        out["edition"] = edition
        return out
    try:
        req = urllib.request.Request(
            GITHUB_RELEASE_API,
            headers={
                "User-Agent": f"Handwrite-plot/{APP_VERSION}",
                "Accept": "application/vnd.github+json",
            },
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8", "replace"))
        tag = str(payload.get("tag_name") or "").strip()
        latest = tag.lstrip("vV") if tag else APP_VERSION
        url = str(payload.get("html_url") or GITHUB_RELEASES_URL)
        if not url.startswith("https://github.com/"):
            url = GITHUB_RELEASES_URL
        result = {
            "checked": bool(tag),
            "current": APP_VERSION,
            "latest": latest,
            "update_available": bool(tag) and is_newer_version(latest, APP_VERSION),
            "edition": edition,
            "url": url,
        }
        _UPDATE_CACHE["ts"] = now_ts
        _UPDATE_CACHE["data"] = result
        return result
    except Exception:  # noqa: BLE001
        return base


def prune_old_data(days=None):
    """Remove uploads and jobs older than KEEP_DAYS (0 = keep forever)."""
    days = KEEP_DAYS if days is None else days
    if not days:
        return 0
    limit = time.time() - days * 86400
    removed = 0
    for base in (UPLOADS, JOBS):
        try:
            names = os.listdir(base)
        except OSError:
            continue
        for name in names:
            if not ID_RE.match(name):
                continue
            d = os.path.join(base, name)
            try:
                if os.path.isdir(d) and os.path.getmtime(d) < limit:
                    shutil.rmtree(d, ignore_errors=True)
                    removed += 1
            except OSError:
                pass
    return removed


# --------------------------------------------------------------------- jobs


def job_dir(job_id):
    return path_in(JOBS, job_id)


def save_job(job):
    d = job_dir(job["id"])
    os.makedirs(d, exist_ok=True)
    write_json(os.path.join(d, "manifest.json"), job)


def load_job(job_id):
    if not ID_RE.match(job_id or ""):
        return None
    p = os.path.join(job_dir(job_id), "manifest.json")
    return read_json(p, None)


def start_job(doc_id, font_id, cfg, page_spec, formats):
    jid = uid()
    d = os.path.join(JOBS, jid)
    os.makedirs(os.path.join(d, "pages"), exist_ok=True)
    job = {
        "id": jid,
        "status": "queued",
        "progress": 0.0,
        "created": now(),
        "doc": doc_meta(doc_id),
        "font": font_info(font_id, with_specimen=False),
        "formats": formats,
        "pages": [],
        "stats": None,
        "error": None,
    }
    save_job(job)
    t = threading.Thread(target=run_job, args=(jid, doc_id, font_id, cfg, page_spec, formats),
                         daemon=True)
    t.start()
    return job


def run_job(jid, doc_id, font_id, cfg, page_spec, formats):
    d = os.path.join(JOBS, jid)
    pdir = os.path.join(d, "pages")
    try:
        with LOCK:
            job = load_job(jid)
            job["status"] = "running"
            job["progress"] = 0.02
            job["message"] = "Читаю документ и раскладываю строки"
            save_job(job)

        doc = doc_meta(doc_id)
        if not doc:
            raise engine.EngineError("Документ не найден.")
        src = None
        for ext in (".docx", ".pdf", ".odt", ".md", ".txt"):
            p = os.path.join(UPLOADS, doc_id, "source" + ext)
            if os.path.exists(p):
                src = p
                break
        if not src:
            raise engine.EngineError("Исходный файл потерян.")
        fpath = font_path(font_id)
        if not fpath:
            raise engine.EngineError("Шрифт не найден.")

        prepared = engine.prepare(src, fpath, cfg)
        selected = engine.select_pages(prepared, page_spec)
        total = len(selected)
        if not total:
            raise engine.EngineError("Не выбрано ни одной страницы.")

        with LOCK:
            job = load_job(jid)
            job["pages_total"] = prepared.page_count
            job["pages_selected"] = total
            job["progress"] = 0.06
            job["message"] = "Страницы готовы к отрисовке"
            save_job(job)

        made = []
        acc = {"chars": 0, "words": 0, "lines": 0, "strokes": 0, "nodes": 0,
               "ink_mm": 0.0, "lifts": 0, "est_sec": 0.0}
        for i, no in enumerate(selected):
            r = engine.render_page(prepared, no)
            base = page_filename_base(no, r.get("transform"))
            entry = {"n": no, "files": {}, "stats": r["stats"],
                     "page_w": r["page_w"], "page_h": r["page_h"],
                     "orientation": r["transform"]}
            if formats.get("svg", True):
                fn = base + ".svg"
                with open(os.path.join(pdir, fn), "w", encoding="utf-8") as f:
                    f.write(r["svg"])
                entry["files"]["svg"] = fn
            if formats.get("gcode", True):
                fn = base + ".gcode"
                with open(os.path.join(pdir, fn), "w", encoding="utf-8") as f:
                    f.write(r["gcode"])
                entry["files"]["gcode"] = fn
            if formats.get("pdf", True):
                fn = base + ".pdf"
                try:
                    import pymupdf
                    doc_pdf = pymupdf.open(stream=r["svg"].encode("utf-8"), filetype="svg")
                    doc_pdf.save(os.path.join(pdir, fn))
                    doc_pdf.close()
                    entry["files"]["pdf"] = fn
                except Exception as exc:  # noqa: BLE001
                    entry["pdf_error"] = str(exc)
            for k in ("chars", "words", "lines", "strokes", "nodes", "lifts"):
                acc[k] += r["stats"][k]
            acc["ink_mm"] += r["stats"]["ink_mm"]
            acc["est_sec"] += r["stats"]["est_sec"]
            made.append(entry)
            with LOCK:
                job = load_job(jid)
                job["pages"] = made
                job["progress"] = 0.08 + 0.86 * (i + 1) / total
                job["message"] = f"Лист {i + 1} из {total}"
                save_job(job)

        acc["ink_mm"] = round(acc["ink_mm"], 1)
        acc["est_sec"] = round(acc["est_sec"], 1)
        acc["pages"] = total
        acc["all_pages"] = prepared.page_count
        with LOCK:
            job = load_job(jid)
            job["stats"] = acc
            job["progress"] = 0.95
            job["message"] = "Собираю архив"
            save_job(job)

        # Combined PDF is handy for previewing/printing the whole set.
        pdfs = [os.path.join(pdir, p["files"]["pdf"]) for p in made if p["files"].get("pdf")]
        if pdfs and formats.get("pdf", True):
            try:
                import pymupdf
                merged = pymupdf.open()
                for p in pdfs:
                    with pymupdf.open(p) as one:
                        merged.insert_pdf(one)
                merged.save(os.path.join(d, "all_pages.pdf"))
                merged.close()
            except Exception:
                pass

        zip_name = archive_filename(doc.get("filename"))
        if formats.get("zip", True):
            settings = {
                "document": doc,
                "font": job.get("font"),
                "config": cfg.__dict__,
                "pages": [p["n"] for p in made],
                "created": now(),
                "generator": "PERO / handwriting-plotter",
            }
            with zipfile.ZipFile(os.path.join(d, zip_name), "w",
                                 compression=zipfile.ZIP_DEFLATED, compresslevel=6) as z:
                for p in made:
                    for fn in p["files"].values():
                        z.write(os.path.join(pdir, fn), arcname=fn)
                if os.path.exists(os.path.join(d, "all_pages.pdf")):
                    z.write(os.path.join(d, "all_pages.pdf"), arcname="all_pages.pdf")
                z.writestr("settings.json", json.dumps(settings, ensure_ascii=False, indent=2))
                z.writestr("README.txt", (
                    "PERO - рукописные листы для перьевого плоттера\n"
                    "================================================\n\n"
                    "page-XX.svg    - векторный лист, 1 мм = 1 единица SVG\n"
                    "page-XX.gcode  - G-code для плоттера (мм, абсолютные координаты)\n"
                    "page-XX.pdf    - PDF для печати/проверки\n"
                    "Суффикс -inv-X / -inv-Y / -inv-X-Y обозначает инверсию осей.\n"
                    "all_pages.pdf  - все листы одним PDF\n\n"
                    "G-code: перо поднято Z=%.2f, опущено Z=%.2f, XY F%d, Z F%d.\n"
                    "Ориентация страниц уже учтена в координатах: инверсии X/Y\n"
                    "применяются только к G-code, поворот меняет лист и PDF.\n"
                    "После листа перо поднимается и, если включён возврат,\n"
                    "плоттер уходит в X0 Y0 перед M2.\n"
                    "Проверьте направление осей и рабочее поле плоттера перед запуском.\n"
                ) % (cfg.pen_up, cfg.pen_down, cfg.feed_xy, cfg.feed_z))

        with LOCK:
            job = load_job(jid)
            job["status"] = "done"
            job["progress"] = 1.0
            job["message"] = "Готово"
            job["finished"] = now()
            if formats.get("zip", True) and os.path.exists(os.path.join(d, zip_name)):
                job["archive"] = "/api/jobs/%s/archive.zip" % jid
                job["archive_file"] = zip_name
                job["archive_name"] = zip_name
            if os.path.exists(os.path.join(d, "all_pages.pdf")):
                job["all_pdf"] = "/api/jobs/%s/all_pages.pdf" % jid
                job["all_pdf_name"] = all_pdf_filename(doc.get("filename"))
            save_job(job)
            prune_job_buffer(keep_ids={jid})
    except Exception as exc:  # noqa: BLE001
        traceback.print_exc()
        with LOCK:
            job = load_job(jid) or {"id": jid}
            job["status"] = "error"
            job["progress"] = 1.0
            job["error"] = str(exc)
            job["message"] = "Ошибка генерации"
            save_job(job)
            prune_job_buffer(keep_ids={jid})


# -------------------------------------------------------------------- server


class Handler(BaseHTTPRequestHandler):
    server_version = f"PERO/{APP_VERSION}"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        print("[%s] %s %s" % (self.command, time.strftime("%H:%M:%S"), fmt % args),
              flush=True)

    # -- response helpers -------------------------------------------------

    def send_bytes(self, blob: bytes, ctype: str, status=200, headers=None):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(blob)))
        self.send_header("X-Content-Type-Options", "nosniff")
        # No Access-Control-Allow-Origin: the UI is served from the same
        # origin, and other web pages must not read or change local data.
        self.send_header("Cache-Control", "no-store")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(blob)

    def send_json(self, data, status=200):
        blob = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_bytes(blob, "application/json; charset=utf-8", status)

    def send_error_json(self, message, status=400):
        self.send_json({"ok": False, "error": str(message)}, status)

    def send_file(self, path, download_name=None):
        if not os.path.isfile(path):
            return self.send_error_json("Файл не найден", 404)
        with open(path, "rb") as f:
            blob = f.read()
        headers = {}
        if download_name:
            ascii_name = re.sub(r"[^A-Za-z0-9_.-]", "_", download_name)
            if not re.search(r"[A-Za-z0-9]", os.path.splitext(ascii_name)[0]):
                ext = os.path.splitext(download_name)[1] or ""
                ascii_name = "handwrite-archive" + ext
            headers["Content-Disposition"] = (
                f"attachment; filename=\"{ascii_name}\"; "
                f"filename*=UTF-8''{quote(download_name, safe='')}"
            )
        self.send_bytes(blob, content_type(path), 200, headers)

    def read_body(self):
        if getattr(self, "_body_cache", None) is not None:
            return self._body_cache
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length <= 0:
            self._body_cache = b""
            return self._body_cache
        if length > MAX_BODY:
            raise engine.EngineError("Слишком большой файл (лимит 64 МБ).")
        self._body_cache = self.rfile.read(length)
        return self._body_cache

    def read_json_body(self):
        body = self.read_body()
        if not body:
            return {}
        try:
            return json.loads(body.decode("utf-8"))
        except Exception as exc:  # noqa: BLE001
            raise engine.EngineError(f"Некорректный JSON: {exc}") from exc

    # -- request guard ------------------------------------------------------

    def _local_bound(self):
        host = (self.server.server_address[0] if self.server else "") or ""
        return host in LOOPBACK or host.startswith("127.")

    def request_allowed(self, mutating=False):
        """Block DNS rebinding and cross-site requests from other web pages.

        When the server listens on loopback only, the Host header must be a
        loopback name.  State-changing requests carrying an Origin header
        must come from a loopback origin (the app itself).
        """
        if self._local_bound():
            host = (self.headers.get("Host") or "").strip()
            hostname = urlparse("//" + host).hostname if host else ""
            if hostname and hostname not in LOOPBACK:
                return False
        if mutating:
            origin = (self.headers.get("Origin") or "").strip()
            if origin and origin != "null":
                o = urlparse(origin)
                if o.hostname not in LOOPBACK:
                    return False
                try:
                    port = o.port or 80
                except ValueError:
                    return False
                if port != self.server.server_address[1]:
                    return False
            elif origin == "null":
                return False
            site = (self.headers.get("Sec-Fetch-Site") or "").lower()
            if site in ("cross-site",):
                return False
        return True

    # -- routing ----------------------------------------------------------

    def do_HEAD(self):
        self.do_GET()

    def do_OPTIONS(self):
        # Cross-origin preflights are never granted.
        self.send_response(403)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):
        self._body_cache = None
        try:
            if not self.request_allowed():
                return self.send_error_json("Запрос отклонён.", 403)
            parsed = urlparse(self.path)
            path = unquote(parsed.path)
            if path == "/":
                return self.serve_static("index.html")
            if path == "/favicon.ico":
                return self.send_bytes(b"", "image/x-icon", 204)
            if path.startswith("/static/"):
                rel = path[len("/static/"):]
                return self.serve_static(rel)
            if path == "/api/health":
                return self.send_json({
                    "ok": True, "app": "PERO", "version": APP_VERSION,
                    "edition": detect_edition(), "time": now(),
                })
            if path == "/api/update":
                return self.send_json({"ok": True, **check_for_update()})
            if path == "/api/fonts":
                return self.send_json({"ok": True, "fonts": list_fonts(), "default": "czizh"})
            m = re.match(r"^/api/fonts/([a-zA-Z0-9_-]+)/specimen\.svg$", path)
            if m:
                return self.serve_specimen(m.group(1))
            m = re.match(r"^/api/docs/([a-f0-9]{32})$", path)
            if m:
                meta = doc_meta(m.group(1))
                return self.send_json({"ok": True, "doc": meta} if meta else
                                      {"ok": False, "error": "Документ не найден"}, 200 if meta else 404)
            if path == "/api/jobs":
                with LOCK:
                    jobs = list_jobs()
                return self.send_json({"ok": True, "jobs": jobs, "max_jobs": MAX_JOBS})
            m = re.match(r"^/api/jobs/([a-f0-9]{32})$", path)
            if m:
                with LOCK:
                    job = load_job(m.group(1))
                if not job:
                    return self.send_error_json("Задание не найдено", 404)
                return self.send_json({"ok": True, "job": self.public_job(job)})
            m = re.match(r"^/api/jobs/([a-f0-9]{32})/pages/(page[_-]\d{1,3}(?:-inv-(?:X|Y|X-Y))?\.(?:svg|gcode|pdf|png))$", path)
            if m:
                jid, name = m.groups()
                if not PAGE_FILE_RE.match(name):
                    return self.send_error_json("Недопустимое имя", 400)
                return self.send_file(path_in(JOBS, jid, "pages", name), name)
            m = re.match(r"^/api/jobs/([a-f0-9]{32})/(archive\.zip|all_pages\.pdf|settings\.json|manifest\.json)$", path)
            if m:
                jid, name = m.groups()
                if not JOB_FILE_RE.match(name):
                    return self.send_error_json("Недопустимое имя", 400)
                with LOCK:
                    job = load_job(jid) or {}
                doc_name = (job.get("doc") or {}).get("filename")
                if name == "archive.zip":
                    disk_name = job.get("archive_file") or "archive.zip"
                    fpath = path_in(JOBS, jid, disk_name)
                    if not os.path.isfile(fpath):
                        fpath = path_in(JOBS, jid, "archive.zip")
                    label = job.get("archive_name") or archive_filename(doc_name)
                    return self.send_file(fpath, label)
                if name == "all_pages.pdf":
                    label = job.get("all_pdf_name") or all_pdf_filename(doc_name)
                    return self.send_file(path_in(JOBS, jid, name), label)
                label = f"handwrite-{safe_doc_stem(doc_name)}-{name}"
                return self.send_file(path_in(JOBS, jid, name), label)
            return self.send_error_json("Страница не найдена", 404)
        except engine.EngineError as exc:
            return self.send_error_json(exc, 400)
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc()
            return self.send_error_json(f"Внутренняя ошибка: {exc}", 500)

    def do_DELETE(self):
        self._body_cache = None
        try:
            self.read_body()
            if not self.request_allowed(mutating=True):
                return self.send_error_json("Запрос отклонён.", 403)
            path = unquote(urlparse(self.path).path)
            m = re.match(r"^/api/fonts/([a-f0-9]{32})$", path)
            if m:
                return self.api_font_delete(m.group(1))
            if path == "/api/jobs":
                with LOCK:
                    removed = clear_jobs()
                    jobs = list_jobs()
                return self.send_json({"ok": True, "removed": removed, "jobs": jobs})
            m = re.match(r"^/api/jobs/([a-f0-9]{32})$", path)
            if m:
                with LOCK:
                    delete_job(m.group(1))
                    jobs = list_jobs()
                return self.send_json({"ok": True, "deleted": m.group(1), "jobs": jobs})
            return self.send_error_json("Страница не найдена", 404)
        except engine.EngineError as exc:
            return self.send_error_json(exc, 400)
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc()
            return self.send_error_json(f"Внутренняя ошибка: {exc}", 500)

    def do_POST(self):
        self._body_cache = None
        try:
            # Always consume the body, even for handlers that ignore it.  Stale
            # bytes on a keep-alive connection would corrupt the next request
            # line (the classic "{}POST /api/..." 501).
            self.read_body()
            if not self.request_allowed(mutating=True):
                return self.send_error_json("Запрос отклонён.", 403)
            path = unquote(urlparse(self.path).path)
            if path == "/api/upload":
                return self.api_upload()
            if path == "/api/text":
                return self.api_text()
            if path == "/api/demo":
                return self.api_demo()
            if path == "/api/fonts":
                return self.api_font_upload()
            m = re.match(r"^/api/fonts/([a-f0-9]{32})/variants$", path)
            if m:
                return self.api_font_variants(m.group(1))
            if path == "/api/preview":
                return self.api_preview()
            if path == "/api/generate":
                return self.api_generate()
            if path == "/api/shutdown":
                return self.api_shutdown()
            return self.send_error_json("Страница не найдена", 404)
        except engine.NoTextError as exc:
            return self.send_error_json(exc, 422)
        except engine.EngineError as exc:
            return self.send_error_json(exc, 400)
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc()
            return self.send_error_json(f"Внутренняя ошибка: {exc}", 500)

    # -- static -----------------------------------------------------------

    def serve_static(self, rel):
        rel = rel.replace("\\", "/").lstrip("/")
        base = os.path.abspath(WEB)
        full = os.path.abspath(os.path.join(base, rel))
        if not (full == base or full.startswith(base + os.sep)) or not os.path.isfile(full):
            return self.send_error_json("Файл не найден", 404)
        with open(full, "rb") as f:
            blob = f.read()
        ctype = content_type(full)
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(blob)))
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(blob)

    def serve_specimen(self, fid):
        p = font_path(fid)
        if not p:
            return self.send_error_json("Шрифт не найден", 404)
        info = font_info(fid)
        key = "%s_%d" % (fid, int(os.path.getmtime(p)))
        cache_path = os.path.join(CACHE, "specimen_%s.svg" % key)
        if not os.path.exists(cache_path):
            svg = engine.render_specimen(p)
            with open(cache_path, "w", encoding="utf-8") as f:
                f.write(svg)
        with open(cache_path, "rb") as f:
            blob = f.read()
        self.send_bytes(blob, "image/svg+xml; charset=utf-8")

    # -- API --------------------------------------------------------------

    def api_upload(self):
        data = self.read_json_body()
        filename = str(data.get("filename") or "document.docx")
        raw = data.get("data") or ""
        if not raw:
            raise engine.EngineError("Файл не передан.")
        try:
            blob = base64.b64decode(str(raw).split(",")[-1], validate=True)
        except Exception as exc:  # noqa: BLE001
            raise engine.EngineError(f"Не удалось декодировать файл: {exc}") from exc
        if len(blob) > 32 * 1024 * 1024:
            raise engine.EngineError("Файл больше 32 МБ. Разделите документ.")
        meta = store_document(filename, blob)
        return self.send_json({"ok": True, "doc": meta})

    def api_text(self):
        data = self.read_json_body()
        text = str(data.get("text") or "")
        title = str(data.get("title") or "")
        doc_id = str(data.get("doc_id") or "") or None
        meta = store_text_document(text, title=title, doc_id=doc_id)
        return self.send_json({"ok": True, "doc": meta})

    def api_demo(self):
        src = os.path.join(SAMPLES, "demo.docx")
        if not os.path.exists(src):
            raise engine.EngineError("Демонстрационный файл не найден.")
        # Reuse the already uploaded demo instead of copying it on every click.
        marker = os.path.join(DATA, "demo.json")
        known = read_json(marker, {}) or {}
        doc_id = str(known.get("id") or "")
        if ID_RE.match(doc_id) and known.get("mtime") == os.path.getmtime(src):
            meta = doc_meta(doc_id)
            if meta:
                return self.send_json({"ok": True, "doc": meta})
        with open(src, "rb") as f:
            blob = f.read()
        meta = store_document("Демо - рукописный лист.docx", blob)
        write_json(marker, {"id": meta["id"], "mtime": os.path.getmtime(src)})
        return self.send_json({"ok": True, "doc": meta})

    def api_font_upload(self):
        data = self.read_json_body()
        filename = str(data.get("filename") or "font.svg")
        if not filename.lower().endswith(".svg"):
            raise engine.EngineError("Нужен однолинейный SVG-шрифт (SVG Font).")
        raw = data.get("data") or ""
        try:
            blob = base64.b64decode(str(raw).split(",")[-1], validate=True)
        except Exception as exc:  # noqa: BLE001
            raise engine.EngineError(f"Не удалось декодировать шрифт: {exc}") from exc
        if len(blob) > 8 * 1024 * 1024:
            raise engine.EngineError("SVG-шрифт больше 8 МБ.")
        fid = uid()
        path = os.path.join(CUSTOM_FONTS, fid + ".svg")
        with open(path, "wb") as f:
            f.write(blob)
        try:
            font = engine.Font(path)
            info = font.stats()
        except Exception:
            try:
                os.remove(path)
            except OSError:
                pass
            raise
        name = os.path.splitext(safe_name(filename))[0] or font.family
        write_json(os.path.join(CUSTOM_FONTS, fid + ".json"), {
            "name": name, "family": font.family, "created": now(),
            **info,
        })
        return self.send_json({"ok": True, "font": font_info(fid)})

    def api_font_delete(self, fid):
        if not ID_RE.match(fid or "") or not font_path(fid):
            raise engine.EngineError("Встроенный шрифт нельзя удалить.")
        removed = 0
        for suffix in (".svg", ".json", ".variants.json"):
            p = path_in(CUSTOM_FONTS, fid + suffix)
            if p and os.path.exists(p):
                try:
                    os.remove(p)
                    removed += 1
                except OSError as exc:
                    raise engine.EngineError(f"Не удалось удалить шрифт: {exc}") from exc
        if not removed:
            raise engine.EngineError("Шрифт не найден.")
        with LOCK:
            FONT_CACHE.pop(fid, None)
        return self.send_json({"ok": True, "deleted": fid})

    def api_font_variants(self, fid):
        if not ID_RE.match(fid or "") or not font_path(fid):
            raise engine.EngineError("Варианты можно добавлять только своим шрифтам.")
        data = self.read_json_body()
        raw = data.get("data") or ""
        try:
            blob = base64.b64decode(str(raw).split(",")[-1], validate=True)
        except Exception as exc:  # noqa: BLE001
            raise engine.EngineError(f"Не удалось декодировать JSON: {exc}") from exc
        if len(blob) > 4 * 1024 * 1024:
            raise engine.EngineError("Файл вариантов больше 4 МБ.")
        try:
            obj = json.loads(blob.decode("utf-8"))
        except Exception as exc:  # noqa: BLE001
            raise engine.EngineError(f"Некорректный JSON вариантов: {exc}") from exc
        payload = validate_variants_payload(obj)
        write_json(os.path.join(CUSTOM_FONTS, fid + ".variants.json"), payload)
        with LOCK:
            FONT_CACHE.pop(fid, None)
        return self.send_json({"ok": True, "font": font_info(fid)})

    def api_preview(self):
        data = self.read_json_body()
        doc_id = str(data.get("doc_id") or "")
        font_id = str(data.get("font_id") or "czizh")
        if not ID_RE.match(doc_id):
            raise engine.EngineError("Сначала загрузите документ.")
        src = None
        for ext in (".docx", ".pdf", ".odt", ".md", ".txt"):
            p = os.path.join(UPLOADS, doc_id, "source" + ext)
            if os.path.exists(p):
                src = p
                break
        if not src:
            raise engine.EngineError("Документ не найден. Загрузите его заново.")
        fp = font_path(font_id)
        if not fp:
            raise engine.EngineError("Шрифт не найден.")
        cfg = engine.Config.from_dict(data.get("config"))
        prepared = engine.prepare(src, fp, cfg)
        page = int(data.get("page") or 1)
        page = max(1, min(page, prepared.page_count))
        t0 = time.time()
        r = engine.render_page(prepared, page, guides=bool(data.get("guides", True)))
        return self.send_json({
            "ok": True,
            "svg": r["svg"],
            "page": page,
            "page_w": r["page_w"],
            "page_h": r["page_h"],
            "transform": r["transform"],
            "pages_total": prepared.page_count,
            "page_stats": r["stats"],
            "info": prepared.info,
            "warnings": prepared.warnings,
            "missing": prepared.missing,
            "doc": doc_meta(doc_id),
            "font": font_info(font_id),
            "elapsed_ms": int((time.time() - t0) * 1000),
        })

    def api_generate(self):
        data = self.read_json_body()
        doc_id = str(data.get("doc_id") or "")
        font_id = str(data.get("font_id") or "czizh")
        if not ID_RE.match(doc_id) or not doc_meta(doc_id):
            raise engine.EngineError("Сначала загрузите документ.")
        if not font_path(font_id):
            raise engine.EngineError("Шрифт не найден.")
        cfg = engine.Config.from_dict(data.get("config"))
        formats = data.get("formats") or {}
        clean = {
            "svg": bool(formats.get("svg", True)),
            "gcode": bool(formats.get("gcode", True)),
            "pdf": bool(formats.get("pdf", True)),
            "zip": bool(formats.get("zip", True)),
        }
        if not any((clean["svg"], clean["gcode"], clean["pdf"])):
            raise engine.EngineError("Выберите хотя бы один формат.")
        job = start_job(doc_id, font_id, cfg, str(data.get("pages") or ""), clean)
        return self.send_json({"ok": True, "job": self.public_job(job)})

    def api_shutdown(self):
        if self.client_address[0] not in ("127.0.0.1", "::1"):
            raise engine.EngineError("Выключение разрешено только с локального компьютера.")
        self.send_json({"ok": True, "message": "PERO stopped"})

        def stop():
            # Let the HTTP response reach the browser before serve_forever ends.
            time.sleep(0.25)
            self.server.shutdown()

        threading.Thread(target=stop, daemon=True).start()
        print("[shutdown] PERO stopped from %s" % (self.client_address[0],), flush=True)

    def public_job(self, job):
        jid = job.get("id")
        out = dict(job)
        pages = []
        for p in job.get("pages", []):
            q = dict(p)
            files = {}
            for k, fn in (p.get("files") or {}).items():
                files[k] = "/api/jobs/%s/pages/%s" % (jid, fn)
            q["files"] = files
            pages.append(q)
        out["pages"] = pages
        return out


def make_server(host="127.0.0.1", port=0):
    """Create the local HTTP server; port=0 picks a free port for the desktop app."""
    httpd = ThreadingHTTPServer((host, port), Handler)
    httpd.daemon_threads = True
    return httpd


def main():
    import argparse
    ap = argparse.ArgumentParser(description="Handwrite-plot handwriting plotter app")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--strict-port", action="store_true",
                    help="fail instead of trying the next ports (used by the desktop shell)")
    args = ap.parse_args()
    try:
        removed = prune_old_data()
        if removed:
            print(f"pruned {removed} old upload/job folders (HANDWRITE_KEEP_DAYS={KEEP_DAYS:g})")
        trimmed = prune_job_buffer()
        if trimmed:
            print(f"pruned {trimmed} excess job folders (HANDWRITE_MAX_JOBS={MAX_JOBS})")
    except Exception:  # noqa: BLE001
        traceback.print_exc()
    httpd = None
    used_port = args.port
    tries = 1 if args.strict_port else 10
    for port in range(args.port, args.port + tries):
        try:
            httpd = make_server(args.host, port)
            used_port = port
            break
        except OSError as exc:
            print(f"port {port} is busy ({exc}); trying {port + 1}")
    if httpd is None:
        if args.strict_port:
            print(f"port {args.port} is busy", flush=True)
            raise SystemExit(3)
        raise SystemExit("No free port in range %d..%d" % (args.port, args.port + 9))
    httpd.daemon_threads = True
    url = "http://%s:%d" % (args.host, used_port)
    print("=" * 64)
    print("  Handwrite-plot - рукописные листы для плоттера")
    print("  " + url)
    print("  Ctrl+C - остановить")
    print("=" * 64)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped")
    finally:
        httpd.server_close()


if __name__ == "__main__":
    main()
