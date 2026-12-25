# supplier-emissions-screening

A first-pass ("screening") estimate of the greenhouse gas emissions embedded in what an
organisation buys. It multiplies spend by industry with published emission factors, then
ranks industries and suppliers so that a sustainability or procurement team can see where
to ask for real supplier data first. This corresponds to the spend-based method for
Scope 3, Category 1 (purchased goods and services) in the GHG Protocol.

## Data

Two public US government sources, both included in `data/` (details and checksums in
[data/SOURCE.md](data/SOURCE.md)):

- **EPA Supply Chain Greenhouse Gas Emission Factors v1.3.0**: kg CO2e per 2022 US dollar
  for 1,016 NAICS 6-digit industries.
- **USAspending.gov**: contract obligations of the US Department of Defense in fiscal year
  2025, by NAICS code (931 rows, 491.3 billion USD) and by recipient within the 100 largest
  NAICS codes (9,001 rows, 6,449 recipients, 85.2% of the total).

Defense contract spend is used only because it is a large, public, real purchasing ledger
with industry codes and supplier names. The tool works on any file with the columns
`naics_code` and `obligated_usd` (plus `supplier` and optionally `uei`).

## Method

`emissions (kg CO2e) = spend x deflator x factor`

- **Factor**: EPA factor "with margins" (production plus transport, wholesale and retail
  margins), because contract spend is at purchaser prices. The "without margins" total is
  reported as a comparison.
- **Matching**: exact 6-digit NAICS match first. If the code is missing from the EPA file,
  the unweighted mean of EPA codes sharing the first five digits, then the first four, is
  used and labelled `naics5` / `naics4`. Nothing broader is attempted; the rest is
  `unmatched` and gets no estimate.
- **Deflator**: optional conversion of spend-year dollars to 2022 dollars (default 1.0,
  meaning no adjustment).
- **Negative amounts** (de-obligations) are set aside and counted, not netted.
- **Hotspots**: the smallest leading set of suppliers or industries that reaches a chosen
  share (default 80%) of estimated emissions.

## Quick start

```bash
python -m pip install -e ".[dev]"

python -m emissions_screening summary
python -m emissions_screening industries --top 12
python -m emissions_screening suppliers  --top 10 --out out/suppliers.csv
python -m emissions_screening hotspots   --share 0.8
python -m emissions_screening summary --deflator 0.92     # example price adjustment

python -m pytest -q                                       # 21 tests, no network needed

# optional: refresh the data (about 10 minutes, 110 API calls)
python -m pip install -e ".[fetch]"
python scripts/fetch_data.py --agency "Department of Defense" --top-naics 100
```

To screen your own purchases, pass `--naics-spend` and `--supplier-spend` files with the
columns listed above.

## Results on the real data

Run of 2026-12-25, no price adjustment (deflator 1.0).

**NAICS match rate (931 NAICS rows; 884 with positive spend)**

| Match | Rows | Spend (billion USD) | Share of spend |
|---|---|---|---|
| Exact 6-digit | 763 | 478.3 | 97.35% |
| 5-digit average | 43 | 8.8 | 1.79% |
| 4-digit average | 14 | 0.3 | 0.06% |
| Unmatched (no estimate) | 64 | 3.9 | 0.80% |
| Negative or zero spend (set aside) | 47 | -0.01 | |

**Totals**

| | |
|---|---|
| Positive spend | 491.4 billion USD |
| Estimated supply chain emissions, factors with margins | 85.6 million t CO2e |
| Same, factors without margins | 81.2 million t CO2e |
| Average intensity of matched spend | 0.176 kg CO2e per USD |
| NAICS codes that make up 80% of estimated emissions | 30 of 820 |

**Largest industries by estimated emissions**

| NAICS | Industry | Spend (billion USD) | Mt CO2e | kg CO2e / USD | Share of spend | Share of emissions |
|---|---|---|---|---|---|---|
| 336411 | Aircraft manufacturing | 60.6 | 8.43 | 0.139 | 12.3% | 9.8% |
| 336611 | Ship building and repairing | 36.3 | 7.11 | 0.196 | 7.4% | 8.3% |
| 541715 | R&D in physical, engineering and life sciences | 33.3 | 5.20 | 0.156 | 6.8% | 6.1% |
| 336414 | Guided missile and space vehicle manufacturing | 30.1 | 4.28 | 0.142 | 6.1% | 5.0% |
| 541330 | Engineering services | 40.1 | 4.13 | 0.103 | 8.2% | 4.8% |
| 562119 | Other waste collection | 4.0 | 3.97 | 0.988 | 0.8% | 4.6% |
| 236220 | Commercial and institutional building construction | 17.2 | 3.86 | 0.224 | 3.5% | 4.5% |
| 336992 | Military armored vehicle and tank manufacturing | 6.4 | 2.83 | 0.443 | 1.3% | 3.3% |
| 483111 | Deep sea freight transportation | 2.7 | 2.18 | 0.816 | 0.5% | 2.5% |

The screening value is in the mismatch between the two share columns: waste collection is
0.8% of spend but 4.6% of estimated emissions, and deep sea freight 0.5% against 2.5%, while
engineering services is 8.2% of spend and 4.8% of emissions.

**Supplier view (truncated file: 6,449 recipients, 418.9 billion USD, 73.1 million t CO2e)**

- 325 recipients (5.0%) account for 80% of the estimated emissions.
- The ten largest by estimated emissions hold 25.7% of the spend and 26.5% of the emissions.
- 67 of the 325 have an emissions share more than twice their spend share; they are mostly
  in waste collection, armored vehicle manufacturing and air or space transport.

A supplier figure here means "estimated emissions associated with this buyer's purchases
from the supplier, at the industry-average rate". It is **not** the supplier's own
reported or measured emissions, and two suppliers in the same NAICS code always get the
same intensity.

## Limitations

- Spend-based factors are industry averages. They cannot distinguish a low-carbon supplier
  from a high-carbon one in the same industry, and the result should be used to prioritise
  data requests, not to report an inventory or compare companies.
- Price year: factors are per 2022 dollar and the spend is fiscal year 2025 dollars. With
  the default deflator of 1.0, emissions are overstated to the extent prices rose after
  2022. No deflator is bundled; supply one from a price index you trust.
- NAICS vintage: EPA uses 2017 codes while contract records also carry 2012 and 2022 codes.
  0.8% of spend has no factor; 1.85% uses a 5- or 4-digit average, which is an
  approximation. No official NAICS concordance is applied.
- The EPA file has no factor for some codes (for example electric power, 2211xx, and public
  administration, 92xxxx), so that spend is unmatched.
- Contract obligations are commitments recorded in the year, not payments or deliveries, and
  the NAICS code describes the contract, not everything the supplier does.
- The supplier file is truncated to the 100 largest codes and 100 largest recipients each.
- Factors describe US average production; purchases made abroad are treated the same way.
- There is no ground truth to validate the totals against; the tests check arithmetic,
  matching and consistency, not accuracy of the estimates.

## Development note

The initial version of this project was written with AI assistance (Claude, Anthropic)
in December 2026. Review the code and results before relying on them.
