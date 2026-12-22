"""make_demo_extract.py - FAKE DATA. Not Omni. Not anything.

Writes an omni_pnl.csv with the right column names and the right SHAPE so you
can run 09_omni_profitability.ipynb end to end before you have Snowflake access,
and so anyone reviewing the method can reproduce every number.

The shape is real even though the numbers are not:

    Organic Omni        first vintage 2026-03, still open    -> young
    Credit Karma Omni   2025-08 to 2026-07, STOPPED          -> has seasoning
    Organic (non-Omni)      } the two segments Omni was sold into,
    Credit Karma (non-Omni) } with full history, as benchmarks

Losses are put on a hump that peaks around month 11, and revenue ramps over the
first four months. That is what makes month-on-book 4 misleading in both
directions - the one-time booking cost is fully in, but most of the losses have
not arrived - and it is the whole reason the notebook reads across instead of
taking a MOB 4 P&L at face value.

DELETE THE CSV AND RE-EXPORT FROM SNOWFLAKE BEFORE YOU PRESENT ANYTHING.

    python3 make_demo_extract.py      ->  omni_pnl.csv
"""
import math
import random
import re
import pandas as pd

random.seed(7)

# The output columns of omni_pnl.sql, read straight out of the file so the demo
# can never drift from the query.
_sql = open("omni_pnl.sql").read()
_final = _sql[_sql.rindex("\nSELECT\n"):]
cols = re.findall(r"\bAS\s+([A-Za-z_][A-Za-z0-9_]*)\s*,", _final) + ["NetCashFlow"]
cols += [c for c in ("ProductGroup", "Retained", "VantageRange") if c not in cols]

ASOF = (2026, 12)                      # the extract runs to December 2026


def months(start, end):
    (y0, m0), (y1, m1) = start, end
    out = []
    while (y0, m0) <= (y1, m1):
        out.append(f"{y0:04d}-{m0:02d}")
        m0 += 1
        if m0 == 13:
            y0, m0 = y0 + 1, 1
    return out


def max_mob(vintage):
    y, m = int(vintage[:4]), int(vintage[5:])
    return (ASOF[0] - y) * 12 + (ASOF[1] - m)


# product -> (vintages, revenue $/acct/month, lifetime provision $/acct,
#             cost of funds $/acct/month, servicing $/acct/month, share retained)
PRODUCTS = {
    "Organic Omni":            (months((2026, 3),  (2026, 11)), 4.15, 44.0, 0.60, 0.52, 0.18),
    "Credit Karma Omni":       (months((2025, 8),  (2026,  7)), 3.70, 52.0, 0.63, 0.56, 0.21),
    "Organic (non-Omni)":      (months((2023, 1),  (2026, 11)), 4.55, 40.0, 0.57, 0.50, 0.38),
    "Credit Karma (non-Omni)": (months((2023, 1),  (2026, 11)), 4.45, 42.0, 0.56, 0.51, 0.40),
}
BANDS = [("<=600", 0.45, 1.30), ("601-639", 0.35, 1.00), ("640+", 0.20, 0.68)]
LINES = [(300, 0.50), (500, 0.30), (750, 0.20)]
BOARDS_PER_VINTAGE = {"Organic Omni": 210, "Credit Karma Omni": 260,
                      "Organic (non-Omni)": 900, "Credit Karma (non-Omni)": 1100}

# Losses arrive on a hump peaking near month 11, so only a small part of the
# lifetime loss has landed by month 4.
_HUMP = {m: math.exp(-((m - 11) ** 2) / (2 * 6.0 ** 2)) for m in range(1, 45)}
_HUMP_TOTAL = sum(_HUMP.values())


def loss_share(mob):
    return _HUMP[mob] / _HUMP_TOTAL


def revenue_ramp(mob):
    return min(mob / 4.0, 1.0)


