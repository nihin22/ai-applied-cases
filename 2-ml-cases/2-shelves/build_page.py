"""Build the local comparison page compare.html (+ counts.csv) from results/llm.json and results/roboflow.json.

Run:  py build_page.py     then open compare.html in your browser (double-click). No server needed.
"""
import csv
import json
import os

from shelf_common import HERE, images, load

llm, rf = load("llm.json"), load("roboflow.json")
rows, data = [], []
for im in images():
    a, b = llm.get(im["id"], {}), rf.get(im["id"], {})
    rows.append({"zone": im["zone"], "image": im["id"], "llm_count": a.get("count", ""),
                 "roboflow_count": b.get("count", ""),
                 "difference": (a.get("count", 0) - b.get("count", 0)) if a and b else ""})
    data.append({"id": im["id"], "zone": im["zone"], "src": im["rel"], "llm": a.get("boxes", []),
                 "rf": b.get("boxes", [])})

with open(os.path.join(HERE, "counts.csv"), "w", newline="", encoding="utf-8-sig") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
    w.writeheader()
    w.writerows(rows)

zones = {}
for r in rows:
    z = zones.setdefault(r["zone"], [0, 0])
    z[0] += r["llm_count"] or 0
    z[1] += r["roboflow_count"] or 0

llm_model = next((v["model"] for v in llm.values()), "not run yet")
rf_model = next((v["model"] for v in rf.values()), "not run yet")
table = "".join(f"<tr><td>{r['zone']}</td><td>{r['image']}</td><td class=n>{r['llm_count']}</td>"
                f"<td class=n>{r['roboflow_count']}</td><td class=n>{r['difference']}</td></tr>" for r in rows)
table += "".join(f"<tr class=tot><td>{z}</td><td>total</td><td class=n>{v[0]}</td><td class=n>{v[1]}</td>"
                 f"<td class=n>{v[0] - v[1]}</td></tr>" for z, v in zones.items())

html = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Empty shelf comparison</title><style>
body{{font:14px system-ui,sans-serif;margin:0;background:#f4f5f7;color:#1b1f24}}
header{{background:#1f3a5f;color:#fff;padding:16px 24px}} h1{{margin:0;font-size:20px}} header p{{margin:4px 0 0;opacity:.85}}
main{{padding:16px 24px;max-width:1400px;margin:auto}}
table{{border-collapse:collapse;background:#fff;margin-bottom:20px}} td,th{{border:1px solid #d9dde3;padding:6px 10px}}
th{{background:#e9eef5;text-align:left}} .n{{text-align:right}} tr.tot td{{font-weight:600;background:#f7f9fc}}
.card{{background:#fff;border:1px solid #d9dde3;border-radius:8px;padding:12px;margin-bottom:18px}}
.pair{{display:flex;gap:12px;flex-wrap:wrap}} .pair figure{{margin:0;flex:1;min-width:300px}}
figcaption{{font-weight:600;margin-bottom:6px}} canvas{{width:100%;height:auto;border-radius:4px}}
.llm{{color:#d62828}} .rf{{color:#1d6fd6}} label{{margin-right:14px}}
</style></head><body>
<header><h1>Empty shelf spaces – LLM vs. specialised model</h1>
<p><span style="color:#ffb3b3">■ LLM: {llm_model}</span> &nbsp; <span style="color:#a9cdff">■ Roboflow: {rf_model}</span></p></header>
<main>
<h2>Counts per image</h2>
<table><tr><th>Zone</th><th>Image</th><th>LLM count</th><th>Roboflow count</th><th>LLM − Roboflow</th></tr>{table}</table>
<p><label><input type=checkbox id=lbl checked> show numbers on boxes</label></p>
<div id=cards></div></main>
<script>
const DATA = {json.dumps(data)};
function draw(c, img, boxes, colour, numbers) {{
  c.width = img.naturalWidth; c.height = img.naturalHeight;
  const g = c.getContext('2d'); g.drawImage(img, 0, 0);
  g.lineWidth = Math.max(2, c.width / 250); g.font = `bold ${{Math.max(12, c.width/40)}}px sans-serif`;
  boxes.forEach((b, i) => {{
    g.strokeStyle = colour; g.fillStyle = colour + '33';
    g.fillRect(b.x1, b.y1, b.x2 - b.x1, b.y2 - b.y1); g.strokeRect(b.x1, b.y1, b.x2 - b.x1, b.y2 - b.y1);
    if (numbers) {{ g.fillStyle = colour; g.fillText(i + 1, b.x1 + 3, b.y1 + c.width/40); }}
  }});
}}
function render() {{
  const numbers = document.getElementById('lbl').checked, root = document.getElementById('cards');
  root.innerHTML = '';
  DATA.forEach(d => {{
    const card = document.createElement('div'); card.className = 'card';
    card.innerHTML = `<h3>${{d.zone}} · ${{d.id}}</h3><div class=pair>
      <figure><figcaption class=llm>LLM: ${{d.llm.length}} empty spaces</figcaption><canvas></canvas></figure>
      <figure><figcaption class=rf>Roboflow model: ${{d.rf.length}} empty spaces</figcaption><canvas></canvas></figure></div>`;
    root.appendChild(card);
    const [c1, c2] = card.querySelectorAll('canvas'), img = new Image();
    img.onload = () => {{ draw(c1, img, d.llm, '#d62828', numbers); draw(c2, img, d.rf, '#1d6fd6', numbers); }};
    img.src = d.src;
  }});
}}
document.getElementById('lbl').onchange = render; render();
</script></body></html>"""
with open(os.path.join(HERE, "compare.html"), "w", encoding="utf-8") as f:
    f.write(html)
print("Wrote compare.html and counts.csv – open compare.html in your browser.")
