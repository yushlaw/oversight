"""Column profiles for the sample estate: completeness, cardinality, range, statistics and sample values.

There are no real tables behind the catalogue, so a profile is made up from what a
column's name and type say it holds — the way the rest of the estate is. Every column
draws from its own random stream (seeded by its id), so profiles are the same on every
build and leave the seeder's own random sequence untouched.

Personal data is never sampled in the clear: a PII column keeps its counts and lengths,
but its samples are masked and it has no range.
"""
from __future__ import annotations

import json
import math
import random
import re
import statistics
from datetime import date, timedelta

DRAWS = 2000          # simulated values behind each numeric profile
_NUMERIC = {"NUMBER", "DECIMAL", "NUMERIC", "INT", "BIGINT"}
_TEMPORAL = {"DATE", "DATETIME", "TIMESTAMP", "TIMESTAMP_NTZ"}
_BOOLEAN = {"BOOLEAN", "BIT"}

# Values of categorical columns, matched on the column name; the first pattern found wins.
_CATEGORIES: list[tuple[str, list[str]]] = [
    (r"CCY_PAIR|CURRENCY_PAIR", ["EURUSD", "GBPUSD", "USDJPY", "USDCHF", "AUDUSD", "USDCAD", "EURGBP"]),
    (r"CCY|CURRENCY", ["USD", "EUR", "GBP", "JPY", "CHF", "SGD", "AUD", "CAD"]),
    (r"CNTRY|COUNTRY", ["GB", "US", "DE", "FR", "SG", "NL", "AE", "CH", "ES", "JP"]),
    (r"CUST_TYPE|CUSTOMER_TYPE", ["Individual", "Corporate"]),
    (r"DR_CR|DEBIT_CREDIT", ["D", "C"]),
    (r"ALERT_STATUS", ["Closed", "Open", "In Review", "Escalated"]),
    (r"APP_STATUS|APPLICATION_STATUS", ["Approved", "Declined", "In Review", "Submitted", "Withdrawn"]),
    (r"LOAN_STATUS", ["Current", "Closed", "Arrears", "Default"]),
    (r"PAYMENT_STATUS|^STATUS$", ["Settled", "Pending", "Rejected", "Returned"]),
    (r"STATUS", ["Active", "Dormant", "Closed"]),
    (r"CHANNEL", ["Mobile", "Online", "Branch", "ATM"]),
    (r"SEGMENT_CODE", ["RET", "AFF", "SME", "CORP", "PVB"]),
    (r"SEGMENT", ["Retail", "Affluent", "SME", "Corporate", "Private Banking"]),
    (r"PROD(UCT)?_FAMILY", ["Deposits", "Lending", "Cards", "Payments", "Treasury"]),
    (r"PROD(UCT)?_LINE", ["Current Accounts", "Savings", "Mortgages", "Personal Loans", "Credit Cards", "FX"]),
    (r"PROD(UCT)?_(NAME|NM)", ["Everyday Current Account", "Premier Savings", "Fixed-Rate Mortgage 5Y", "Flexible Personal Loan", "Platinum Credit Card"]),
    (r"PROD(UCT)?_(CD|CODE)", ["CA001", "SA010", "MG205", "PL110", "CC300", "FX020", "TD090"]),
    (r"BRANCH_(NAME|NM)", ["London City", "Manchester Central", "Singapore Raffles", "Frankfurt Main", "New York Midtown", "Leeds Park Row"]),
    (r"BRANCH", ["BR0101", "BR0114", "BR0207", "BR0312", "BR0420", "BR0533"]),
    (r"REGION", ["EMEA", "AMER", "APAC", "UK"]),
    (r"ENTITY", ["UKPLC", "EUAG", "SGPTE", "USINC"]),
    (r"BOOK", ["BANKING", "TRADING", "ALM"]),
    (r"COLL(ATERAL)?_TYPE", ["Residential Property", "Commercial Property", "Cash Deposit", "Securities", "Guarantee"]),
    (r"ID_DOC(UMENT)?_TYPE", ["Passport", "National ID", "Driving Licence", "Company Registration"]),
    (r"RISK_RATING", ["Low", "Medium", "High"]),
    (r"DELINQUENCY", ["Current", "1-30", "31-60", "61-90", "90+"]),
    (r"INSTRUMENT", ["FX Spot", "FX Forward", "Interest Rate Swap", "Government Bond", "Repo"]),
    (r"SCHEME", ["SEPA", "SWIFT", "FPS", "CHAPS", "ACH"]),
    (r"EVENT_TYPE", ["Open", "Click", "Conversion", "Unsubscribe"]),
    (r"TXN_TYPE|TRANSACTION_TYPE", ["Card Payment", "Transfer", "Deposit", "Withdrawal", "Fee", "Interest"]),
    (r"RATE_SOURCE", ["Reuters", "Bloomberg", "ECB"]),
    (r"SOURCE_DATASET", ["FACT_SALES", "TRANSACTION_FACT", "LOAN_ACCOUNT", "PAYMENT_ORDER"]),
    (r"SOURCE", ["CBS", "CRM", "LOS", "LMS", "TMS", "PAY"]),
    (r"SCENARIO", ["STRUCTURING", "RAPID_MOVE", "HIGH_RISK_GEO", "DORMANT_ACT", "CASH_INTENS"]),
    (r"TEMPLATE", ["C 01.00", "C 07.00", "F 01.01", "F 18.00"]),
    (r"ROW_CODE", ["0010", "0020", "0030", "0040", "0050", "0060"]),
    (r"^MCC$", ["5411", "5812", "4111", "5999", "7011", "5541"]),
    (r"COST_CENTRE", ["CC1001", "CC1040", "CC2210", "CC3305", "CC4120"]),
    (r"GL_ACCOUNT", ["100100", "120450", "200300", "310200", "400150", "520700"]),
    (r"IFRS9_STAGE|STRATUM", ["1", "2", "3"]),
]
_SINGLE_CHAR = {"Individual": "I", "Corporate": "C", "Active": "A", "Dormant": "D", "Closed": "C"}

