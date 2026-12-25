"""Re-create the data extracts in ``data/`` from the original public sources.

Sources
-------
1. US EPA, Supply Chain Greenhouse Gas Emission Factors v1.3.0 by NAICS-6
   (kg CO2e per 2022 USD, purchaser price).
2. USAspending.gov API v2 (US Department of the Treasury): contract obligations
   of one awarding agency in one fiscal year, by NAICS code and by recipient.

Usage:  python scripts/fetch_data.py [--agency "Department of Defense"]
                                     [--top-naics 100] [--out data]
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import time
from pathlib import Path

import requests

EPA_URL = (
    "https://pasteur.epa.gov/uploads/10.23719/1531143/"
    "SupplyChainGHGEmissionFactors_v1.3.0_NAICS_CO2e_USD2022.csv"
)
API = "https://api.usaspending.gov/api/v2/search/spending_by_category"
HEADERS = {"User-Agent": "data-fetch/1.0"}
FY_START, FY_END = "2024-10-01", "2025-09-30"
CONTRACT_TYPES = ["A", "B", "C", "D"]  # BPA call, purchase order, delivery order, definitive contract


def _filters(agency: str, naics: str | None = None) -> dict:
    f = {
        "time_period": [{"start_date": FY_START, "end_date": FY_END}],
        "agencies": [{"type": "awarding", "tier": "toptier", "name": agency}],
        "award_type_codes": CONTRACT_TYPES,
    }
    if naics:
        f["naics_codes"] = [naics]
    return f


def _post(category: str, body: dict, retries: int = 4) -> dict:
    for attempt in range(retries):
        try:
            r = requests.post(f"{API}/{category}/", json=body, headers=HEADERS, timeout=120)
            if r.status_code == 200:
                return r.json()
        except requests.RequestException:
            pass
        time.sleep(5 * (attempt + 1))
    raise RuntimeError(f"USAspending request failed after {retries} attempts: {category}")


def fetch_naics_totals(agency: str, max_pages: int = 30) -> list[dict]:
    rows: list[dict] = []
    for page in range(1, max_pages + 1):
        d = _post("naics", {"filters": _filters(agency), "limit": 100, "page": page})
        rows += [{"naics_code": x["code"], "naics_title": x["name"], "obligated_usd": x["amount"]}
                 for x in d["results"]]
        if not d["page_metadata"].get("hasNext"):
            break
    return rows


def fetch_suppliers(agency: str, naics_rows: list[dict], top_naics: int) -> list[dict]:
    out: list[dict] = []
    for i, n in enumerate(naics_rows[:top_naics], 1):
        d = _post("recipient", {"filters": _filters(agency, n["naics_code"]), "limit": 100, "page": 1})
        for x in d["results"]:
            out.append({"naics_code": n["naics_code"], "naics_title": n["naics_title"],
                        "supplier": x["name"], "uei": x.get("uei") or "",
                        "obligated_usd": x["amount"]})
        print(f"  [{i}/{top_naics}] {n['naics_code']} {len(d['results'])} suppliers", flush=True)
        time.sleep(0.5)
    return out


def _write(path: Path, rows: list[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--agency", default="Department of Defense")
    ap.add_argument("--top-naics", type=int, default=100)
    ap.add_argument("--out", default="data")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    r = requests.get(EPA_URL, headers=HEADERS, timeout=120)
    r.raise_for_status()
    (out / "epa_supply_chain_ghg_factors_v1.3.0_naics.csv").write_bytes(r.content)

    naics = fetch_naics_totals(a.agency)
    naics.sort(key=lambda x: -x["obligated_usd"])
    _write(out / "contract_spend_by_naics_fy2025.csv", naics)
    print(f"{len(naics)} NAICS codes", flush=True)
    sup = fetch_suppliers(a.agency, naics, a.top_naics)
    _write(out / "contract_spend_by_supplier_fy2025.csv", sup)

    for p in sorted(out.glob("*.csv")):
        print(p.name, hashlib.sha256(p.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
