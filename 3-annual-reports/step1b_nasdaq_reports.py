"""Step 1b – download annual reports from the public Nasdaq Nordic news archive (no AI).

Listed companies publish their annual report as a company announcement, usually with the report PDF attached.
The script reads all "Annual Financial Report" announcements since FROM_DATE, matches them to companies.csv by
company name and saves the largest PDF attachment of each company's newest announcement to reports/<company>.pdf.
Reports already in the folder are kept unless --replace is given. Results are merged into output/reports_log.csv.

Run:  py step1b_nasdaq_reports.py            (--list only writes output/nasdaq_announcements.csv)
"""
import json
import os
import re
import sys
import time

import requests

from common import OUT_DIR, REPORT_DIR, get, read_csv, slug, write_csv

API = "https://api.news.eu.nasdaq.com/news/query.action"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/124.0 Safari/537.36"}
FROM_DATE, TO_DATE = "2025-07-01", "2026-11-01"
MIN_BYTES, MAX_BYTES = 300_000, 150_000_000
PAGE = 200
MIN_PUBLISHED = "2025-06-01"
NOT_REPORT = re.compile(r"halv|half|interim|highlight|summary|delars|financial statement release", re.I)
MARKET = "Main Market, Copenhagen"
MAX_ITEMS = 2000
CACHE = os.path.join(OUT_DIR, "nasdaq_cache.json")
LOOKUP_CACHE = os.path.join(OUT_DIR, "nasdaq_lookup_cache.json")
DROP_WORDS = {"as", "a", "s", "af", "plc", "ag", "hf", "pf", "p", "f", "aktieselskab", "aktieselskabet", "holding",
              "group", "the", "co", "and", "og", "international"}
SKIP_FILE = re.compile(r"announcement|meddelelse|presentation|press|remuneration|vederlag|nyhed|esg|governance|sustainab|baeredygt", re.I)
FOLD = str.maketrans({"æ": "a", "ø": "o", "å": "a", "ü": "u", "ö": "o", "ä": "a", "é": "e", "ó": "o"})
# Nasdaq's name where the database uses another name or spelling
ALIASES = {"A P MOLLER-MAERSK A/S": "Mærsk", "NOVOZYMES A/S": "Novonesis", "DAMPSKIBSSELSKABET NORDEN A/S": "Norden",
           "COPENHAGEN AIRPORTS A/S": "Københavns Lufthavne", "BANK OF GREENLAND": "Grønlandsbanken",
           "ALK-ABELLO A/S": "ALK-Abelló", "ORSTED A/S": "Ørsted", "MT HOJGAARD HOLDING A/S": "MT Højgaard",
           "BRONDBY IF A/S": "Brøndby", "OESTJYDSK BANK A/S": "Østjydsk Bank", "BANKNORDIK P/F": "BankNordik",
           "RINGKJOBING LANDBOBANK. AKTIESELSKAB": "Ringkjøbing Landbobank", "SPAREKASSEN SJALLAND-FYN A/S": "Sjælland-Fyn",
           "DET OSTASIATISKE KOMPAGNI A/S": "Østasiatiske Kompagni", "EGNSINVEST EJENDOMME TYSKLAND A/S": "Ejendomme Tyskland"}


def key(name):
    """Normalised company name without legal-form and filler words; Danish spelling variants become the same."""
    text = name.lower().translate(FOLD).replace("oe", "o").replace("ae", "a").replace("aa", "a")
    words = re.sub(r"[^a-z0-9 ]", " ", text).split()
    return " ".join(w for w in words if w not in DROP_WORDS)


def query(params):
    """Polite API call: waits longer after each failed attempt, and gives up after five."""
    for attempt in range(5):
        try:
            r = requests.get(API, params=params, headers=UA, timeout=60)
            r.raise_for_status()
            return r.json()
        except requests.RequestException as e:
            if attempt == 4:
                raise
            print(f"   request failed ({type(e).__name__}), waiting {60 * (attempt + 1)} s")
            time.sleep(60 * (attempt + 1))


def params_for(start=0, **extra):
    return {"type": "json", "showAttachments": "true", "showCompany": "true", "showCnsSpecific": "true",
            "countResults": "true", "freeText": "", "cnscategory": "Annual Financial Report",
            "fromDate": FROM_DATE, "toDate": TO_DATE, "globalGroup": "exchangeNotice",
            "globalName": "NordicAllMarkets", "displayLanguage": "en", "timeZone": "CET",
            "dateMask": "yyyy-MM-dd HH:mm:ss", "limit": PAGE, "start": start, "dir": "DESC", **extra}


def announcements():
    """All Main Market Copenhagen announcements, from a cached copy if there is one."""
    if os.path.exists(CACHE):
        return json.load(open(CACHE, encoding="utf-8"))
    items, start = {}, 0
    while start < MAX_ITEMS:
        page = (query(params_for(start, market=MARKET)).get("results") or {}).get("item") or []
        items.update({i["disclosureId"]: i for i in page})
        print(f"   {MARKET}: {start + len(page)} read, {len(items)} unique")
        if len(page) < PAGE:
            break
        start += PAGE
        time.sleep(3)
    items = list(items.values())
    json.dump(items, open(CACHE, "w", encoding="utf-8"))
    return items


