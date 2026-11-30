from __future__ import annotations

import asyncio
import base64
import logging
import os
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse

from playwright.async_api import Browser, BrowserContext, Page, async_playwright

from .config import AppConfig, BrowserSpec, Site

log = logging.getLogger(__name__)


@dataclass
class BrowserState:
    spec: BrowserSpec
    site: Site
    browser: Browser | None = None
    context: BrowserContext | None = None
    page: Page | None = None
    status: str = "stopped"
    last_error: str | None = None
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)


class BrowserManager:
    def __init__(self, config: AppConfig):
        self.config = config
        self.playwright: Any = None
        self.states: dict[str, BrowserState] = {}
        self._macro_enabled = False
        self._macro_source: str | None = None
        self._macro_targets: set[str] = set()
        self._macro_lock = asyncio.Lock()

    async def start(self) -> None:
        self.playwright = await async_playwright().start()
        for spec in self.config.browsers:
            if not spec.enabled:
                continue
            site = next(s for s in self.config.sites if s.id == spec.site_id)
            if site.enabled:
                self.states[spec.id] = BrowserState(spec=spec, site=site)

    async def close(self) -> None:
        for state in self.states.values():
            await self.stop_browser(state.spec.id)
        if self.playwright:
            await self.playwright.stop()
            self.playwright = None

    async def start_browser(self, browser_id: str) -> dict[str, Any]:
        state = self._state(browser_id)
        async with state.lock:
            if state.page and not state.page.is_closed():
                return self.describe(browser_id)
            try:
                proxy = None
                if state.site.tailscale:
                    proxy_server = os.getenv("TAILSCALE_SOCKS5_PROXY", "socks5://127.0.0.1:1055")
                    proxy = {"server": proxy_server}
                state.browser = await self.playwright.chromium.launch(
                    headless=self.config.settings.headless,
                    proxy=proxy,
                )
                state.context = await state.browser.new_context(viewport={"width": 1365, "height": 900})
                state.page = await state.context.new_page()
                state.page.set_default_timeout(self.config.settings.default_timeout_ms)
                await state.page.goto(str(state.site.url), wait_until="domcontentloaded")
                state.status = "online"
                state.last_error = None
            except Exception as exc:
                state.status = "error"
                state.last_error = str(exc)[:500]
                log.exception("Failed to start %s", browser_id)
            return self.describe(browser_id)

    async def stop_browser(self, browser_id: str) -> None:
        state = self.states.get(browser_id)
        if not state:
            return
        async with state.lock:
            if state.context:
                await state.context.close()
            if state.browser:
                await state.browser.close()
            state.browser = state.context = state.page = None
            state.status = "stopped"
            state.last_error = None

    def register_browser(self, spec: BrowserSpec) -> None:
        if spec.id in self.states:
            raise ValueError(f"Browser already registered: {spec.id}")
        site = next((s for s in self.config.sites if s.id == spec.site_id), None)
        if not site:
            raise ValueError(f"Unknown site: {spec.site_id}")
        self.states[spec.id] = BrowserState(spec=spec, site=site)

    def register_site_for_browsers(self, site: Site) -> None:
        self.config.sites.append(site)

    async def start_all(self) -> list[dict[str, Any]]:
        return await asyncio.gather(*(self.start_browser(k) for k in self.states))

    async def screenshot(self, browser_id: str) -> str:
        state = self._state(browser_id)
        if not state.page or state.page.is_closed():
            await self.start_browser(browser_id)
        if not state.page:
            raise RuntimeError(state.last_error or "Browser is not available")
        data = await state.page.screenshot(type="jpeg", quality=65, full_page=False)
        return base64.b64encode(data).decode("ascii")

    async def navigate(self, browser_id: str, url: str, *, sync_macro: bool = True) -> dict[str, Any]:
        state = self._state(browser_id)
        self._validate_site_url(state.site, url)
        if not state.page or state.page.is_closed():
            await self.start_browser(browser_id)
        if not state.page:
            raise RuntimeError(state.last_error or "Browser is not available")
        await state.page.goto(url, wait_until="domcontentloaded")
        if sync_macro:
            await self._replicate_navigation(browser_id, url)
        return self.describe(browser_id)

    async def click(self, browser_id: str, x: int, y: int, *, sync_macro: bool = True) -> dict[str, Any]:
        state = self._state(browser_id)
        if not state.page or state.page.is_closed():
            raise RuntimeError("Browser is not running")
        # Macro replay intentionally avoids form controls and submit actions.
        if self._macro_enabled:
            safe = await state.page.evaluate("""([x, y]) => {
              const el = document.elementFromPoint(x, y);
              if (!el) return false;
              if (el.closest('form')) return false;
              const tag = el.tagName.toLowerCase();
              const type = (el.getAttribute('type') || '').toLowerCase();
              return !(tag === 'input' || tag === 'textarea' || tag === 'select' ||
                       type === 'submit' || type === 'button' || el.isContentEditable);
            }""", [x, y])
            if not safe:
                raise ValueError("Macro click replay is limited to non-form UI elements")
        await state.page.mouse.click(x, y)
        if sync_macro:
            await self._replicate_click(browser_id, x, y)
        return self.describe(browser_id)

    async def set_macro(self, enabled: bool, source: str | None, targets: list[str]) -> dict[str, Any]:
        if enabled:
            if not source or source not in self.states:
                raise ValueError("Select a valid source browser")
            if not targets or any(t not in self.states for t in targets):
                raise ValueError("Select at least one valid target browser")
            if source in targets:
                targets = [t for t in targets if t != source]
            if not targets:
                raise ValueError("Source browser cannot also be the only target")
        async with self._macro_lock:
            self._macro_enabled = enabled
            self._macro_source = source if enabled else None
            self._macro_targets = set(targets) if enabled else set()
        return self.macro_status()

    def macro_status(self) -> dict[str, Any]:
        return {"enabled": self._macro_enabled, "source": self._macro_source, "targets": sorted(self._macro_targets)}

    async def _replicate_navigation(self, source: str, url: str) -> None:
        if not self._macro_enabled or source != self._macro_source:
            return
        targets = list(self._macro_targets)
        await asyncio.gather(*(self.navigate(t, url, sync_macro=False) for t in targets), return_exceptions=True)

    async def _replicate_click(self, source: str, x: int, y: int) -> None:
        if not self._macro_enabled or source != self._macro_source:
            return
        targets = list(self._macro_targets)
        await asyncio.gather(*(self.click(t, x, y, sync_macro=False) for t in targets), return_exceptions=True)

    def _state(self, browser_id: str) -> BrowserState:
        if browser_id not in self.states:
            raise KeyError(f"Unknown browser: {browser_id}")
        return self.states[browser_id]

    @staticmethod
    def _validate_site_url(site: Site, url: str) -> None:
        requested = urlparse(url)
        allowed = urlparse(str(site.url))
        if requested.scheme not in {"http", "https"} or requested.hostname != allowed.hostname:
            raise ValueError(f"Navigation is restricted to configured site host: {allowed.hostname}")

    def describe(self, browser_id: str) -> dict[str, Any]:
        state = self._state(browser_id)
        current_url = state.page.url if state.page and not state.page.is_closed() else None
        return {
            "id": state.spec.id,
            "name": state.spec.name,
            "site_id": state.site.id,
            "url": current_url or str(state.site.url),
            "status": state.status,
            "tailscale": state.site.tailscale,
            "last_error": state.last_error,
        }

    def list_browsers(self) -> list[dict[str, Any]]:
        return [self.describe(k) for k in self.states]
