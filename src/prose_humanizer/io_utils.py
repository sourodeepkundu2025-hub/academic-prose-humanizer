"""Cross-platform UTF-8 I/O, atomic file writes, and SHA-256 hashing helpers."""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Any


def configure_utf8_stdio() -> None:
    """Ensure UTF-8 stdout/stderr/stdin on Windows without crashing on redirected streams."""
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def canonicalize_plain(text: str) -> str:
    """Canonical whitespace-normalized plain text for cross-format lock comparison."""
    s = text.replace("\r\n", "\n").replace("\r", "\n")
    s = re.sub(r"\s+", " ", s).strip()
    return s


def canonical_sha256(text: str) -> str:
    return sha256_text(canonicalize_plain(text))


def read_text_utf8(path: str | Path) -> str:
    p = Path(path)
    return p.read_text(encoding="utf-8-sig")


def read_json(path: str | Path) -> Any:
    return json.loads(read_text_utf8(path))


def atomic_write_bytes(path: str | Path, data: bytes) -> Path:
    dest = Path(path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{dest.name}.", suffix=".tmp", dir=str(dest.parent))
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_name, dest)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
    return dest


def atomic_write_text(path: str | Path, text: str) -> Path:
    return atomic_write_bytes(path, text.encode("utf-8"))


def atomic_write_json(path: str | Path, payload: Any, indent: int = 2) -> Path:
    serialized = json.dumps(payload, indent=indent, ensure_ascii=False) + "\n"
    return atomic_write_text(path, serialized)
