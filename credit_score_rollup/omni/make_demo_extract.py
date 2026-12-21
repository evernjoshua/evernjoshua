"""make_demo_extract.py - FAKE DATA. Not Omni. Not anything.

Writes an omni_pnl.csv with the right column names and the right shape so you
can run 09_omni_profitability.ipynb end to end before you have Snowflake access,
and so anyone reviewing the method can reproduce every number.

The numbers are invented and chosen to give the analysis something to find:
Omni loses money, Credit Karma does not, and retained accounts do better than
non-retained. DELETE THE CSV AND RE-EXPORT FROM SNOWFLAKE BEFORE YOU PRESENT
ANYTHING.

    python3 make_demo_extract.py      ->  omni_pnl.csv
"""
import random, pandas as pd
random.seed(7)

# The output columns of omni_pnl.sql, read straight out of the file so the
# demo can never drift from the query.
import re
_sql = open("omni_pnl.sql").read()
_final = _sql[_sql.rindex("\nSELECT\n"):]
cols = re.findall(r"\bAS\s+([A-Za-z_][A-Za-z0-9_]*)\s*,", _final) + ["NetCashFlow"]
cols += [c for c in ("ProductGroup", "Retained", "VantageRange") if c not in cols]
DIMS = {"ProductGroup","Retained","Vintage","VintageDate","Branding","Acquisitions",
        "Association","AcqSource","Subchannel","AnnualFeeGroup","Fee",
        "OriginalCreditLine","VantageRange","MonthsOnBooks"}

VINTAGES = [("2023-%02d" % m, 40 - m) for m in range(1, 13)] + \
           [("2024-%02d" % m, 28 - m) for m in range(1, 13)] + \
           [("2025-%02d" % m, 16 - m) for m in range(1, 7)]

# per-account monthly economics: (revenue, provision, cost of funds, servicing)
PROFILE = {
    ("Omni", "Non-Retained"):                    (3.10, 1.95, 0.62, 0.55),
    ("Omni", "Retained"):                        (4.60, 1.55, 0.58, 0.52),
    ("Credit Karma (non-Omni)", "Non-Retained"): (4.40, 1.60, 0.55, 0.50),
    ("Credit Karma (non-Omni)", "Retained"):     (5.20, 1.45, 0.54, 0.49),
    ("Other Digital", "Non-Retained"):           (4.10, 1.70, 0.57, 0.52),
    ("Other Digital", "Retained"):               (4.90, 1.50, 0.55, 0.50),
}
BOARDS = {"Omni": 1400, "Credit Karma (non-Omni)": 2600, "Other Digital": 4200}
BANDS  = [("<=600", 0.45, 1.25), ("601-639", 0.35, 1.00), ("640+", 0.20, 0.72)]
LINES  = [(300, 0.5), (500, 0.3), (750, 0.2)]

rows = []
for group in BOARDS:
    for retained in ("Non-Retained", "Retained"):
        share_ret = 0.22 if group == "Omni" else 0.40
        w_ret = share_ret if retained == "Retained" else 1 - share_ret
        rev, prov, cof, svc = PROFILE[(group, retained)]
        for vintage, maxmob in VINTAGES:
            if maxmob < 1:
                continue
            for band, w_band, loss_mult in BANDS:
                for line, w_line in LINES:
                    n = round(BOARDS[group] * w_ret * w_band * w_line / len(VINTAGES))
                    if n < 1:
                        continue
                    for mob in range(1, min(maxmob, 44) + 1):
                        season = 1.0 if mob > 3 else 0.55          # ramps up
                        r = {c: 0.0 for c in cols}
                        r.update(ProductGroup=group, Retained=retained,
                                 Vintage=vintage, VintageDate=vintage + "-28",
                                 Branding="CK Omni" if group == "Omni" else group,
                                 Acquisitions="PQ", Association="Visa",
                                 AcqSource="Credit Karma" if "Karma" in group or group == "Omni" else "Other",
                                 Subchannel="Digital", AnnualFeeGroup="75/Annual",
                                 Fee="75", OriginalCreditLine=line, VantageRange=band,
                                 MonthsOnBooks=mob)
                        j = lambda: 1 + random.uniform(-0.04, 0.04)
                        r["NewAccounts"]        = n if mob == 1 else 0
                        r["GrossRevenue"]       = rev * n * season * j() * (1 + (line - 300) / 2000)
                        r["ProvisionExpense"]   = prov * n * season * loss_mult * j()
                        r["CostofFundsExpense"] = cof * n * season * j() * (line / 300) ** 0.5
                        r["CustomerServiceExpense"]          = svc * 0.45 * n * j()
                        r["CollectionsExpensePreCalland530"]  = svc * 0.20 * n * loss_mult * j()
                        r["CollectionsExpense60Plus"]         = svc * 0.15 * n * loss_mult * j()
                        r["SystemsExpense"]                   = svc * 0.12 * n * j()
                        r["CreditProtectionExpense"]          = svc * 0.04 * n * j()
                        r["OtherOverheadExpense"]             = svc * 0.04 * n * j()
                        r["OneTimeBookingExpense"]            = 18.0 * n if mob == 1 else 0.0
                        r["RecoveryExpense"]                  = 0.06 * n * loss_mult * j()
                        r["FraudGrossAmount88"]               = 0.05 * n * j() if mob <= 6 else 0.0
                        r["FraudNetAmount52"]                 = 0.03 * n * j() if mob <= 6 else 0.0
                        r["ChargeOffPrincipalAmount"] = prov * 0.82 * n * season * loss_mult * j()
                        r["RecoveriesAmount"]         = prov * 0.11 * n * season * loss_mult * j()
                        r["NetCashFlow"]              = (rev - prov * 0.82 - cof - svc) * n * season
                        # balances
                        r["EndingReceivable"]        = line * 0.42 * n * min(mob / 6, 1) * j()
                        r["PrincipalReceivable"]     = r["EndingReceivable"] * 0.95
                        r["ActiveCreditLine"]        = line * n * j()
                        r["ActiveAccountIndicator"]  = round(n * max(0.95 - 0.012 * mob, 0.45))
                        r["RequiredReserves"]        = r["EndingReceivable"] * 0.09
                        rows.append(r)

df = pd.DataFrame(rows)[cols]
df.to_csv("omni_pnl.csv", index=False)
print(f"{len(df):,} rows, {len(df.columns)} columns -> omni_pnl.csv")
print(df.groupby("ProductGroup").MonthsOnBooks.max().to_string())
