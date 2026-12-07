"""LLM detection of empty shelf spaces with Google Gemini.

Each photo is sent to Gemini, which returns every empty space (gap where products are missing) as a bounding box
[ymin, xmin, ymax, xmax] on a 0-1000 scale (Gemini's standard box format). The boxes are converted to pixels and
saved to results/llm.json for the comparison page.

Run:  py shelf_llm.py        (GEMINI_API_KEY in .env or  $env:GEMINI_API_KEY = "...")
"""
import base64
import json
import os
import sys
import time

import requests
from PIL import Image

from shelf_common import images, load, save

MODEL = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("GEMINI_MODEL", "gemini-flash-latest")
PROMPT = """This is a photo of supermarket shelves. Find every EMPTY SPACE on the shelves: a place on a shelf where
products are missing and the shelf back or the shelf itself is visible (out-of-stock gap). Do not mark spaces
between shelves, price labels, the floor or areas outside the shelves. Each separate gap is one detection.
Return a JSON list; for each gap give "box_2d": [ymin, xmin, ymax, xmax] with coordinates normalised to 0-1000,
and "label": "empty". Return [] if there are no empty spaces."""
SCHEMA = {"type": "ARRAY", "items": {"type": "OBJECT", "properties": {
    "box_2d": {"type": "ARRAY", "items": {"type": "INTEGER"}}, "label": {"type": "STRING"}},
    "required": ["box_2d"]}}


FALLBACK = "gemini-flash-lite-latest"
MODELS = list(dict.fromkeys([MODEL, FALLBACK]))
current = MODEL            # the model that worked last time; used first until it fails


def detect(path):
    """Returns (detections, usage, model_used). Starts with the model that worked last time and keeps using it
    until it fails; then the other model is tried. Less 'thinking' for speed."""
    global current
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        raise SystemExit('Set GEMINI_API_KEY in .env or:  $env:GEMINI_API_KEY = "your-key"')
    with open(path, "rb") as f:
        img = base64.b64encode(f.read()).decode()
    order = [current] + [m for m in MODELS if m != current]
    for model in order:
        cfg = {"temperature": 0, "responseMimeType": "application/json", "responseSchema": SCHEMA,
               "thinkingConfig": {"thinkingLevel": "low"}}
        body = {"contents": [{"role": "user", "parts": [{"inline_data": {"mime_type": "image/jpeg", "data": img}},
                                                        {"text": PROMPT}]}], "generationConfig": cfg}
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        timeouts = 0
        for wait in (10, 20, 40, 80):
            try:
                r = requests.post(url, headers={"x-goog-api-key": key}, json=body, timeout=120)
            except (requests.Timeout, requests.ConnectionError):
                timeouts += 1
                print(f"   {model}: no answer within 120 s")
                if timeouts >= 2:
                    break
                continue
            if r.status_code == 200:
                d = r.json()
                text = "".join(p.get("text", "") for p in d["candidates"][0]["content"]["parts"])
                if model != current:
                    print(f"   switching to {model} for the next images")
                current = model
                return json.loads(text), d.get("usageMetadata", {}), model
            if r.status_code == 400 and "thinking" in r.text.lower() and "thinkingConfig" in cfg:
                cfg.pop("thinkingConfig")                 # model does not support the setting
                continue
            if r.status_code in (429, 500, 503):
                print(f"   Gemini {r.status_code}, waiting {wait}s")
                time.sleep(wait)
                continue
            raise RuntimeError(f"Gemini error {r.status_code}: {r.text[:300]}")
        print(f"   giving up on {model}")
    raise RuntimeError("Gemini did not answer – run the script again later (finished images are kept).")


def main():
    results = load("llm.json")
    for im in images():
        if im["id"] in results:
            continue
        print(im["id"])
        w, h = Image.open(im["path"]).size
        raw, usage, used = detect(im["path"])
        boxes = []
        for d in raw:
            b = d.get("box_2d") or []
            if len(b) != 4:
                continue
            y1, x1, y2, x2 = b
            boxes.append({"x1": round(x1 / 1000 * w), "y1": round(y1 / 1000 * h),
                          "x2": round(x2 / 1000 * w), "y2": round(y2 / 1000 * h), "conf": None})
        results[im["id"]] = {"model": used, "count": len(boxes), "boxes": boxes,
                             "tokens": usage.get("totalTokenCount", 0)}
        print(f"   {len(boxes)} empty spaces")
        save("llm.json", results)
        time.sleep(5)
    print("Saved results/llm.json")


if __name__ == "__main__":
    main()
