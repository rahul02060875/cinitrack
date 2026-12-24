"""Redraw the sample artwork (needs requirements-dev.txt and Google Chrome)."""
import base64
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from services.seed import MOVIES  # noqa: E402

with sync_playwright() as p:
    page = p.chromium.launch(channel="chrome").new_page()
    page.goto((Path(__file__).parent / "art.html").as_uri())
    for slug, title, *_ in MOVIES:
        for folder, wide in (("posters", False), ("backdrops", True)):
            data = page.evaluate("([s,t,w]) => render(s,t,w)", [slug, title, wide])
            (ROOT / "frontend/img" / folder / f"{slug}.jpg").write_bytes(base64.b64decode(data.split(",")[1]))
