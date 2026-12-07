"""Method 4 – refined hybrid method.

Starts from the deterministic parser of Method 1 (free, exact transcription of the numbers) and then fixes the
mistakes found in Methods 1-3 with accounting rules instead of trusting the printed summary figures:

  1. Text glyphs: pdfplumber mis-decodes some Symbol-font characters (e.g. "↔" becomes "«"); descriptions are
     re-read with pypdf, which decodes them correctly.
  2. VAT-inclusive invoices ("All prices include 20% VAT", "Subtotal (incl. VAT)"): line prices are converted to
     net prices (gross / (1 + rate)) so that every invoice is stored on the same net basis.
  3. VAT rate not printed ("Statutory VAT applies"): derived from VAT amount / subtotal, else the 20% standard rate.
     Reverse charge -> 0%. Mixed rates -> each line's rate is found by matching the printed VAT lines.
  4. Subtotal is recomputed as the sum of the line amounts (printed subtotals contain arithmetic errors).
  5. Discounts: percentage discounts are recomputed on the net subtotal; fixed rebates are kept; conditional
     trade terms such as "2/10 net 30" are not deducted (discount 0) because they depend on future payment.
  6. VAT and total are recomputed: total = subtotal + VAT - discount (printed totals contain errors).
  7. Every invoice is checked; differences between printed and recomputed figures are written to
     outputs/method4_refined_flags.csv so an accountant can follow up with the vendor.
  8. Optional: if the parser cannot read an invoice at all, the cheap LLM (Method 2) is used as a fallback
     (only when GEMINI_API_KEY is set).

Run:  py method4_refined.py
"""
import csv
import itertools
import os
import re
from decimal import Decimal, ROUND_HALF_UP

import pypdf

import method1_rules as m1
from common import OUT_DIR, money, parse_number, pdf_files, pdf_text, rate, write_csvs

D = Decimal
CENT = D("0.01")
STANDARD_RATE = D("0.20")
KNOWN_RATES = [D("0.20"), D("0.19"), D("0.10"), D("0.07"), D("0.05"), D("0.21"), D("0.25"), D("0.081"),
               D("0.077"), D("0")]


def r2(x):
    return D(x).quantize(CENT, rounding=ROUND_HALF_UP)


def fix_glyphs(desc, py_text):
    """pdfplumber mis-decodes some Symbol-font characters (e.g. '↔' -> '«'). If the description contains a
    character that pypdf's text does not have, re-read that description from the pypdf text."""
    bad = [ch for ch in set(desc) if ch not in py_text]
    if not bad:
        return desc
    pattern = "".join("." if ch in bad else re.escape(ch) for ch in desc)
    m = re.search(pattern, py_text)
    return m.group(0) if m else desc


def find_percent_discount(text):
    """Return (percent, conditional) for a stated percentage discount."""
    m = re.search(r"(?:Discount|Less)\s*\(?\s*(\d+(?:\.\d+)?)%[^\n]*discount", text, re.I)
    m = m or re.search(r"adjustment per[^\n]*?\(?-\s?(\d+(?:\.\d+)?)%", text, re.I)
    return D(m.group(1)) / 100 if m else None


def mixed_rates(amounts, vat_by_rate):
    """Assign a VAT rate to every line so that sum(line * rate) matches each printed VAT line (subset search)."""
    rates = list(vat_by_rate)
    n = len(amounts)
    best, best_err = None, None
    for combo in itertools.product(range(len(rates)), repeat=n):
        err = D(0)
        for k, rt in enumerate(rates):
            base = sum((amounts[i] for i in range(n) if combo[i] == k), D(0))
            err += abs(r2(base * rt) - vat_by_rate[rt])
        if best_err is None or err < best_err:
            best, best_err = combo, err
    return [rates[c] for c in best]


