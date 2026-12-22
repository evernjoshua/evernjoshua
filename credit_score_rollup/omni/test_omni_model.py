"""Tests for omni_model, on made-up numbers small enough to check by hand.

Run:  python3 test_omni_model.py
"""
import pandas as pd
import omni_model as om


def fake_extract():
    """Two cohorts x three months on book, with numbers chosen so the answers
    are obvious: 100 accounts, revenue $10/account/month, and one balance that
    changes every month so that adding it up would give a different (wrong)
    answer from taking it as at MOB 3."""
    rows = []
    for group, retained, rev in [("Omni", "Non-Retained", 10.0), ("Omni", "Retained", 30.0)]:
        for mob in (1, 2, 3):
            rows.append(dict(
                ProductGroup=group, Retained=retained, Vintage="2024-01",
                VintageDate="2024-01-31", Branding="CK Omni", Acquisitions="PQ",
                Association="Visa", AcqSource="Credit Karma", Subchannel="Digital",
                AnnualFeeGroup="75/Annual", Fee="75", OriginalCreditLine=300,
                VantageRange="601-639", MonthsOnBooks=mob,
                NewAccounts=100 if mob == 1 else 0,
                GrossRevenue=rev * 100,
                ProvisionExpense=4.0 * 100,
                CustomerServiceExpense=1.0 * 100,
                CollectionsExpensePreCalland530=0.0,
                CollectionsExpense60Plus=0.0,
                SystemsExpense=0.0,
                CreditProtectionExpense=0.0,
                OtherOverheadExpense=0.0,
                CostofFundsExpense=2.0 * 100,
                OneTimeBookingExpense=5.0 * 100 if mob == 1 else 0.0,
                RecoveryExpense=0.0,
                FraudGrossAmount88=0.0,
                FraudNetAmount52=0.0,
                EndingReceivable=1000.0 * mob,          # a BALANCE
                ChargeOffPrincipalAmount=0.0,
                RecoveriesAmount=0.0,
                NetCashFlow=0.0,
            ))
    return pd.DataFrame(rows)


def test_cumulative_adds_flows_and_takes_balances_as_at():
    cum = om.cumulative(fake_extract(), mob=3, by=["ProductGroup", "Retained"])
    row = cum[cum.Retained == "Non-Retained"].iloc[0]
    # revenue happens every month: 3 x $1,000
    assert row.GrossRevenue == 3000.0, row.GrossRevenue
    # the balance is taken AS AT MOB 3, not 1000+2000+3000
    assert row.EndingReceivable == 3000.0, row.EndingReceivable
    # booked accounts come from MOB 1 only
    assert row.BookedAccounts == 100, row.BookedAccounts
    # average receivable over MOB 1..3 = (1000+2000+3000)/3
    assert row.AvgReceivable == 2000.0, row.AvgReceivable
    print("ok  cumulative: flows added, balances as at, boards from MOB 1")


def test_pnl_arithmetic_by_hand():
    cum = om.cumulative(fake_extract(), mob=3, by=["ProductGroup", "Retained"])
    row = cum[cum.Retained == "Non-Retained"].iloc[0]
    p = om.pnl(row)
    #   revenue        3 x 10            =  30
    #   provision      3 x  4            =  12
    #   cust service   3 x  1            =   3
    #   cost of funds  3 x  2            =   6
    #   booking        1 x  5            =   5
    #   -> 30 - 12 - 3 - 6 - 5           =   4
    assert abs(om.pti(p) - 4.0) < 1e-9, om.pti(p)
    # and ROA = (4 / 20 avg receivable per account) / 3 months * 12
    assert abs(om.roa_annualised(p) - 0.8) < 1e-9, om.roa_annualised(p)
    print(f"ok  pnl: pre-tax income ${om.pti(p):.2f} an account, by hand")


def test_breakeven_round_trip():
    """The real test: take the change break-even asks for, apply it, and the
    bottom line must land on exactly zero."""
    cum = om.cumulative(fake_extract(), mob=3, by=["ProductGroup", "Retained"])
    row = cum[cum.Retained == "Non-Retained"].iloc[0].copy()
    row["GrossRevenue"] = 2000.0                       # force a loss: $20/acct rev
    p = om.pnl(row)
    assert om.pti(p) < 0, "expected a loss to test break-even against"
    be = om.breakeven(p)
    checked = 0
    for _, r in be.iterrows():
        if r.Feasible.startswith("not on its own"):
            continue
        lines = p.copy()
        lines.attrs = dict(p.attrs)
        lines.loc[lines.Line == r.Line, "PerAccount"] = r.Needed
        rev = lines.loc[lines.Kind == "revenue", "PerAccount"].sum()
        exp = lines.loc[lines.Kind == "expense", "PerAccount"].sum()
        assert abs((rev - exp) - 0.0) < 1e-9, (r.Line, rev - exp)
        checked += 1
    assert checked >= 2, checked
    print(f"ok  breakeven: {checked} lines each land pre-tax income on zero")


