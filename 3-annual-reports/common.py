"""Shared helpers: settings, .env loading, Gemini calls with free-tier friendly retries, CSV helpers."""
import base64
import csv
import json
import os
import re
import time
import unicodedata

import requests

HERE = os.path.dirname(os.path.abspath(__file__))
REPORT_DIR = os.path.join(HERE, "reports")
OUT_DIR = os.path.join(HERE, "output")
os.makedirs(REPORT_DIR, exist_ok=True)
os.makedirs(OUT_DIR, exist_ok=True)


def load_env(path=os.path.join(HERE, ".env")):
    """Read GEMINI_API_KEY etc. from a git-ignored .env file (the key is never written in the code)."""
    if os.path.exists(path):
        for line in open(path, encoding="utf-8-sig"):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


load_env()
MODEL = os.environ.get("GEMINI_MODEL", "gemini-flash-lite-latest")
SEARCH_MODEL = os.environ.get("GEMINI_SEARCH_MODEL", "gemini-flash-latest")
API = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
MODELS_API = "https://generativelanguage.googleapis.com/v1beta/models?pageSize=1000"
_DEAD = set()          # models whose daily free-tier quota is used up (skipped for the rest of the run)
_FALLBACK = {}         # requested model -> ordered list of models to try


def _model_order(first):
    """The requested model first, then other Flash-Lite and Flash models available to the key.

    Each Gemini model has its own free-tier quota, so when one model's daily quota is used up the next one is
    used. Lite models come first when a Lite model was requested (cheap tasks), otherwise Flash models first.
    """
    if first in _FALLBACK:
        return _FALLBACK[first]
    found = []
    try:
        r = requests.get(MODELS_API, headers={"x-goog-api-key": os.environ.get("GEMINI_API_KEY", "").strip()},
                         timeout=30)
        for m in r.json().get("models", []):
            name = m.get("name", "").removeprefix("models/")
            if ("generateContent" in m.get("supportedGenerationMethods", []) and name.startswith("gemini")
                    and "flash" in name and not any(x in name for x in (
                        "image", "tts", "audio", "live", "embedding", "robotics", "computer-use", "thinking-exp"))):
                found.append(name)
    except Exception as e:
        print(f"   could not list models ({e})")
    want_lite = "lite" in first
    found.sort(key=lambda n: (("lite" in n) != want_lite, "preview" in n or "exp" in n, [-ord(c) for c in n]))
    order = list(dict.fromkeys([first, *found]))
    if len(order) > 1:
        print("   models in order of use when a daily quota runs out: " + ", ".join(order))
    _FALLBACK[first] = order
    return order


def gemini(parts, model=None, system=None, schema=None, tools=None, max_tokens=2048, retries=3, timeout=180):
    """Call Gemini; switches to the next model when one model's daily quota is used up.
    Returns (text, usage, raw); raw["_model"] is the model that answered."""
    for m in _model_order(model or MODEL):
        if (m, bool(tools)) in _DEAD:
            continue
        try:
            return _gemini_one(parts, m, system, schema, tools, max_tokens, retries, timeout)
        except _ModelUnavailable as e:
            print(f"   {e} – switching model")
            _DEAD.add((m, bool(tools)))
    raise RuntimeError("All Gemini models refused" + (" Google Search" if tools else "") +
                       " (free-tier quotas used up). Run the script again tomorrow – it continues where it stopped.")


class _ModelUnavailable(Exception):
    pass


def _gemini_one(parts, model, system, schema, tools, max_tokens, retries, timeout):
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        raise SystemExit('GEMINI_API_KEY missing: put it in .env or run  $env:GEMINI_API_KEY = "your-key"')
    ps = []
    for p in parts:
        if isinstance(p, str):
            ps.append({"text": p})
        else:
            ps.append({"inline_data": {"mime_type": p["mime"], "data": base64.b64encode(p["data"]).decode()}})
    body = {"contents": [{"role": "user", "parts": ps}],
            "generationConfig": {"temperature": 0, "maxOutputTokens": max_tokens}}
    if system:
        body["systemInstruction"] = {"parts": [{"text": system}]}
    if schema:
        body["generationConfig"].update({"responseMimeType": "application/json", "responseSchema": schema})
    if tools:
        body["tools"] = tools
    wait = 15
    for attempt in range(retries):
        try:
            r = requests.post(API.format(model=model), headers={"x-goog-api-key": key}, json=body,
                              timeout=timeout)
        except (requests.Timeout, requests.ConnectionError) as e:
            print(f"   network/timeout ({type(e).__name__}), retrying …")
            continue
        if r.status_code == 200:
            data = r.json()
            cand = (data.get("candidates") or [{}])[0]
            text = "".join(p.get("text", "") for p in cand.get("content", {}).get("parts", []))
            data["_model"] = model
            return text, data.get("usageMetadata", {}), data
        if r.status_code == 404:
            raise _ModelUnavailable(f"{model}: model not found")
        if r.status_code == 429 and tools and "exceeded your current quota" in r.text:
            # Google Search grounding has no (or no remaining) free-tier quota – waiting does not help
            raise _ModelUnavailable(f"{model}: no free-tier quota for Google Search")
        if r.status_code == 429 and ("PerDay" in r.text or "limit: 0" in r.text or '"limit": 0' in r.text):
            quota = re.findall(r'"quotaId":\s*"([^"]+)"', r.text)
            raise _ModelUnavailable(f"{model}: no free-tier quota left ({', '.join(dict.fromkeys(quota)) or 'quota'})")
        if r.status_code == 400 and tools and "tool" in r.text.lower():
            raise _ModelUnavailable(f"{model}: does not support Google Search")
        if r.status_code in (429, 500, 503, 504):
            msg = ""
            try:
                msg = r.json().get("error", {}).get("message", "")[:160]
            except Exception:
                pass
            quota = ", ".join(dict.fromkeys(re.findall(r'"quotaId":\s*"([^"]+)"', r.text)))
            print(f"   Gemini {r.status_code} on {model} (busy / per-minute limit) – waiting {wait}s  {quota or msg}")
            time.sleep(wait)
            wait = min(wait * 2, 120)
            continue
        raise RuntimeError(f"Gemini error {r.status_code}: {r.text[:300]}")
    raise _ModelUnavailable(f"{model}: kept refusing after {retries} attempts")


def read_csv(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        sample = f.read(4096)
        f.seek(0)
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t") if sample else csv.excel
        return list(csv.DictReader(f, dialect=dialect))


def write_csv(path, rows, fields=None):
    fields = fields or list(dict.fromkeys(k for r in rows for k in r))
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def slug(name):
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z0-9]+", "_", s).strip("_")[:60] or "company"


def norm_name(name):
    """Normalise company names for matching: lower case, no accents, no legal suffixes."""
    s = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode().lower()
    s = s.replace("&", " and ")
    s = re.sub(r"\b(a/s|as|aps|plc|ab|asa|hf|holding|group|groups|the|ltd|limited|inc|se|nv|sa|s\.a\.|amba|af 1990)\b", " ", s)
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return " ".join(s.split())


def get(row, *names):
    """Case-insensitive column lookup with several possible names (database exports differ)."""
    low = {k.lower().strip(): v for k, v in row.items() if k}
    for n in names:
        if n.lower() in low and str(low[n.lower()]).strip():
            return str(low[n.lower()]).strip()
    return ""
