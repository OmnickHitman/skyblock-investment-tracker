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


def test_units():
    from sbtracker.util import looks_like_wrong_unit
    assert parse_coins("12.5", "m") == 12.5e6
    assert parse_coins("12.5k", "m") == 12_500          # a suffix always wins
    assert parse_coins("12,5m") == 12.5e6               # decimal comma
    assert parse_coins("12.5 mil") == 12.5e6
    assert parse_coins("300 coins", "m") == 300         # explicit coins wins too
    assert looks_like_wrong_unit(12.5, 12.5e6)
    assert not looks_like_wrong_unit(12.5e6, 12.5e6)
    assert not looks_like_wrong_unit(3.0, 4.0)          # genuinely cheap item
    assert looks_like_wrong_unit(12.5, None)            # no price yet: under 1,000 is suspicious


def test_import_format():
    from sbtracker import io_formats as f
    from sbtracker.models import Board

    r = f.parse_text(f.TEMPLATE_CSV)
    assert not r.errors and r.board_name == "Skin flips" and r.unit == "m"
    assert [l.qty for l in r.lots] == [1, 4, 2, 64, 1]
    paladin = [l for l in r.lots if l.name.startswith("Paladin")]
    assert len(paladin) == 2 and paladin[0].cost_each == 38e6 and paladin[1].cost_each == 41.5e6  # kept apart
    assert paladin[0].sale == {"qty": 2.0, "price": 55e6, "date": "2026-12-01"}
    assert r.lots[3].cost_each == 121.6e6 / 64          # total_cost / quantity
    assert r.lots[4].cost_each is None                  # unknown cost allowed

    # unit override, AI code fences, semicolons and header aliases
    messy = "```csv\n# board: X\nName;Qty;Price each;Date\nHyperion;1;905;2026-11-12\nTotal;;;\n```"
    r = f.parse_text(messy, unit_override="m")
    assert [(l.name, l.cost_each, l.line) for l in r.lots] == [("Hyperion", 905e6, 4)]
    assert any("totals" in w for w in r.warnings)

    bad = f.parse_text("item,quantity,sold_quantity,sold_each\nA,2,3,5m\nB,x\n,1")
    assert len(bad.errors) == 3 and not bad.lots

    # export -> import round trip keeps every number, split sales rejoin into one purchase
    b = Board(id="x", name="RT")
    b.investments = [
        Investment(id="1", name="Skin", tag="SKIN", qty=6, cost_per=38e6, date="2026-11-20", notes="a, b",
                   sales=[{"qty": 2, "price": 55e6, "date": "2026-12-01"}, {"qty": 1, "price": 60e6, "date": ""}]),
        Investment(id="2", name="Skin", tag="SKIN", qty=2, cost_per=41.5e6, date="2026-11-25"),
        Investment(id="3", name="Necron's Handle", tag="NECRON_HANDLE", qty=1, cost_per=None),
    ]
    back = f.group_lots(f.parse_text(f.import_csv_text(b)).lots)
    assert [(i.name, i.qty, i.cost_per, i.date, i.notes, len(i.sales)) for i in back] == \
        [("Skin", 6, 38e6, "2026-11-20", "a, b", 2), ("Skin", 2, 41.5e6, "2026-11-25", "", 0),
         ("Necron's Handle", 1, None, "", "", 0)]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
