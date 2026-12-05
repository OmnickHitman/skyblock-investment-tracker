"""Data model: boards (portfolios) holding investments, persisted as JSON."""
from __future__ import annotations

import json
import os
import uuid
from collections import defaultdict
from dataclasses import asdict, dataclass, field, fields
from datetime import datetime
from pathlib import Path

BOARD_COLORS = ["#f2b632", "#a97cff", "#3fd0c9", "#ff7aa8", "#6aa5ff", "#9be36b"]


def new_id() -> str:
    return uuid.uuid4().hex


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


@dataclass
class Investment:
    id: str
    name: str
    tag: str
    qty: float
    cost_per: float | None          # None = cost not entered yet
    date: str = ""
    notes: str = ""
    sales: list = field(default_factory=list)  # [{"qty", "price", "date"}]
    price: float | None = None      # cached market price per unit
    volume: float | None = None     # cached average daily sales volume
    updated: str = ""
    rarity: str = ""
    source: str = ""                # e.g. "Ender Chest" when imported from a player

    @classmethod
    def from_dict(cls, d: dict) -> "Investment":
        names = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in d.items() if k in names})


@dataclass
class Board:
    id: str
    name: str
    kind: str = "blank"             # "blank" | "player"
    color: str = BOARD_COLORS[0]
    favorite: bool = False
    player_name: str = ""
    player_uuid: str = ""
    profile_id: str = ""
    profile_name: str = ""
    created: str = ""
    opened: str = ""
    last_refresh: str = ""
    investments: list = field(default_factory=list)
    history: list = field(default_factory=list)  # [{"t", "value", "cost"}]

    @classmethod
    def from_dict(cls, d: dict) -> "Board":
        names = {f.name for f in fields(cls)}
        b = cls(**{k: v for k, v in d.items() if k in names and k != "investments"})
        b.investments = [Investment.from_dict(x) for x in d.get("investments", [])]
        return b

    def to_dict(self) -> dict:
        d = asdict(self)
        d["history"] = self.history[-2000:]
        return d

    def find(self, iid: str) -> Investment | None:
        return next((i for i in self.investments if i.id == iid), None)

    @property
    def subtitle(self) -> str:
        if self.kind == "player" and self.player_name:
            return f"{self.player_name} · {self.profile_name}" if self.profile_name else self.player_name
        return "Manual board"


# ----------------------------------------------------------------------------
# Calculations (tax = fraction taken when selling, e.g. 0.01)
# ----------------------------------------------------------------------------
def sold_qty(i: Investment) -> float:
    return sum(s["qty"] for s in i.sales)


def held_qty(i: Investment) -> float:
    return max(i.qty - sold_qty(i), 0)


def has_cost(i: Investment) -> bool:
    return i.cost_per is not None


def total_cost(i: Investment) -> float | None:
    return None if i.cost_per is None else i.qty * i.cost_per


def realized_pl(i: Investment, tax: float) -> float | None:
    if not i.sales or i.cost_per is None:
        return None
    return sum(s["qty"] * (s["price"] * (1 - tax) - i.cost_per) for s in i.sales)


def market_value(i: Investment) -> float | None:
    return None if i.price is None else held_qty(i) * i.price


def unrealized_pl(i: Investment, tax: float) -> float | None:
    if i.price is None or i.cost_per is None or held_qty(i) <= 0:
        return None
    return held_qty(i) * (i.price * (1 - tax) - i.cost_per)


def total_pl(i: Investment, tax: float) -> float | None:
    r, u = realized_pl(i, tax), unrealized_pl(i, tax)
    if r is None and u is None:
        return None
    return (r or 0) + (u or 0)


def status_of(i: Investment) -> str:
    s = sold_qty(i)
    if s <= 0:
        return "Holding"
    return "Sold" if s >= i.qty else "Partial"


