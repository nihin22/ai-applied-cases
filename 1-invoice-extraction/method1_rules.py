"""Method 1 – programmatic, non-LLM extraction.

Reads the text layer of each PDF with pdfplumber and extracts the fields with regular expressions.
It records the values exactly as printed on the invoice (no arithmetic checks).
Run:  py method1_rules.py
"""
import re

from common import (NUM_RE, country_code, money, parse_date, parse_number, pdf_files, pdf_text, rate,
                    write_csvs)

POSTAL = re.compile(r"^([A-Z]{1,2}\d[A-Z\d]?\s\d[A-Z]{2}|\d{4}\s[A-Z]{2}|\d{4,5})\s+(.+)$")
SUMMARY_START = re.compile(r"^(Subtotal|The subtotal|Net prices|Plus |Statutory VAT|All prices|VAT|Prices|"
                           r"Less|Discount|TOTAL|The total|Payment terms|Bank:|Thank you|-{5,})", re.I)
N = r"(-?\s?(?:EUR\s?)?-?\d[\d'.,]*\d|-?\d)"          # one number, optionally with EUR in front


def num(s):
    return parse_number(s) if s else None


def split_postal(s):
    m = POSTAL.match(s.strip())
    return (m.group(1), m.group(2)) if m else ("", s.strip())


def parse_header(lines, text):
    out = {}
    m = re.search(r"(?:Invoice|Credit Note) No:\s*(\S+)", text)
    out["invoice_id"] = m.group(1) if m else ""
    out["is_credit_note"] = "true" if re.search(r"CREDIT NOTE", text) else "false"
    # vendor block: line with "Invoice No:" then street (+Date:), postal/city (+Due:), country
    i = next(k for k, l in enumerate(lines) if re.search(r"(Invoice|Credit Note) No:", l))
    out["vendor"] = re.split(r"\s+(?:Invoice|Credit Note) No:", lines[i])[0].strip()
    street = re.split(r"\s+Date:", lines[i + 1])[0]
    postal_city = re.split(r"\s+Due:", lines[i + 2])[0]
    out["vendor_street"] = street.strip()
    out["vendor_postal_code"], out["vendor_city"] = split_postal(postal_city)
    out["vendor_country"] = country_code(lines[i + 3])
    m = re.search(r"Date:\s*([^\n]+)", text)
    out["date"] = parse_date(m.group(1)) if m else ""
    m = re.search(r"Due:\s*([^\n]+)", text)
    out["due_date"] = parse_date(m.group(1)) if m else ""
    # recipient block
    j = next((k for k, l in enumerate(lines) if l.strip() == "Bill to:"), None)
    if j is not None:
        block = [l for l in lines[j + 1:j + 6] if l.strip()][:3]
        out["recipient"] = block[0].strip() if block else ""
        out["recipient_street"] = block[1].strip() if len(block) > 1 else ""
        if len(block) > 2:
            pc, _, country = block[2].rpartition(",")
            out["recipient_postal_code"], out["recipient_city"] = split_postal(pc)
            out["recipient_country"] = country_code(country)
    m = re.search(r"Payment terms:\s*(.+)", text)
    out["payment_terms"] = m.group(1).strip() if m else ""
    m = re.search(r"Bank:\s*(.+)", text)
    out["bank_details"] = m.group(1).strip() if m else ""
    out["currency"] = "EUR" if "EUR" in text else ""
    return out


