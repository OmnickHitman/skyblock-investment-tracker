"""Player lookup (Mojang), Skyblock profiles (Hypixel API v2) and storage parsing."""
from __future__ import annotations

import json
import threading
import time
import urllib.parse
from dataclasses import dataclass, field

from . import nbt
from .net import ApiError, HypixelBudget, RateLimited, SlidingLimiter, http_request
from .util import dashed_uuid, is_uuid, rarity_from_lore, strip_codes, NAME_RE

HYPIXEL = "https://api.hypixel.net/v2"
_mojang_limiter = SlidingLimiter([(10, 10)], min_gap=0.2)
_profile_cache: dict[str, tuple[float, list]] = {}
_cache_lock = threading.Lock()
PROFILE_CACHE_SECONDS = 180

# Containers offered for import, in display order.
CONTAINERS = [("inv_contents", "Inventory"), ("ender_chest_contents", "Ender Chest"),
              ("backpack_contents", "Backpack"), ("personal_vault_contents", "Personal Vault")]
SKIP_IDS = {"SKYBLOCK_MENU"}


@dataclass
class Player:
    uuid: str   # 32 hex chars, no dashes
    name: str


@dataclass
class Profile:
    id: str
    name: str
    game_mode: str
    selected: bool
    member: dict = field(repr=False, default_factory=dict)

    @property
    def label(self) -> str:
        mode = {"ironman": " (Ironman)", "island": " (Stranded)", "bingo": " (Bingo)"}.get(self.game_mode, "")
        return f"{self.name}{mode}{'  (last played)' if self.selected else ''}"


@dataclass
class StoredItem:
    name: str
    tag: str
    count: int
    rarity: str
    container: str
    slot: int
    hypixel_id: str
    unique: bool  # has its own uuid (weapons/armor) -> never merged


# ----------------------------------------------------------------------------
# Mojang
# ----------------------------------------------------------------------------
def resolve_player(text: str) -> Player:
    text = text.strip()
    if is_uuid(text):
        u = text.replace("-", "").lower()
        name = u[:8]
        try:
            _mojang_limiter.acquire()
            st, data, _ = http_request(f"https://sessionserver.mojang.com/session/minecraft/profile/{u}", timeout=10)
            if st == 200 and isinstance(data, dict) and data.get("name"):
                name = data["name"]
            elif st in (204, 404):
                raise ApiError("No Minecraft account has that UUID.")
        except ApiError as e:
            if "No Minecraft" in str(e):
                raise
        return Player(u, name)
    if not NAME_RE.match(text):
        raise ApiError("That doesn't look like a Minecraft username or UUID.")
    urls = [f"https://api.mojang.com/users/profiles/minecraft/{urllib.parse.quote(text)}",
            f"https://api.minecraftservices.com/minecraft/profile/lookup/name/{urllib.parse.quote(text)}"]
    last = None
    for url in urls:
        _mojang_limiter.acquire()
        try:
            st, data, _ = http_request(url, timeout=10)
        except ApiError as e:
            last = e
            continue
        if st == 200 and isinstance(data, dict) and data.get("id"):
            return Player(data["id"].replace("-", "").lower(), data.get("name", text))
        if st in (204, 404):
            raise ApiError(f"No Minecraft account named “{text}”.")
        last = ApiError(f"Mojang lookup failed (HTTP {st}).")
    raise last or ApiError("Mojang lookup failed.")


# ----------------------------------------------------------------------------
# Hypixel
# ----------------------------------------------------------------------------
def hypixel_get(path: str, params: dict, key: str, budget: HypixelBudget):
    key = (key or "").strip()
    if not key:
        raise ApiError("Add your Hypixel API key on the start screen first.")
    budget.acquire()  # raises RateLimited when the per-minute budget is used up
    url = f"{HYPIXEL}{path}?{urllib.parse.urlencode(params)}" if params else f"{HYPIXEL}{path}"
    status, data, headers = http_request(url, headers={"API-Key": key})
    budget.on_response(status, headers)
    cause = (data or {}).get("cause", "") if isinstance(data, dict) else ""
    if status == 200 and isinstance(data, dict) and data.get("success", True):
        return data
    if status == 403:
        raise ApiError("Hypixel rejected this API key. It may be wrong or expired "
                       "(development keys expire after 3 days). Get a new one at developer.hypixel.net.")
    if status == 429:
        st = budget.status()
        raise RateLimited(st["blocked_for"] or 60, f"Hypixel rate limit hit. Requests are paused for "
                                                   f"{st['blocked_for'] or 60}s.")
    if status == 400:
        raise ApiError(f"Hypixel couldn't process that request ({cause or 'bad request'}).")
    if status in (502, 503, 504):
        raise ApiError("Hypixel's API is down or under maintenance. Try again later.")
    raise ApiError(f"Hypixel error {status}{': ' + cause if cause else ''}")


