"""SkyCofl (Coflnet) price API + the searchable item catalog."""
from __future__ import annotations

import json
import re
import statistics
import threading
import time
import urllib.parse
from collections import defaultdict
from pathlib import Path

from .net import ApiError, SlidingLimiter, http_request

API = "https://sky.coflnet.com/api"
HYPIXEL_ITEMS = "https://api.hypixel.net/v2/resources/skyblock/items"  # no key needed

# Coflnet: 30 req / 10 s and 100 req / min per IP. Stay comfortably below both, sequentially.
limiter = SlidingLimiter([(10, 20), (60, 80)], min_gap=0.7)


def _get(path: str, timeout: float = 20, retries: int = 3):
    for attempt in range(retries):
        limiter.acquire()
        status, data, headers = http_request(API + path, timeout=timeout)
        if status == 200:
            return data
        if status == 429:
            try:
                wait = float(headers.get("Retry-After", "10"))
            except (TypeError, ValueError):
                wait = 10.0
            time.sleep(min(wait, 30))
            continue
        if status == 404:
            raise ApiError("Item not found on Coflnet (check the item tag)")
        if status >= 500 and attempt < retries - 1:
            time.sleep(2)
            continue
        raise ApiError(f"Coflnet error {status}")
    raise ApiError("Coflnet is rate limiting requests — try again in a minute")


def fetch_history(tag: str, duration: str):
    return _get(f"/item/price/{urllib.parse.quote(tag, safe='')}/history/{duration}")


def search_live(term: str):
    data = _get(f"/item/search/{urllib.parse.quote(term, safe='')}", timeout=8, retries=1)
    out = []
    for d in data if isinstance(data, list) else []:
        if isinstance(d, dict):
            name = d.get("name") or d.get("text") or d.get("itemName")
            tag = d.get("tag") or d.get("id") or d.get("itemTag")
            if name and tag:
                out.append((str(name), str(tag), str(d.get("tier") or "")))
    return out


def summarize(entries, mode: str):
    """Coflnet history entries -> (price, avg daily volume) or (None, None)."""
    rows = []
    for e in entries if isinstance(entries, list) else []:
        if not isinstance(e, dict):
            continue
        avg = e.get("avg", e.get("average", e.get("price")))
        if avg is None:
            continue
        t = str(e.get("time") or e.get("timestamp") or "")
        rows.append((t, float(avg), float(e.get("volume") or 0)))
    if not rows:
        return None, None
    rows.sort(key=lambda r: r[0])
    if mode == "latest":
        price = rows[-1][1]
    elif mode == "median":
        price = statistics.median(r[1] for r in rows)
    else:  # volume-weighted average
        vol = sum(r[2] for r in rows)
        price = sum(r[1] * r[2] for r in rows) / vol if vol > 0 else statistics.fmean(r[1] for r in rows)
    per_day = defaultdict(float)
    for t, _, v in rows:
        per_day[t[:10]] += v
    return price, sum(per_day.values()) / len(per_day)


# ----------------------------------------------------------------------------
# Item catalog: every Skyblock item name + tag, cached locally for instant search
# ----------------------------------------------------------------------------
def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9 ]+", "", s.lower().replace("_", " ")).strip()


class ItemCatalog:
    MAX_AGE = 3 * 24 * 3600

    def __init__(self, cache_file: Path):
        self.file = cache_file
        self.items: list[tuple[str, str, str]] = []  # (name, tag, tier)
        self.fetched = 0.0
        self.source = ""
        self.lock = threading.Lock()
        self._loading = False
        self._load_cache()

    def _load_cache(self):
        try:
            d = json.loads(self.file.read_text("utf-8"))
            self.items = [tuple(x) for x in d.get("items", [])]
            self.fetched, self.source = float(d.get("fetched", 0)), d.get("source", "")
        except Exception:
            pass

    @property
    def stale(self) -> bool:
        return not self.items or time.time() - self.fetched > self.MAX_AGE

    def refresh(self):
        """Blocking (run in a worker thread). Tries Coflnet's list, then Hypixel's item resource."""
        if self._loading:
            return
        self._loading = True
        try:
            items, source = [], ""
            try:
                data = _get("/items", timeout=25, retries=1)
                for d in data if isinstance(data, list) else []:
                    if isinstance(d, dict):
                        tag = d.get("tag") or d.get("id")
                        name = d.get("name") or d.get("itemName")
                        if tag and name:
                            items.append((str(name), str(tag), str(d.get("tier") or "")))
                source = "SkyCofl"
            except ApiError:
                pass
            if len(items) < 500:
                st, data, _ = http_request(HYPIXEL_ITEMS, timeout=25)
                if st == 200 and isinstance(data, dict):
                    items = [(d.get("name", ""), d.get("id", ""), d.get("tier", "") or "")
                             for d in data.get("items", []) if d.get("id") and d.get("name")]
                    source = "Hypixel"
            if items:
                seen, uniq = set(), []
                for name, tag, tier in items:
                    if tag not in seen:
                        seen.add(tag)
                        uniq.append((name, tag, tier))
                with self.lock:
                    self.items, self.fetched, self.source = uniq, time.time(), source
                self.file.write_text(json.dumps({"fetched": self.fetched, "source": source,
                                                 "items": uniq}), "utf-8")
        finally:
            self._loading = False

    def search(self, term: str, limit: int = 40):
        q = _norm(term)
        if not q:
            return []
        qtag = term.strip().upper().replace(" ", "_")
        scored = []
        with self.lock:
            for name, tag, tier in self.items:
                n = _norm(name)
                if n == q or tag == qtag:
                    s = 0
                elif n.startswith(q):
                    s = 1
                elif f" {q}" in f" {n}":
                    s = 2
                elif q in n:
                    s = 3
                elif qtag in tag:
                    s = 4
                else:
                    continue
                scored.append((s, len(name), name, tag, tier))
        scored.sort()
        return [(n, t, r) for _, _, n, t, r in scored[:limit]]

    def name_for(self, tag: str) -> str | None:
        with self.lock:
            for name, t, _ in self.items:
                if t == tag:
                    return name
        return None
