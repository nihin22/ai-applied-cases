"""Step 1 – download the latest annual report (PDF) for every company in companies.csv.

companies.csv needs at least a company-name column. Optional columns: isin, website, report_url.
 * If report_url is filled in, that PDF is downloaded directly.
 * Otherwise the company's own website (from the database export) is searched first, without AI: the home page
   and its investor-relations / annual-report pages are scanned for annual-report PDF links (newest year first).
 * Only if that fails, Gemini with Google Search finds candidate links; every link is downloaded and checked
   (must really be a PDF of reasonable size). If a link is a web page, the script looks for annual-report
   PDF links on that page.
Results: reports/<company>.pdf and output/reports_log.csv. Companies that fail are marked "NOT FOUND" –
download those by hand into the reports folder (same file name) or put the URL in report_url and rerun.

Run:  py step1_download_reports.py
"""
import os
import re
import sys
import time
from urllib.parse import urljoin

import requests

from common import OUT_DIR, REPORT_DIR, SEARCH_MODEL, gemini, get, read_csv, slug, write_csv

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/124.0 Safari/537.36"}
MIN_BYTES, MAX_BYTES = 300_000, 150_000_000
URL_RE = re.compile(r"https?://[^\s<>\"')\]]+")
REPORT_WORDS = re.compile(r"annual|arsrapport|årsrapport|aarsrapport|annual-report|integrated|ar20|ar-20", re.I)


def is_pdf(content):
    return content[:5] == b"%PDF-"


def fetch(url):
    try:
        r = requests.get(url, headers=UA, timeout=90, allow_redirects=True, stream=True)
        if r.status_code != 200:
            return None, None
        data = b""
        for chunk in r.iter_content(1 << 16):
            data += chunk
            if len(data) > MAX_BYTES:
                return None, None
        return data, r.headers.get("content-type", "")
    except requests.RequestException:
        return None, None


def pdf_links_on_page(html, base):
    links = re.findall(r'href=["\']([^"\']+\.pdf[^"\']*)["\']', html, re.I)
    links = [urljoin(base, l) for l in links]
    def year(l):
        return max([int(y) for y in re.findall(r"20\d\d", l)] or [0])
    scored = sorted(links, key=lambda l: (not REPORT_WORDS.search(l), -year(l)))
    return list(dict.fromkeys(scored))[:5]


def try_url(url, depth=0):
    """Return PDF bytes if url (or an annual-report PDF linked from it) is a real annual-report PDF."""
    data, ctype = fetch(url)
    if data is None:
        return None, url
    if is_pdf(data):
        return (data, url) if len(data) >= MIN_BYTES else (None, url)
    if depth == 0 and "html" in (ctype or "").lower():
        for link in pdf_links_on_page(data.decode("utf-8", "ignore"), url):
            pdf, used = try_url(link, depth=1)
            if pdf:
                return pdf, used
    return None, url


NOT_ANNUAL = re.compile(r"interim|quarter|q[1-4][-_ ]|[-_ ]q[1-4]|half|h1[-_ ]|six-month|9m|remuneration|presentation|"
                        r"policy|charter|articles|prospectus|notice|agm|minutes|factsheet|fact-sheet|esef|xbrl", re.I)
IR_WORDS = re.compile(r"investor|/ir[/-]|annual|reports?|financial|downloads?|publications?|results|"
                      r"aarsrapport|årsrapport|regnskab|rapporter", re.I)


def page_links(html, base):
    return [urljoin(base, l) for l in re.findall(r'href=["\']([^"\'#]+)["\']', html, re.I)]


def score_pdf(link):
    years = [int(y) for y in re.findall(r"20[12]\d", link)]
    return (0 if REPORT_WORDS.search(link) else 1, -(max(years) if years else 0))


def website_candidates(website):
    """Scan the home page and up to 6 investor/annual-report pages for annual-report PDF links (no AI)."""
    if not website:
        return []
    home = website if website.startswith("http") else "https://" + website.strip("/")
    data, ctype = fetch(home)
    if data is None or "html" not in (ctype or "").lower():
        return []
    host = re.sub(r"^https?://(www\.)?", "", home).split("/")[0]
    site = host.split(".")[-2] if "." in host else host

    def ir_pages(links):
        found = [l for l in dict.fromkeys(links) if IR_WORDS.search(l) and ".pdf" not in l.lower() and site in l]
        return sorted(found, key=lambda l: (not re.search(r"annual|aarsrapport|årsrapport|report", l, re.I), len(l)))

    links = page_links(data.decode("utf-8", "ignore"), home)
    pdfs = [l for l in links if ".pdf" in l.lower()]
    queue, seen = ir_pages(links)[:5], {home}
    while queue and len(seen) < 10:                       # home page + up to 9 IR pages, two levels deep
        page = queue.pop(0)
        if page in seen:
            continue
        seen.add(page)
        d, ct = fetch(page)
        if d is None or "html" not in (ct or "").lower():
            continue
        sub = page_links(d.decode("utf-8", "ignore"), page)
        pdfs += [l for l in sub if ".pdf" in l.lower()]
        queue += [l for l in ir_pages(sub)[:4] if l not in seen]
    pdfs = [l for l in dict.fromkeys(pdfs) if REPORT_WORDS.search(l) and not NOT_ANNUAL.search(l)]
    return sorted(pdfs, key=score_pdf)[:5]


