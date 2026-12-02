# NovaMart forecasting interpretation guide

This fictional methodology guide describes the implemented analytical tool. A sales forecast estimates future recorded net revenue, not unconstrained demand. Historical missing transaction dates are filled with zero only because the generated ledger is a validated complete source. Stock availability and censored demand require separate evidence before interpreting low sales as low demand.

Supported forecast horizons are 30, 60 and 90 days after the dataset's last observation. Candidate methods are naive, seasonal naive, exponential smoothing and Random Forest. Three chronological validation folds choose the candidate. A later held-out period measures performance independently of candidate selection. No method is guaranteed to beat the naive baseline, and weak measured results must be retained.

The tool uses earlier validation residuals for an 80-percent prediction interval. The interval is an empirical uncertainty summary; future coverage is not guaranteed under distribution shift. Do not call it a guaranteed range. Compare the selected method, baseline, validation errors and held-out errors before recommending planning decisions. Predictions are associated with the dataset version, horizon and country scope.

Do not train on future observations, fit transformations using the held-out period, or report validation accuracy as final test accuracy. A forecast generated after the fixed synthetic dataset end is a historical demonstration; it is not a current market prediction.
