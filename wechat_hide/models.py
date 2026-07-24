from __future__ import annotations

import urllib.request
from pathlib import Path

from .config import DETECT_MODEL, DETECT_URLS, MODELS_DIR


def _download(urls: list[str], dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".tmp")
    last_error: Exception | None = None
    for url in urls:
        try:
            print(f"Downloading {dest.name} ...")
            print(f"  from {url}")
            req = urllib.request.Request(url, headers={"User-Agent": "wechat-hide/1.0"})
            with urllib.request.urlopen(req, timeout=120) as resp, open(tmp, "wb") as out:
                while True:
                    chunk = resp.read(1024 * 256)
                    if not chunk:
                        break
                    out.write(chunk)
            if tmp.stat().st_size < 10_000:
                raise RuntimeError(f"Downloaded file too small: {tmp.stat().st_size} bytes")
            tmp.replace(dest)
            print(f"Saved {dest} ({dest.stat().st_size} bytes)")
            return
        except Exception as exc:  # noqa: BLE001 - try next mirror
            last_error = exc
            print(f"  failed: {exc}")
            if tmp.exists():
                tmp.unlink(missing_ok=True)
    raise RuntimeError(f"Unable to download {dest.name}. Last error: {last_error}")


def ensure_models() -> Path:
    """Download YuNet face detection ONNX if missing."""
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    if not DETECT_MODEL.exists():
        _download(DETECT_URLS, DETECT_MODEL)
    return DETECT_MODEL
