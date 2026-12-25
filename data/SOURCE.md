# Data sources

Retrieved 2026-12-25 with `scripts/fetch_data.py`. Both sources are works of the US federal
government and carry no copyright restrictions in the United States.

## 1. `epa_supply_chain_ghg_factors_v1.3.0_naics.csv`

| | |
|---|---|
| Dataset | Supply Chain Greenhouse Gas Emission Factors v1.3.0 by NAICS-6 |
| Publisher | US Environmental Protection Agency, Office of Research and Development |
| URL | https://pasteur.epa.gov/uploads/10.23719/1531143/SupplyChainGHGEmissionFactors_v1.3.0_NAICS_CO2e_USD2022.csv |
| Content | 1,016 rows, one per 2017 NAICS 6-digit code; all greenhouse gases as kg CO2e per 2022 US dollar at purchaser prices; factors without margins, margins, and with margins |
| Changes | none, file stored as downloaded |
| SHA-256 | `6025a14c4fe16675735efba1683030e4d36011e3973f3c4261f8231aa69c002f` |

## 2. USAspending.gov contract obligations

| | |
|---|---|
| Publisher | US Department of the Treasury, Bureau of the Fiscal Service (USAspending.gov API v2, no key) |
| Endpoints | `POST https://api.usaspending.gov/api/v2/search/spending_by_category/naics/` and `.../spending_by_category/recipient/` |
| Filters | `time_period` 2024-10-01 to 2025-09-30 (federal fiscal year 2025); `agencies` = awarding, toptier, "Department of Defense"; `award_type_codes` = A, B, C, D (contracts) |
| Amount | net obligations of contract transactions in the period, US dollars (can be negative when money is de-obligated) |

Request body (the recipient query adds `"naics_codes": ["<code>"]` to the filters):

```json
{"filters": {"time_period": [{"start_date": "2024-10-01", "end_date": "2025-09-30"}],
             "agencies": [{"type": "awarding", "tier": "toptier", "name": "Department of Defense"}],
             "award_type_codes": ["A", "B", "C", "D"]},
 "limit": 100, "page": 1}
```

| File | Content | Rows | SHA-256 |
|---|---|---|---|
| `contract_spend_by_naics_fy2025.csv` | every NAICS code returned (all pages): `naics_code`, `naics_title`, `obligated_usd` | 931 (4 without a code) | `442147cd126d0524ddf386003ad260d0384822c4a6c06c9e16a0a6410d36fbed` |
| `contract_spend_by_supplier_fy2025.csv` | for the 100 NAICS codes with the largest obligations, the first page (up to 100 largest recipients) of each: `naics_code`, `naics_title`, `supplier`, `uei`, `obligated_usd` | 9,001 | `37ae336cad95150d19c63582df0d78b1823c9ea3e4413cc7c78ac1ecee0f1459` |

Notes

- The NAICS file totals 491.34 billion USD. The supplier file sums to 418.70 billion USD,
  85.2% of that; it is a truncated view (largest codes, largest recipients), not a full ledger.
- Recipient names and Unique Entity IDs are public award records. One name,
  "MISCELLANEOUS FOREIGN AWARDEES", is an aggregate used by the source, not a single company.
- USAspending figures are revised as agencies correct their reports, so a later fetch can
  return slightly different amounts and checksums.
