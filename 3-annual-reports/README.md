# Fancy annual reports vs. profit – Nasdaq Copenhagen

Scripts (run in PowerShell in this folder):

| Step | Script | What it does |
|---|---|---|
| 0 | – | Export the companies + profit from the SDU database to `companies.csv` (see below) |
| 1 | `py step1_download_reports.py` | Finds and downloads each company's latest annual report PDF into `reports/` |
| 1b | `py step1b_nasdaq_reports.py` | Fills the gaps from the public Nasdaq Nordic news archive (no AI): newest annual-report PDF per company, published from June 2025 |
| 2 | `py step2_define_fancy.py` | Asks the LLM for its definition of a "fancy" report -> `fancy_definition.txt` (read/edit it!) |
| 3 | `py step3_rate_fancy.py` | Rates every report 1–5 using that definition -> `output/fancy_scores.csv` |
| 4 | `py step4_build_dataset.py` | Merges profit and score -> `output/dataset.csv` |
| 5 | Excel | You run the regression yourself (instructions below) |

```powershell
py -m pip install -r requirements.txt
Copy-Item .env.example .env ; notepad .env      # put your Gemini key in .env (never committed)
```

## Step 0 – SDU database export (companies + profit)
Through the SDU Library database list (e.g. **Orbis**):
1. Search → *Stock exchange* = **Nasdaq Copenhagen** (main market), *Listed/Delisted* = **Listed**.
2. Columns: **Company name**, **ISIN number**, **Website address**, **P/L for period [=Net income]**
   (last available year), the year of that figure, and currency. Choose one currency (e.g. DKK) and one unit
   (e.g. thousands) in the export settings so all profits are comparable.
3. Export to Excel and *Save As* **CSV** in this folder as `companies.csv` (also used as the profit file).
The scripts accept other column names too (e.g. "name", "net income"). `companies_template.csv` shows the minimum.

## Step 1 – reports
Gemini + Google Search proposes links; every link is downloaded and verified as a real PDF.
Companies marked **NOT FOUND** in `output/reports_log.csv`: download the PDF by hand into `reports/` using the file
name shown in the log, or paste the PDF link into a `report_url` column in `companies.csv` and rerun.
Large reports are fine – only sample pages are sent to the AI in step 3.

## Step 5 – regression in Excel (do this yourself)
1. Open `output/dataset.csv` in Excel. Delete rows without a numeric profit.
2. File → Options → Add-ins → Manage *Excel Add-ins* → tick **Analysis ToolPak**.
3. Data → **Data Analysis** → **Regression**: *Input Y Range* = the `profit` column, *Input X Range* = the
   `fancy_score` column, tick *Labels*, OK.
4. Report from the output: the **coefficient** of `fancy_score`, its **P-value**, and **Observations**
   (= number of companies). Take a screenshot of the output.

Interpretation: the coefficient is the average difference in profit (in the export's currency and unit) between
companies whose reports differ by one point in fanciness. It is a correlation, not a causal effect – larger,
more profitable companies can afford more expensive report design.
