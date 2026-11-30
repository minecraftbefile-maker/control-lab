import json

from app.config import AppConfig
from app.browser_manager import BrowserManager
from app.config import BrowserSpec, Site


def test_default_config_contains_agent_code():
    from pathlib import Path
    data = json.loads((Path(__file__).parents[1] / "config" / "sites.json").read_text())
    cfg = AppConfig.model_validate(data)
    assert str(cfg.sites[0].url) == "https://agentcode.freesrv.com/"
    assert cfg.browsers[0].site_id == "agent-code"


def test_site_tailscale_flag_is_boolean():
    site = Site(id="x", name="X", url="https://example.com", tailscale=True)
    assert site.tailscale is True


def test_browser_rejects_unknown_site():
    manager = BrowserManager(AppConfig())
    try:
        manager.register_browser(BrowserSpec(id="b1", name="B1", site_id="missing"))
    except ValueError as exc:
        assert "Unknown site" in str(exc)
    else:
        raise AssertionError("expected unknown-site validation")
