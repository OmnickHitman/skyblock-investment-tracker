"""Shared app services: data store, Hypixel budget, item catalog, toasts."""
from __future__ import annotations

from pathlib import Path

from .coflnet import ItemCatalog
from .models import Store
from .net import HypixelBudget


class AppContext:
    def __init__(self, directory: Path | None = None):
        self.store = Store(directory)
        self.budget = HypixelBudget(self.store.dir / "hypixel_usage.json")
        self.catalog = ItemCatalog(self.store.dir / "items.json")
        self.toasts = None  # set by the main window

    @property
    def key(self) -> str:
        return (self.store.settings.get("hypixel_key") or "").strip()

    def toast(self, text: str, kind: str = "info", action=None, ms: int = 4500):
        if self.toasts:
            self.toasts.show(text, kind, ms, action)

    def toast_error(self, err):
        if self.toasts:
            self.toasts.error(err)
