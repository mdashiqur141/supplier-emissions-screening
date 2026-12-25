"""Join spend by NAICS code with EPA supply chain emission factors and rank hotspots.

Emissions (kg CO2e) = spend in factor-year USD x factor (kg CO2e per USD, purchaser price).
The factor "with margins" covers cradle-to-gate production plus transport, wholesale and
retail margins, which is the appropriate choice for spend recorded at purchaser prices.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

FACTOR_COLS = {
    "2017 NAICS Code": "naics_code",
    "2017 NAICS Title": "factor_title",
    "Supply Chain Emission Factors without Margins": "factor_without_margins",
    "Supply Chain Emission Factors with Margins": "factor_with_margins",
    "Reference USEEIO Code": "useeio_code",
}
MATCH_LEVELS = ["naics6", "naics5", "naics4", "unmatched"]


def load_factors(path: str | Path) -> pd.DataFrame:
    """Read the EPA Supply Chain GHG Emission Factors file (NAICS-6, all GHGs, kg CO2e per USD)."""
    raw = pd.read_csv(path, dtype={"2017 NAICS Code": str})
    missing = [c for c in FACTOR_COLS if c not in raw.columns]
    if missing:
        raise ValueError(f"not an EPA supply chain factor file, missing columns: {missing}")
    if not raw["Unit"].str.startswith("kg CO2e/").all():
        raise ValueError("unexpected unit in factor file")
    f = raw[list(FACTOR_COLS)].rename(columns=FACTOR_COLS)
    if not f["naics_code"].is_unique:
        raise ValueError("duplicate NAICS codes in factor file")
    return f


def load_spend(path: str | Path) -> pd.DataFrame:
    """Read a spend file. Required columns: naics_code, obligated_usd. Optional: supplier, uei, naics_title."""
    df = pd.read_csv(path, dtype={"naics_code": str, "uei": str})
    for c in ("naics_code", "obligated_usd"):
        if c not in df.columns:
            raise ValueError(f"missing column: {c}")
    return df


def match_factors(codes: pd.Series, factors: pd.DataFrame, column: str = "factor_with_margins") -> pd.DataFrame:
    """Find a factor for each NAICS code.

    Level ``naics6`` is an exact match. If there is none, the unweighted mean factor of all
    EPA codes sharing the first five digits (``naics5``) and then the first four (``naics4``)
    is used. Anything else is ``unmatched``; no broader fallback is applied because sectors
    at the 2- or 3-digit level mix very different emission intensities.
    """
    exact = factors.set_index("naics_code")[column]
    p5 = factors.groupby(factors["naics_code"].str[:5])[column].mean()
    p4 = factors.groupby(factors["naics_code"].str[:4])[column].mean()
    c = codes.astype("string")
    out = pd.DataFrame({"factor": c.map(exact).astype(float)}, index=codes.index)
    out["match_level"] = np.where(out["factor"].notna(), "naics6", "unmatched")
    for level, table, width in (("naics5", p5, 5), ("naics4", p4, 4)):
        need = out["factor"].isna() & c.notna()
        cand = c[need].str[:width].map(table).astype(float)
        hit = cand.dropna()
        out.loc[hit.index, "factor"] = hit
        out.loc[hit.index, "match_level"] = level
    return out


def estimate(spend: pd.DataFrame, factors: pd.DataFrame, deflator: float = 1.0,
             column: str = "factor_with_margins") -> pd.DataFrame:
    """Add factor, match level and estimated emissions to each spend row.

    ``deflator`` converts spend-year dollars to factor-year dollars (factor-year price level
    divided by spend-year price level; 1.0 = no adjustment). Rows with negative net spend
    (de-obligations) or without a factor get zero emissions and are reported by ``coverage``.
    """
    if deflator <= 0:
        raise ValueError("deflator must be positive")
    out = spend.copy()
    m = match_factors(out["naics_code"], factors, column)
    out["factor_kg_per_usd"] = m["factor"]
    out["match_level"] = m["match_level"]
    out["countable_usd"] = out["obligated_usd"].clip(lower=0)
    out["kg_co2e"] = (out["countable_usd"] * deflator * out["factor_kg_per_usd"]).fillna(0.0)
    out["t_co2e"] = out["kg_co2e"] / 1000.0
    return out


def coverage(est: pd.DataFrame) -> pd.DataFrame:
    """Rows and positive spend per match level, plus the negative-spend rows that were set aside."""
    pos = est[est["obligated_usd"] > 0]
    tab = pos.groupby("match_level").agg(rows=("obligated_usd", "size"), spend_usd=("obligated_usd", "sum"))
    tab = tab.reindex(MATCH_LEVELS, fill_value=0)
    tab["share_of_rows"] = tab["rows"] / tab["rows"].sum()
    tab["share_of_spend"] = tab["spend_usd"] / tab["spend_usd"].sum()
    neg = est[est["obligated_usd"] <= 0]
    tab.loc["negative_or_zero_spend"] = [len(neg), neg["obligated_usd"].sum(), np.nan, np.nan]
    return tab


def _shares(tab: pd.DataFrame) -> pd.DataFrame:
    tab = tab.sort_values("t_co2e", ascending=False)
    tab["share_of_spend"] = tab["spend_usd"] / tab["spend_usd"].sum()
    tab["share_of_emissions"] = tab["t_co2e"] / tab["t_co2e"].sum()
    tab["cum_share_of_emissions"] = tab["share_of_emissions"].cumsum()
    # intensity is only meaningful where a factor was found
    tab["kg_co2e_per_usd"] = (tab["t_co2e"] * 1000 / tab["matched_spend_usd"]).where(tab["matched_spend_usd"] > 0)
    return tab


def _prep(est: pd.DataFrame) -> pd.DataFrame:
    d = est.copy()
    d["matched_spend_usd"] = d["countable_usd"].where(d["match_level"] != "unmatched", 0.0)
    return d


def by_industry(est: pd.DataFrame) -> pd.DataFrame:
    """Spend and estimated emissions per NAICS code, largest emitters first."""
    d = _prep(est)
    title = "naics_title" if "naics_title" in d.columns else "naics_code"
    tab = d.groupby("naics_code", dropna=False).agg(
        naics_title=(title, "first"), match_level=("match_level", "first"),
        spend_usd=("countable_usd", "sum"), matched_spend_usd=("matched_spend_usd", "sum"),
        t_co2e=("t_co2e", "sum"))
    return _shares(tab)


def by_supplier(est: pd.DataFrame) -> pd.DataFrame:
    """Spend and estimated emissions per supplier (grouped by ``uei`` when present)."""
    if "supplier" not in est.columns:
        raise ValueError("spend file has no supplier column")
    d = _prep(est)
    key = "uei" if "uei" in d.columns and d["uei"].notna().all() else "supplier"
    top = d.sort_values("kg_co2e", ascending=False).groupby(key)["naics_code"].first().rename("top_naics_code")
    tab = d.groupby(key).agg(
        supplier=("supplier", "first"), naics_codes=("naics_code", "nunique"),
        spend_usd=("countable_usd", "sum"), matched_spend_usd=("matched_spend_usd", "sum"),
        t_co2e=("t_co2e", "sum"))
    return _shares(tab.join(top))


def hotspots(table: pd.DataFrame, share: float = 0.80) -> pd.DataFrame:
    """Smallest leading set of rows (from ``by_supplier`` / ``by_industry``) reaching ``share`` of emissions."""
    if not 0 < share <= 1:
        raise ValueError("share must be in (0, 1]")
    before = table["cum_share_of_emissions"] - table["share_of_emissions"]
    return table[before < share - 1e-12]