def test_breakeven_flags_lines_too_small_to_matter():
    cum = om.cumulative(fake_extract(), mob=3, by=["ProductGroup", "Retained"])
    row = cum[cum.Retained == "Non-Retained"].iloc[0].copy()
    row["GrossRevenue"] = 500.0                        # a $20.50/account loss
    be = om.breakeven(om.pnl(row))
    cs = be[be.Line == "(Customer Service)"].iloc[0]
    # customer service is $3 an account; it cannot close a $20.50 gap alone
    assert cs.Feasible.startswith("not on its own"), cs.Feasible
    rev = be[be.Line == "Total Gross Revenues"].iloc[0]
    assert rev.Feasible == "yes" and rev.Change > 0
    print("ok  breakeven: a line smaller than the gap is called out as such")


def test_apply_levers_matches_by_name():
    cum = om.cumulative(fake_extract(), mob=3, by=["ProductGroup", "Retained"])
    row = cum[cum.Retained == "Non-Retained"].iloc[0]
    p = om.pnl(row)
    base = om.pti(p)
    # cost of funds is $6 an account; halving it adds $3
    assert abs(om.apply_levers(p, {"Cost of Funds": -0.50}) - (base + 3.0)) < 1e-9
    # 10% more revenue on $30 adds $3
    assert abs(om.apply_levers(p, {"Total Gross Revenues": 0.10}) - (base + 3.0)) < 1e-9
    # and the two together add $6
    assert abs(om.apply_levers(p, {"Cost of Funds": -0.50,
                                   "Total Gross Revenues": 0.10}) - (base + 6.0)) < 1e-9
    print("ok  apply_levers: named lines move, and combine additively")


def test_grid_and_smallest_wins():
    cum = om.cumulative(fake_extract(), mob=3, by=["ProductGroup", "Retained"])
    row = cum[cum.Retained == "Non-Retained"].iloc[0].copy()
    # revenue $24/acct against $26 of expense = a $2.00 loss an account
    row["GrossRevenue"] = 2400.0
    p = om.pnl(row)
    g = om.grid(p, {"Cost of Funds": [0, -0.25, -0.50],
                    "Provision": [0, -0.25]})
    assert len(g) == 6, len(g)
    # doing nothing must reproduce the base loss
    none = g[(g["Cost of Funds"] == "+0%") & (g["Provision"] == "+0%")].iloc[0]
    assert abs(none["PTI per account"] - om.pti(p)) < 1e-9
    # cutting cost of funds 50% is +$3 on a -$2 loss, so it clears on its own
    best = om.smallest_wins(g, n=1).iloc[0]
    assert best.ClearsZero and best["Levers moved"] == 1, best.to_dict()
    print(f"ok  grid: {len(g)} combinations, smallest win moves "
          f"{best['Levers moved']} lever")


def test_mix_reweights_actual_economics():
    cum = om.cumulative(fake_extract(), mob=3, by=["ProductGroup", "Retained"])
    tab = om.by_attribute(cum, "Retained")
    ret = tab.set_index("Retained").PTIPerAccount
    # retained earns $30/month revenue vs $10, so $60 more over three months
    assert abs((ret["Retained"] - ret["Non-Retained"]) - 60.0) < 1e-9
    # 50/50 today, so the blend is the midpoint
    assert abs(om.mix(tab, "Retained", {"Retained": 1, "Non-Retained": 1})
               - (ret.mean())) < 1e-9
    # all retained = the retained number itself
    assert abs(om.mix(tab, "Retained", {"Retained": 1.0}) - ret["Retained"]) < 1e-9
    print("ok  mix: 'all retained' returns what retained accounts actually did")


def test_mix_refuses_a_group_with_no_actuals():
    cum = om.cumulative(fake_extract(), mob=3, by=["ProductGroup", "Retained"])
    tab = om.by_attribute(cum, "Retained")
    try:
        om.mix(tab, "Retained", {"Imaginary": 1.0})
    except KeyError as e:
        assert "Imaginary" in str(e)
        print("ok  mix: refuses to re-weight onto a group that booked nothing")
    else:
        raise AssertionError("expected a KeyError")


def test_tornado_ranks_the_biggest_line_first():
    cum = om.cumulative(fake_extract(), mob=3, by=["ProductGroup", "Retained"])
    p = om.pnl(cum[cum.Retained == "Non-Retained"].iloc[0])
    t = om.tornado(p, pct=0.10)
    assert t.iloc[0].Line == "Total Gross Revenues", t.iloc[0].Line
    assert t.iloc[1].Line == "(Provision for Loan Loss)", t.iloc[1].Line
    print("ok  tornado: ranked by swing, biggest line first")




