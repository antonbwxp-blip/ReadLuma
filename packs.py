"""Verified optional downloads. This module does no networking on import."""

import hashlib
from functools import lru_cache
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
DATA = Path(os.getenv("READLUMA_DATA") or ROOT.parent / "Data").resolve()
TEMP = DATA / "Temp"
CACHE = DATA / "Downloads"
MANIFEST = json.loads((ROOT / "assets.json").read_text("utf-8"))
FILES = MANIFEST["files"]
MODEL = "onnx/model_quantized.onnx"
CONVERTER = "converter"
VOICES = sorted(Path(name).stem for name in FILES if name.startswith("voices/"))
BASE = (
    "https://huggingface.co/onnx-community/Kokoro-82M-v1.0-ONNX/resolve/"
    + MANIFEST["revision"]
    + "/"
)
CALIBRE = "https://github.com/kovidgoyal/calibre/releases/download/v9.21.0/calibre-portable-installer-9.21.0.exe"
CONVERTER_DIR = CACHE / "calibre-9.21.0"
EXE = CONVERTER_DIR / "ebook-convert.exe"


def voice_key(voice):
    if voice not in VOICES:
        raise ValueError("Unknown voice")
    return "voices/" + voice + ".bin"


def destination(key):
    if key not in FILES:
        raise ValueError("Unrecognized download")
    if key == CONVERTER:
        return CACHE / "calibre-9.21.0.archive"
    return CACHE / MANIFEST["revision"][:12] / key


def check_bytes(key, data):
    if hashlib.sha256(data).hexdigest() != FILES[key]["sha256"]:
        raise ValueError("File integrity check failed. Please download again.")
    return data


def verified_file(key, path):
    if not path.is_file() or path.stat().st_size != FILES[key]["size"]:
        return False
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest() == FILES[key]["sha256"]


@lru_cache(maxsize=64)
def _checked(key, path, mtime_ns):
    return verified_file(key, path)


def installed(key):
    if key == CONVERTER:
        return EXE.is_file() and (CONVERTER_DIR / ".complete").is_file()
    p = destination(key)
    return p.is_file() and _checked(key, p, p.stat().st_mtime_ns)


def required(voice, all_voices=False):
    if voice == CONVERTER:
        return [] if installed(CONVERTER) else [CONVERTER]
    keys = [MODEL, voice_key(voice)]
    if all_voices:
        keys.extend(voice_key(v) for v in VOICES if v != voice)
    return [k for k in keys if not installed(k)]


def remaining(key):
    path = destination(key)
    size = FILES[key]["size"]
    if (
        key == CONVERTER
        and path.is_file()
        and _checked(key, path, path.stat().st_mtime_ns)
    ):
        return 0
    part = path.with_suffix(".partial")
    if part.exists():
        count = part.stat().st_size
        if count < size:
            return size - count
        if _checked(key, part, part.stat().st_mtime_ns):
            return 0
    return size


def request(url, offset):
    from urllib.request import build_opener, HTTPRedirectHandler, Request

    class Secure(HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, target):
            if not target.lower().startswith("https://"):
                raise ValueError("Download redirected to an insecure address.")
            return super().redirect_request(req, fp, code, msg, headers, target)

    headers = {"User-Agent": "ReadLuma/1.0", "Accept-Encoding": "identity"}
    if offset:
        headers["Range"] = f"bytes={offset}-"
    return build_opener(Secure()).open(Request(url, headers=headers), timeout=30)


def retrieve(key, report):
    from urllib.error import HTTPError

    path = destination(key)
    path.parent.mkdir(exist_ok=True, parents=True)
    if verified_file(key, path):
        return path
    url = CALIBRE if key == CONVERTER else BASE + key + "?download=true"
    part = path.with_suffix(".partial")
    total = FILES[key]["size"]
    if part.exists() and part.stat().st_size >= total:
        if verified_file(key, part):
            part.replace(path)
            return path
        part.unlink()
    for attempt in range(3):
        start = part.stat().st_size if part.exists() else 0
        try:
            with request(url, start) as response:
                if response.status == 200:
                    start = 0
                elif response.status != 206 or not response.headers.get(
                    "Content-Range", ""
                ).startswith(f"bytes {start}-"):
                    raise ValueError("The server returned an unexpected file range.")
                with part.open("ab" if start else "wb") as f:
                    received = start
                    while data := response.read(128 * 1024):
                        received += len(data)
                        if received > total:
                            raise ValueError("Download exceeds the expected size.")
                        f.write(data)
                        report(received, total)
                if received != total:
                    raise OSError("Connection interrupted.")
            break
        except OSError as exc:
            if isinstance(exc, HTTPError) and exc.code in (403, 416) and start:
                part.unlink(missing_ok=True)
            if attempt == 2:
                raise
            time.sleep(attempt + 1)
    if not verified_file(key, part):
        part.unlink(missing_ok=True)
        raise ValueError("The download failed verification. Please try again.")
    part.replace(path)
    return path


def install(keys, emit):
    if not keys or any(k not in FILES for k in keys):
        raise ValueError("No downloads selected.")
    CACHE.mkdir(parents=True, exist_ok=True)
    needed = sum(remaining(k) for k in keys) + (
        1450000000 if CONVERTER in keys else 1000000
    )
    if shutil.disk_usage(CACHE).free < needed:
        raise ValueError("There isn't enough space for these downloads.")
    total = sum(FILES[k]["size"] for k in keys)
    done = 0
    for k in keys:
        label = (
            "Book converter"
            if k == CONVERTER
            else ("English speech model" if k == MODEL else Path(k).stem[3:].title())
        )

        def progress(n, size):
            emit(label, done + n, total)

        progress(FILES[k]["size"] - remaining(k), FILES[k]["size"])
        path = retrieve(k, progress)
        done += FILES[k]["size"]
        if k == CONVERTER:
            from unpack import unpack

            emit("Preparing the converter…", done, total)
            if not installed(CONVERTER):
                with tempfile.TemporaryDirectory(dir=CACHE, prefix="unpack-") as work:
                    out = Path(work) / "books"
                    unpack(path, out)
                    if not (out / "ebook-convert.exe").is_file():
                        raise ValueError("The converter package is incomplete.")
                    (out / ".complete").write_text(FILES[k]["sha256"])
                    if CONVERTER_DIR.exists():
                        CONVERTER_DIR.rename(
                            CACHE / ("incomplete-" + str(time.time_ns()))
                        )
                    out.rename(CONVERTER_DIR)
            path.unlink(missing_ok=True)
    emit("Ready", total, total)


if __name__ == "__main__":
    try:
        install(sys.argv[1:], lambda *args: print(json.dumps(args), flush=True))
    except Exception as e:
        print(json.dumps({"error": str(e)[:240]}), flush=True)
        sys.exit(1)
