#!/usr/bin/env python3
"""Set a configured browser count while preserving existing site definitions."""
import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config" / "sites.json"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("count", type=int, help="Number of browser environments (1-50)")
    parser.add_argument("--site", default=None, help="Site id for the generated browsers")
    args = parser.parse_args()
    if not 1 <= args.count <= 50:
        parser.error("count must be between 1 and 50")
    data = json.loads(CONFIG.read_text(encoding="utf-8"))
    site_id = args.site or data["settings"].get("default_site_id") or data["sites"][0]["id"]
    if site_id not in {site["id"] for site in data["sites"]}:
        parser.error(f"unknown site id: {site_id}")
    data["settings"]["max_browsers"] = max(args.count, 1)
    data["browsers"] = [
        {"id": f"browser-{index:02d}", "name": f"Browser {index:02d}", "site_id": site_id, "enabled": True}
        for index in range(1, args.count + 1)
    ]
    CONFIG.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    print(f"Configured {args.count} browsers for site {site_id}")


if __name__ == "__main__":
    main()
