"""Exercise read_actuals against a file shaped like the real extract."""
import numpy as np, pandas as pd, read_actuals as ra

# The header row as the workbook spells it.
HEADERS = ["VINTAGE", "VINTAGEDATE", "ACCOUNT", "SUBCHANNEL",
           "APPLICATIONCREDITSCORE", "VANTAGERANGE", "ANNUALFEEGROUP", "FEE",
           "ORIGINALCREDITLINE", "MONTHSONBOOKS", "NEWACCOUNTS",
           "ENDINGRECEIVABLE", "NET_UNIT_CO", "UNWINDCOUNT",
           "ACTIVEACCOUNTINDICATOR", "NET_DOLLAR_CO_BEFORE_RECOV",
           "NET_DOLLAR_CO_AFTER_RECOV", "ACTIVECREDITLINE", "THIRTYPLUS_UNIT",
           "THIRTYPLUS_BAL", "BUCKET_AMOUNT", "GROSSREVENUE",
           "CF_PRETAXINCOME"]

COHORTS = [("2022-03", "3/31/2022", "<=600",   "$75", 300),
           ("2022-05", "5/31/2022", "601-639", "$75", 300),
           ("2022-05", "5/31/2022", "640+",    "$99", 500)]


SCORES = {"<=600": [563, 572, 581], "601-639": [605, 620],
          "640+": [655, 670, 690]}


def fixture(seed=4, mobs=40, cumulative=True, hazard=0.004):
    """One row per cohort per SCORE POINT per month on books.

    The real extract splits each cohort by APPLICATIONCREDITSCORE, so several
    rows share a vintage, band, fee and credit line and differ only by score.
    """
    rng = np.random.default_rng(seed)
    rows = []
    for vintage, vdate, band, fee, line in COHORTS:
      for score in SCORES[band]:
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
                "ACCOUNT": "First Account", "SUBCHANNEL": "Digital",
                "APPLICATIONCREDITSCORE": score,
                "VANTAGERANGE": band, "ANNUALFEEGROUP": "$75/$99",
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
                "ACTIVECREDITLINE": active * line * 1.6,
                "THIRTYPLUS_UNIT": int(active * 0.22),
                "THIRTYPLUS_BAL": active * 80.0,
                "BUCKET_AMOUNT": active * 260.0,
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
    gone = cmap[cmap["column in your file"] == "- MISSING -"]["used as"].tolist()
    assert gone == ["Campaign"], gone      # the only one the file lacks

    log = []
    df = ra.resolve_columns(raw, report=log)
    assert "ACCOUNT" not in df.columns and "ANNUALFEEGROUP" not in df.columns
    print("\nvalues found")
    print(ra.dimension_values(df).to_string(index=False))

    # one row per score point: several rows per cohort-month
    per_cohort = (len(raw) /
                  raw.groupby(["VINTAGE", "VANTAGERANGE", "FEE",
                               "ORIGINALCREDITLINE", "MONTHSONBOOKS"]).ngroups)
    assert per_cohort > 1, per_cohort
    print(f"\nextract grain: {per_cohort:.0f} score points per cohort-month")

    df = ra.weight_score(df, report=log)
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
    assert np.isclose(r[ra.AVG_LINE], r["ActiveCreditLine"] / r["ActiveAccounts"])

    # the score survives the grouping as an account-weighted average, and
    # lands inside the range of the score points that went into it
    assert ra.AVG_SCORE in df.columns, "credit score was dropped"
    for _i, row in df.iterrows():
        lo, hi = min(SCORES[row["VantageRange"]]), max(SCORES[row["VantageRange"]])
        assert lo <= row[ra.AVG_SCORE] <= hi, (row["VantageRange"],
                                               row[ra.AVG_SCORE], lo, hi)
    # and the grouping says what it collapsed
    assert any("collapsed by the grouping" in n and "AppScore" in n
               for n in log), [n for n in log if "collapse" in n]
    assert (df[ra.UNIT_RATE] > 0).all() and (df[ra.UNIT_RATE] < 1).all()
    assert (df[ra.BOARDS] > 0).all(), "boards must survive to MOB 12/24/36"

    print("\nactuals by cohort and year")
    for _i, r in df.iterrows():
        print(f"  {r['VantageRange']:<8} {r['AnnualFee']:<5} line {r['CreditLine']:<4}"
              f" {r[ra.YEAR]}  unit C/O {r[ra.UNIT_RATE]:>7.2%}"
              f"  $ C/O {r[ra.DOLLAR_RATE]:>7.2%}"
              f"  ROA {r[ra.ROA]:>8.2%}"
              f"  avg line ${r[ra.AVG_LINE]:>6,.0f}"
              f"  avg score {r[ra.AVG_SCORE]:>5.0f}")

    # ---- the same file written as monthly flows gives the same answers -----
    monthly = ra.weight_score(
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
    heavy = ra.weight_score(ra.resolve_columns(fixture(hazard=0.025),
                                               report=[]), report=[])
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
    one = b[(b.VantageRange == "<=600")].sort_values("MOB")
    assert one[ra.UNIT_DEN].nunique() == 1, "boards should not move with MOB"
    assert one[ra.UNIT_RATE].is_monotonic_increasing

    print("\nall assertions passed")


if __name__ == "__main__":
    main()
