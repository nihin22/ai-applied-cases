"""Method 3 – more expensive LLM (default: Gemini Flash – about 3-4x the price of Flash-Lite).

Run:  $env:GEMINI_API_KEY = "your-key"
      py method3_llm_expensive.py                   (or: py method3_llm_expensive.py <model-name>)
Gemini Pro was tried first but its free-tier quota stopped after a few invoices (HTTP 429), so the
full run uses Gemini Flash. If a model's daily quota runs out, the script switches to the next Flash/Pro
model available to the key (never a Lite model); the model used per invoice is in outputs/method3_llm_expensive_usage.csv.
The script pauses between invoices and resumes from its cache if stopped.
"""
import sys

import llm_extract

if __name__ == "__main__":
    model = sys.argv[1] if len(sys.argv) > 1 else llm_extract.EXPENSIVE_MODEL
    llm_extract.run("method3_llm_expensive", model, pause=5.0, tier="expensive")