def parse_items(lines):
    items = []
    # table layout
    h = next((k for k, l in enumerate(lines) if re.match(r"Description\s+Qty\s+Unit Price\s+Amount", l)), None)
    if h is not None:
        for l in lines[h + 1:]:
            if SUMMARY_START.match(l.strip()):
                break
            m = re.match(rf"^(.*?)\s+(-?\d+)\s+{N}\s+{N}\s*$", l.strip())
            if m:
                items.append({"description": m.group(1).strip(), "quantity": m.group(2),
                              "unit_price": num(m.group(3)), "amount": num(m.group(4))})
            elif items and l.strip():                       # wrapped description
                items[-1]["description"] += " " + l.strip()
        return items
    # paragraph layout – first re-join sentences that wrap onto the next line ("... = " / "... =")
    joined = []
    for l in lines:
        if joined and re.search(r"(=|= EUR|× [^=]*)\s*$", joined[-1]) and not joined[-1].rstrip().endswith("."):
            joined[-1] = joined[-1].rstrip() + " " + l.strip()
        else:
            joined.append(l)
    for l in joined:
        s = l.strip()
        m = re.match(rf"^(.*):\s+(-?\d+)\s*[×x]\s*{N}(?:\s*EUR)?\s*=\s*{N}(?:\s*EUR)?\.?$", s)
        if m:
            items.append({"description": m.group(1).strip(), "quantity": m.group(2),
                          "unit_price": num(m.group(3)), "amount": num(m.group(4))})
            continue
        m = re.match(rf"^For (.*), we invoice\s+{N}(?:\s*EUR)?\.?$", s)
        if m:
            a = num(m.group(2))
            items.append({"description": m.group(1).strip(), "quantity": "1", "unit_price": a, "amount": a})
    return items


def first(pattern, text):
    m = re.search(pattern, text, re.I | re.M)
    return num(m.group(1)) if m else None


def parse_totals(text):
    out = {}
    out["subtotal"] = first(rf"^(?:Subtotal(?: \(incl\. VAT\))?:|The subtotal(?: including VAT)? is)\s*{N}", text)
    out["total"] = first(rf"^(?:TOTAL:|The total amount due is)\s*{N}", text)
    vat_lines = re.findall(rf"^(?:Statutory )?VAT(?: \(\d+%\))?:\s*{N}", text, re.M)
    vat_lines += re.findall(rf"VAT(?: \(\d+%\))? applies:\s*{N}", text)
    vat_lines += re.findall(rf"(?:Plus statutory VAT of|amounting to)\s*{N}", text)
    vat = [parse_number(v) for v in vat_lines]
    out["vat_amount"] = sum(vat) if vat else None
    rates = set(re.findall(r"(\d+(?:\.\d+)?)% VAT|VAT \((\d+)%\)", text))
    rates = {float(a or b) for a, b in rates}
    if re.search(r"reverse charge", text, re.I):
        out["vat_rate"] = 0
        out["vat_amount"] = out["vat_amount"] or 0
    elif len(rates) == 1:
        out["vat_rate"] = rates.pop() / 100
    else:
        out["vat_rate"] = None
    disc = re.search(rf"^(?:Discount \(.*?\):|Less: .*?:|adjustment per [^:(]*?(?:\([^)]*\))?:)\s*{N}\s*(?:EUR)?\s*$", text, re.M | re.I)
    disc = disc or re.search(rf"^Less .*?\(\s*{N}\s*(?:EUR)?\s*\)", text, re.M)
    disc = disc or re.search(rf"^Less an agreed rebate of\s*{N}", text, re.M)
    disc = disc or re.search(rf"^adjustment per .*?\(\s*{N}\s*(?:EUR)?\s*\)", text, re.M)
    out["discount_amount"] = abs(parse_number(disc.group(1))) if disc else 0
    return out


def extract(path):
    text = pdf_text(path)
    lines = text.splitlines()
    inv = parse_header(lines, text)
    t = parse_totals(text)
    inv.update({k: money(t[k]) for k in ("subtotal", "vat_amount", "discount_amount", "total")})
    inv["vat_rate"] = rate(t["vat_rate"]) if t["vat_rate"] is not None else ""
    items = parse_items(lines)
    rows = [{"invoice_id": inv["invoice_id"], "line_no": n, "description": it["description"],
             "quantity": it["quantity"], "unit_price": money(it["unit_price"]), "vat_rate": inv["vat_rate"],
             "amount": money(it["amount"])} for n, it in enumerate(items, 1)]
    return inv, rows


def main():
    invoices, lines = [], []
    for p in pdf_files():
        try:
            inv, rows = extract(p)
        except Exception as e:                  # keep going; a failed invoice just scores 0
            print(f"{p}: {e}")
            continue
        invoices.append(inv)
        lines.extend(rows)
    write_csvs("method1_rules", invoices, lines)


if __name__ == "__main__":
    main()
