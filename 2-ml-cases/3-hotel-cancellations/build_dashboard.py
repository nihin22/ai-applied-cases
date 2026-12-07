"""Turn Orange's predictions for the 200 planned reservations into
  * predictions_200.csv  – one row per reservation with the cancellation probability of the chosen model
  * dashboard.html       – nightly bookings vs. expected room use vs. the 37-room capacity (open in a browser)

In Orange: Predictions widget -> Save Data -> save as  planned_predictions.csv  (or .tab) in this folder.
Run:  py build_dashboard.py                   (optional: py build_dashboard.py "Random Forest")
"""
import json
import os
import sys
from datetime import date, timedelta

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
CAPACITY = 37
MONTHS = {m: i for i, m in enumerate(["January", "February", "March", "April", "May", "June", "July", "August",
                                      "September", "October", "November", "December"], 1)}


def read_orange(path):
    if path.endswith(".tab"):
        df = pd.read_csv(path, sep="\t", skiprows=[1, 2])
    else:
        df = pd.read_csv(path)
        # Orange CSV export may also carry type rows – drop them if present
        first = df.iloc[0].astype(str).str.lower()
        if first.isin(["continuous", "discrete", "string", "c", "d", "s", "time"]).any():
            df = df.iloc[2:].reset_index(drop=True) if df.iloc[1].astype(str).str.lower().isin(
                ["class", "meta", ""]).any() else df.iloc[1:].reset_index(drop=True)
    return df


path = next((os.path.join(HERE, f) for f in ("planned_predictions.csv", "planned_predictions.tab")
             if os.path.exists(os.path.join(HERE, f))), None)
if not path:
    sys.exit("Save Orange's predictions as planned_predictions.csv in this folder first.")
df = read_orange(path)
prob_cols = [c for c in df.columns if "(yes)" in c]
if not prob_cols:
    sys.exit(f"No probability column found. Columns are: {list(df.columns)}")
want = sys.argv[1] if len(sys.argv) > 1 else None
col = next((c for c in prob_cols if want and c.lower().startswith(want.lower())), prob_cols[0])
model = col.replace(" (yes)", "")
df["p_cancel"] = pd.to_numeric(df[col], errors="coerce")

# arrival date and nights
year = pd.to_numeric(df.get("ArrivalDateYear", pd.Series([2017] * len(df))), errors="coerce").fillna(2017).astype(int)
month = df["ArrivalDateMonth"].map(lambda m: MONTHS.get(str(m).strip(), None) if not str(m).isdigit() else int(m))
day = pd.to_numeric(df["ArrivalDateDayOfMonth"], errors="coerce").astype(int)
df["arrival"] = [date(y, m, d) for y, m, d in zip(year, month, day)]
df["nights"] = (pd.to_numeric(df["StaysInWeekendNights"]) + pd.to_numeric(df["StaysInWeekNights"])).clip(lower=1).astype(int)

id_col = next((c for c in df.columns if c.lower() in ("reservationid", "id", "bookingid")), None)
out = pd.DataFrame({"ReservationID": df[id_col] if id_col else range(1, len(df) + 1),
                    "ArrivalDate": df["arrival"], "Nights": df["nights"],
                    "CancellationProbability": df["p_cancel"].round(4),
                    "ExpectedToShowUp": (1 - df["p_cancel"]).round(4),
                    "PredictedCancel": (df["p_cancel"] >= 0.5).map({True: "yes", False: "no"}),
                    "Model": model})
out.to_csv(os.path.join(HERE, "predictions_200.csv"), index=False)

# nightly totals
nights = {}
for _, r in df.iterrows():
    for k in range(r["nights"]):
        n = r["arrival"] + timedelta(days=k)
        b, e = nights.get(n, (0, 0.0))
        nights[n] = (b + 1, e + (1 - r["p_cancel"]))
days = []
if nights:                                   # every night in the period, also nights without bookings
    d0, d1 = min(nights), max(nights)
    days = [d0 + timedelta(days=i) for i in range((d1 - d0).days + 1)]
    for d in days:
        nights.setdefault(d, (0, 0.0))
series = [{"date": d.isoformat(), "bookings": nights[d][0], "expected": round(nights[d][1], 2)} for d in days]
over = [s for s in series if s["expected"] > CAPACITY]
peak = max(series, key=lambda s: s["expected"]) if series else None
summary = {"model": model, "reservations": len(df), "nights": len(series),
           "nights_bookings_over_capacity": sum(s["bookings"] > CAPACITY for s in series),
           "nights_expected_over_capacity": len(over), "peak": peak,
           "avg_cancel_prob": round(float(df["p_cancel"].mean()), 3)}

html = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Hotel overbooking dashboard</title><style>
body{font:14px system-ui,sans-serif;margin:0;background:#f4f5f7;color:#1b1f24}
header{background:#1f3a5f;color:#fff;padding:16px 24px}h1{margin:0;font-size:20px}header p{margin:4px 0 0;opacity:.85}
main{max-width:1200px;margin:auto;padding:16px 24px}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:12px;margin-bottom:16px}
.tile{background:#fff;border:1px solid #d9dde3;border-radius:8px;padding:12px}.tile span{color:#5d6b7c;font-size:12px;display:block}.tile b{font-size:22px}
.card{background:#fff;border:1px solid #d9dde3;border-radius:8px;padding:12px}
svg text{font-size:11px;fill:#5d6b7c}.legend span{margin-right:16px}
table{border-collapse:collapse;width:100%;margin-top:12px}td,th{border-bottom:1px solid #e3e6ea;padding:4px 8px;text-align:right}th:first-child,td:first-child{text-align:left}
tr.over td{background:#fdecea}
</style></head><body>
<header><h1>Should the hotel overbook? – nightly bookings vs. expected room use</h1>
<p>Model: __MODEL__ · capacity 37 rooms · expected rooms = Σ (1 − cancellation probability) of the reservations staying that night</p></header>
<main><div class=tiles>
<div class=tile><span>Planned reservations</span><b>__N__</b></div>
<div class=tile><span>Average cancellation probability</span><b>__AVG__</b></div>
<div class=tile><span>Nights where bookings &gt; 37</span><b>__OVERB__</b></div>
<div class=tile><span>Nights where expected use &gt; 37</span><b>__OVERE__</b></div>
<div class=tile><span>Peak expected rooms</span><b>__PEAK__</b></div></div>
<div class=card><div class=legend><span style="color:#9fb8d4">■ booked rooms</span><span style="color:#1f4e79">━ expected rooms used</span><span style="color:#d62828">┄ capacity 37</span></div>
<svg id=chart viewBox="0 0 1100 380" width="100%"></svg>
<table id=tbl><tr><th>Night</th><th>Bookings</th><th>Expected rooms used</th><th>Spare rooms (37 − expected)</th></tr></table></div>
</main><script>
const S = __DATA__, CAP = 37, W = 1100, H = 380, L = 45, R = 10, T = 15, B = 45;
const svg = document.getElementById('chart'), max = Math.max(CAP + 5, ...S.map(s => s.bookings)) * 1.05;
const x = i => L + (i + 0.5) * (W - L - R) / S.length, y = v => H - B - v / max * (H - T - B), bw = (W - L - R) / S.length * 0.7;
let g = '';
for (let v = 0; v <= max; v += 10) g += `<line x1=${L} x2=${W-R} y1=${y(v)} y2=${y(v)} stroke="#eef0f3"/><text x=${L-6} y=${y(v)+4} text-anchor=end>${v}</text>`;
S.forEach((s, i) => { g += `<rect x=${x(i)-bw/2} y=${y(s.bookings)} width=${bw} height=${y(0)-y(s.bookings)} fill="${s.bookings>CAP?'#f2b8b5':'#9fb8d4'}"><title>${s.date}: ${s.bookings} bookings, ${s.expected} expected</title></rect>`;
  if (i % Math.ceil(S.length / 15) === 0) g += `<text x=${x(i)} y=${H-B+16} text-anchor=middle>${s.date.slice(5)}</text>`; });
g += `<polyline fill=none stroke="#1f4e79" stroke-width=2.5 points="${S.map((s,i)=>x(i)+','+y(s.expected)).join(' ')}"/>`;
g += `<line x1=${L} x2=${W-R} y1=${y(CAP)} y2=${y(CAP)} stroke="#d62828" stroke-width=2 stroke-dasharray="6 4"/><text x=${W-R} y=${y(CAP)-5} text-anchor=end fill="#d62828">capacity 37</text>`;
svg.innerHTML = g;
const tb = document.getElementById('tbl');
S.forEach(s => tb.insertAdjacentHTML('beforeend', `<tr class="${s.expected>CAP?'over':''}"><td>${s.date}</td><td>${s.bookings}</td><td>${s.expected.toFixed(1)}</td><td>${(CAP-s.expected).toFixed(1)}</td></tr>`));
</script></body></html>"""
html = (html.replace("__DATA__", json.dumps(series)).replace("__MODEL__", model).replace("__N__", str(len(df)))
        .replace("__AVG__", f"{summary['avg_cancel_prob']:.0%}").replace("__OVERB__", str(summary["nights_bookings_over_capacity"]))
        .replace("__OVERE__", str(summary["nights_expected_over_capacity"]))
        .replace("__PEAK__", f"{peak['expected']:.1f} ({peak['date']})" if peak else "–"))
open(os.path.join(HERE, "dashboard.html"), "w", encoding="utf-8").write(html)
print(json.dumps(summary, indent=1, default=str))
print("Wrote predictions_200.csv and dashboard.html")
