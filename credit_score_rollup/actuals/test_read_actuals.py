"""Exercise read_actuals against a file shaped like the real extract."""
import numpy as np, pandas as pd, read_actuals as ra

# The header row as the workbook spells it.
# The trimmed extract, exactly as the workbook now has it.
HEADERS = ["ACQUISITIONSEGMENT", "VINTAGE", "VINTAGEDATE", "VANTAGERANGE",
           "FEE",
           "ORIGINALCREDITLINE", "MONTHSONBOOKS", "NEWACCOUNTS",
           "ENDINGRECEIVABLE", "NET_UNIT_CO", "UNWINDCOUNT",
           "ACTIVEACCOUNTINDICATOR", "NET_DOLLAR_CO_BEFORE_RECOV",
           "NET_DOLLAR_CO_AFTER_RECOV", "GROSSREVENUE", "CF_PRETAXINCOME"]

COHORTS = [("Sunoco",   "2022-03", "3/31/2022", "<=600",   "$75", 300),
           ("Sunoco",   "2022-05", "5/31/2022", "601-639", "$75", 300),
           ("Experian", "2022-05", "5/31/2022", "640+",    "$99", 500)]


# The score column is gone but its rows remain, so a cohort-month still has
# several rows in the file.
SLICES = {"<=600": 3, "601-639": 2, "640+": 3}


def fixture(seed=4, mobs=40, cumulative=True, hazard=0.004):
    """Several rows per cohort per month on books, as the extract comes."""
    rng = np.random.default_rng(seed)
    rows = []
    for campaign, vintage, vdate, band, fee, line in COHORTS:
      for _slice in range(SLICES[band]):
        boards = int(rng.integers(700, 1200))
        active, cum_unit, cum_dollar, cum_pretax = boards, 0, 0.0, 0.0
        for mob in range(1, mobs + 1):
            co = int(rng.binomial(max(active, 1), hazard))
            active -= co
            cum_unit += co
            dollar = co * 950.0 * float(rng.uniform(0.8, 1.2))
            cum_dollar += dollar
            pretax = active * float(rng.uniform(-4, 9))
            cum_pretax += pretax
            rows.append({
                "VINTAGE": vintage, "VINTAGEDATE": vdate,
                "ACQUISITIONSEGMENT": campaign, "VANTAGERANGE": band,
                "FEE": fee, "ORIGINALCREDITLINE": line,
                "MONTHSONBOOKS": mob,
                "NEWACCOUNTS": boards if mob == 1 else 0,
                "ENDINGRECEIVABLE": active * 350.0 * (1 - 0.006 * mob),
                "NET_UNIT_CO": cum_unit if cumulative else co,
                "UNWINDCOUNT": int(rng.integers(0, 3)) if mob <= 4 else 0,
                "ACTIVEACCOUNTINDICATOR": active,
                "NET_DOLLAR_CO_BEFORE_RECOV":
                    cum_dollar if cumulative else dollar,
                "NET_DOLLAR_CO_AFTER_RECOV":
                    (cum_dollar if cumulative else dollar) * 0.73,
                "GROSSREVENUE": active * 30.0,
                "CF_PRETAXINCOME": cum_pretax if cumulative else pretax,
            })
    return pd.DataFrame(rows, columns=HEADERS)