# Numeric columns: (name pattern, median, spread, low, high). The first pattern found wins;
# amounts fall through to _amount().
_MEASURES: list[tuple[str, float, float, float, float]] = [
    (r"PROBABILITY|_PD$", 0.012, 1.3, 0.0003, 0.6),
    (r"LOSS_GIVEN", 0.42, 0.35, 0.05, 0.95),
    (r"APPROVAL_RATE", 0.68, 0.18, 0.2, 0.97),
    (r"NPL_RATIO", 0.021, 0.6, 0.001, 0.18),
    (r"LCR_RATIO", 1.38, 0.14, 1.0, 2.4),
    (r"LTV|LOAN_TO_VALUE", 0.62, 0.33, 0.05, 1.15),
    (r"INT(EREST)?_RATE", 0.054, 0.45, 0.0099, 0.249),
    (r"BID_RATE|ASK_RATE|MID_RATE|FX_RATE", 0.92, 0.75, 0.0061, 1.64),
    (r"CREDIT_SCORE", 692, 0.12, 300, 850),
    (r"SCORE", 38, 0.55, 0, 100),
    (r"DAYS_PAST_DUE", 4, 1.9, 0, 720),
    (r"DAYS", 9, 0.9, 0, 400),
    (r"LINE_NO", 4, 0.9, 1, 60),
    (r"COUNT|_12M$", 6, 1.2, 0, 4800),
]


def _base(data_type: str) -> tuple[str, int, int]:
    """'NUMBER(18,2)' -> ('NUMBER', 18, 2); 'VARCHAR2(60)' -> ('VARCHAR2', 60, 0)."""
    m = re.match(r"\s*([A-Z_0-9]+)\s*(?:\((\d+)(?:\s*,\s*(\d+))?\))?", data_type.upper())
    return m.group(1), int(m.group(2) or 0), int(m.group(3) or 0)


def _is_identifier(name: str) -> bool:
    return bool(re.search(r"(^|_)(ID|NO|REF|KEY|TOKEN|ACCT|ACCOUNT|ANALYST|BY)$|^(DEBTOR|CREDITOR)_ACC", name)) and "GL_ACCOUNT" not in name


def _shares(rng: random.Random, n: int) -> list[float]:
    """n shares that fall away from the first and sum to 1."""
    weights = sorted((rng.uniform(0.5, 1.0) / (i + 1) ** rng.uniform(0.6, 1.3) for i in range(n)), reverse=True)
    total = sum(weights)
    return [w / total for w in weights]


def _num(value: float, scale: int) -> str:
    return f"{value:,.{scale}f}"


def _mask(name: str, rng: random.Random, length: int) -> list[str]:
    """Masked look-alikes of a personal-data column's values."""
    digits = lambda n: "".join(rng.choice("0123456789") for _ in range(n))  # noqa: E731
    initial = lambda: rng.choice("ABCDEFGHJKLMNPRST")  # noqa: E731
    out = []
    for _ in range(4):
        if "EMAIL" in name:
            out.append(f"{initial().lower()}•••••@•••••.{rng.choice(['com', 'co.uk', 'de', 'sg'])}")
        elif "MOBILE" in name or "PHONE" in name:
            out.append(f"+{rng.choice(['44', '1', '49', '65'])} •••• •••{digits(3)}")
        elif "BIRTH" in name:
            out.append(f"{rng.randint(1940, 2005)}-••-••")
        elif "FULL_NAME" in name:
            out.append(f"{initial()}•••• {initial()}••••••")
        elif re.search(r"(^|_)(NM|NAME)$", name):
            out.append(f"{initial()}•••••")
        else:
            out.append("•" * max(4, min(length or 10, 12) - 4) + digits(4))
    return out


