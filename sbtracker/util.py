"""Small formatting / parsing helpers shared across the app."""
from __future__ import annotations

import re

_COLOR_CODES = re.compile(r"§.")

RARITIES = ["COMMON", "UNCOMMON", "RARE", "EPIC", "LEGENDARY", "MYTHIC",
            "DIVINE", "SPECIAL", "VERY SPECIAL", "ULTIMATE", "ADMIN"]


def strip_codes(text: str) -> str:
    """Remove Minecraft '§x' formatting codes."""
    return _COLOR_CODES.sub("", text or "").strip()


def fmt_coins(n, signed: bool = False) -> str:
    """1234567 -> '1.23M'. None -> '—'."""
    if n is None:
        return "—"
    sign = "-" if n < 0 else ("+" if signed and n > 0 else "")
    a = abs(n)
    for div, suf in ((1e12, "T"), (1e9, "B"), (1e6, "M"), (1e3, "k")):
        if a >= div:
            return f"{sign}{(a / div):.2f}".rstrip("0").rstrip(".") + suf
    s = f"{a:,.2f}".rstrip("0").rstrip(".")
    return f"{sign}{s or '0'}"


def fmt_pct(p, signed: bool = True) -> str:
    if p is None:
        return "—"
    return f"{p:+.1f}%" if signed else f"{p:.1f}%"


def fmt_qty(q) -> str:
    return f"{q:,.0f}" if float(q).is_integer() else f"{q:,.2f}"


def parse_coins(text: str) -> float:
    """Accepts '45m', '1.2b', '250k', '1,500,000'. Raises ValueError."""
    t = str(text).strip().lower().replace(",", "").replace("_", "").replace(" ", "")
    if not t:
        raise ValueError("empty")
    mult = 1.0
    if t[-1] in "kmbt":
        mult = {"k": 1e3, "m": 1e6, "b": 1e9, "t": 1e12}[t[-1]]
        t = t[:-1]
    value = float(t) * mult
    if value < 0:
        raise ValueError("negative")
    return value


def raw_coins(n: float | None) -> str:
    """A number formatted for an input box (no scientific notation)."""
    if n is None:
        return ""
    return f"{n:.2f}".rstrip("0").rstrip(".")


def tone(v) -> str | None:
    if v is None or abs(v) < 1e-9:
        return None
    return "pos" if v > 0 else "neg"


def pick_unit(maxabs: float):
    for div, suf in ((1e9, "B"), (1e6, "M"), (1e3, "k")):
        if maxabs >= div:
            return div, suf
    return 1.0, ""


def rarity_from_lore(lore: list[str]) -> str:
    """Skyblock puts the rarity in the last non-empty lore line, e.g. 'LEGENDARY SWORD'."""
    for line in reversed(lore or []):
        clean = strip_codes(line).upper()
        if not clean:
            continue
        for r in sorted(RARITIES, key=len, reverse=True):
            if clean.startswith(r) or clean.startswith("A " + r) or f" {r} " in f" {clean} ":
                return r
        break
    return ""


UUID_RE = re.compile(r"^[0-9a-fA-F]{8}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{12}$")
NAME_RE = re.compile(r"^[A-Za-z0-9_]{1,16}$")


def is_uuid(text: str) -> bool:
    return bool(UUID_RE.match(text.strip()))


def dashed_uuid(u: str) -> str:
    u = u.replace("-", "").lower()
    return f"{u[:8]}-{u[8:12]}-{u[12:16]}-{u[16:20]}-{u[20:]}"