def test_average_receivable_is_averaged_over_months_not_rows():
    """The bug this guards: with several rows per cohort-month (one per vintage,
    band and credit line, which is how the real extract arrives) averaging the
    ROWS gives the mean balance of a row, not the balance of the cohort. It
    reads many times too small and ROA comes out in the hundreds of per cent."""
    rows = []
    for slice_no in range(4):                      # four slices in one cohort
        for mob in (1, 2):
            rows.append(dict(
                ProductGroup="Omni", Retained="Non-Retained", Vintage="2024-01",
                VintageDate="2024-01-31", Branding="x", Acquisitions="x",
                Association="x", AcqSource="x", Subchannel="Digital",
                AnnualFeeGroup="75/Annual", Fee="75",
                OriginalCreditLine=300 + slice_no, VantageRange="601-639",
                MonthsOnBooks=mob,
                NewAccounts=25 if mob == 1 else 0,
                GrossRevenue=1000.0, ProvisionExpense=0.0,
                CustomerServiceExpense=0.0, CollectionsExpensePreCalland530=0.0,
                CollectionsExpense60Plus=0.0, SystemsExpense=0.0,
                CreditProtectionExpense=0.0, OtherOverheadExpense=0.0,
                CostofFundsExpense=0.0, OneTimeBookingExpense=0.0,
                RecoveryExpense=0.0, FraudGrossAmount88=0.0, FraudNetAmount52=0.0,
                EndingReceivable=100.0 * mob,      # each slice holds 100 then 200
            ))
    cum = om.cumulative(pd.DataFrame(rows), mob=2, by=["ProductGroup"])
    row = cum.iloc[0]
    # 4 slices x $100 = $400 in month 1, 4 x $200 = $800 in month 2.
    # Averaged over the two months that is $600 - NOT the $150 you get by
    # averaging the eight rows.
    assert row.AvgReceivable == 600.0, row.AvgReceivable
    assert row.BookedAccounts == 100, row.BookedAccounts        # 4 slices x 25
    p = om.pnl(row)
    # revenue 8 x 1000 / 100 accounts = $80; receivable $600/100 = $6 an account
    assert abs(om.pti(p) - 80.0) < 1e-9, om.pti(p)
    assert abs(om.roa_annualised(p) - (80.0 / 6.0 / 2 * 12)) < 1e-9
    print("ok  cumulative: average receivable is per month, not per row")


def two_products():
    """Organic Omni from 2026-03 (young), Credit Karma Omni 2025-08..2026-07
    (older, and stopped) - the real shape of the problem."""
    rows = []
    plan = [("Organic Omni",      ["2026-%02d" % m for m in range(3, 10)]),
            ("Credit Karma Omni", ["2025-%02d" % m for m in range(8, 13)] +
                                  ["2026-%02d" % m for m in range(1, 8)])]
    asof = (2026, 12)
    for group, vintages in plan:
        for v in vintages:
            y, m = int(v[:4]), int(v[5:])
            maxmob = (asof[0] - y) * 12 + (asof[1] - m)
            for mob in range(1, maxmob + 1):
                rows.append(dict(
                    ProductGroup=group, Retained="Non-Retained", Vintage=v,
                    VintageDate=v + "-28", Branding="Omni", Acquisitions="PQ",
                    Association="Visa",
                    AcqSource="Organic" if "Organic" in group else "Credit Karma",
                    Subchannel="Digital", AnnualFeeGroup="75/Annual", Fee="75",
                    OriginalCreditLine=300, VantageRange="601-639",
                    MonthsOnBooks=mob,
                    NewAccounts=100 if mob == 1 else 0,
                    GrossRevenue=4.0 * 100,
                    ProvisionExpense=2.0 * 100,
                    CustomerServiceExpense=0.5 * 100,
                    CollectionsExpensePreCalland530=0.0,
                    CollectionsExpense60Plus=0.0, SystemsExpense=0.0,
                    CreditProtectionExpense=0.0, OtherOverheadExpense=0.0,
                    CostofFundsExpense=0.6 * 100,
                    OneTimeBookingExpense=18.0 * 100 if mob == 1 else 0.0,
                    RecoveryExpense=0.0, FraudGrossAmount88=0.0,
                    FraudNetAmount52=0.0, EndingReceivable=120.0 * 100,
                    ChargeOffPrincipalAmount=0.0, RecoveriesAmount=0.0,
                    NetCashFlow=0.0,
                ))
    return pd.DataFrame(rows)


