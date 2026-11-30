from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, HttpUrl, ValidationError

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = Path(os.getenv("CONTROL_LAB_CONFIG", ROOT / "config" / "sites.json"))


class Site(BaseModel):
    id: str
    name: str
    url: HttpUrl
    tailscale: bool = False
    enabled: bool = True


class BrowserSpec(BaseModel):
    id: str
    name: str
    site_id: str
    enabled: bool = True


class Settings(BaseModel):
    max_browsers: int = Field(default=10, ge=1, le=50)
    default_timeout_ms: int = Field(default=20000, ge=1000, le=120000)
    headless: bool = True
    default_site_id: str | None = None


class AppConfig(BaseModel):
    settings: Settings = Settings()
    sites: list[Site] = []
    browsers: list[BrowserSpec] = []


def load_config() -> AppConfig:
    if not CONFIG_PATH.exists():
        return AppConfig()
    try:
        data: dict[str, Any] = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        cfg = AppConfig.model_validate(data)
    except (json.JSONDecodeError, ValidationError) as exc:
        raise RuntimeError(f"Invalid config at {CONFIG_PATH}: {exc}") from exc
    site_ids = {s.id for s in cfg.sites}
    browser_ids: set[str] = set()
    for browser in cfg.browsers:
        if browser.id in browser_ids:
            raise RuntimeError(f"Duplicate browser id: {browser.id}")
        browser_ids.add(browser.id)
        if browser.site_id not in site_ids:
            raise RuntimeError(f"Browser {browser.id} references unknown site {browser.site_id}")
    if len(cfg.browsers) > cfg.settings.max_browsers:
        raise RuntimeError("Configured browser count exceeds settings.max_browsers")
    return cfg


def save_config(cfg: AppConfig) -> None:
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    temp = CONFIG_PATH.with_suffix(".json.tmp")
    temp.write_text(json.dumps(cfg.model_dump(mode="json"), indent=2) + "\n", encoding="utf-8")
    temp.replace(CONFIG_PATH)
