# Part 3 – step by step

## 0. Prepare the data (PowerShell, in this folder)
1. Open the Google Sheet with the 200 planned reservations → **File → Download → Comma-separated values (.csv)**,
   save it in this folder as `planned_reservations.csv`.
2. `py -m pip install pandas` and `py prepare_data.py` → creates `historical_orange.tab` and `planned_orange.tab`.
   (Leakage columns ReservationStatus, ReservationStatusDate and AssignedRoomType are removed; IsCanceled is the target.)

## 1. Orange workflow (install Orange from orangedatamining.com)
```
File (historical_orange.tab) ─┬─> Logistic Regression ─┐
                              ├─> Random Forest ───────┼─> Test and Score   (Cross validation, 10 folds)
                              ├─> Gradient Boosting ───┘        └─> Confusion Matrix / ROC Analysis
                              └─> Data Table (check the data)
File (planned_orange.tab) ──> Predictions  <── (the chosen model)  ──> Save Data → planned_predictions.csv
```
1. **File** widget → open `historical_orange.tab`. Check that *IsCanceled* has role **target**.
2. Add three learners: **Logistic Regression**, **Random Forest**, **Gradient Boosting** (or Tree / kNN / Naive Bayes).
3. Connect the File widget (Data) and all three learners (Learner) to **Test and Score** → *Cross validation*,
   10 folds, stratified. Target class: **yes**.
4. Compare **AUC**, **CA** (accuracy), **F1**, **Precision** and **Recall**. Connect **ROC Analysis** and
   **Confusion Matrix** to Test and Score for the screenshot. AUC is the best single measure here, because we use
   the *probabilities* (not just yes/no) to calculate expected room use; also look at calibration – a model whose
   probabilities are too extreme will mis-estimate the number of rooms.
5. Second **File** widget → `planned_orange.tab`. Connect it (Data) and the **chosen learner** (Model) to
   **Predictions**. Show probabilities for class *yes*.
6. **Predictions → Save Data** → save as `planned_predictions.csv` in this folder (CSV, with type annotations is fine).
7. Take a screenshot of the whole workflow + Test and Score.

## 2. Dashboard
`py build_dashboard.py` (or `py build_dashboard.py "Random Forest"` if several models are in the file)
→ `predictions_200.csv` (the 200-row prediction file to submit) and `dashboard.html` (open, screenshot).
The dashboard shows bookings per night, expected occupied rooms = Σ(1 − P(cancel)) and the 37-room capacity.