def refine(path):
    text = pdf_text(path)
    lines = text.splitlines()
    py_text = pypdf.PdfReader(path).pages[0].extract_text()
    inv = m1.parse_header(lines, text)
    printed = m1.parse_totals(text)
    items = m1.parse_items(lines)
    if not items:
        raise ValueError("no line items found")
    for it in items:
        it["description"] = fix_glyphs(it["description"], py_text)
        it["quantity"] = D(it["quantity"])

    flags = []
    reverse = bool(re.search(r"reverse charge", text, re.I))
    included = bool(re.search(r"include[sd]? \d+% VAT|incl\. VAT|including VAT", text, re.I))
    vat_lines = {D(r) / 100: abs(parse_number(v)) for r, v in
                 re.findall(rf"^VAT \((\d+)%\):\s*{m1.N}", text, re.M)}

    # ---- VAT rate
    stated = re.findall(r"(\d+(?:\.\d+)?)% VAT|VAT \((\d+(?:\.\d+)?)%\)", text)
    stated = {D(a or b) / 100 for a, b in stated}
    if reverse:
        vat_rate = D(0)
    elif len(vat_lines) > 1:
        vat_rate = None                                    # mixed rates
    elif len(stated) == 1:
        vat_rate = stated.pop()
    else:
        vat_rate = None
        if printed["vat_amount"] and printed["subtotal"]:
            implied = abs(printed["vat_amount"] / printed["subtotal"])
            vat_rate = min(KNOWN_RATES, key=lambda r: abs(r - implied))
        vat_rate = STANDARD_RATE if vat_rate is None else vat_rate
        flags.append(f"VAT rate not printed; used {vat_rate * 100:.0f}%")

    # ---- line items on a net basis
    for it in items:
        it["unit_price"] = D(it["unit_price"])
        if included and vat_rate:
            it["unit_price"] = r2(it["unit_price"] / (1 + vat_rate))
        it["amount"] = r2(it["unit_price"] * it["quantity"])
    if included:
        flags.append("prices printed incl. VAT; converted to net")

    if vat_rate is None:                                   # mixed VAT: find each line's rate
        line_rates = mixed_rates([it["amount"] for it in items], vat_lines)
    else:
        line_rates = [vat_rate] * len(items)

    subtotal = sum((it["amount"] for it in items), D(0))
    vat = sum((r2(sum((it["amount"] for it, lr in zip(items, line_rates) if lr == rt), D(0)) * rt)
               for rt in set(line_rates)), D(0))

    # ---- discount
    pct = find_percent_discount(text)
    if pct is not None:
        discount = r2(abs(subtotal) * pct)
    else:
        discount = D(printed["discount_amount"] or 0)
    if re.search(r"\b\d+/\d+ net \d+", inv.get("payment_terms", "")) and not printed["discount_amount"]:
        flags.append("conditional early-payment terms; discount not deducted")
    total = subtotal + vat - discount

    # ---- compare with printed figures
    def chk(name, calc, shown, basis_ok=True):
        if shown is not None and basis_ok and abs(D(shown) - calc) > D("0.02"):
            flags.append(f"printed {name} {money(shown)} differs from recomputed {money(calc)}")
    chk("subtotal", subtotal, printed["subtotal"], not included)
    if included and printed["subtotal"] is not None:
        chk("subtotal incl. VAT", r2(subtotal * (1 + (vat_rate or 0))), printed["subtotal"])
    chk("total", total, printed["total"])

    inv.update({"subtotal": money(subtotal), "vat_amount": money(vat), "discount_amount": money(discount),
                "total": money(total), "vat_rate": rate(vat_rate) if vat_rate is not None else ""})
    rows = [{"invoice_id": inv["invoice_id"], "line_no": n, "description": it["description"],
             "quantity": str(int(it["quantity"])) if it["quantity"] == it["quantity"].to_integral()
             else str(it["quantity"]), "unit_price": money(it["unit_price"]), "vat_rate": rate(lr),
             "amount": money(it["amount"])} for n, (it, lr) in enumerate(zip(items, line_rates), 1)]
    return inv, rows, flags


def llm_fallback(path):
    if not os.environ.get("GEMINI_API_KEY"):
        return None
    import llm_extract
    return llm_extract.extract_one(path, os.environ.get("GEMINI_CHEAP_MODEL", llm_extract.CHEAP_MODEL))


def main():
    invoices, lines, flag_rows = [], [], []
    for p in pdf_files():
        try:
            inv, rows, flags = refine(p)
        except Exception as e:
            print(f"{os.path.basename(p)}: parser failed ({e}); trying LLM fallback")
            res = llm_fallback(p)
            if not res:
                continue
            inv, rows = res
            flags = [f"parser failed ({e}); extracted with LLM fallback"]
        invoices.append(inv)
        lines.extend(rows)
        flag_rows += [{"invoice_id": inv["invoice_id"], "flag": f} for f in flags]
    write_csvs("method4_refined", invoices, lines)
    with open(os.path.join(OUT_DIR, "method4_refined_flags.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["invoice_id", "flag"])
        w.writeheader()
        w.writerows(flag_rows)
    print(f"{len(flag_rows)} review flags written to outputs/method4_refined_flags.csv")


if __name__ == "__main__":
    main()
