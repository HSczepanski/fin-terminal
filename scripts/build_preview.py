#!/usr/bin/env python3
"""Bundle index.html + assets + a data folder into ONE self-contained HTML file (for sandboxed previews).
Usage: python scripts/build_preview.py [data_dir=demo] [out=build/preview.html]"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
data_dir = ROOT / (sys.argv[1] if len(sys.argv) > 1 else "demo")
out = ROOT / (sys.argv[2] if len(sys.argv) > 2 else "build/preview.html")

data = {}
for name in ("meta", "macro", "yield_curve", "rates", "auctions", "fomc", "filings", "liquidity", "cot", "ecb", "fed_news", "econ_calendar", "imports"):
    f = data_dir / f"{name}.json"
    if f.exists():
        data[name] = json.loads(f.read_text())
data["futures"] = json.loads((ROOT / "data/static/futures.json").read_text())
for name in ("portwatch", "ships", "ownership", "splc"):
    f = data_dir / f"{name}.json"
    if f.exists():
        data[name] = json.loads(f.read_text())
data["routes"] = json.loads((ROOT / "data/static/routes.json").read_text())
data["land"] = json.loads((ROOT / "data/static/land.geojson").read_text())

html = (ROOT / "index.html").read_text()
css = (ROOT / "assets/style.css").read_text()
js = (ROOT / "assets/app.js").read_text()
payload = json.dumps(data, separators=(",", ":")).replace("</", "<\\/")
html = html.replace('<link rel="stylesheet" href="assets/style.css">', f"<style>\n{css}\n</style>")
html = html.replace('<script src="assets/app.js"></script>',
                    f"<script>window.__PREVIEW__=true;window.__DATA__={payload};</script>\n<script>\n{js}\n</script>")
html = html.replace("<title>FT Terminal</title>", "<title>FT Terminal · demo</title>")
html = html.replace('placeholder="AAPL GP · YC · ECO · HELP"', 'placeholder="GLOBE · YC · ACME OWN · MENU"')
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(html)
print(f"wrote {out} ({out.stat().st_size/1024:.0f} KB)")
