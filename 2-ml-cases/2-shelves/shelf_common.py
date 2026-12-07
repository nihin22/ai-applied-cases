"""Shared helpers for Part 2: find the shelf photos, read keys from .env, save detections."""
import glob
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
RESULTS = os.path.join(HERE, "results")
os.makedirs(RESULTS, exist_ok=True)


def load_env(path=os.path.join(HERE, ".env")):
    if os.path.exists(path):
        for line in open(path, encoding="utf-8-sig"):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


load_env()


def images():
    """All shelf photos in the zone folders (this script lives in the 'Part 2 - shelves' folder)."""
    out = []
    for p in sorted(glob.glob(os.path.join(HERE, "zone *", "*.jp*g"))):
        out.append({"id": os.path.basename(os.path.dirname(p)).replace(" ", "") + "_" + os.path.basename(p).split("_jpg")[0],
                    "zone": os.path.basename(os.path.dirname(p)), "path": p,
                    "rel": os.path.relpath(p, HERE).replace("\\", "/")})
    return out


def save(name, data):
    with open(os.path.join(RESULTS, name), "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1)


def load(name):
    p = os.path.join(RESULTS, name)
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {}
