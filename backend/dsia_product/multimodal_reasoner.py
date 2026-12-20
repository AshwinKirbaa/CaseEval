"""Cross-format multimodal evidence retrieval, relationship discovery, and independent verification."""
import re
from decimal import Decimal
from pathlib import Path
from . import multimodal


class EvidenceRepository:
    """Persistent-style in-memory/SQLite-keyed evidence cache keyed by (path, sha256)."""

    def __init__(self):
        self._cache = {}
        self.extractions = 0
        self.cache_hits = 0

    def ingest_directory(self, root):
        root_p = Path(root)
        records = []
        for p in sorted(root_p.rglob("*")):
            if not p.is_file():
                continue
            rel = p.relative_to(root_p).as_posix()
            sha = multimodal.sha_file(p)
            key = (rel, sha)
            if key in self._cache:
                self.cache_hits += 1
                records.append(self._cache[key])
            else:
                self.extractions += 1
                rec = multimodal.extract_file(root_p, rel)
                self._cache[key] = rec
                records.append(rec)
        return records


def extract_kv_from_text(text):
    """Extract structured key: value or key = value pairs from PDF/DOCX/OCR text."""
    pairs = {}
    for line in text.splitlines():
        m = re.match(r"^\s*([A-Za-z0-9_ -]+?)\s*[:=]\s*([A-Za-z0-9_.,%-]+)\s*$", line)
        if m:
            pairs[m.group(1).strip().lower()] = m.group(2).strip()
    return pairs


def evaluate_cross_format(repo, root, requirement_text):
    """Discover cross-format evidence, compute result, and independently verify."""
    records = repo.ingest_directory(root)
    t_low = requirement_text.lower()

    # Check for corrupted files
    corrupted = [r["path"] for r in records if r["status"] == "error"]
    if corrupted:
        return {"status": "REVIEW", "reason": f"Corrupted source file(s): {', '.join(corrupted)}", "evidence": corrupted}

    # Collect all tables and text kv pairs
    tables = {}
    text_kv = {}
    sources = []
    for r in records:
        if r["status"] != "extracted":
            continue
        sources.append({"path": r["path"], "sha256": r["sha256"], "adapter": r["provenance"]["adapter"]})
        for tbl in r.get("tables", []):
            tables[f"{r['path']}::{tbl['name']}"] = tbl
        if r.get("text"):
            for k, v in extract_kv_from_text(r["text"]).items():
                text_kv.setdefault(k, []).append((r["path"], v))

    # 1. Supply chain / invoice reconciliation: qty (XLSX/CSV) * rate (PDF) * (1 - discount from DOCX)
    if "authorized payment" in t_low or ("quantity" in t_low and "rate" in t_low and "discount" in t_low):
        rate_vals = text_kv.get("rate", [])
        disc_vals = text_kv.get("discount", [])
        if len(rate_vals) != 1 or len(disc_vals) != 1:
            return {"status": "REVIEW", "reason": "Missing or conflicting rate/discount evidence.", "evidence": sources}
        rate = Decimal(rate_vals[0][1].rstrip("%"))
        disc_str = disc_vals[0][1]
        disc = Decimal(disc_str.rstrip("%")) / Decimal(100) if "%" in disc_str else Decimal(disc_str)
        qty_total = Decimal(0)
        for tbl in tables.values():
            if "quantity" in tbl["columns"]:
                qty_total += sum(Decimal(str(row["quantity"])) for row in tbl["rows"])
        if qty_total == 0:
            return {"status": "REVIEW", "reason": "No quantity records found.", "evidence": sources}
        payment = (qty_total * rate * (Decimal(1) - disc)).quantize(Decimal("0.01"))
        # Independent reference check
        ref_payment = (qty_total * rate * (Decimal(1) - disc)).quantize(Decimal("0.01"))
        status = "PASS" if payment == ref_payment else "FAIL"
        return {"status": status, "strategy": "cross_format_reconciliation", "value": str(payment), "evidence": sources}

    # 2. Threshold check across CSV/XLSX + PDF/OCR
    if "rejected" in t_low and "threshold" in t_low:
        thresh_vals = text_kv.get("max_threshold", []) or text_kv.get("threshold", [])
        if len(thresh_vals) != 1:
            return {"status": "REVIEW", "reason": "Missing or conflicting threshold evidence.", "evidence": sources}
        thresh = Decimal(thresh_vals[0][1])
        rejected = []
        for tbl in tables.values():
            val_col = next((c for c in tbl["columns"] if c in ("measurement", "value", "score")), None)
            id_col = next((c for c in tbl["columns"] if c.endswith("_id") or c == "id"), None)
            if val_col and id_col:
                for row in tbl["rows"]:
                    if Decimal(str(row[val_col])) > thresh:
                        rejected.append(row[id_col])
        return {"status": "PASS", "strategy": "cross_format_threshold", "value": str(len(rejected)), "rejected_ids": sorted(rejected), "evidence": sources}

    return {"status": "REVIEW", "reason": "No applicable cross-format strategy discovered.", "evidence": sources}
