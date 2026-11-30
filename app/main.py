from __future__ import annotations

import os
import secrets
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, HttpUrl

from .browser_manager import BrowserManager
from .config import AppConfig, BrowserSpec, Site, load_config, save_config

ROOT = Path(__file__).resolve().parents[1]
DASHBOARD_TOKEN = os.getenv("DASHBOARD_TOKEN", "")


class NavigateRequest(BaseModel):
    url: HttpUrl


class ClickRequest(BaseModel):
    x: int = Field(ge=0, le=5000)
    y: int = Field(ge=0, le=5000)


class MacroRequest(BaseModel):
    enabled: bool
    source: str | None = None
    targets: list[str] = []


class SiteRequest(BaseModel):
    id: str
    name: str
    url: HttpUrl
    tailscale: bool = False
    enabled: bool = True


class BrowserRequest(BaseModel):
    id: str
    name: str
    site_id: str
    enabled: bool = True


@asynccontextmanager
async def lifespan(app: FastAPI):
    cfg = load_config()
    manager = BrowserManager(cfg)
    await manager.start()
    app.state.config = cfg
    app.state.manager = manager
    yield
    await manager.close()


app = FastAPI(title="Control Lab", version="0.1.0", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=ROOT / "app" / "static"), name="static")


async def authenticate(authorization: str | None = Header(default=None)) -> None:
    # Local development can omit the token. Production deployments must set DASHBOARD_TOKEN.
    if not DASHBOARD_TOKEN:
        if os.getenv("CONTROL_LAB_ALLOW_INSECURE", "0") == "1":
            return
        raise HTTPException(503, "Set DASHBOARD_TOKEN before exposing the dashboard")
    expected = f"Bearer {DASHBOARD_TOKEN}"
    if not authorization or not secrets.compare_digest(authorization, expected):
        raise HTTPException(401, "Authentication required")


def manager(request: Request) -> BrowserManager:
    return request.app.state.manager


def config(request: Request) -> AppConfig:
    return request.app.state.config


@app.get("/")
async def index():
    return FileResponse(ROOT / "app" / "static" / "index.html")


@app.get("/api/health")
async def health():
    return {"status": "ok", "service": "control-lab"}


@app.get("/api/state", dependencies=[Depends(authenticate)])
async def state(m: BrowserManager = Depends(manager), c: AppConfig = Depends(config)):
    return {
        "settings": c.settings.model_dump(),
        "sites": [s.model_dump(mode="json") for s in c.sites],
        "browsers": m.list_browsers(),
        "macro": m.macro_status(),
    }


@app.post("/api/browsers/start", dependencies=[Depends(authenticate)])
async def start_all(m: BrowserManager = Depends(manager)):
    return {"browsers": await m.start_all()}


@app.post("/api/browsers/{browser_id}/start", dependencies=[Depends(authenticate)])
async def start_one(browser_id: str, m: BrowserManager = Depends(manager)):
    try:
        return await m.start_browser(browser_id)
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from exc


@app.post("/api/browsers/{browser_id}/stop", dependencies=[Depends(authenticate)])
async def stop_one(browser_id: str, m: BrowserManager = Depends(manager)):
    await m.stop_browser(browser_id)
    return {"status": "stopped", "id": browser_id}


@app.get("/api/browsers/{browser_id}/screenshot", dependencies=[Depends(authenticate)])
async def screenshot(browser_id: str, m: BrowserManager = Depends(manager)):
    try:
        return {"image": await m.screenshot(browser_id)}
    except (KeyError, RuntimeError) as exc:
        raise HTTPException(400, str(exc)) from exc


@app.post("/api/browsers/{browser_id}/navigate", dependencies=[Depends(authenticate)])
async def navigate(browser_id: str, body: NavigateRequest, m: BrowserManager = Depends(manager)):
    try:
        return await m.navigate(browser_id, str(body.url))
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(502, str(exc)[:300]) from exc


@app.post("/api/browsers/{browser_id}/click", dependencies=[Depends(authenticate)])
async def click(browser_id: str, body: ClickRequest, m: BrowserManager = Depends(manager)):
    try:
        return await m.click(browser_id, body.x, body.y)
    except KeyError as exc:
        raise HTTPException(404, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(400, str(exc)[:300]) from exc


@app.put("/api/macro", dependencies=[Depends(authenticate)])
async def macro(body: MacroRequest, m: BrowserManager = Depends(manager)):
    try:
        return await m.set_macro(body.enabled, body.source, body.targets)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@app.post("/api/sites", dependencies=[Depends(authenticate)])
async def add_site(body: SiteRequest, request: Request):
    cfg = config(request)
    if any(s.id == body.id for s in cfg.sites):
        raise HTTPException(409, "Site id already exists")
    site = Site.model_validate(body.model_dump())
    cfg.sites.append(site)
    request.app.state.manager.register_site_for_browsers(site)
    save_config(cfg)
    return {"status": "saved", "site": body.model_dump(mode="json")}


@app.post("/api/browsers", dependencies=[Depends(authenticate)])
async def add_browser(body: BrowserRequest, request: Request):
    cfg = config(request)
    if len(cfg.browsers) >= cfg.settings.max_browsers:
        raise HTTPException(409, "Configured browser limit reached; update settings.max_browsers")
    if any(b.id == body.id for b in cfg.browsers):
        raise HTTPException(409, "Browser id already exists")
    if not any(s.id == body.site_id for s in cfg.sites):
        raise HTTPException(404, "Unknown site id")
    spec = BrowserSpec.model_validate(body.model_dump())
    try:
        request.app.state.manager.register_browser(spec)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    cfg.browsers.append(spec)
    save_config(cfg)
    return {"status": "registered", "browser": request.app.state.manager.describe(spec.id)}
