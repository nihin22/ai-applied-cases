"""Shared LLM extraction used by Method 2 (cheap model) and Method 3 (expensive model).

Each PDF is sent directly to Google Gemini (the model reads the PDF itself) with a JSON schema, and the answer is
converted to the same CSV format as the other methods. Results are cached in outputs/raw/<method>/ so an
interrupted run (e.g. free-tier rate limit) can simply be started again and continues where it stopped.
Token usage per invoice is written to outputs/<method>_usage.csv for the cost paragraph.

The API key is read from the environment variable GEMINI_API_KEY – it is never stored in the code.
  PowerShell:  $env:GEMINI_API_KEY = "your-key"
"""
import base64
import csv
import json
import os
import sys
import time

import requests

from common import OUT_DIR, from_json, pdf_files, write_csvs

CHEAP_MODEL = "gemini-flash-lite-latest"
EXPENSIVE_MODEL = "gemini-flash-latest"   # Pro has (almost) no free-tier quota
API = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
MODELS_API = "https://generativelanguage.googleapis.com/v1beta/models?pageSize=1000"


class ModelUnavailable(Exception):
    """The model refused every retry (daily free-tier quota used up, or the model does not exist)."""

PROMPT = """Extract all information from this invoice PDF and return it as JSON that follows the schema.
- Write every number as a plain decimal with a dot, no thousands separators (e.g. 1234.50).
- Write dates as YYYY-MM-DD and countries as ISO 3166 alpha-2 codes (e.g. DE, AT, GB).
- vat_rate is a fraction (20% = 0.20). amount is the line total (quantity x unit price) as printed.
- Use 0 for a discount or VAT amount that is not on the invoice.
- Include every line item."""

ADDRESS = {"type": "OBJECT", "properties": {"street": {"type": "STRING"}, "postal_code": {"type": "STRING"},
                                             "city": {"type": "STRING"}},
           "required": ["street", "postal_code", "city"]}
SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "invoice_id": {"type": "STRING"}, "is_credit_note": {"type": "BOOLEAN"},
        "vendor": {"type": "STRING"}, "vendor_address": ADDRESS, "vendor_country": {"type": "STRING"},
        "recipient": {"type": "STRING"}, "recipient_address": ADDRESS, "recipient_country": {"type": "STRING"},
        "date": {"type": "STRING"}, "due_date": {"type": "STRING"}, "currency": {"type": "STRING"},
        "line_items": {"type": "ARRAY", "items": {"type": "OBJECT", "properties": {
            "description": {"type": "STRING"}, "quantity": {"type": "NUMBER"}, "unit_price": {"type": "NUMBER"},
            "vat_rate": {"type": "NUMBER"}, "amount": {"type": "NUMBER"}},
            "required": ["description", "quantity", "unit_price", "vat_rate", "amount"]}},
        "subtotal": {"type": "NUMBER"}, "vat_rate": {"type": "NUMBER"}, "vat_amount": {"type": "NUMBER"},
        "discount_amount": {"type": "NUMBER"}, "total": {"type": "NUMBER"},
        "payment_terms": {"type": "STRING"}, "bank_details": {"type": "STRING"},
    },
    # every field is required – optional fields are silently left out by small models (e.g. line amounts)
    "required": ["invoice_id", "is_credit_note", "vendor", "vendor_address", "vendor_country", "recipient",
                 "recipient_address", "recipient_country", "date", "due_date", "currency", "line_items",
                 "subtotal", "vat_rate", "vat_amount", "discount_amount", "total", "payment_terms", "bank_details"],
}


def call_gemini(pdf_path, model, prompt=PROMPT, retries=6):
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        sys.exit('Set your key first:  $env:GEMINI_API_KEY = "your-key"')
    with open(pdf_path, "rb") as f:
        pdf_b64 = base64.b64encode(f.read()).decode()
    body = {
        "contents": [{"role": "user", "parts": [
            {"inline_data": {"mime_type": "application/pdf", "data": pdf_b64}}, {"text": prompt}]}],
        "generationConfig": {"temperature": 0, "responseMimeType": "application/json", "responseSchema": SCHEMA,
                             "maxOutputTokens": 32768},   # thinking tokens count towards this limit
    }
    thinking = os.environ.get("GEMINI_THINKING", "").strip()      # e.g. low / minimal – less thinking = faster
    if thinking:
        body["generationConfig"]["thinkingConfig"] = {"thinkingLevel": thinking}
    wait, bad_json, timeouts = 10, 0, 0
    for attempt in range(retries):
        try:
            r = requests.post(API.format(model=model), headers={"x-goog-api-key": key}, json=body, timeout=180)
        except (requests.Timeout, requests.ConnectionError) as e:
            timeouts += 1                                  # the model did not answer within 3 minutes
            print(f"   no answer within 180 s ({type(e).__name__})")
            if timeouts >= 2:
                return {"_error": "no answer within 180 s, twice"}, {}
            continue
        if r.status_code == 200:
            data = r.json()
            cand = (data.get("candidates") or [{}])[0]
            text = "".join(p.get("text", "") for p in cand.get("content", {}).get("parts", []))
            try:
                return json.loads(text), data.get("usageMetadata", {})
            except json.JSONDecodeError:
                bad_json += 1                              # e.g. the model looped and the answer was cut off
                print(f"   invalid JSON from the model ({len(text):,} chars, finish={cand.get('finishReason')})")
                if bad_json >= 2:
                    return {"_error": f"invalid JSON after 2 attempts ({len(text):,} chars, "
                                      f"finish={cand.get('finishReason')})"}, data.get("usageMetadata", {})
                continue
        if r.status_code == 404:
            raise ModelUnavailable(f"{model}: model not found")
        if r.status_code == 429 and "PerDay" in r.text:  # daily quota used up – waiting will not help today
            raise ModelUnavailable(f"{model}: daily free-tier quota used up")
        if r.status_code in (429, 500, 503, 504):        # rate limit / overloaded: wait and retry
            print(f"   {r.status_code} from Gemini, waiting {wait}s …")
            time.sleep(wait)
            wait = min(wait * 2, 120)
            continue
        if r.status_code == 400 and "thinking" in r.text.lower() and "thinkingConfig" in body["generationConfig"]:
            print("   this model does not accept the thinking setting – continuing without it")
            body["generationConfig"].pop("thinkingConfig")
            continue
        raise RuntimeError(f"Gemini error {r.status_code}: {r.text[:300]}")
    raise ModelUnavailable(f"{model}: kept refusing after {retries} attempts (rate limit / quota)")