def _identifier(name: str, rng: random.Random, base: str, length: int) -> list[str]:
    hexa = lambda n: "".join(rng.choice("0123456789abcdef") for _ in range(n))  # noqa: E731
    digits = lambda n: "".join(rng.choice("0123456789") for _ in range(n))  # noqa: E731
    out = []
    for _ in range(4):
        if base == "UUID" or length == 36:
            out.append(f"{hexa(8)}-{hexa(4)}-4{hexa(3)}-{rng.choice('89ab')}{hexa(3)}-{hexa(12)}")
        elif length == 34:                                   # an IBAN
            out.append(f"{rng.choice(['GB', 'DE', 'FR', 'NL'])}{digits(2)}{rng.choice(['NWBK', 'DEUT', 'BNPA', 'INGB'])}{digits(14)}")
        elif re.search(r"ANALYST|_BY$|EMPLOYEE|MANAGER", name):
            out.append(f"E{digits(5)}")
        elif "TOKEN" in name:
            out.append(f"tok_{hexa(min(length or 20, 32) - 4)}")
        else:
            prefix = re.sub(r"[^A-Z]", "", name.split("_")[0])[:3]
            room = max(4, min(length or 12, 14) - len(prefix) - 1)
            out.append(f"{prefix}-{digits(min(room, 9))}")
    return out


def _amount(name: str, precision: int) -> tuple[float, float, float, float]:
    """(median, spread, low, high) for a money column, by how large its type says it can get."""
    signed = bool(re.search(r"BAL|NET_|GL_", name))
    if precision >= 22:                                      # aggregates and positions
        return 2_400_000, 1.7, (-48_000_000 if signed else 0), 980_000_000
    if precision >= 20:
        return 18_500, 1.9, (-250_000 if signed else 0), 45_000_000
    return 1_850, 1.6, (-12_000 if signed else 0.01), 4_900_000


