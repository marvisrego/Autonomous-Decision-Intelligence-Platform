# NovaMart revenue metric contract

This is fictional NovaMart business knowledge for the synthetic AegisAI demonstration. It is a definition, not evidence that any particular event caused a change.

Net merchandise revenue is the sum of completed order-item quantity times native-currency unit price, less the line discount, converted to AED using the synthetic FX rate on the completion date. Tax and shipping are excluded. Cancelled and pending purchases do not contribute completed sales. Successful refunds reduce revenue on the refund date using that date's synthetic FX rate. Returns requested but not refunded do not yet reduce the ledger. Revenue can be negative on a date with more refunds than sales.

The standard diagnostic compares the last 90 dataset days with the preceding 90 days. Country and category contributions must sum exactly to the total AED change. The supported countries are UAE (AE), Saudi Arabia (SA), and the United Kingdom (GB). A country filter must apply to both comparison windows. The dataset's latest date, rather than today's wall-clock date, anchors historical analysis.

A contribution decomposition identifies where an accounting change occurred. It does not establish causation or prove that campaigns, stockouts or policy changes produced the change. Any recommendation must distinguish measured associations from tested causal effects. The synthetic FX rates are analytical fixtures, not historical market exchange-rate observations.