def test_mob_cover_shows_what_cannot_be_asked():
    cover = om.mob_cover(two_products()).set_index("ProductGroup")
    org = cover.loc["Organic Omni"]
    ck  = cover.loc["Credit Karma Omni"]
    # Organic opened 2026-03, so by 2026-12 its oldest cohort is 9 months on
    # book. MOB 4 is reachable, MOB 12 and 24 are not - at all.
    assert org.DeepestMOB == 9, org.DeepestMOB
    assert org.MOB4 > 0 and org.MOB12 == 0 and org.MOB24 == 0, org.to_dict()
    assert org.FirstVintage == "2026-03" and org.LastVintage == "2026-09"
    # Credit Karma Omni opened 2025-08 and stopped 2026-07, so it reaches 16
    assert ck.DeepestMOB == 16, ck.DeepestMOB
    assert ck.MOB12 > 0 and ck.MOB24 == 0, ck.to_dict()
    print("ok  mob_cover: Organic cannot reach MOB 12, Credit Karma Omni can")


def test_deepest_mob_respects_the_share_floor():
    df = two_products()
    # every Organic vintage reaches MOB 3, only the oldest reaches 9
    assert om.deepest_mob(df, "Organic Omni", min_share=1.0) == 3
    assert om.deepest_mob(df, "Organic Omni", min_share=0.01) == 9
    # vintages 2026-03..09 reach MOB 9,8,7,6,5,4,3 - so 4 of the 7 reach MOB 6
    assert om.deepest_mob(df, "Organic Omni", min_share=0.5) == 6
    print("ok  deepest_mob: trades depth against how much of the book is left")


def test_projecting_a_product_onto_its_own_development_returns_itself():
    """The invariant that proves the arithmetic: take Credit Karma Omni's own
    MOB 4 P&L, carry it forward on its own MOB 4 -> MOB 16 development, and it
    must land exactly on its own MOB 16 P&L. Both methods, to the cent."""
    df = two_products()
    ck = df[df.ProductGroup == "Credit Karma Omni"]
    seasoned = ck.groupby("Vintage").MonthsOnBooks.max()
    ck16 = ck[ck.Vintage.isin(seasoned[seasoned >= 16].index)]

    early  = om.pnl(om.cumulative(ck16, 4,  ["ProductGroup"]).iloc[0])
    mature = om.pnl(om.cumulative(ck16, 16, ["ProductGroup"]).iloc[0])
    dev = om.development(early, mature)
    assert dev.attrs["from_mob"] == 4 and dev.attrs["to_mob"] == 16

    for how in ("ratio", "delta"):
        back = om.project(early, dev, how=how)
        assert abs(om.pti(back) - om.pti(mature)) < 1e-9, (how, om.pti(back))
        for a, b in zip(back.PerAccount, mature.PerAccount):
            assert abs(a - b) < 1e-9, (how, a, b)
    print("ok  project: a product carried forward on its own curve lands on itself")


def test_projection_moves_the_young_product_the_right_way():
    df = two_products()
    ck = df[df.ProductGroup == "Credit Karma Omni"]
    seasoned = ck.groupby("Vintage").MonthsOnBooks.max()
    ck16 = ck[ck.Vintage.isin(seasoned[seasoned >= 16].index)]
    dev = om.development(
        om.pnl(om.cumulative(ck16, 4,  ["ProductGroup"]).iloc[0]),
        om.pnl(om.cumulative(ck16, 16, ["ProductGroup"]).iloc[0]))

    org = df[df.ProductGroup == "Organic Omni"]
    org4 = om.pnl(om.cumulative(org, 4, ["ProductGroup"]).iloc[0])
    # At MOB 4 the $18 booking cost is fully in against only 4 months of margin,
    # so the young product shows a loss...
    assert om.pti(org4) < 0, om.pti(org4)
    # ...and twelve more months of margin at $0.90/month must turn it positive.
    for how in ("ratio", "delta"):
        fwd = om.project(org4, dev, how=how)
        assert fwd.attrs["mob"] == 16
        assert om.pti(fwd) > om.pti(org4), (how, om.pti(fwd))
    print("ok  project: carries the young product forward, booking cost and all")


def test_project_rejects_an_unknown_method():
    df = two_products()
    ck = df[df.ProductGroup == "Credit Karma Omni"]
    e = om.pnl(om.cumulative(ck, 4, ["ProductGroup"]).iloc[0])
    try:
        om.project(e, om.development(e, e), how="guess")
    except ValueError as err:
        assert "ratio" in str(err)
        print("ok  project: refuses a method it does not have")
    else:
        raise AssertionError("expected a ValueError")


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
    print("\nall tests passed")
