"""Domain-independent dataset schema intelligence and relationship profiling."""
import csv
import re
from pathlib import Path

ISO_TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}")


def profile_dataset(dataset_root, inventory):
    """Profile CSV tables: column types, distinct categorical values, and foreign-key candidates."""
    root = Path(dataset_root)
    tables = {}
    for f in inventory.get("files", []):
        if f.get("kind") != "csv":
            continue
        path = root if root.is_file() else root / f["path"]
        if not path.exists():
            continue
        with path.open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.DictReader(stream)
            rows = list(reader)
            cols = list(reader.fieldnames or [])
        col_profiles = {}
        for c in cols:
            vals = [r[c] for r in rows if r.get(c) not in (None, "")]
            distinct = sorted(set(vals))
            is_temporal = bool(vals) and all(ISO_TS_RE.match(v) for v in vals)
            is_numeric = False
            if vals and not is_temporal:
                try:
                    for v in vals:
                        float(v)
                    is_numeric = True
                except ValueError:
                    is_numeric = False
            col_profiles[c] = {
                "numeric": is_numeric,
                "temporal": is_temporal,
                "distinct": distinct,
                "cardinality": len(distinct),
                "is_unique": len(distinct) == len(rows) and len(rows) > 0,
            }
        tables[f["path"]] = {"columns": cols, "rows": len(rows), "profiles": col_profiles}

    # Infer foreign-key join pairs: (fact_table, dim_table, join_col)
    joins = []
    t_names = sorted(tables.keys())
    for t1 in t_names:
        for t2 in t_names:
            if t1 == t2:
                continue
            shared = set(tables[t1]["columns"]) & set(tables[t2]["columns"])
            for col in sorted(shared):
                if col.endswith("_id") or tables[t2]["profiles"][col]["is_unique"]:
                    if tables[t2]["profiles"][col]["is_unique"] and not tables[t1]["profiles"][col]["is_unique"]:
                        joins.append({"fact": t1, "dim": t2, "on": col})
    return {"tables": tables, "joins": joins}