SEARCH_OK = True          # set to False when Google Search grounding has no free-tier quota


def search_candidates(company, isin, website):
    prompt = (f"Find the latest published annual report (årsrapport / annual report, financial year 2025 or the most "
              f"recent one available) of the company \"{company}\", listed on Nasdaq Copenhagen"
              f"{f', ISIN {isin}' if isin else ''}{f', website {website}' if website else ''}.\n"
              "Reply ONLY with up to 4 URLs, one per line: first direct links to the PDF file, then the company's "
              "investor-relations page that lists the annual reports. No other text.")
    global SEARCH_OK
    raw, text, usage = {}, "", {}
    if SEARCH_OK:
        try:
            text, usage, raw = gemini([prompt], model=SEARCH_MODEL, tools=[{"google_search": {}}], max_tokens=1024)
        except RuntimeError as e:
            print(f"   {e}\n   -> continuing WITHOUT Google Search (links from the model's own knowledge, every link "
                  "is checked by downloading it)")
            SEARCH_OK = False
    if not SEARCH_OK:
        text, usage, raw = gemini([prompt + "\nGive your best known URLs; they will be checked automatically."],
                                  model=SEARCH_MODEL, max_tokens=1024)
    urls = [u.rstrip(".,;") for u in URL_RE.findall(text)]
    # grounding sources (Google redirect links) as extra candidates
    gm = ((raw.get("candidates") or [{}])[0]).get("groundingMetadata", {})
    urls += [c.get("web", {}).get("uri", "") for c in gm.get("groundingChunks", [])]
    return [u for u in dict.fromkeys(urls) if u], usage


def main():
    src = sys.argv[1] if len(sys.argv) > 1 else "companies.csv"
    companies = read_csv(src)
    log_path = os.path.join(OUT_DIR, "reports_log.csv")
    log = {r["company"]: r for r in read_csv(log_path)} if os.path.exists(log_path) else {}
    for n, row in enumerate(companies, 1):
        company = get(row, "company", "company name", "name", "navn", "selskab")
        if not company:
            continue
        isin, website = get(row, "isin", "isin number"), get(row, "website", "website address", "web")
        path = os.path.join(REPORT_DIR, slug(company) + ".pdf")
        if os.path.exists(path):
            log.setdefault(company, {"company": company, "file": os.path.basename(path), "status": "OK (existing)"})
            continue
        print(f"[{n}/{len(companies)}] {company}")
        cands, tokens, how = [], 0, ""
        pdf, used = None, ""
        if get(row, "report_url"):
            cands, how = [get(row, "report_url")], "report_url"
        else:
            cands, how = website_candidates(website), "website"
            print(f"   website: {len(cands)} annual-report PDF link(s) found" if cands else
                  "   website: no annual-report PDF link found – asking Gemini")
        for url in cands:
            pdf, used = try_url(url)
            if pdf:
                break
        if not pdf and how == "website":
            try:
                cands, usage = search_candidates(company, isin, website)
                tokens, how = usage.get("totalTokenCount", 0), "gemini search" if SEARCH_OK else "gemini (no search)"
            except Exception as e:
                print("   Gemini search failed:", e)
                cands = []
            for url in cands:
                pdf, used = try_url(url)
                if pdf:
                    break
        if pdf:
            with open(path, "wb") as f:
                f.write(pdf)
            log[company] = {"company": company, "file": os.path.basename(path), "url": used,
                            "size_mb": round(len(pdf) / 1e6, 1), "status": "OK", "found_via": how, "search_tokens": tokens}
            print(f"   saved {os.path.basename(path)} ({len(pdf) / 1e6:.1f} MB) via {how}: {used}")
        else:
            log[company] = {"company": company, "file": os.path.basename(path), "url": " | ".join(cands[:4]),
                            "status": "NOT FOUND – download manually", "search_tokens": tokens}
            print("   NOT FOUND – download it by hand to reports\\" + os.path.basename(path))
        write_csv(log_path, list(log.values()),
                  ["company", "file", "status", "found_via", "url", "size_mb", "search_tokens"])
        time.sleep(4 if how.startswith("gemini") else 0.5)
    ok = sum(1 for r in log.values() if r["status"].startswith("OK"))
    print(f"\n{ok}/{len(log)} reports in the reports folder. Log: {log_path}")


if __name__ == "__main__":
    main()
