# Zippto Night Owl — Data Analyst Build

End-to-end analysis of the supplied Zippto Night Owl v1.1 dataset.

## Decision in one line
Do **not** scale blanket night delivery or the free-delivery subsidy yet: night contribution margin is **−₹21.52/order** versus **+₹97.17/order** by day. The subsidy increases night orders per assigned user by 14.85%, but conversion lift is not statistically significant and treatment orders have worse contribution margin.

## Repository map

- `analysis.py` — reproducible data cleaning, metrics, experiment analysis and forecast.
- `data/raw/` — original supplied ZIP plus extracted source files.
- `data/processed/` — cleaned order-level data, city/hour economics, experiment user metrics and four-week forecast.
- `sql/business_questions.sql` — DuckDB SQL for the 12 business questions.
- `reports/final_analysis.pdf` — final analysis report, with city × hour-band contribution-margin appendix.
- `reports/cfo_memo.pdf` — one-page CFO decision memo.
- `reports/12_answers_with_queries.csv` — answer table with the query used for each answer.
- `dashboard/app.py` — interactive Streamlit dashboard.
- `notebooks/Zippto_Night_Owl.ipynb` — guided analysis notebook.
- `figures/` — report charts.

## Reproduce

From the repository root:

```bash
python -m pip install -r requirements.txt
python analysis.py --zip data/raw/zippto_night_owl_v1.1.zip
```

The script writes cleaned data and calculated outputs to `data/processed/`.

## Run the dashboard

```bash
streamlit run dashboard/app.py
```

The dashboard supports filters for city, hour band, week and experiment group, with order-level drill-down and CSV export.

For Streamlit Community Cloud, connect the public GitHub repository and set the app entry point to `dashboard/app.py`. Keep the repository root as the working directory so the relative data paths resolve.

## Run SQL

Use DuckDB from the repository root and execute `sql/business_questions.sql`. The SQL loads the cleaned CSVs and raw source tables directly from `data/`.

## Key definitions and assumptions

- Night = 00:00–03:59 IST; day = all other hours.
- Launch cohort = order timestamp on/after 2026-09-28 00:00 IST.
- Only unique, non-test, delivered orders are counted as orders.
- Z-suffixed timestamps are UTC and converted to IST; naive timestamps are treated as IST.
- Refunds are separate negative rows; they are linked by stripping the `-R` suffix and aggregated as positive refunded GMV.
- Net revenue = 22% × (GMV − discount) + delivery fee.
- Contribution margin = net revenue − rider cost by hour − ₹7 packaging/order − night store cost.
- Night store cost = ₹2,300 per night-enabled store-night. All 896 enabled-store nights in the observed launch period had at least one night order; the full store-night calendar is included.
- The four-week forecast is an additive-trend Holt model on eight weekly post-launch observations and should be treated as directional only.

## Data-quality reconciliation

- 340,249 raw rows; 3,702 duplicate order rows removed; 336,547 unique order IDs.
- 102,224 raw rows have Z-stamped UTC timestamps; 238,025 naive timestamps treated as IST.
- 102,359 raw rows had non-canonical city labels; aliases/spacing/case were standardised to four cities.
- 10,128 raw refund rows reduced to 10,005 unique refund rows.
- 917 raw test rows reduced to 900 unique flagged rows; 870 delivered test orders excluded.
- 321,328 raw delivered rows → 317,851 unique delivered rows → 316,981 after removing delivered test orders.

## Experiment readout (headline)

- Free delivery: 15,754 night orders / 21,098 assigned users = 0.7467 night orders per assigned user.
- Control: 13,589 night orders / 20,902 assigned users = 0.6501.
- Frequency lift: 14.85%; Welch p = 1.66e-10; 95% CI for absolute difference = 0.0670 to 0.1262 orders/user.
- Conversion: 21.53% vs 21.18%; +0.35 pp, p = 0.377 (not significant).
- AOV difference is not significant under user-cluster bootstrap; contribution margin/order is about ₹24.62 worse in free delivery.
- Weekly lift fades from 36.6% in the first week to approximately zero in week eight.

## AI judgment

AI assisted with scaffolding and narrative. Outputs were recomputed with pandas/SciPy and checked against SQL. A first-pass city normalisation missed trailing whitespace; a null-city audit caught it and `strip().lower()` plus alias mapping fixed it. This is why model-generated cleaning code must be reconciled with row counts and null audits.

## Publishing note

This package is GitHub-ready, but no GitHub repository has been created or published from this session. Create a **new public repository after the brief unlock**, upload this folder, and use the Streamlit deployment instructions above to publish the live dashboard.