def fallback_models(first, tier):
    """first = the requested model; then every other model of the same price tier that this key can use.

    tier "cheap"     -> Flash-Lite models only (Method 2)
    tier "expensive" -> Flash and Pro models, never Lite (Method 3), Pro first because it is the most expensive.
    Each Gemini model has its own free-tier quota, so when one model's daily quota is used up the next one is tried.
    The model that produced each invoice is recorded in <method>_usage.csv.
    """
    extra = [m.strip() for m in os.environ.get("GEMINI_FALLBACK_MODELS", "").split(",") if m.strip()]
    found = []
    try:
        r = requests.get(MODELS_API, headers={"x-goog-api-key": os.environ.get("GEMINI_API_KEY", "").strip()},
                         timeout=30)
        for m in r.json().get("models", []):
            name = m.get("name", "").removeprefix("models/")
            if "generateContent" not in m.get("supportedGenerationMethods", []):
                continue
            if not name.startswith("gemini") or any(x in name for x in (
                    "image", "tts", "audio", "live", "embedding", "robotics", "computer-use", "thinking-exp")):
                continue
            lite = "lite" in name
            if tier == "cheap" and lite or tier == "expensive" and not lite and ("flash" in name or "pro" in name):
                found.append(name)
    except Exception as e:                                 # no list available: use only the given models
        print(f"   could not list models ({e})")
    found.sort(key=lambda n: (0 if "pro" in n else 1, "preview" in n or "exp" in n, [-ord(c) for c in n]))
    order = []
    for m in [first, *extra, *found]:
        if m not in order:
            order.append(m)
    return order


def extract_one(pdf_path, model, prompt=PROMPT):
    d, _ = call_gemini(pdf_path, model, prompt)
    return from_json(d)


def run(method, model, prompt=PROMPT, pause=4.0, tier=None):
    raw_dir = os.path.join(OUT_DIR, "raw", method)
    os.makedirs(raw_dir, exist_ok=True)
    usage_path = os.path.join(OUT_DIR, f"{method}_usage.csv")
    usage = {}
    if os.path.exists(usage_path):
        with open(usage_path, encoding="utf-8-sig") as f:
            usage = {r["invoice_id"]: r for r in csv.DictReader(f)}
    invoices, lines = [], []
    files = pdf_files()
    models = fallback_models(model, tier) if tier else [model]
    if len(models) > 1:
        print("Models in order of use (next one is used when a model's quota runs out):\n   " + ", ".join(models))
    stopped = False
    for n, p in enumerate(files, 1):
        iid = os.path.splitext(os.path.basename(p))[0]
        cache = os.path.join(raw_dir, iid + ".json")
        if os.path.exists(cache):
            with open(cache, encoding="utf-8") as f:
                d = json.load(f)
        elif stopped:
            continue
        else:
            d = None
            while models:
                model = models[0]
                print(f"[{n}/{len(files)}] {iid} -> {model}")
                t0 = time.time()
                try:
                    d, meta = call_gemini(p, model, prompt)
                    break
                except ModelUnavailable as e:
                    print(f"   {e} – switching model")
                    models.pop(0)
            if d is None:
                print("All models refused. Finished invoices are cached – run the same command again later.")
                stopped = True
                continue
            with open(cache, "w", encoding="utf-8") as f:
                json.dump(d, f, ensure_ascii=False, indent=1)
            usage[iid] = {"invoice_id": iid, "model": model,
                          "input_tokens": meta.get("promptTokenCount", 0),
                          "output_tokens": meta.get("candidatesTokenCount", 0),
                          "thinking_tokens": meta.get("thoughtsTokenCount", 0),
                          "seconds": round(time.time() - t0, 1)}
            time.sleep(pause)                              # stay under free-tier requests-per-minute
        if "_error" in d:                                  # failed extraction: counted as missing in evaluate.py
            print(f"   {iid}: no usable answer ({d['_error']})")
            continue
        d["invoice_id"] = iid                              # key results by file name
        inv, li = from_json(d)
        invoices.append(inv)
        lines.extend(li)
    if stopped:
        print(f"Only {len(invoices)}/{len(files)} invoices done – CSV files are written with these.")
    write_csvs(method, invoices, lines)
    with open(usage_path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["invoice_id", "model", "input_tokens", "output_tokens",
                                          "thinking_tokens", "seconds"])
        w.writeheader()
        w.writerows(usage.values())
    tot_in = sum(int(u["input_tokens"]) for u in usage.values())
    tot_out = sum(int(u["output_tokens"]) + int(u["thinking_tokens"] or 0) for u in usage.values())
    print(f"Tokens used: {tot_in:,} input, {tot_out:,} output (incl. thinking). Details in {usage_path}")