def same_company(a, b):
    """True if the two name keys are equal, or all words of the shorter one are in the longer one."""
    x, y = set(key(a).split()), set(key(b).split())
    small, large = (x, y) if len(x) <= len(y) else (y, x)
    return bool(small) and small <= large and sum(map(len, small)) >= 4


def lookup(company):
    """Annual-report announcements for one company, searched by name (needed for First North and renamed issuers)."""
    cache = {}
    if os.path.exists(LOOKUP_CACHE):
        cache = json.load(open(LOOKUP_CACHE, encoding="utf-8"))
    if company not in cache:
        term = ALIASES.get(company, " ".join(key(company).split()) or company)
        hits = {}
        for category in ("Annual Financial Report", "Annual financial report"):   # spelled differently per market
            page = (query(params_for(0, freeText=term, cnscategory=category, limit=100)).get("results") or {}).get("item") or []
            hits.update({i["disclosureId"]: i for i in page if i.get("cnsCategory", "").lower() == "annual financial report"
                         and same_company(i.get("company", ""), ALIASES.get(company, company))})
            time.sleep(3)
        cache[company] = list(hits.values())
        json.dump(cache, open(LOOKUP_CACHE, "w", encoding="utf-8"))
    return cache[company]


def recent(items):
    """The API does not reliably apply the date filter, so reports older than MIN_PUBLISHED are dropped here."""
    return [i for i in items if i.get("published", "") >= MIN_PUBLISHED]


def download(item):
    """Largest non-announcement PDF of an announcement, as (bytes, file name, url)."""
    best = (None, "", "")
    attachments = item.get("attachment") or []
    if isinstance(attachments, dict):
        attachments = [attachments]
    for a in attachments:
        name = a.get("fileName", "")
        if "pdf" not in a.get("mimetype", "") or name.startswith("Download") or NOT_REPORT.search(name) or (
                SKIP_FILE.search(name) and len(attachments) > 1 and not re.search(r"annual|rsrapport", name, re.I)):
            continue
        try:
            r = requests.get(a["attachmentUrl"], headers=UA, timeout=180)
        except requests.RequestException:
            continue
        data = r.content
        if r.status_code == 200 and data[:5] == b"%PDF-" and MIN_BYTES <= len(data) <= MAX_BYTES:
            if best[0] is None or len(data) > len(best[0]):
                best = (data, a["fileName"], a["attachmentUrl"])
    return best


def main():
    replace = "--replace" in sys.argv
    items = announcements()
    write_csv(os.path.join(OUT_DIR, "nasdaq_announcements.csv"),
              [{"company": i.get("company", ""), "market": i.get("market", ""), "published": i.get("published", ""),
                "language": i.get("language", ""), "headline": i.get("headline", "")} for i in items],
              ["company", "market", "published", "language", "headline"])
    if "--list" in sys.argv:
        return
    by_company = {}
    for i in items:
        by_company.setdefault(key(i.get("company", "")), []).append(i)

    log_path = os.path.join(OUT_DIR, "reports_log.csv")
    log = {r["company"]: r for r in read_csv(log_path)} if os.path.exists(log_path) else {}
    companies = [get(r, "company") for r in read_csv("companies.csv")]
    for n, company in enumerate(companies, 1):
        path = os.path.join(REPORT_DIR, slug(company) + ".pdf")
        if os.path.exists(path) and not replace:
            continue
        found = recent(by_company.get(key(company), [])) or recent(lookup(company))
        data = None
        for item in sorted(found, key=lambda i: i.get("published", ""), reverse=True):
            data, name, url = download(item)
            if data:
                break
        if data:
            with open(path, "wb") as f:
                f.write(data)
            log[company] = {"company": company, "file": os.path.basename(path), "status": "OK", "found_via": "nasdaq archive",
                            "url": url, "size_mb": round(len(data) / 1e6, 1), "search_tokens": 0}
            print(f"[{n}/{len(companies)}] {company}: {item.get('company', '')} / {name} "
                  f"({len(data) / 1e6:.1f} MB, {item.get('published', '')[:10]})")
        else:
            log.setdefault(company, {"company": company, "file": os.path.basename(path),
                                     "status": "NOT FOUND – download manually"})
            print(f"[{n}/{len(companies)}] {company}: {'no usable PDF' if found else 'no announcement matched'}")
        write_csv(log_path, list(log.values()), ["company", "file", "status", "found_via", "url", "size_mb", "search_tokens"])
    ok = sum(os.path.exists(os.path.join(REPORT_DIR, slug(c) + ".pdf")) for c in companies)
    print(f"\n{ok}/{len(companies)} reports in the reports folder.")


if __name__ == "__main__":
    main()
