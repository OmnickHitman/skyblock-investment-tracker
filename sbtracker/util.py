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


UNITS = {"coins": 1.0, "k": 1e3, "m": 1e6, "b": 1e9}
UNIT_LABELS = [("coins", "coins"), ("k", "thousands (k)"), ("m", "millions (M)"), ("b", "billions (B)")]
SUFFIX = {"k": 1e3, "m": 1e6, "b": 1e9, "t": 1e12}


def parse_coins(text: str, unit: str = "coins") -> float:
    """'45m', '1.2b', '250k', '1,500,000' -> coins. A plain number is multiplied by `unit`
    (coins / k / m / b). An explicit suffix always wins. Raises ValueError."""
    t = str(text).strip().lower().replace("_", "").replace(" ", "")
    explicit_coins = False
    for word, suf in (("thousand", "k"), ("million", "m"), ("mil", "m"), ("billion", "b"), ("bil", "b"),
                      ("coins", ""), ("coin", "")):
        if t.endswith(word):
            t = t[: -len(word)] + suf
            explicit_coins = suf == ""
            break
    if not t:
        raise ValueError("empty")
    if "," in t:
        if t.count(",") == 1 and "." not in t and len(t.split(",")[1]) not in (0, 3):
            t = t.replace(",", ".")  # European decimal comma, e.g. 12,5m
        else:
            t = t.replace(",", "")
    mult = 1.0 if explicit_coins else UNITS.get(unit, 1.0)
    if t[-1] in SUFFIX:
        mult = SUFFIX[t[-1]]
        t = t[:-1]
    value = float(t) * mult
    if value < 0 or value != value or value == float("inf"):
        raise ValueError("invalid")
    return value


def exact_coins(n: float) -> str:
    """12500000 -> '12,500,000'."""
    return f"{n:,.2f}".rstrip("0").rstrip(".")


def looks_like_wrong_unit(cost: float | None, price: float | None) -> bool:
    """True when a cost is tiny compared with the market price, e.g. 12.5 typed for 12.5M."""
    if cost is None or cost <= 0 or cost >= 10_000:
        return False
    if price is None:
        return cost < 1_000
    return price >= 100 * cost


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
