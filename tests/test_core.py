"""Core tests (no network). Run:  python -m pytest tests  (or python tests/test_core.py)"""
from __future__ import annotations

import base64
import gzip
import io
import json
import struct
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sbtracker import hypixel, nbt  # noqa: E402
from sbtracker.models import Investment, Store, summarize_board, unrealized_pl  # noqa: E402
from sbtracker.net import HypixelBudget, RateLimited  # noqa: E402
from sbtracker.util import fmt_coins, parse_coins, rarity_from_lore, strip_codes  # noqa: E402


# ---------------------------------------------------------------- NBT writer (tests only)
def _w_str(f, s):
    b = s.encode()
    f.write(struct.pack(">H", len(b)) + b)


def _w_payload(f, v):
    if isinstance(v, bool) or (isinstance(v, int) and -128 <= v < 128 and getattr(v, "_byte", False)):
        f.write(struct.pack(">b", int(v)))
    elif isinstance(v, int):
        f.write(struct.pack(">i", v))
    elif isinstance(v, str):
        _w_str(f, v)
    elif isinstance(v, dict):
        for k, x in v.items():
            f.write(struct.pack(">b", _tag(x)))
            _w_str(f, k)
            _w_payload(f, x)
        f.write(b"\x00")
    elif isinstance(v, list):
        sub = _tag(v[0]) if v else 10
        f.write(struct.pack(">bi", sub, len(v)))
        for x in v:
            _w_payload(f, x)


def _tag(v):
    if isinstance(v, str):
        return 8
    if isinstance(v, int):
        return 3
    if isinstance(v, dict):
        return 10
    if isinstance(v, list):
        return 9
    raise TypeError(v)


def encode_inventory(items: list[dict]) -> str:
    f = io.BytesIO()
    f.write(b"\x0a")
    _w_str(f, "")
    _w_payload(f, {"i": items})
    return base64.b64encode(gzip.compress(f.getvalue())).decode()


def item(iid, name, count=1, lore=None, **extra):
    return {"id": 1, "Count": count,
            "tag": {"display": {"Name": name, "Lore": lore or ["§6§lLEGENDARY SWORD"]},
                    "ExtraAttributes": {"id": iid, **extra}}}


# ---------------------------------------------------------------- tests
def test_format_parse():
    assert parse_coins("1.5m") == 1_500_000
    assert parse_coins("250k") == 250_000
    assert parse_coins("1,000") == 1000
    assert parse_coins("2B") == 2e9
    assert fmt_coins(1_234_567) == "1.23M"
    assert fmt_coins(-45e6, True) == "-45M"
    assert fmt_coins(None) == "—"
    assert strip_codes("§6Hyperion §d✪") == "Hyperion ✪"
    assert rarity_from_lore(["x", "§d§lMYTHIC DUNGEON SWORD"]) == "MYTHIC"
    assert rarity_from_lore(["§9§lRARE"]) == "RARE"


def test_nbt_and_storage():
    inv = encode_inventory([
        item("HYPERION", "§6Hyperion", uuid="abc"),
        {},
        item("WITHER_CATALYST", "§9Wither Catalyst", count=12, lore=["§9§lRARE"]),
        item("PET", "§7[Lvl 100] §6Ender Dragon", petInfo=json.dumps({"type": "ENDER_DRAGON", "tier": "LEGENDARY"})),
        item("ENCHANTED_BOOK", "§fEnchanted Book", enchantments={"ultimate_wise": 5}),
        item("UNIQUE_RUNE", "§dRainbow Rune III", runes={"RAINBOW": 3}),
        item("SKYBLOCK_MENU", "§aSkyBlock Menu"),
    ])
    items = nbt.decode_inventory(inv)
    assert len(items) == 7 and items[1] == {}
    member = {"inventory": {"inv_contents": {"type": 0, "data": inv},
                            "backpack_contents": {"1": {"type": 0, "data": inv}},
                            "personal_vault_contents": {"type": 0, "data": encode_inventory([])}}}
    assert hypixel.inventory_api_enabled(member)
    groups = hypixel.extract_storage(member)
    labels = [g[0] for g in groups]
    assert labels == ["Inventory", "Backpack 2"], labels
    tags = [i.tag for i in groups[0][1]]
    assert tags == ["HYPERION", "WITHER_CATALYST", "PET_ENDER_DRAGON", "ENCHANTMENT_ULTIMATE_WISE_5",
                    "UNIQUE_RUNE_RAINBOW"], tags
    cat = groups[0][1][1]
    assert cat.count == 12 and cat.rarity == "RARE" and cat.name == "Wither Catalyst"
    assert groups[0][1][0].unique and not cat.unique
    assert not hypixel.inventory_api_enabled({"inventory": {}})


def test_budget_minute_limit():
    clock = [1_000_000 * 60 + 5.0]  # 5 s into a minute
    with tempfile.TemporaryDirectory() as d:
        b = HypixelBudget(Path(d) / "u.json", limit=50)
        b._now = lambda: clock[0]
        for _ in range(50):
            b.acquire()
        try:
            b.acquire()
            raise AssertionError("51st request in the same minute must be refused")
        except RateLimited as e:
            assert e.seconds == 55
        assert b.status()["used"] == 50
        # restarting the app keeps the count
        b2 = HypixelBudget(Path(d) / "u.json", limit=50)
        b2._now = lambda: clock[0]
        try:
            b2.acquire()
            raise AssertionError("budget must survive a restart")
        except RateLimited:
            pass
        clock[0] += 55  # next clock minute
        b2.acquire()
        assert b2.status()["used"] == 1
        # server header guard
        b2.on_response(200, {"RateLimit-Remaining": "3", "RateLimit-Reset": "40", "RateLimit-Limit": "300"})
        try:
            b2.acquire()
            raise AssertionError("must pause when Hypixel says the key is nearly exhausted")
        except RateLimited as e:
            assert e.seconds == 40
        clock[0] += 41
        b2.acquire()
        b2.on_response(429, {"Retry-After": "30"})
        assert b2.status()["blocked_for"] == 30


def test_store_migration_and_calcs():
    with tempfile.TemporaryDirectory() as d:
        v1 = {"version": 1, "settings": {"duration": "week", "tax": 1.0, "last_refresh": "2026-12-01T10:00:00"},
              "history": [{"t": "2026-12-01T10:00:00", "value": 10, "cost": 8}],
              "investments": [{"id": "a", "name": "Hyperion", "tag": "HYPERION", "qty": 2, "cost_per": 100.0,
                               "sales": [{"qty": 1, "price": 150.0, "date": "2026-12-02"}], "price": 120.0}]}
        (Path(d) / "data.json").write_text(json.dumps(v1))
        s = Store(Path(d))
        assert len(s.boards) == 1 and s.boards[0].name == "My investments" and s.boards[0].favorite
        b = s.boards[0]
        assert b.last_refresh == "2026-12-01T10:00:00" and len(b.history) == 1
        assert s.settings["duration"] == "week"
        raw = json.loads((Path(d) / "data.json").read_text())
        assert raw["version"] == 2 and "investments" not in raw
        b.investments.append(Investment(id="b", name="Catalyst", tag="WITHER_CATALYST", qty=10, cost_per=None,
                                        price=5.0))
        sm = summarize_board(b, tax=0.0)
        assert sm["invested"] == 200 and sm["missing_cost"] == 1
        assert sm["real"] == 50 and sm["unreal"] == 20 and sm["value"] == 170
        assert unrealized_pl(b.investments[1], 0) is None
        s.save()
        s2 = Store(Path(d))
        assert s2.boards[0].investments[1].cost_per is None


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