def summarize_board(b: Board, tax: float) -> dict:
    invs = b.investments
    invested = sum(total_cost(i) or 0 for i in invs)
    value = sum(market_value(i) or 0 for i in invs)
    unreal = sum(unrealized_pl(i, tax) or 0 for i in invs)
    real = sum(realized_pl(i, tax) or 0 for i in invs)
    held_cost = sum(held_qty(i) * i.cost_per for i in invs
                    if i.cost_per is not None and i.price is not None and held_qty(i) > 0)
    total = unreal + real
    by_pl, by_val = defaultdict(float), defaultdict(float)
    for i in invs:
        t = total_pl(i, tax)
        if t is not None:
            by_pl[i.name] += t
        by_val[i.name] += market_value(i) or 0
    return dict(
        invested=invested, value=value, unreal=unreal, real=real, total=total,
        roi=(total / invested * 100) if invested else None,
        unreal_pct=(unreal / held_cost * 100) if held_cost else None,
        n=len(invs), n_sales=sum(len(i.sales) for i in invs),
        missing_price=sum(1 for i in invs if held_qty(i) > 0 and i.price is None),
        missing_cost=sum(1 for i in invs if i.cost_per is None),
        pl_items=sorted(by_pl.items(), key=lambda x: -x[1]),
        val_items=list(by_val.items()),
    )


# ----------------------------------------------------------------------------
# Storage
# ----------------------------------------------------------------------------
def data_dir() -> Path:
    override = os.environ.get("SKYBLOCK_TRACKER_DATA")
    if override:
        return Path(override)
    base = os.environ.get("APPDATA") or os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / "SkyblockTracker"


DEFAULT_SETTINGS = {
    "duration": "month",        # day | week | month | full
    "value_mode": "average",    # average | median | latest
    "tax": 0.0,                 # % taken off when selling
    "refresh_on_open": True,    # refresh a board's prices when it is opened (if stale)
    "auto_minutes": 0,          # 0 = off
    "plain_unit": "coins",      # what a plain number like 12.5 means: coins | k | m | b
    "hypixel_key": "",
    "tutorial_done": False,
}


class Store:
    def __init__(self, directory: Path | None = None):
        self.dir = directory or data_dir()
        self.dir.mkdir(parents=True, exist_ok=True)
        self.path = self.dir / "data.json"
        self.settings = dict(DEFAULT_SETTINGS)
        self.boards: list[Board] = []
        self.load()

    @property
    def tax(self) -> float:
        return float(self.settings.get("tax", 0)) / 100.0

    def load(self):
        if not self.path.exists():
            return
        try:
            raw = json.loads(self.path.read_text("utf-8"))
        except Exception:
            self.path.replace(self.dir / f"data.corrupt-{datetime.now():%Y%m%d%H%M%S}.json")
            return
        self.settings.update(raw.get("settings", {}))
        if "boards" in raw:
            self.boards = [Board.from_dict(d) for d in raw["boards"]]
        elif "investments" in raw:  # v1 file: a single portfolio -> becomes the first board
            b = Board(id=new_id(), name="My investments", favorite=True, created=now_iso(),
                      last_refresh=self.settings.pop("last_refresh", "") or "",
                      history=raw.get("history", []))
            b.investments = [Investment.from_dict(d) for d in raw["investments"]]
            self.boards = [b]
            self.settings.pop("refresh_on_start", None)
            self.save()

    def save(self):
        raw = {"version": 2, "settings": self.settings, "boards": [b.to_dict() for b in self.boards]}
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(raw, indent=2), "utf-8")
        tmp.replace(self.path)

    def board(self, bid: str) -> Board | None:
        return next((b for b in self.boards if b.id == bid), None)

    def add_board(self, b: Board):
        b.created = b.created or now_iso()
        self.boards.append(b)
        self.save()

    def delete_board(self, b: Board):
        self.boards = [x for x in self.boards if x.id != b.id]
        self.save()

    def next_color(self) -> str:
        return BOARD_COLORS[len(self.boards) % len(BOARD_COLORS)]
