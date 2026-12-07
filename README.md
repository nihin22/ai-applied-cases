# Applied AI cases: AI in Accounting and Business, Assignment 1

Three cases from the course *AI in Accounting and Business* (SDU, autumn 2026), built with AI coding assistants. The other Assignment 1 projects have their own repositories: [pcard](https://github.com/nihin22/pcard), [policy-bot](https://github.com/nihin22/policy-bot) and [Pokemon](https://github.com/nihin22/Pokemon).

| Folder | Case | Main result |
|---|---|---|
| [`1-invoice-extraction/`](1-invoice-extraction/) | Four ways to extract header and line data from 50 PDF invoices: rules (regex), a cheap LLM, an expensive LLM and a refined hybrid with accounting checks. Report: [`REPORT.md`](1-invoice-extraction/REPORT.md). | Rules and the two LLMs got 9-14 of 50 invoices fully correct, mostly failing on the same accounting problems (VAT-inclusive prices, printed totals with arithmetic errors). The hybrid, which recomputes VAT and totals, got 50 of 50 on this set, but it was designed after seeing these invoices. |
| [`2-ml-cases/`](2-ml-cases/) | Counting sheep in an aerial photo (LLM, an LLM-written OpenCV script and a counting app); finding empty shelf space (LLM vs. a trained Roboflow detector); predicting hotel cancellations in Orange Data Mining. | The trained detector was recommended over the LLM for shelves; Random Forest predicted cancellations best (AUC 0.877). |
| [`3-annual-reports/`](3-annual-reports/) | Gemini rated the visual "fanciness" of Danish listed companies' annual reports (1-5), and the scores were regressed on profit. | No clear association: p = 0.088, R² = 0.025, 115 companies. |

## Not included

- The invoice PDFs and ground truth, and the case texts, which were supplied by the course. `1-invoice-extraction/` expects them in `../pdf/` and `../ground_truth/`.
- The annual-report PDFs (almost 1 GB) and the profit figures, which come from the licensed Orbis database. The design scores, the download log and the regression result are included.
- `.env` files with API keys (`.env.example` shows the settings).
