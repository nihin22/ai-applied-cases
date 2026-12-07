"""Method 2 – low-cost LLM (default: Gemini Flash-Lite).

Run:  $env:GEMINI_API_KEY = "your-key"
      py method2_llm_cheap.py                       (or: py method2_llm_cheap.py <model-name>)
"""
import sys

import llm_extract

if __name__ == "__main__":
    model = sys.argv[1] if len(sys.argv) > 1 else llm_extract.CHEAP_MODEL
    llm_extract.run("method2_llm_cheap", model, pause=4.0, tier="cheap")
