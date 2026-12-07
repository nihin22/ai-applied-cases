"""Specialised computer-vision model from Roboflow Universe.

Model: "Empty Spaces Detection in Shelf Data" (empty-spaces-detection-in-shelf-data, version 2, class emptySpaces)
https://universe.roboflow.com/dsjourney/empty-spaces-detection-in-shelf-data/model/2
It is called through Roboflow's hosted inference API. Boxes come back as centre x/y + width/height in pixels and
are saved to results/roboflow.json.

Run:  py shelf_roboflow.py        (ROBOFLOW_API_KEY in .env – free key from app.roboflow.com → Settings → API Keys)
Options: py shelf_roboflow.py <model_id/version> <min_confidence 0-1>
"""
import base64
import os
import sys
import time

import requests

from shelf_common import images, save

MODEL = sys.argv[1] if len(sys.argv) > 1 else "empty-spaces-detection-in-shelf-data/2"
CONF = float(sys.argv[2]) if len(sys.argv) > 2 else 0.40


def detect(path):
    key = os.environ.get("ROBOFLOW_API_KEY", "").strip()
    if not key:
        raise SystemExit('Set ROBOFLOW_API_KEY in .env or:  $env:ROBOFLOW_API_KEY = "your-key"')
    with open(path, "rb") as f:
        img = base64.b64encode(f.read()).decode()
    r = requests.post(f"https://serverless.roboflow.com/{MODEL}", params={"api_key": key},
                      data=img, headers={"Content-Type": "application/x-www-form-urlencoded"}, timeout=120)
    if r.status_code != 200:
        raise RuntimeError(f"Roboflow error {r.status_code}: {r.text[:300]}")
    return r.json()


def main():
    results = {}
    for im in images():
        print(im["id"])
        d = detect(im["path"])
        boxes = []
        for p in d.get("predictions", []):
            if p.get("confidence", 1) < CONF:
                continue
            x, y, w, h = p["x"], p["y"], p["width"], p["height"]
            boxes.append({"x1": round(x - w / 2), "y1": round(y - h / 2), "x2": round(x + w / 2),
                          "y2": round(y + h / 2), "conf": round(p.get("confidence", 0), 3)})
        results[im["id"]] = {"model": MODEL, "count": len(boxes), "boxes": boxes, "min_confidence": CONF}
        print(f"   {len(boxes)} empty spaces")
        time.sleep(1)
    save("roboflow.json", results)
    print("Saved results/roboflow.json")


if __name__ == "__main__":
    main()
