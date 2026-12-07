"""Step 3 – rate the visual fanciness (1-5) of every annual report in the reports folder.

For each PDF the script renders a sample of pages to small JPEG images – the cover, the first pages and pages
spread evenly through the report – and sends them to Gemini together with the rubric in fancy_definition.txt
(from step 2). Gemini answers with a score 1-5 and a short justification.

Free-tier friendly: images are small, the script pauses between reports, and every answer is cached in
output/fancy_cache/, so if the daily limit is reached you simply run the script again later.

Run:  py step3_rate_fancy.py            (optional: py step3_rate_fancy.py 12   -> number of pages per report)
Output: output/fancy_scores.csv
"""
import io
import json
import os
import sys
import time

import pypdfium2 as pdfium

from common import HERE, MODEL, OUT_DIR, REPORT_DIR, gemini, write_csv

PAGES = int(sys.argv[1]) if len(sys.argv) > 1 else 10
PAUSE = float(os.environ.get("PAUSE_SECONDS", "6"))
CACHE = os.path.join(OUT_DIR, "fancy_cache")
os.makedirs(CACHE, exist_ok=True)

SCHEMA = {"type": "OBJECT", "properties": {
    "score": {"type": "INTEGER"}, "reasons": {"type": "STRING"}}, "required": ["score", "reasons"]}


def sample_pages(n_total, k):
    """Cover + first pages + evenly spread pages (0-based indices)."""
    first = list(range(min(4, n_total)))
    rest = k - len(first)
    if n_total <= k:
        return list(range(n_total))
    step = (n_total - 4) / (rest + 1)
    spread = [int(4 + step * (i + 1)) for i in range(rest)]
    return sorted(set(first + spread))[:k]


def render(path, k):
    pdf = pdfium.PdfDocument(path)
    n = len(pdf)
    images = []
    for i in sample_pages(n, k):
        page = pdf[i]
        w = page.get_width()
        scale = min(1.5, 900 / max(w, 1))            # ~900 px wide is enough to judge design
        img = page.render(scale=scale).to_pil().convert("RGB")
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=70)
        images.append({"mime": "image/jpeg", "data": buf.getvalue()})
    pdf.close()
    return images, n


def main():
    rubric_path = os.path.join(HERE, "fancy_definition.txt")
    if not os.path.exists(rubric_path):
        raise SystemExit("Run step2_define_fancy.py first and read fancy_definition.txt.")
    rubric = open(rubric_path, encoding="utf-8").read()
    system = ("You rate the VISUAL design of annual reports. Use exactly this definition and scale:\n\n" + rubric +
              "\n\nJudge only what you see on the page images (layout, photography, colour, typography, "
              "infographics, overall polish), not the company's results. Return an integer score from 1 to 5.")
    files = sorted(f for f in os.listdir(REPORT_DIR) if f.lower().endswith(".pdf"))
    rows = []
    for n, fname in enumerate(files, 1):
        cache = os.path.join(CACHE, fname[:-4] + ".json")
        if os.path.exists(cache):
            rows.append(json.load(open(cache, encoding="utf-8")))
            continue
        print(f"[{n}/{len(files)}] {fname}")
        try:
            images, n_pages = render(os.path.join(REPORT_DIR, fname), PAGES)
        except Exception as e:
            print("   could not read PDF:", e)
            continue
        parts = images + [f"These are {len(images)} sample pages of a {n_pages}-page annual report. "
                          "Rate its visual fanciness."]
        try:
            text, usage, raw = gemini(parts, system=system, schema=SCHEMA, max_tokens=600)
            ans = json.loads(text)
        except Exception as e:
            print("   rating failed:", e)
            continue
        score = max(1, min(5, int(ans.get("score", 0) or 0)))
        row = {"file": fname, "fancy_score": score, "reasons": ans.get("reasons", ""), "pages_in_report": n_pages,
               "pages_rated": len(images), "model": raw.get("_model", MODEL), "input_tokens": usage.get("promptTokenCount", 0),
               "output_tokens": usage.get("candidatesTokenCount", 0)}
        json.dump(row, open(cache, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        rows.append(row)
        print(f"   score {score}: {row['reasons'][:100]}")
        time.sleep(PAUSE)
    write_csv(os.path.join(OUT_DIR, "fancy_scores.csv"), rows)
    print(f"\n{len(rows)}/{len(files)} reports rated -> output/fancy_scores.csv")


if __name__ == "__main__":
    main()
