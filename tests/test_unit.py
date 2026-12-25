"""Logic tests with small hand-written fixtures (not real data)."""
import numpy as np
import pandas as pd
import pytest

from emissions_screening import (by_industry, by_supplier, coverage, estimate, hotspots, load_factors,
                                 match_factors)


@pytest.fixture
def factors() -> pd.DataFrame:
    return pd.DataFrame({
        "naics_code": ["111110", "541713", "541714", "336411", "336412"],
        "factor_title": ["Soy", "R&D nano", "R&D bio", "Aircraft", "Engines"],
        "factor_without_margins": [0.4, 0.1, 0.3, 0.2, 0.4],
        "factor_with_margins": [0.5, 0.1, 0.3, 0.2, 0.4],
        "useeio_code": ["a", "b", "b", "c", "d"],
    })


@pytest.fixture
def spend() -> pd.DataFrame:
    return pd.DataFrame({
        "naics_code": ["111110", "336411", "336411", "541712", "999999", "336412"],
        "naics_title": ["Soy", "Aircraft", "Aircraft", "Old R&D code", "Unknown", "Engines"],
        "supplier": ["Farm Co", "Jet Co", "Wing Co", "Lab Co", "Mystery Co", "Jet Co"],
        "uei": ["U1", "U2", "U3", "U4", "U5", "U2"],
        "obligated_usd": [1000.0, 2000.0, -500.0, 3000.0, 4000.0, 500.0],
    })


def test_match_levels(factors):
    codes = pd.Series(["111110", "541712", "336499", "999999", None])
    m = match_factors(codes, factors)
    assert m["match_level"].tolist() == ["naics6", "naics5", "naics4", "unmatched", "unmatched"]
    assert m["factor"].iloc[0] == 0.5
    assert m["factor"].iloc[1] == pytest.approx(0.2)   # mean of 54171x: (0.1 + 0.3) / 2
    assert m["factor"].iloc[2] == pytest.approx(0.3)   # mean of 3364xx: (0.2 + 0.4) / 2
    assert m["factor"].iloc[3:].isna().all()


def test_no_fallback_beyond_four_digits(factors):
    # 336999 shares only three digits (336) with the fixture codes -> must stay unmatched
    assert match_factors(pd.Series(["336999"]), factors)["match_level"].iloc[0] == "unmatched"


def test_estimate_arithmetic(factors, spend):
    est = estimate(spend, factors)
    # 1000*0.5, 2000*0.2, negative -> 0, 3000*0.2 (naics5), unmatched -> 0, 500*0.4
    assert est["kg_co2e"].tolist() == pytest.approx([500, 400, 0, 600, 0, 200])
    assert est["t_co2e"].sum() == pytest.approx(1.7)
    assert est["countable_usd"].tolist() == [1000, 2000, 0, 3000, 4000, 500]


def test_estimate_deflator_scales_linearly_and_is_validated(factors, spend):
    assert estimate(spend, factors, deflator=0.9)["kg_co2e"].sum() == pytest.approx(0.9 * 1700)
    with pytest.raises(ValueError):
        estimate(spend, factors, deflator=0)


def test_estimate_other_factor_column(factors, spend):
    est = estimate(spend, factors, column="factor_without_margins")
    assert est["kg_co2e"].iloc[0] == pytest.approx(400)


def test_coverage_counts_and_shares(factors, spend):
    cov = coverage(estimate(spend, factors))
    assert cov.loc["naics6", "rows"] == 3 and cov.loc["naics5", "rows"] == 1 and cov.loc["unmatched", "rows"] == 1
    assert cov.loc["naics6", "share_of_spend"] == pytest.approx(3500 / 10500)
    assert cov.loc["unmatched", "share_of_spend"] == pytest.approx(4000 / 10500)
    assert cov.loc["negative_or_zero_spend", "rows"] == 1
    assert cov.loc["negative_or_zero_spend", "spend_usd"] == -500


def test_by_supplier_groups_on_uei(factors, spend):
    sup = by_supplier(estimate(spend, factors))
    jet = sup.loc["U2"]
    assert jet["supplier"] == "Jet Co" and jet["naics_codes"] == 2
    assert jet["spend_usd"] == 2500 and jet["t_co2e"] == pytest.approx(0.6)
    assert jet["top_naics_code"] == "336411"              # 400 kg beats 200 kg
    assert jet["kg_co2e_per_usd"] == pytest.approx(600 / 2500)
    assert sup.index[0] in ("U2", "U4")                    # both 600 kg, the largest
    assert sup["share_of_emissions"].sum() == pytest.approx(1.0)
    assert sup["share_of_spend"].sum() == pytest.approx(1.0)
    assert np.isnan(sup.loc["U5", "kg_co2e_per_usd"])      # unmatched supplier has no intensity


def test_by_industry_intensity_equals_factor_for_exact_matches(factors, spend):
    ind = by_industry(estimate(spend, factors))
    assert ind.loc["336411", "kg_co2e_per_usd"] == pytest.approx(0.2)
    assert ind.loc["336411", "spend_usd"] == 2000          # the -500 row is not netted
    assert ind["cum_share_of_emissions"].iloc[-1] == pytest.approx(1.0)


def test_hotspots_threshold():
    tab = pd.DataFrame({"share_of_emissions": [0.5, 0.3, 0.15, 0.05]})
    tab["cum_share_of_emissions"] = tab["share_of_emissions"].cumsum()
    assert len(hotspots(tab, 0.80)) == 2
    assert len(hotspots(tab, 0.81)) == 3
    assert len(hotspots(tab, 1.0)) == 4
    with pytest.raises(ValueError):
        hotspots(tab, 0)


def test_by_supplier_requires_supplier_column(factors, spend):
    with pytest.raises(ValueError):
        by_supplier(estimate(spend.drop(columns=["supplier"]), factors))


def test_load_factors_rejects_other_files(tmp_path):
    f = tmp_path / "x.csv"
    f.write_text("a,b\n1,2\n")
    with pytest.raises(ValueError):
        load_factors(f)