rows = []
for group, (vintages, rev_run, prov_life, cof_run, svc_run, share_ret) in PRODUCTS.items():
    for retained, w_ret in [("Retained", share_ret), ("Non-Retained", 1 - share_ret)]:
        # retained accounts earn more and lose less
        rev = rev_run * (1.22 if retained == "Retained" else 1.0)
        prov = prov_life * (0.80 if retained == "Retained" else 1.0)
        for vintage in vintages:
            mm = max_mob(vintage)
            if mm < 1:
                continue
            for band, w_band, loss_mult in BANDS:
                for line, w_line in LINES:
                    n = round(BOARDS_PER_VINTAGE[group] * w_ret * w_band * w_line)
                    if n < 1:
                        continue
                    for mob in range(1, min(mm, 44) + 1):
                        j = lambda: 1 + random.uniform(-0.03, 0.03)
                        r = {c: 0.0 for c in cols}
                        r.update(
                            ProductGroup=group, Retained=retained, Vintage=vintage,
                            VintageDate=vintage + "-28", Branding="Omni Card",
                            Acquisitions="PQ", Association="Visa",
                            AcqSource="Organic" if "Organic" in group else "Credit Karma",
                            Subchannel="Digital", AnnualFeeGroup="75/Annual", Fee="75",
                            OriginalCreditLine=line, VantageRange=band,
                            MonthsOnBooks=mob,
                        )
                        ls = loss_share(mob)
                        r["NewAccounts"]        = n if mob == 1 else 0
                        r["GrossRevenue"]       = rev * n * revenue_ramp(mob) * j() \
                                                  * (1 + (line - 300) / 2200)
                        r["ProvisionExpense"]   = prov * n * ls * loss_mult * j()
                        r["CostofFundsExpense"] = cof_run * n * revenue_ramp(mob) * j() \
                                                  * (line / 300) ** 0.5
                        r["CustomerServiceExpense"]          = svc_run * 0.45 * n * j()
                        r["CollectionsExpensePreCalland530"]  = svc_run * 2.4 * n * ls * loss_mult * j()
                        r["CollectionsExpense60Plus"]         = svc_run * 1.8 * n * ls * loss_mult * j()
                        r["SystemsExpense"]                   = svc_run * 0.12 * n * j()
                        r["CreditProtectionExpense"]          = svc_run * 0.04 * n * j()
                        r["OtherOverheadExpense"]             = svc_run * 0.04 * n * j()
                        r["OneTimeBookingExpense"]            = 18.0 * n if mob == 1 else 0.0
                        r["RecoveryExpense"]                  = prov * 0.05 * n * ls * loss_mult * j()
                        r["FraudGrossAmount88"]               = 0.05 * n * j() if mob <= 6 else 0.0
                        r["FraudNetAmount52"]                 = 0.03 * n * j() if mob <= 6 else 0.0
                        r["ChargeOffPrincipalAmount"] = prov * 0.80 * n * ls * loss_mult * j()
                        r["RecoveriesAmount"]         = prov * 0.10 * n * ls * loss_mult * j()
                        r["NetCashFlow"] = (r["GrossRevenue"] - r["ChargeOffPrincipalAmount"]
                                            - r["CostofFundsExpense"]
                                            - r["CustomerServiceExpense"])
                        # balances
                        r["EndingReceivable"]       = line * 0.42 * n * revenue_ramp(mob) * j()
                        r["PrincipalReceivable"]    = r["EndingReceivable"] * 0.95
                        r["ActiveCreditLine"]       = line * n * j()
                        r["ActiveAccountIndicator"] = round(n * max(0.95 - 0.012 * mob, 0.45))
                        r["RequiredReserves"]       = r["EndingReceivable"] * 0.09
                        rows.append(r)

df = pd.DataFrame(rows)[cols]
df.to_csv("omni_pnl.csv", index=False)

print(f"{len(df):,} rows, {len(df.columns)} columns -> omni_pnl.csv\n")
summary = df.groupby("ProductGroup").agg(
    first_vintage=("Vintage", "min"), last_vintage=("Vintage", "max"),
    deepest_mob=("MonthsOnBooks", "max"))
summary["booked"] = df[df.MonthsOnBooks == 1].groupby("ProductGroup").NewAccounts.sum()
print(summary.to_string())
