"""Shared helpers for the four invoice-extraction methods: PDF text, number/date parsing, CSV output."""
import csv
import glob
import json
import os
import re
from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

import pdfplumber

HERE = os.path.dirname(os.path.abspath(__file__))
INVOICE_DIR = os.path.dirname(HERE)                       # .../Invoices
PDF_DIR = os.path.join(INVOICE_DIR, "pdf")
GT_DIR = os.path.join(INVOICE_DIR, "ground_truth")
OUT_DIR = os.path.join(HERE, "outputs")

INVOICE_FIELDS = [
    "invoice_id", "is_credit_note", "vendor", "vendor_street", "vendor_postal_code", "vendor_city", "vendor_country",
    "recipient", "recipient_street", "recipient_postal_code", "recipient_city", "recipient_country",
    "date", "due_date", "currency", "subtotal", "vat_rate", "vat_amount", "discount_amount", "total",
    "payment_terms", "bank_details",
]
LINE_FIELDS = ["invoice_id", "line_no", "description", "quantity", "unit_price", "vat_rate", "amount"]

COUNTRIES = {
    "austria": "AT", "germany": "DE", "france": "FR", "united kingdom": "GB", "switzerland": "CH",
    "netherlands": "NL", "belgium": "BE", "italy": "IT", "spain": "ES", "estonia": "EE", "luxembourg": "LU",
    "ireland": "IE", "denmark": "DK", "sweden": "SE", "poland": "PL", "czech republic": "CZ", "portugal": "PT",
    "finland": "FI", "norway": "NO", "latvia": "LV", "lithuania": "LT", "hungary": "HU", "slovakia": "SK",
}
MONTHS = {m: i for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august",
                                      "september", "october", "november", "december"], 1)}


def pdf_files():
    return sorted(glob.glob(os.path.join(PDF_DIR, "*.pdf")))


def pdf_text(path):
    with pdfplumber.open(path) as pdf:
        return "\n".join(page.extract_text() or "" for page in pdf.pages)


# ------------------------------------------------------------------ numbers
NUM_RE = r"-?\s?(?:EUR\s?)?-?\d[\d'.,]*\d|-?\d"


def parse_number(s):
    """Parse '1,234.56' (English), '1.234,56' (German) or 1'234.56 (Swiss) into Decimal."""
    if s is None:
        return None
    s = str(s).replace("EUR", "").replace("€", "").replace(" ", "").replace("’", "'").strip()
    if not s:
        return None
    neg = s.startswith("-") or s.endswith("-")
    s = s.strip("-").replace("'", "")
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):     # German 1.234,56
            s = s.replace(".", "").replace(",", ".")
        else:                               # English 1,234.56
            s = s.replace(",", "")
    elif "," in s:
        head, tail = s.rsplit(",", 1)
        s = s.replace(",", ".") if len(tail) == 2 and "," not in head else s.replace(",", "")
    elif s.count(".") > 1 or (s.count(".") == 1 and len(s.rsplit(".", 1)[1]) == 3 and not s.startswith("0.")):
        s = s.replace(".", "")              # German thousands only, e.g. 1.232
    try:
        v = Decimal(s)
    except InvalidOperation:
        return None
    return -v if neg else v


def money(v):
    """Decimal -> string with 2 decimals (or '' for None)."""
    if v is None or v == "":
        return ""
    return str(Decimal(v).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def rate(v):
    if v is None or v == "":
        return ""
    return str(Decimal(v).quantize(Decimal("0.01")) if Decimal(v) * 100 % 1 == 0 else Decimal(v).normalize())


def parse_date(s):
    """'15 April 2026' / '15.04.2026' / '2026-04-15' -> '2026-04-15'."""
    if not s:
        return ""
    s = s.strip()
    m = re.match(r"(\d{1,2})\.?\s+([A-Za-z]+)\s+(\d{4})", s)
    if m and m.group(2).lower() in MONTHS:
        return f"{int(m.group(3)):04d}-{MONTHS[m.group(2).lower()]:02d}-{int(m.group(1)):02d}"
    for fmt in ("%Y-%m-%d", "%d.%m.%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(s, fmt).strftime("%Y-%m-%d")
        except ValueError:
            pass
    return s


def country_code(name):
    if not name:
        return ""
    n = name.strip().lower()
    if len(n) == 2:
        return n.upper()
    return COUNTRIES.get(n, name.strip())


# ------------------------------------------------------------------ output
def write_csvs(method, invoices, lines):
    """invoices: list of dicts (INVOICE_FIELDS); lines: list of dicts (LINE_FIELDS)."""
    os.makedirs(OUT_DIR, exist_ok=True)
    p1 = os.path.join(OUT_DIR, f"{method}_invoices.csv")
    p2 = os.path.join(OUT_DIR, f"{method}_line_items.csv")
    with open(p1, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=INVOICE_FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(invoices)
    with open(p2, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=LINE_FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(lines)
    print(f"Wrote {p1}\nWrote {p2}")


def jnum(v):
    """Number from JSON: real numbers are taken as-is, strings are parsed with parse_number."""
    if isinstance(v, bool) or v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        d = Decimal(str(v))
    else:
        d = parse_number(v)
    return d if d is not None and d.is_finite() else None     # e.g. the model answered Infinity


def from_json(d):
    """Convert a nested invoice dict (ground-truth / LLM JSON schema) into flat CSV rows."""
    va, ra = d.get("vendor_address") or {}, d.get("recipient_address") or {}
    inv = {
        "invoice_id": d.get("invoice_id", ""),
        "is_credit_note": str(bool(d.get("is_credit_note"))).lower(),
        "vendor": d.get("vendor", ""), "vendor_street": va.get("street", ""),
        "vendor_postal_code": va.get("postal_code", ""), "vendor_city": va.get("city", ""),
        "vendor_country": country_code(d.get("vendor_country", "")),
        "recipient": d.get("recipient", ""), "recipient_street": ra.get("street", ""),
        "recipient_postal_code": ra.get("postal_code", ""), "recipient_city": ra.get("city", ""),
        "recipient_country": country_code(d.get("recipient_country", "")),
        "date": parse_date(d.get("date") or ""), "due_date": parse_date(d.get("due_date") or ""),
        "currency": d.get("currency", ""),
        "subtotal": money(jnum(d.get("subtotal"))), "vat_rate": rate(jnum(d.get("vat_rate"))),
        "vat_amount": money(jnum(d.get("vat_amount"))),
        "discount_amount": money(jnum(d.get("discount_amount")) or 0),   # no discount = 0
        "total": money(jnum(d.get("total"))),
        "payment_terms": d.get("payment_terms", ""), "bank_details": d.get("bank_details", ""),
    }
    lines = []
    for i, li in enumerate(d.get("line_items") or [], 1):
        q = jnum(li.get("quantity"))
        lines.append({
            "invoice_id": inv["invoice_id"], "line_no": i, "description": li.get("description", ""),
            "quantity": "" if q is None else (str(int(q)) if q == q.to_integral() else str(q)),
            "unit_price": money(jnum(li.get("unit_price"))),
            "vat_rate": rate(jnum(li.get("vat_rate"))), "amount": money(jnum(li.get("amount"))),
        })
    return inv, lines


def load_ground_truth():
    invs, lines = [], []
    for f in sorted(glob.glob(os.path.join(GT_DIR, "*.json"))):
        with open(f, encoding="utf-8") as fh:
            inv, li = from_json(json.load(fh))
        invs.append(inv)
        lines.extend(li)
    return invs, lines