def profile(col: dict, rows: int, today: date) -> dict:
    """The profile row of one column. `col` is a row of the columns table; `rows` the table's row count."""
    rng = random.Random(col["column_id"])
    name, pii, pk = col["name"], bool(col["is_pii"]), bool(col["is_primary_key"])
    base, length, scale = _base(col["data_type"])
    nulls = 0 if pk or not col["is_nullable"] else int(rows * rng.choice([0.004, 0.02, 0.07, 0.18, 0.34]) * rng.uniform(0.7, 1.3))
    filled = rows - nulls
    out = {"column_id": col["column_id"], "kind": "text", "row_count": rows, "null_count": nulls, "distinct_count": filled,
           "min_value": None, "max_value": None, "mean": None, "median": None, "std_dev": None, "min_length": None, "max_length": None,
           "avg_length": None, "top_values": None, "sample_values": "[]", "is_masked": int(pii)}

    category = next((values for pattern, values in _CATEGORIES if re.search(pattern, name)), None)
    is_flag = base in _BOOLEAN or bool(re.search(r"_(FLG|FLAG)$", name))

    if is_flag:
        yes = rng.choice([0.004, 0.02, 0.08, 0.31, 0.64, 0.93]) * rng.uniform(0.8, 1.05)
        labels = ("Y", "N") if base == "CHAR" else ("true", "false")
        tops = sorted([(labels[0], min(yes, 0.99)), (labels[1], 1 - min(yes, 0.99))], key=lambda t: -t[1])
        out.update(kind="boolean", distinct_count=2, top_values=json.dumps(tops), sample_values=json.dumps([t[0] for t in tops]))

    elif base in _TEMPORAL or "BIRTH" in name:
        if "BIRTH" in name:
            lo, hi = date(1938, 1, 1), today - timedelta(days=18 * 365)
        elif re.search(r"MATURITY|NEXT_", name):
            lo, hi = today - timedelta(days=rng.randint(60, 400)), today + timedelta(days=rng.randint(1500, 9000))
        elif re.search(r"OPEN|ONBOARD|LAUNCH", name):
            lo, hi = date(rng.randint(1996, 2006), rng.randint(1, 12), rng.randint(1, 28)), today - timedelta(days=1)
        elif re.search(r"_TS$|EXTRACT|LOAD|CREATED", name):
            lo, hi = today - timedelta(days=rng.randint(380, 1100)), today
        else:
            lo, hi = today - timedelta(days=rng.randint(700, 3200)), today - timedelta(days=rng.randint(0, 2))
        if "MONTH" in name:
            lo, hi = lo.replace(day=1), hi.replace(day=1)
        days = (hi - lo).days
        stamp = base != "DATE" and "BIRTH" not in name
        clock = lambda: f" {rng.randint(0, 23):02d}:{rng.randint(0, 59):02d}:{rng.randint(0, 59):02d}" if stamp else ""  # noqa: E731
        samples = sorted((lo + timedelta(days=rng.randint(0, days))).isoformat() + clock() for _ in range(4))
        distinct = min(filled, days // 30 + 1 if "MONTH" in name else (filled if stamp else days + 1))
        out.update(kind="date", distinct_count=distinct, min_value=lo.isoformat() + (" 00:00:04" if stamp else ""),
                   max_value=hi.isoformat() + (" 23:59:51" if stamp else ""))
        if pii:
            out.update(min_value=None, max_value=None, sample_values=json.dumps(_mask(name, rng, length)))
        else:
            out["sample_values"] = json.dumps(samples)

    elif category is not None and not pii:
        values = [_SINGLE_CHAR.get(v, v[:1]) for v in category] if base == "CHAR" and length == 1 else list(category)
        if length and any(len(v) > length for v in values):          # a code column: abbreviate to what fits
            values = [re.sub(r"[^A-Z0-9]", "", v.upper())[:length] for v in values]
        values = list(dict.fromkeys(values))
        tops = list(zip(values, _shares(rng, len(values))))
        lens = [len(v) for v in values]
        out.update(kind="category", distinct_count=len(values), top_values=json.dumps(tops[:6]), sample_values=json.dumps(values[:4]),
                   min_value=min(values), max_value=max(values), min_length=min(lens), max_length=max(lens),
                   avg_length=round(sum(len(v) * s for v, s in tops), 1))

    elif base in _NUMERIC and (pk or _is_identifier(name)):
        low = 10 ** max(min(length, 12) - 2, 4) + rng.randint(1, 9000)
        high = low + int(rows * (1.0 if pk else rng.uniform(0.2, 0.7)) * rng.uniform(1.02, 1.3))
        distinct = filled if pk else max(1, int(filled * rng.uniform(0.15, 0.6)))
        out.update(kind="identifier", distinct_count=distinct, min_value=str(low), max_value=str(high),
                   sample_values=json.dumps(sorted(str(rng.randint(low, high)) for _ in range(4))))

    elif base in _NUMERIC:
        median, spread, low, high = next(((m, s, lo, hi) for pattern, m, s, lo, hi in _MEASURES if re.search(pattern, name)), _amount(name, length))
        whole = scale == 0
        draws = []
        for _ in range(DRAWS):
            v = median * math.exp(rng.gauss(0, spread))
            if low < 0 and rng.random() < 0.06:
                v = -v * rng.uniform(0.05, 0.6)
            v = min(max(v, low), high)
            draws.append(round(v) if whole else round(v, scale))
        distinct = min(filled, max(2, int(len(set(draws)) / DRAWS * filled))) if not whole else min(filled, int(max(draws) - min(draws)) + 1)
        out.update(kind="number", distinct_count=distinct, min_value=_num(min(draws), scale), max_value=_num(max(draws), scale),
                   mean=statistics.fmean(draws), median=statistics.median(draws), std_dev=statistics.pstdev(draws),
                   sample_values=json.dumps([_num(v, scale) for v in rng.sample(draws, 4)]))

    else:                                                            # free text and identifiers
        if pii:
            samples = _mask(name, rng, length)
            distinct = max(1, int(filled * rng.uniform(0.82, 0.995)))
        elif _is_identifier(name) or base == "UUID":
            samples = _identifier(name, rng, base, length)
            distinct = filled if pk else max(1, int(filled * rng.uniform(0.2, 0.9)))
        elif "FISCAL_PERIOD" in name:
            samples = [f"{today.year - (1 if m > today.month else 0)}-{m:02d}" for m in sorted(rng.sample(range(1, 13), 4))]
            distinct = min(filled, 36)
        else:
            samples = [f"{name.title().replace('_', ' ')} {i}" for i in sorted(rng.sample(range(1, 400), 4))]
            distinct = max(1, int(filled * rng.uniform(0.1, 0.6)))
        lens = [len(s) for s in samples]
        out.update(kind="identifier" if not pii and (_is_identifier(name) or base == "UUID") else "text", distinct_count=distinct,
                   min_length=min(lens), max_length=max(lens), avg_length=round(sum(lens) / len(lens), 1), sample_values=json.dumps(samples))
    return out
