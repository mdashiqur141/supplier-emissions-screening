"""Command line interface: ``python -m emissions_screening {summary,industries,suppliers,hotspots}``."""
from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from .core import by_industry, by_supplier, coverage, estimate, hotspots, load_factors, load_spend

DATA = Path("data")
FACTORS = DATA / "epa_supply_chain_ghg_factors_v1.3.0_naics.csv"
NAICS_SPEND = DATA / "contract_spend_by_naics_fy2025.csv"
SUPPLIER_SPEND = DATA / "contract_spend_by_supplier_fy2025.csv"


def _est(path: str, a: argparse.Namespace, column: str = "factor_with_margins") -> pd.DataFrame:
    return estimate(load_spend(path), load_factors(a.factors), a.deflator, column)


def _save(df: pd.DataFrame, out: str | None) -> None:
    if out:
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(out)
        print(f"\nwritten: {out}")


def cmd_summary(a: argparse.Namespace) -> int:
    est = _est(a.naics_spend, a)
    cov = coverage(est)
    print("== coverage of the NAICS-level spend file ==")
    print(cov.round(4).to_string(), "\n")
    total_t = est["t_co2e"].sum()
    matched = est.loc[est["match_level"] != "unmatched", "countable_usd"].sum()
    alt = _est(a.naics_spend, a, "factor_without_margins")["t_co2e"].sum()
    print(f"positive spend                 : {est['countable_usd'].sum() / 1e9:,.1f} billion USD")
    print(f"spend with a factor            : {matched / 1e9:,.1f} billion USD")
    print(f"estimated emissions            : {total_t / 1e6:,.1f} million t CO2e (factors with margins)")
    print(f"same, factors without margins  : {alt / 1e6:,.1f} million t CO2e")
    print(f"average intensity (matched)    : {total_t * 1000 / matched:.3f} kg CO2e per USD")
    ind = by_industry(est)
    print(f"NAICS codes for 80% of emissions: {len(hotspots(ind, 0.8))} of {int((ind['t_co2e'] > 0).sum())}")
    sup = by_supplier(_est(a.supplier_spend, a))
    print(f"\nsupplier-level file: {len(sup):,} suppliers, {sup['spend_usd'].sum() / 1e9:,.1f} billion USD, "
          f"{sup['t_co2e'].sum() / 1e6:,.1f} million t CO2e")
    print(f"suppliers for 80% of those emissions: {len(hotspots(sup, 0.8))}")
    print(f"top 10 suppliers: {sup['share_of_spend'].head(10).sum():.1%} of spend, "
          f"{sup['share_of_emissions'].head(10).sum():.1%} of emissions (ranked by emissions)")
    return 0


def _show(tab: pd.DataFrame, cols: list[str], top: int) -> None:
    v = tab[cols].head(top).copy()
    v["spend_usd"] = (v["spend_usd"] / 1e6).round(1)
    v["t_co2e"] = (v["t_co2e"] / 1e3).round(1)
    v = v.rename(columns={"spend_usd": "spend_musd", "t_co2e": "kt_co2e"})
    pd.set_option("display.width", 250, "display.max_colwidth", 48)
    print(v.round(3).to_string())


def cmd_industries(a: argparse.Namespace) -> int:
    tab = by_industry(_est(a.naics_spend, a))
    _show(tab, ["naics_title", "match_level", "spend_usd", "t_co2e", "kg_co2e_per_usd", "share_of_spend",
                "share_of_emissions"], a.top)
    _save(tab, a.out)
    return 0


def cmd_suppliers(a: argparse.Namespace) -> int:
    tab = by_supplier(_est(a.supplier_spend, a))
    _show(tab, ["supplier", "top_naics_code", "spend_usd", "t_co2e", "kg_co2e_per_usd", "share_of_spend",
                "share_of_emissions"], a.top)
    _save(tab, a.out)
    return 0


def cmd_hotspots(a: argparse.Namespace) -> int:
    tab = by_supplier(_est(a.supplier_spend, a))
    hs = hotspots(tab, a.share)
    over = hs[hs["share_of_emissions"] > 2 * hs["share_of_spend"]]
    print(f"{len(hs)} of {len(tab)} suppliers account for {a.share:.0%} of estimated emissions")
    print(f"{len(over)} of them have an emissions share more than twice their spend share; first {a.top}:")
    _show(over, ["supplier", "top_naics_code", "spend_usd", "t_co2e", "kg_co2e_per_usd", "share_of_spend",
                 "share_of_emissions"], a.top)
    _save(hs, a.out)
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="emissions_screening", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, fn in (("summary", cmd_summary), ("industries", cmd_industries), ("suppliers", cmd_suppliers),
                     ("hotspots", cmd_hotspots)):
        p = sub.add_parser(name)
        p.add_argument("--factors", default=str(FACTORS))
        p.add_argument("--naics-spend", default=str(NAICS_SPEND))
        p.add_argument("--supplier-spend", default=str(SUPPLIER_SPEND))
        p.add_argument("--deflator", type=float, default=1.0,
                       help="factor-year price level / spend-year price level (1.0 = no adjustment)")
        p.add_argument("--top", type=int, default=15)
        p.add_argument("--share", type=float, default=0.80)
        p.add_argument("--out")
        p.set_defaults(fn=fn)
    a = ap.parse_args(argv)
    return a.fn(a)
