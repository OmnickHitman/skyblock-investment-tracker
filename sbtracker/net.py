"""HTTP helper and the two rate limiters (Coflnet + Hypixel)."""
from __future__ import annotations

import json
import math
import threading
import time
import urllib.error
import urllib.request
from collections import deque
from pathlib import Path

USER_AGENT = "SkyblockInvestmentTracker/2.0 (desktop app)"


class ApiError(Exception):
    """A request failed with a message that can be shown to the user."""


class RateLimited(ApiError):
    def __init__(self, seconds: int, message: str):
        super().__init__(message)
        self.seconds = max(1, int(seconds))


def http_request(url: str, headers: dict | None = None, timeout: float = 20):
    """GET url -> (status, parsed_json_or_None, headers). Never raises on HTTP status codes."""
    h = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    h.update(headers or {})
    req = urllib.request.Request(url, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            status, body, rh = r.status, r.read(), r.headers
    except urllib.error.HTTPError as e:
        status, rh = e.code, e.headers
        try:
            body = e.read()
        except Exception:
            body = b""
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        reason = getattr(e, "reason", e)
        raise ApiError(f"Couldn't connect ({reason}). Check your internet connection.")
    data = None
    if body:
        try:
            data = json.loads(body.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            data = None
    return status, data, rh


class SlidingLimiter:
    """Blocking limiter: waits until a request fits every (window_seconds, max_requests) rule.

    Used for Coflnet (30 req / 10 s and 100 req / min per IP; they ask for ~1 req/s)."""

    def __init__(self, rules, min_gap: float = 0.0):
        self.rules = rules
        self.min_gap = min_gap
        self.stamps: deque[float] = deque()
        self.lock = threading.Lock()

    def acquire(self):
        longest = max(w for w, _ in self.rules)
        while True:
            with self.lock:
                now = time.monotonic()
                while self.stamps and now - self.stamps[0] > longest:
                    self.stamps.popleft()
                wait = 0.0
                if self.stamps:
                    wait = max(wait, self.stamps[-1] + self.min_gap - now)
                for window, limit in self.rules:
                    inside = [t for t in self.stamps if now - t < window]
                    if len(inside) >= limit:
                        wait = max(wait, inside[0] + window - now)
                if wait <= 0:
                    self.stamps.append(now)
                    return
            time.sleep(min(wait, 5))


class HypixelBudget:
    """Keeps this app well under Hypixel's personal-key limit.

    * At most LIMIT requests per clock minute (resets at hh:mm:00). If the budget is used up,
      requests are refused (RateLimited) until the next minute instead of being sent.
    * Hypixel's own RateLimit-Remaining / RateLimit-Reset headers are read on every response;
      if the key is nearly exhausted (e.g. other apps use the same key) or a 429 comes back,
      all requests pause until Hypixel says the window resets.
    * State is saved to disk, so restarting the app doesn't reset the counter.
    """

    LIMIT = 50
    SERVER_RESERVE = 5  # stop when Hypixel says only this many requests remain

    def __init__(self, state_file: Path | None = None, limit: int | None = None):
        self.limit = limit or self.LIMIT
        self.file = state_file
        self.lock = threading.Lock()
        self.minute = 0
        self.count = 0
        self.block_until = 0.0
        self.block_reason = ""
        self.server_remaining: int | None = None
        self.server_limit: int | None = None
        self.total = 0
        self._load()

    # ---- persistence -------------------------------------------------------
    def _load(self):
        if not self.file or not self.file.exists():
            return
        try:
            d = json.loads(self.file.read_text("utf-8"))
            self.minute, self.count = int(d.get("minute", 0)), int(d.get("count", 0))
            self.block_until = float(d.get("block_until", 0))
            self.block_reason = d.get("block_reason", "")
            self.total = int(d.get("total", 0))
        except Exception:
            pass

    def _save(self):
        if not self.file:
            return
        try:
            self.file.write_text(json.dumps({"minute": self.minute, "count": self.count,
                                             "block_until": self.block_until,
                                             "block_reason": self.block_reason,
                                             "total": self.total}), "utf-8")
        except OSError:
            pass

    # ---- core --------------------------------------------------------------
    @staticmethod
    def _now() -> float:
        return time.time()

    def acquire(self):
        """Reserve one request or raise RateLimited."""
        with self.lock:
            now = self._now()
            if self.block_until > now:
                secs = math.ceil(self.block_until - now)
                raise RateLimited(secs, f"{self.block_reason or 'Hypixel API paused'}. "
                                        f"Try again in {secs}s.")
            minute = int(now // 60)
            if minute != self.minute:
                self.minute, self.count = minute, 0
            if self.count >= self.limit:
                secs = math.ceil(60 - (now % 60))
                raise RateLimited(secs, f"Hypixel API limit reached ({self.limit} requests this minute). "
                                        f"Requests are paused — try again in {secs}s.")
            self.count += 1
            self.total += 1
            self._save()

    def on_response(self, status: int, headers):
        """Read Hypixel's rate-limit headers and pause early if needed."""
        def header_int(name):
            try:
                v = headers.get(name) if headers is not None else None
                return int(float(v)) if v is not None else None
            except (TypeError, ValueError):
                return None

        remaining, reset = header_int("RateLimit-Remaining"), header_int("RateLimit-Reset")
        limit = header_int("RateLimit-Limit")
        with self.lock:
            now = self._now()
            if remaining is not None:
                self.server_remaining = remaining
            if limit is not None:
                self.server_limit = limit
            if status == 429:
                wait = header_int("Retry-After") or reset or 60
                self.block_until = now + wait
                self.block_reason = "Hypixel says this key hit its rate limit"
            elif remaining is not None and remaining <= self.SERVER_RESERVE:
                self.block_until = now + (reset or 60)
                self.block_reason = "Your API key is nearly at Hypixel's limit (other apps may be using it)"
            self._save()

    def status(self) -> dict:
        with self.lock:
            now = self._now()
            used = self.count if int(now // 60) == self.minute else 0
            blocked = max(0, math.ceil(self.block_until - now))
            return {"used": used, "limit": self.limit, "reset_in": math.ceil(60 - (now % 60)),
                    "blocked_for": blocked, "reason": self.block_reason if blocked else "",
                    "server_remaining": self.server_remaining, "server_limit": self.server_limit}
