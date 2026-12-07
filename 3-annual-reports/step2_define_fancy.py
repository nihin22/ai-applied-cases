"""Step 2 – ask the LLM how it defines a visually "fancy" annual report BEFORE classifying anything.

The answer is saved to fancy_definition.txt. Read it and check that it matches what you mean by "fancy".
If not, edit the file by hand (Notepad) – step 3 uses exactly the text in this file as its scoring rubric.

Run:  py step2_define_fancy.py
"""
import os

from common import HERE, MODEL, gemini

PROMPT = """I want to rate how visually "fancy" companies' annual reports are, on a scale from 1 to 5, looking only
at the design of the PDF pages (not the financial content).

1. Define in your own words what a visually "fancy" annual report is.
2. List the concrete visual features you would look at.
3. Describe what a report scoring 1, 2, 3, 4 and 5 looks like, so the scale can be applied consistently.
Keep it under 350 words."""

if __name__ == "__main__":
    text, usage, _ = gemini([PROMPT], max_tokens=1500)
    path = os.path.join(HERE, "fancy_definition.txt")
    with open(path, "w", encoding="utf-8") as f:
        f.write(f"# Definition produced by {MODEL}. Edit if it does not match your intended meaning.\n\n{text.strip()}\n")
    print(text)
    print(f"\nSaved to {path}. Read it before running step 3.")
