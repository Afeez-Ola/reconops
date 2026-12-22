"""Read-only, educational trade reconciliation prototype."""
import argparse
import csv
import json
import sqlite3
from collections import Counter
from datetime import datetime
from decimal import Decimal
from pathlib import Path

FIELDS = ("account", "trade_id", "execution_id", "instrument", "side",
          "quantity", "price", "currency", "executed_at")
IDENTITY = ("account", "execution_id", "instrument", "side",
            "price", "currency", "executed_at")
COMPARE = IDENTITY[1:] + ("quantity",)

# FULL OUTER JOIN expressed as two LEFT JOINs for SQLite compatibility.
PAIR_SQL = """
SELECT f.account, f.trade_id AS fund_id, c.trade_id AS custodian_id
FROM fund f LEFT JOIN custodian c
  ON f.account = c.account AND f.trade_id = c.trade_id
UNION ALL
SELECT c.account, NULL, c.trade_id
FROM custodian c LEFT JOIN fund f
  ON f.account = c.account AND f.trade_id = c.trade_id
WHERE f.trade_id IS NULL
ORDER BY 1, 2, 3
"""

def read_trades(path):
    with open(path, newline="", encoding="utf-8") as file:
        reader = csv.DictReader(file)
        if reader.fieldnames != list(FIELDS):
            raise ValueError(f"{path}: unexpected CSV headers")
        rows = []
        for line, row in enumerate(reader, 2):
            if None in row or any(not (row.get(k) or "").strip() for k in FIELDS):
                raise ValueError(f"{path}:{line}: incomplete record")
            row = {k: row[k].strip() for k in FIELDS}
            # Fixed-point decimal normalization, no floating-point comparison.
            for field in ("quantity", "price"):
                value = Decimal(row[field])
                if not value.is_finite() or value <= 0:
                    raise ValueError(f"{path}:{line}: invalid {field}")
                row[field] = format(value.normalize(), "f")
            if row["side"] not in ("BUY", "SELL"):
                raise ValueError(f"{path}:{line}: invalid side")
            instant = datetime.fromisoformat(row["executed_at"].replace("Z", "+00:00"))
            if instant.utcoffset() is None:
                raise ValueError(f"{path}:{line}: timezone required")
            from datetime import timezone
            row["executed_at"] = instant.astimezone(timezone.utc).isoformat()
            rows.append(row)
    return rows

def equal_fields(a, b, names):
    return all(a[k] == b[k] for k in names)

def reconcile(fund, custodian, broker):
    # Fail closed on duplicate local IDs, rather than multiply rows in SQL.
    for name, trades in (("fund", fund), ("custodian", custodian)):
        keys = Counter((r["account"], r["trade_id"]) for r in trades)
        duplicates = [key for key, count in keys.items() if count > 1]
        if duplicates:
            raise ValueError(f"{name}: duplicate trade keys require review: {duplicates}")

    f_by_key = {(r["account"], r["trade_id"]): r for r in fund}
    c_by_key = {(r["account"], r["trade_id"]): r for r in custodian}
    with sqlite3.connect(":memory:") as db:
        for name, rows in (("fund", fund), ("custodian", custodian)):
            db.execute(f"CREATE TABLE {name} (account TEXT, trade_id TEXT, PRIMARY KEY(account, trade_id))")
            db.executemany(f"INSERT INTO {name} VALUES (?, ?)",
                           [(r["account"], r["trade_id"]) for r in rows])
        pairs = db.execute(PAIR_SQL).fetchall()

    def result(status, f=None, c=None, **extra):
        representative = f or c
        return {"status": status, "account": representative["account"],
                "fund_id": f["trade_id"] if f else None,
                "custodian_id": c["trade_id"] if c else None,
                "fund_quantity": f["quantity"] if f else None,
                "custodian_quantity": c["quantity"] if c else None, **extra}

    def review_pair(f, c):
        differences = {k: {"fund": f[k], "custodian": c[k]}
                       for k in COMPARE if f[k] != c[k]}
        if not differences:
            return result("MATCHED", f, c)
        status = "QUANTITY_MISMATCH" if set(differences) == {"quantity"} else "ATTRIBUTES_MISMATCH"
        evidence = [b for b in broker
                    if b["account"] == f["account"] and b["execution_id"] == f["execution_id"]]
        proposal = None
        if (status == "QUANTITY_MISMATCH" and len(evidence) == 1
                and equal_fields(f, evidence[0], IDENTITY)
                and equal_fields(c, evidence[0], IDENTITY)):
            b = evidence[0]
            if b["quantity"] == c["quantity"]:
                proposal = {"target": "fund", "field": "quantity",
                            "from": f["quantity"], "to": b["quantity"]}
            elif b["quantity"] == f["quantity"]:
                proposal = {"target": "custodian", "field": "quantity",
                            "from": c["quantity"], "to": b["quantity"]}
        return result(status, f, c, differences=differences,
                      broker_evidence=evidence, proposed_correction=proposal,
                      disposition="REVIEW_REQUIRED", applied=False)

    output = []
    unmatched_f, unmatched_c = [], []
    for account, f_id, c_id in pairs:
        f = f_by_key.get((account, f_id))
        c = c_by_key.get((account, c_id))
        if f and c:
            output.append(review_pair(f, c))
        elif f:
            unmatched_f.append(f)
        else:
            unmatched_c.append(c)

    # Candidate matches only. A unique execution reference and all other
    # identity fields must agree; even then the ID mapping needs review.
    used_c = set()
    for f in unmatched_f:
        candidates = [c for c in unmatched_c if equal_fields(f, c, IDENTITY)]
        if len(candidates) == 1:
            c = candidates[0]
            reverse = [other for other in unmatched_f if equal_fields(other, c, IDENTITY)]
            if len(reverse) == 1:
                used_c.add((c["account"], c["trade_id"]))
                output.append(result("ID_MAPPING_CANDIDATE", f, c,
                    execution_id=f["execution_id"],
                    quantity_matches=f["quantity"] == c["quantity"],
                    disposition="REVIEW_REQUIRED", applied=False))
                continue
        output.append(result("MISSING_AT_CUSTODIAN", f,
            candidate_ids=[c["trade_id"] for c in candidates],
            disposition="REVIEW_REQUIRED", applied=False))
    for c in unmatched_c:
        if (c["account"], c["trade_id"]) not in used_c:
            output.append(result("MISSING_AT_FUND", None, c,
                disposition="REVIEW_REQUIRED", applied=False))
    return output

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=Path(__file__).parent / "data")
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()
    trades = [read_trades(args.data / f"{name}.csv") for name in ("fund", "custodian", "broker")]
    exceptions = reconcile(*trades)
    report = {"counts": dict(sorted(Counter(r["status"] for r in exceptions).items())),
              "records": exceptions, "source_records_modified": False}
    content = json.dumps(report, indent=2)
    if args.out:
        if args.out.exists():
            raise SystemExit("Output already exists; choose a fresh report path.")
        args.out.write_text(content + "\n", encoding="utf-8")
    print(content)

if __name__ == "__main__":
    main()
