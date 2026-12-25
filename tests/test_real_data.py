"""Tests on the vendored real data: EPA emission factors v1.3.0 and USAspending FY2025 contract spend."""
from pathlib import Path

import pandas as pd
import pytest

from emissions_screening import by_industry, by_supplier, coverage, estimate, hotspots, load_factors, load_spend

DATA = Path(__file__).resolve().parents[1] / "data"


@pytest.fixture(scope="module")
def factors() -> pd.DataFrame:
    return load_factors(DATA / "epa_supply_chain_ghg_factors_v1.3.0_naics.csv")


@pytest.fixture(scope="module")
def naics_est(factors) -> pd.DataFrame:
    return estimate(load_spend(DATA / "contract_spend_by_naics_fy2025.csv"), factors)


@pytest.fixture(scope="module")
def supplier_est(factors) -> pd.DataFrame:
    return estimate(load_spend(DATA / "contract_spend_by_supplier_fy2025.csv"), factors)


def test_factor_file(factors):
    assert len(factors) == 1016 and factors["naics_code"].str.fullmatch(r"\d{6}").all()
    assert (factors["factor_with_margins"] > 0).all()
    assert (factors["factor_with_margins"] >= factors["factor_without_margins"] - 1e-9).all()
    assert factors["factor_with_margins"].max() == pytest.approx(3.924)
    assert factors.set_index("naics_code").loc["336411", "factor_with_margins"] == pytest.approx(0.139)


def test_spend_files_shape(naics_est, supplier_est):
    assert len(naics_est) == 931 and len(supplier_est) == 9001
    assert naics_est["obligated_usd"].sum() == pytest.approx(491.34e9, rel=1e-4)
    assert supplier_est["naics_code"].nunique() == 100
    assert supplier_est.groupby("naics_code").size().max() == 100   # top 100 recipients per code
    assert supplier_est["uei"].nunique() == 6449


def test_supplier_file_covers_about_85_percent_of_agency_spend(naics_est, supplier_est):
    share = supplier_est["obligated_usd"].sum() / naics_est["obligated_usd"].sum()
    assert share == pytest.approx(0.852, abs=0.002)


def test_naics_match_rates(naics_est):
    cov = coverage(naics_est)
    assert cov.loc["naics6", "share_of_spend"] == pytest.approx(0.9735, abs=0.0005)
    assert cov.loc["naics5", "share_of_spend"] == pytest.approx(0.0179, abs=0.0005)
    assert cov.loc["unmatched", "share_of_spend"] == pytest.approx(0.0080, abs=0.0005)
    assert cov.loc["unmatched", "rows"] == 64
    assert cov["rows"].sum() == 931


def test_total_estimate_matches_readme(naics_est, factors):
    assert naics_est["t_co2e"].sum() / 1e6 == pytest.approx(85.6, abs=0.1)
    alt = estimate(load_spend(DATA / "contract_spend_by_naics_fy2025.csv"), factors,
                   column="factor_without_margins")
    assert alt["t_co2e"].sum() / 1e6 == pytest.approx(81.2, abs=0.1)


def test_industry_table_is_consistent(naics_est):
    ind = by_industry(naics_est)
    assert ind["t_co2e"].sum() == pytest.approx(naics_est["t_co2e"].sum())
    assert ind["share_of_emissions"].sum() == pytest.approx(1.0)
    assert ind["cum_share_of_emissions"].is_monotonic_increasing
    assert ind.index[0] == "336411"                              # aircraft manufacturing is the largest
    assert ind.loc["336411", "kg_co2e_per_usd"] == pytest.approx(0.139)
    assert len(hotspots(ind, 0.80)) == 30


def test_emissions_are_not_proportional_to_spend(naics_est):
    ind = by_industry(naics_est)
    waste = ind.loc["562119"]                                    # other waste collection
    eng = ind.loc["541330"]                                      # engineering services
    assert waste["share_of_emissions"] > 5 * waste["share_of_spend"]
    assert eng["share_of_emissions"] < eng["share_of_spend"]


def test_supplier_table(supplier_est):
    sup = by_supplier(supplier_est)
    assert len(sup) == 6449
    assert sup["t_co2e"].sum() / 1e6 == pytest.approx(73.1, abs=0.1)
    assert len(hotspots(sup, 0.80)) == 325
    matched = sup["matched_spend_usd"] > 0
    assert sup.loc[matched, "kg_co2e_per_usd"].between(0.029, 3.924).all()   # within the factor range
    assert (sup["spend_usd"] >= 0).all()


def test_deflator_is_linear_on_real_data(factors, naics_est):
    est = estimate(load_spend(DATA / "contract_spend_by_naics_fy2025.csv"), factors, deflator=0.9)
    assert est["t_co2e"].sum() == pytest.approx(0.9 * naics_est["t_co2e"].sum())


def test_negative_spend_rows_contribute_nothing(supplier_est):
    neg = supplier_est[supplier_est["obligated_usd"] < 0]
    assert len(neg) == 153 and (neg["kg_co2e"] == 0).all()
