# NovaMart customer inactivity and retention guide

This fictional analytical guide defines customer inactivity for the synthetic retailer. The initial target is no completed purchase in the following 90 days. It is an inactivity proxy, not a statement that the customer has permanently left. The proposed observation window is 180 days. Labels must mature for the full following 90 days before training or evaluation.

RFM features summarize recency, completed purchase frequency and historical monetary value. Features must use events available at the observation cutoff. Refunds and support or session events must obey their own timestamps. Temporal cohorts require purging to keep outcome windows from leaking across training and evaluation periods. Customer-disjoint validation remains a separate outstanding check.

Implemented candidates include a prevalence baseline, Logistic Regression and Random Forest. Report measured held-out discrimination and calibration, including weak results. Inactivity probability multiplied by historical AED monetary value is a prioritization heuristic. It is not expected incremental profit, customer lifetime value, or measured retention uplift. A high-risk customer might not respond to any proposed intervention.

SHAP and feature importance describe model associations. They do not prove causes of inactivity. Use randomized or appropriately designed causal evaluation before claiming a retention action works. All customer identities and contact details are synthetic and cannot be used for real outreach.
