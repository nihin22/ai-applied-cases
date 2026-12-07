# Model choice

I trained Logistic Regression, Random Forest and Gradient Boosting in Orange Data Mining on the 4,000 historical reservations, using 10-fold stratified cross-validation with "yes" (cancelled) as the target class.

| Model | AUC | Accuracy | F1 | Precision | Recall | MCC |
|---|---|---|---|---|---|---|
| **Random Forest** | **0.877** | **0.796** | **0.733** | **0.774** | **0.696** | **0.571** |
| Gradient Boosting | 0.853 | 0.769 | 0.688 | 0.753 | 0.632 | 0.511 |
| Logistic Regression | 0.822 | 0.738 | 0.641 | 0.714 | 0.582 | 0.444 |

I chose **Random Forest** because it scored highest on every measure. AUC matters most here, because expected room use is calculated from the predicted cancellation probabilities rather than from yes/no predictions, and AUC measures how well a model ranks reservations by cancellation risk across all thresholds. Orange's model comparison also gives a probability of 0.999 that Random Forest's AUC is higher than Gradient Boosting's, and 1.000 that it is higher than Logistic Regression's.

The main limitation is that AUC does not show whether the probabilities themselves are well calibrated, and I did not test calibration. The expected room numbers should therefore be treated as estimates. With a recall of 0.696, the model also misses about 30% of actual cancellations when it is used as a yes/no classifier at the default threshold.
