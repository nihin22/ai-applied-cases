"""Step 4 – combine each company's profit figure (from the SDU database export) with its fanciness score.

Inputs
  profits.csv              export from the SDU database (company name, ISIN if available, profit, currency, year)
                           – can be the same file as companies.csv
  output/reports_log.csv   from step 1 (links company names to PDF files)
  output/fancy_scores.csv  from step 3
Matching: ISIN first, then normalised company name, then close name match. Check output/unmatched.csv.

Run:  py step4_build_dataset.py              (or: py step4_build_dataset.py my_export.csv)
Output: output/dataset.csv  -> open in Excel and run the regression yourself (see README.md).
"""
import difflib
import os
import re
import sys

from common import HERE, OUT_DIR, get, norm_name, read_csv, slug, write_csv


def to_number(s):
    s = str(s).strip().replace(" ", "").replace(" ", "")
    if s.lower() in ("", "n.a.", "na", "n/a", "-", "--"):
        return None
    neg = s.startswith("(") and s.endswith(")")
    s = s.strip("()")
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".") if s.rfind(",") > s.rfind(".") else s.replace(",", "")
    elif "," in s:
        s = s.replace(",", ".") if len(s.split(",")[-1]) != 3 else s.replace(",", "")
    elif s.count(".") > 1 or (s.count(".") == 1 and len(s.split(".")[-1]) == 3):
        s = s.replace(".", "")                 # Danish thousands separator, e.g. 1.234
    try:
        v = float(re.sub(r"[^0-9.\-eE]", "", s))
    except ValueError:
        return None
    return -v if neg else v


def main():
    src = sys.argv[1] if len(sys.argv) > 1 else ("profits.csv" if os.path.exists(os.path.join(HERE, "profits.csv"))
                                                 else "companies.csv")
    profits = read_csv(os.path.join(HERE, src))
    scores = {r["file"]: r for r in read_csv(os.path.join(OUT_DIR, "fancy_scores.csv"))}
    log = read_csv(os.path.join(OUT_DIR, "reports_log.csv")) if os.path.exists(
        os.path.join(OUT_DIR, "reports_log.csv")) else []
    companies = read_csv(os.path.join(HERE, "companies.csv")) if os.path.exists(
        os.path.join(HERE, "companies.csv")) else []
    isin_of = {get(c, "company", "company name", "name"): get(c, "isin", "isin number") for c in companies}

    # one entry per rated report: company name, isin, score
    rated = []
    by_file = {r["file"]: r["company"] for r in log}
    for f, s in scores.items():
        name = by_file.get(f, f[:-4].replace("_", " "))
        rated.append({"company": name, "isin": isin_of.get(name, ""), "norm": norm_name(name), **s})

    out, unmatched, used = [], [], set()
    names = [r["norm"] for r in rated]
    for p in profits:
        name = get(p, "company", "company name", "name", "navn", "selskab")
        isin = get(p, "isin", "isin number")
        profit_raw = get(p, "profit", "net income", "net profit", "p/l for period [=net income]", "p/l for period",
                         "resultat", "aarets resultat", "årets resultat", "profit (loss) for the period")
        match, how = None, ""
        if isin:
            match = next((r for r in rated if r["isin"] and r["isin"] == isin), None)
            how = "isin" if match else ""
        if not match:
            match = next((r for r in rated if r["norm"] == norm_name(name)), None)
            how = "name" if match else ""
        if not match:
            close = difflib.get_close_matches(norm_name(name), names, n=1, cutoff=0.85)
            match = next((r for r in rated if r["norm"] == close[0]), None) if close else None
            how = f"close name ({close[0]})" if match else ""
        if not match:
            unmatched.append({"company": name, "isin": isin, "reason": "no rated report"})
            continue
        used.add(match["file"])
        out.append({"company": name, "isin": isin or match["isin"], "profit": to_number(profit_raw),
                    "profit_as_exported": profit_raw, "currency": get(p, "currency", "valuta"),
                    "fiscal_year": get(p, "year", "fiscal year", "last avail. year", "regnskabsår"),
                    "fancy_score": match["fancy_score"], "report_file": match["file"], "matched_by": how})
    for r in rated:
        if r["file"] not in used:
            unmatched.append({"company": r["company"], "isin": r["isin"], "reason": "no profit figure"})
    write_csv(os.path.join(OUT_DIR, "dataset.csv"), out)
    write_csv(os.path.join(OUT_DIR, "unmatched.csv"), unmatched, ["company", "isin", "reason"])
    n_ok = sum(1 for r in out if r["profit"] is not None)
    print(f"{len(out)} companies matched ({n_ok} with a numeric profit) -> output/dataset.csv")
    print(f"{len(unmatched)} unmatched -> output/unmatched.csv (fix names/ISINs and rerun if needed)")


if __name__ == "__main__":
    main()
