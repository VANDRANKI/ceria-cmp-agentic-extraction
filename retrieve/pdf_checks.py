"""PDF integrity checks.

Downloads are checked for file size, header integrity and corruption. A file passes when it
is larger than the configured minimum, starts with the %PDF- header and ends with an %%EOF
marker. The SHA-256 checksum is recorded so that the same file can be identified later.
"""

import hashlib
from pathlib import Path


def check_pdf(path: Path, min_bytes: int) -> dict:
    """Return the size, header, end marker and checksum of a PDF, and whether it passes."""
    result = {"path": str(path), "size_bytes": 0, "header_ok": False, "eof_ok": False,
              "sha256": "", "ok": False, "problem": ""}
    if not path.is_file():
        result["problem"] = "missing"
        return result
    data = path.read_bytes()
    result["size_bytes"] = len(data)
    result["header_ok"] = data[:1024].lstrip().startswith(b"%PDF-")
    result["eof_ok"] = b"%%EOF" in data[-2048:]
    result["sha256"] = hashlib.sha256(data).hexdigest()
    if len(data) < min_bytes:
        result["problem"] = "too small"
    elif not result["header_ok"]:
        result["problem"] = "no PDF header"
    elif not result["eof_ok"]:
        result["problem"] = "truncated or corrupted, no %%EOF marker"
    result["ok"] = not result["problem"]
    return result
