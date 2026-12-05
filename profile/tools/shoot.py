#!/usr/bin/env python3
"""QA helper: open every SVG in headless Chromium through an <img> (like GitHub does) and screenshot it.
   python profile/tools/shoot.py <cards_dir> <out_dir> [wait_ms] [reduced]   (set names via NAMES=a,b)"""
import os, sys
from pathlib import Path
from playwright.sync_api import sync_playwright

src, out = Path(sys.argv[1]), Path(sys.argv[2])
wait = int(sys.argv[3]) if len(sys.argv) > 3 else 6500
reduced = len(sys.argv) > 4 and sys.argv[4] == "reduced"
names = os.environ.get("NAMES", "").split(",") if os.environ.get("NAMES") else None
out.mkdir(parents=True, exist_ok=True)
with sync_playwright() as p:
    b = p.chromium.launch()
    for f in sorted(src.glob("*.svg")):
        if names and f.stem not in names:
            continue
        ctx = b.new_context(viewport={"width": 1320, "height": 900}, device_scale_factor=1,
                            reduced_motion="reduce" if reduced else "no-preference")
        pg = ctx.new_page()
        msgs = []
        pg.on("console", lambda m: msgs.append(m.text))
        page = out / f"_{f.stem}.html"
        page.write_text(f'<body style="margin:0;background:#0d1117;padding:20px"><img id="i" src="file://{f.resolve()}"></body>')
        pg.goto(f"file://{page.resolve()}")
        pg.wait_for_timeout(wait)
        el = pg.query_selector("#i")
        box = el.bounding_box()
        pg.set_viewport_size({"width": 1320, "height": int(box["height"]) + 60})
        el.screenshot(path=str(out / f"{f.stem}.png"))
        ok = pg.evaluate("document.getElementById('i').naturalWidth")
        print(f"{f.stem}: natural width {ok}", ("console: " + "; ".join(msgs)) if msgs else "")
        ctx.close()
    b.close()
