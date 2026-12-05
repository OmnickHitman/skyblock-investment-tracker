"""Minimal NBT reader for Hypixel inventory data (base64 -> gzip -> NBT)."""
from __future__ import annotations

import base64
import gzip
import io
import struct


class NBTError(Exception):
    pass


def _read(fmt: str, f):
    size = struct.calcsize(fmt)
    data = f.read(size)
    if len(data) != size:
        raise NBTError("unexpected end of data")
    return struct.unpack(fmt, data)[0]


def _string(f) -> str:
    n = _read(">H", f)
    return f.read(n).decode("utf-8", errors="replace")


def _payload(tag: int, f, depth: int = 0):
    if depth > 64:
        raise NBTError("nesting too deep")
    if tag == 1:
        return _read(">b", f)
    if tag == 2:
        return _read(">h", f)
    if tag == 3:
        return _read(">i", f)
    if tag == 4:
        return _read(">q", f)
    if tag == 5:
        return _read(">f", f)
    if tag == 6:
        return _read(">d", f)
    if tag == 7:
        n = _read(">i", f)
        return f.read(n)
    if tag == 8:
        return _string(f)
    if tag == 9:
        sub, n = _read(">b", f), _read(">i", f)
        return [_payload(sub, f, depth + 1) for _ in range(max(n, 0))]
    if tag == 10:
        out = {}
        while True:
            t = _read(">b", f)
            if t == 0:
                return out
            name = _string(f)
            out[name] = _payload(t, f, depth + 1)
    if tag == 11:
        n = _read(">i", f)
        return [_read(">i", f) for _ in range(n)]
    if tag == 12:
        n = _read(">i", f)
        return [_read(">q", f) for _ in range(n)]
    raise NBTError(f"unknown tag type {tag}")


def parse(raw: bytes) -> dict:
    f = io.BytesIO(raw)
    t = _read(">b", f)
    if t != 10:
        raise NBTError("root is not a compound")
    _string(f)
    return _payload(10, f)


def decode_inventory(b64: str) -> list[dict]:
    """Hypixel 'data' string -> list of item compounds (empty slots are {})."""
    raw = base64.b64decode(b64)
    try:
        raw = gzip.decompress(raw)
    except OSError:
        pass  # not gzipped
    root = parse(raw)
    items = root.get("i", [])
    return items if isinstance(items, list) else []