def main():
    raw = fixture()
    assert list(raw.columns) == HEADERS

    # the map names every column and what it became
    cmap = ra.column_map(raw)
    print("column map")
    print(cmap.to_string(index=False))
    gone = set(cmap[cmap["column in your file"] == "- MISSING -"]["used as"])
    # AppScore is not here: it is in IGNORE, not ALIASES, so it never shows
    # up as a column the code wanted and could not find
    assert gone == {"Subchannel", "ActiveCreditLine", "ThirtyPlusUnit",
                    "ThirtyPlusBal", "BucketAmount"}, gone
    assert cmap.loc[cmap["column in your file"] == "ACQUISITIONSEGMENT",
                    "used as"].iloc[0] == "Campaign"
    assert not (cmap["used as"] == "- not used").any(), \
        cmap[cmap["used as"] == "- not used"]

    log = []
    df = ra.resolve_columns(raw, report=log)
    assert not [c for c in df.columns if "score" in str(c).lower()]
    # the cohort grain is exactly the heat map's join key
    assert ra.cohort_keys(df) == ["Campaign", "Vintage", "VintageDate",
                                  "VantageRange", "AnnualFee",
                                  "CreditLine"], ra.cohort_keys(df)
    cov = ra.coverage(df, report=log)
    assert not any("no campaign column" in n for n in log), log
    assert any("campaign join key" in n for n in log), log
    assert cov["lack"] == ["Avg. Credit Line"], cov
    assert set(cov["have"]) == {"Booked Accts", "Yr n Unit C/O",
                                "Yr n $ C/O", "Yr n ROA"}, cov
    print("\nvalues found")
    print(ra.dimension_values(df).to_string(index=False))

    # one row per score point: several rows per cohort-month
    per_cohort = (len(raw) /
                  raw.groupby(["ACQUISITIONSEGMENT", "VINTAGE",
                               "VANTAGERANGE", "FEE",
                               "ORIGINALCREDITLINE", "MONTHSONBOOKS"]).ngroups)
    assert per_cohort > 1, per_cohort
    print(f"\nextract grain: {per_cohort:.1f} rows per cohort-month")

    # the score points are summed away before anything walks across MOB
    before = len(df)
    df = ra.collapse_to_cohort(df, report=log)
    assert len(df) == before / per_cohort, (len(df), before, per_cohort)
    df = ra.add_cumulative(df, report=log)
    df = ra.keep_year_mobs(df, report=log)
    df = ra.aggregate(df, report=log)
    df = ra.add_rates(df, report=log)
    print("\nnotes")
    for line in log:
        print("  -", line)

    assert set(df["MOB"]) == {12, 24, 36}
    assert set(df[ra.YEAR]) == {"Yr 1", "Yr 2", "Yr 3"}

    # the rates are what they claim to be
    r = df.iloc[0]
    # the default denominator is booked accounts less unwinds
    assert ra.UNIT_CO_DENOMINATOR == "boards"
    assert np.isclose(r[ra.UNIT_DEN],
                      r["CohortBoards"] - r["CohortUnwinds"])
    assert np.isclose(r[ra.UNIT_RATE], r["Cumul. UnitCO"] / r[ra.UNIT_DEN])
    assert np.isclose(r[ra.DOLLAR_RATE],
                      r["Cumul. DollarCOBefore"] / r[ra.AVG_REC])
    assert np.isclose(r[ra.ROA],
                      r["Cumul. Pretax"] / r[ra.AVG_REC] / r["MOB"] * 12)
    assert ra.AVG_LINE not in df.columns, "no ACTIVECREDITLINE in this file"

    # nothing score-shaped survives
    assert not [c for c in df.columns if "score" in str(c).lower()]
    assert any("credit-score split" in n for n in log), log
    assert (df[ra.UNIT_RATE] > 0).all() and (df[ra.UNIT_RATE] < 1).all()
    assert (df[ra.BOARDS] > 0).all(), "boards must survive to MOB 12/24/36"

    print("\nactuals by cohort and year")
    for _i, r in df.iterrows():
        print(f"  {r['Campaign']:<9} {r['VantageRange']:<8}"
              f" {r['AnnualFee']:<5} line {r['CreditLine']:<4}"
              f" {r[ra.YEAR]}  unit C/O {r[ra.UNIT_RATE]:>7.2%}"
              f"  $ C/O {r[ra.DOLLAR_RATE]:>7.2%}"
              f"  ROA {r[ra.ROA]:>8.2%}"
              )

    # ---- the same file written as monthly flows gives the same answers -----
    monthly = ra.collapse_to_cohort(
        ra.resolve_columns(fixture(cumulative=False), report=[]), report=[])
    log2 = []
    m = ra.add_cumulative(monthly, report=log2)
    m = ra.add_rates(ra.aggregate(ra.keep_year_mobs(m, report=log2),
                                  report=log2), report=log2)
    assert any("monthly" in n for n in log2), log2
    for col in (ra.UNIT_RATE, ra.DOLLAR_RATE, ra.ROA):
        assert np.allclose(sorted(df[col]), sorted(m[col])), col
    print("\ncumulative and monthly inputs agree; detection said:")
    for n in log2:
        if "cumulative" in n or "monthly" in n:
            print("  -", n)

    # ---- a rate over 100% ---------------------------------------------
    # With enough charge-offs, cumulative units pass the count of accounts
    # still active - the numerator is a running total and "active" is not.
    heavy = ra.collapse_to_cohort(
        ra.resolve_columns(fixture(hazard=0.025), report=[]), report=[])
    heavy = ra.aggregate(ra.keep_year_mobs(ra.add_cumulative(heavy, report=[]),
                                           report=[]), report=[])

    log3 = []
    over = ra.add_rates(heavy, unit_denominator="active", report=log3)
    worst = over[ra.UNIT_RATE].max()
    assert worst > 1.0, f"expected a rate over 100%, worst was {worst:.1%}"
    assert any("over 100%" in n for n in log3), log3
    print(f"\nover active accounts:       worst {worst:>8.1%}  <- the bug")

    for mode in ("boards", "exposed"):
        fixed = ra.add_rates(heavy, unit_denominator=mode, report=(l4 := []))
        w = fixed[ra.UNIT_RATE].max()
        assert w <= 1.0, f"{mode} gave {w:.1%}"
        assert not any("over 100%" in n for n in l4), l4
        assert (fixed[ra.UNIT_RATE] > 0).all()
        print(f"over {mode:<20} worst {w:>8.1%}")

    # boards is fixed across MOB; exposed and active move with the book
    b = ra.add_rates(heavy, unit_denominator="boards", report=[])
    one = b[b.VantageRange == "<=600"].sort_values("MOB")
    assert one[ra.UNIT_DEN].nunique() == 1, "boards should not move with MOB"
    assert one[ra.UNIT_RATE].is_monotonic_increasing

    print("\nall assertions passed")


if __name__ == "__main__":
    main()
