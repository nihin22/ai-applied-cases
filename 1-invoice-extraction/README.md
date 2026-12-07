# Invoice extraction – four methods

All commands are run in PowerShell **inside this `solution` folder**.

```powershell
py -m pip install -r requirements.txt
$env:GEMINI_API_KEY = "your-gemini-key"      # only needed for methods 2 and 3 (lasts until PowerShell is closed)

py method1_rules.py            # 1. programmatic, non-LLM (regular expressions)
py method2_llm_cheap.py        # 2. low-cost LLM  (Gemini Flash-Lite)
py method3_llm_expensive.py    # 3. more expensive LLM (Gemini Flash)
py method4_refined.py          # 4. refined hybrid: parser + accounting checks (+ LLM fallback)
py evaluate.py                 # compare all four with the ground truth
```

Another model can be passed as an argument, e.g. `py method2_llm_cheap.py gemini-3.8-flash-lite`.
Methods 2 and 3 cache every answer in `outputs/raw/`, so if the free tier's rate limit stops a run, just run the
same command again later and it continues.

## Output (folder `outputs/`)
| File | Content |
|---|---|
| `<method>_invoices.csv` | one row per invoice (header fields and totals) |
| `<method>_line_items.csv` | one row per invoice line |
| `<method>_usage.csv` | tokens used per invoice (LLM methods) |
| `method4_refined_flags.csv` | differences between printed and recomputed figures, for follow-up |
| `comparison.csv` | accuracy of every method against the ground truth |
| `errors_<method>.csv` | every wrong field, with the invoice's ground-truth variant |

The API key is read from the `GEMINI_API_KEY` environment variable and is never written into any file.