def validate_key(key: str, budget: HypixelBudget):
    """Uses one request. Returns True or raises ApiError."""
    hypixel_get("/skyblock/profiles", {"uuid": "069a79f444e94726a5befca90e38aaf5"}, key, budget)
    return True


def get_profiles(player: Player, key: str, budget: HypixelBudget, use_cache: bool = True) -> list[Profile]:
    with _cache_lock:
        hit = _profile_cache.get(player.uuid)
    if use_cache and hit and time.time() - hit[0] < PROFILE_CACHE_SECONDS:
        raw_profiles = hit[1]
    else:
        data = hypixel_get("/skyblock/profiles", {"uuid": dashed_uuid(player.uuid)}, key, budget)
        raw_profiles = data.get("profiles") or []
        with _cache_lock:
            _profile_cache[player.uuid] = (time.time(), raw_profiles)
    out = []
    for p in raw_profiles:
        members = p.get("members") or {}
        member = members.get(player.uuid) or members.get(dashed_uuid(player.uuid)) or {}
        out.append(Profile(id=p.get("profile_id", ""), name=p.get("cute_name", "Profile"),
                           game_mode=p.get("game_mode", "") or "", selected=bool(p.get("selected")),
                           member=member))
    out.sort(key=lambda x: (not x.selected, x.name))
    return out


def coflnet_tag(extra: dict) -> str:
    """Hypixel item attributes -> the item tag Coflnet uses for prices."""
    iid = str(extra.get("id", ""))
    try:
        if iid == "PET" and extra.get("petInfo"):
            info = extra["petInfo"]
            info = json.loads(info) if isinstance(info, str) else info
            if info.get("type"):
                return f"PET_{info['type']}"
        if iid == "ENCHANTED_BOOK" and isinstance(extra.get("enchantments"), dict) \
                and len(extra["enchantments"]) == 1:
            (ench, lvl), = extra["enchantments"].items()
            return f"ENCHANTMENT_{ench.upper()}_{lvl}"
        if iid in ("RUNE", "UNIQUE_RUNE") and isinstance(extra.get("runes"), dict) and extra["runes"]:
            rtype = next(iter(extra["runes"]))
            return f"{iid}_{rtype.upper()}"
        if iid == "POTION" and extra.get("potion"):
            return f"POTION_{str(extra['potion']).upper()}"
    except (ValueError, TypeError, AttributeError):
        pass
    return iid


def _get_container(member: dict, key: str):
    inv = member.get("inventory")
    if isinstance(inv, dict) and key in inv:
        return inv[key]
    return member.get(key)


def inventory_api_enabled(member: dict) -> bool:
    return any(_get_container(member, k) for k, _ in CONTAINERS)


def _parse_items(blob, label: str) -> list[StoredItem]:
    if not isinstance(blob, dict) or not blob.get("data"):
        return []
    try:
        raw_items = nbt.decode_inventory(blob["data"])
    except Exception:
        return []
    out = []
    for slot, it in enumerate(raw_items):
        if not isinstance(it, dict) or not it:
            continue
        tag = it.get("tag") or {}
        extra = tag.get("ExtraAttributes") or {}
        iid = extra.get("id")
        if not iid or iid in SKIP_IDS:
            continue
        display = tag.get("display") or {}
        name = strip_codes(display.get("Name", "")) or str(iid).replace("_", " ").title()
        out.append(StoredItem(name=name, tag=coflnet_tag(extra), count=int(it.get("Count", 1) or 1),
                              rarity=rarity_from_lore(display.get("Lore") or []), container=label,
                              slot=slot, hypixel_id=str(iid), unique=bool(extra.get("uuid"))))
    return out


def extract_storage(member: dict) -> list[tuple[str, list[StoredItem]]]:
    """-> [(container label, items)] for inventory, ender chest, each backpack, personal vault."""
    groups = []
    for key, label in CONTAINERS:
        blob = _get_container(member, key)
        if key == "backpack_contents":
            if isinstance(blob, dict):
                for idx in sorted(blob, key=lambda k: int(k) if str(k).isdigit() else 999):
                    items = _parse_items(blob[idx], f"Backpack {int(idx) + 1 if str(idx).isdigit() else idx}")
                    if items:
                        groups.append((items[0].container, items))
            continue
        items = _parse_items(blob, label)
        if items:
            groups.append((label, items))
    return groups
