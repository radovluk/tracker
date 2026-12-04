"""Turn the CSVs in OUT_DIR and template/page.html into a single static site/index.html."""
import datetime, os, sys

OUT, SITE = sys.argv[1], sys.argv[2]
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
page = open(os.path.join(ROOT, "template", "page.html")).read()
updated = datetime.datetime.now(datetime.UTC).strftime("%-d %b %Y, %H:%M")
page = page.replace("{{UPDATED}}", updated)
style_end = page.index("</style>")
css, body = page[:style_end].replace("<style>", ""), page[style_end + len("</style>"):]

tokens = open(os.path.join(ROOT, "template", "theme.css")).read()
shim = open(os.path.join(ROOT, "template", "runtime.js")).read()

csvs = ""
for name in ("transactions", "contracts", "events", "token_transfers", "links", "nodes"):
    text = open(os.path.join(OUT, name + ".csv")).read()
    if "</script" in text.lower():
        raise SystemExit("unexpected </script in " + name)
    csvs += f'<script type="text/csv" data-id="{name}">\n{text}</script>\n'

html = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Hackathon On-Chain Tracker — Team A vs Team B</title>
<script src="https://cdn.jsdelivr.net/npm/d3@7.9.0/dist/d3.min.js"></script>
<style>{tokens}{css}</style></head>
<body><div class="hk-wrap">
{csvs}<script>{shim}</script>
{body}
<script>dash._all(); setTimeout(() => location.reload(), 5 * 60 * 1000);</script>
</div></body></html>
"""
os.makedirs(SITE, exist_ok=True)
open(os.path.join(SITE, "index.html"), "w").write(html)
open(os.path.join(SITE, ".nojekyll"), "w").write("")
print("site built", len(html), "bytes, updated", updated)
