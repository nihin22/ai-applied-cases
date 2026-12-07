"""Compare each method's CSV output with the ground truth.

Run:  py evaluate.py            -> prints the comparison and writes outputs/comparison.csv + outputs/errors_<method>.csv
"""
import csv
import glob
import json
import os
import sys
import unicodedata
from collections import Counter, defaultdict
from decimal import Decimal

from common import GT_DIR, INVOICE_FIELDS, OUT_DIR, load_ground_truth

METHODS = ["method1_rules", "method2_llm_cheap", "method3_llm_expensive", "method4_refined"]
NUMERIC = {"subtotal", "vat_rate", "vat_amount", "discount_amount", "total", "quantity", "unit_price", "amount"}
SCORED = [f for f in INVOICE_FIELDS if f != "invoice_id"]
LINE_SCORED = ["description", "quantity", "unit_price", "vat_rate", "amount"]


def norm(field, v):
    v = "" if v is None else str(v).strip()
    if field in NUMERIC:
        if v == "":
            return ""
        try:
            return str(Decimal(v).quantize(Decimal("0.001")))
        except Exception:
            return v
    v = unicodedata.normalize("NFKC", v).casefold()
    return " ".join(v.replace("«", "<").split())


def read(path):
    with open(path, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def variants():
    out = {}
    for f in glob.glob(os.path.join(GT_DIR, "*.json")):
        d = json.load(open(f, encoding="utf-8"))
        out[d["invoice_id"]] = d["variants"]
    return out


def evaluate(method, gt_inv, gt_lines, var):
    p1 = os.path.join(OUT_DIR, f"{method}_invoices.csv")
    p2 = os.path.join(OUT_DIR, f"{method}_line_items.csv")
    if not os.path.exists(p1):
        return None
    pred_inv = {r["invoice_id"]: r for r in read(p1)}
    pred_lines = defaultdict(list)
    for r in read(p2):
        pred_lines[r["invoice_id"]].append(r)
    gl = defaultdict(list)
    for r in gt_lines:
        gl[r["invoice_id"]].append(r)

    field_ok, errors, perfect = Counter(), [], 0
    line_ok = Counter()
    n_lines = 0
    for g in gt_inv:
        iid = g["invoice_id"]
        p = pred_inv.get(iid, {})
        bad = []
        for f in SCORED:
            if norm(f, g[f]) == norm(f, p.get(f, "")):
                field_ok[f] += 1
            else:
                bad.append(f)
                errors.append({"invoice_id": iid, "level": "invoice", "field": f, "expected": g[f],
                               "extracted": p.get(f, ""), **{f"variant_{k}": v for k, v in var[iid].items()}})
        pl = sorted(pred_lines.get(iid, []), key=lambda r: int(r["line_no"] or 0))
        if len(pl) != len(gl[iid]):
            bad.append("line_count")
            errors.append({"invoice_id": iid, "level": "line", "field": "line_count", "expected": len(gl[iid]),
                           "extracted": len(pl), **{f"variant_{k}": v for k, v in var[iid].items()}})
        for k, gline in enumerate(gl[iid]):
            n_lines += 1
            pline = pl[k] if k < len(pl) else {}
            for f in LINE_SCORED:
                if norm(f, gline[f]) == norm(f, pline.get(f, "")):
                    line_ok[f] += 1
                else:
                    bad.append("line_" + f)
                    errors.append({"invoice_id": iid, "level": "line", "field": f"line{k + 1}_{f}",
                                   "expected": gline[f], "extracted": pline.get(f, ""),
                                   **{f"variant_{k2}": v for k2, v in var[iid].items()}})
        perfect += not bad
    n = len(gt_inv)
    res = {"method": method, "invoices_fully_correct": f"{perfect}/{n}",
           "header_field_accuracy": round(100 * sum(field_ok.values()) / (n * len(SCORED)), 1),
           "line_field_accuracy": round(100 * sum(line_ok.values()) / (n_lines * len(LINE_SCORED)), 1)}
    for f in ["subtotal", "vat_rate", "vat_amount", "discount_amount", "total", "date", "due_date", "vendor",
              "recipient", "vendor_postal_code", "recipient_postal_code", "payment_terms", "is_credit_note"]:
        res[f] = f"{field_ok[f]}/{n}"
    for f in ["quantity", "unit_price", "amount", "vat_rate", "description"]:
        res["line_" + f] = f"{line_ok[f]}/{n_lines}"
    with open(os.path.join(OUT_DIR, f"errors_{method}.csv"), "w", newline="", encoding="utf-8-sig") as fh:
        if errors:
            w = csv.DictWriter(fh, fieldnames=list(errors[0].keys()))
            w.writeheader()
            w.writerows(errors)
    return res


def main():
    gt_inv, gt_lines = load_ground_truth()
    var = variants()
    methods = sys.argv[1:] or METHODS
    results = [r for m in methods if (r := evaluate(m, gt_inv, gt_lines, var))]
    if not results:
        print("No method outputs found in", OUT_DIR)
        return
    keys = list(results[0].keys())
    with open(os.path.join(OUT_DIR, "comparison.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(results)
    width = max(len(k) for k in keys)
    print("metric".ljust(width), *[r["method"].ljust(22) for r in results])
    for k in keys[1:]:
        print(k.ljust(width), *[str(r[k]).ljust(22) for r in results])
    print("\nWrote outputs/comparison.csv and outputs/errors_<method>.csv")


if __name__ == "__main__":
    main()
