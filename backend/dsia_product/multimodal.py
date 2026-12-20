"""Unified multimodal evidence extraction engine for CaseEval 6.0."""
import csv
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from .datasets import sha_file


def extract_file(root, rel_path):
    """Extract normalized evidence from a single file in a dataset."""
    path = Path(root) / rel_path
    ext = path.suffix.lower()
    base = {
        "path": rel_path,
        "sha256": sha_file(path),
        "bytes": path.stat().st_size,
        "status": "extracted",
        "tables": [],
        "text": "",
        "metadata": {},
        "provenance": {"adapter": "none", "location": rel_path},
    }
    try:
        if ext == ".csv":
            with path.open(encoding="utf-8-sig", newline="") as f:
                r = csv.DictReader(f)
                rows = list(r)
                base.update({
                    "kind": "csv",
                    "tables": [{"name": path.stem, "columns": list(r.fieldnames or []), "rows": rows}],
                    "provenance": {"adapter": "csv", "location": rel_path},
                })
        elif ext == ".json":
            data = json.loads(path.read_text(encoding="utf-8"))
            rows = data if isinstance(data, list) else [data]
            cols = list(rows[0].keys()) if rows and isinstance(rows[0], dict) else []
            base.update({
                "kind": "json",
                "tables": [{"name": path.stem, "columns": cols, "rows": rows}] if cols else [],
                "text": json.dumps(data, indent=2)[:4000],
                "provenance": {"adapter": "json", "location": rel_path},
            })
        elif ext in {".sqlite", ".db"}:
            tables = []
            with closing(sqlite3.connect(str(path))) as db:
                db.row_factory = sqlite3.Row
                t_names = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
                for tn in t_names:
                    rows = [dict(r) for r in db.execute(f'SELECT * FROM "{tn}"').fetchall()]
                    cols = list(rows[0].keys()) if rows else []
                    tables.append({"name": tn, "columns": cols, "rows": rows})
            base.update({"kind": "sqlite", "tables": tables, "provenance": {"adapter": "sqlite3", "location": rel_path}})
        elif ext == ".xlsx":
            import openpyxl
            wb = openpyxl.load_workbook(path, data_only=True)
            tables = []
            for name in wb.sheetnames:
                ws = wb[name]
                all_rows = list(ws.iter_rows(values_only=True))
                if not all_rows:
                    continue
                hdr = [str(c) if c is not None else f"col_{i}" for i, c in enumerate(all_rows[0])]
                rows = [{hdr[i]: ("" if v is None else str(v)) for i, v in enumerate(r)} for r in all_rows[1:]]
                tables.append({"name": name, "columns": hdr, "rows": rows})
            base.update({"kind": "xlsx", "tables": tables, "provenance": {"adapter": "openpyxl", "location": rel_path}})
        elif ext == ".xls":
            import xlrd
            wb = xlrd.open_workbook(str(path))
            tables = []
            for sh in wb.sheets():
                if sh.nrows == 0:
                    continue
                hdr = [str(sh.cell_value(0, c)) for c in range(sh.ncols)]
                rows = [{hdr[c]: str(sh.cell_value(r, c)) for c in range(sh.ncols)} for r in range(1, sh.nrows)]
                tables.append({"name": sh.name, "columns": hdr, "rows": rows})
            base.update({"kind": "xls", "tables": tables, "provenance": {"adapter": "xlrd", "location": rel_path}})
        elif ext == ".pdf":
            import fitz
            doc = fitz.open(str(path))
            pages = [page.get_text("text") for page in doc]
            base.update({
                "kind": "pdf",
                "text": "\n".join(pages),
                "metadata": {"pages": len(doc)},
                "provenance": {"adapter": "pymupdf", "location": f"{rel_path}#pages=1-{len(doc)}"},
            })
        elif ext == ".docx":
            import docx
            d = docx.Document(str(path))
            text = "\n".join(p.text for p in d.paragraphs if p.text.strip())
            tables = []
            for idx, tbl in enumerate(d.tables):
                t_rows = [[c.text.strip() for c in row.cells] for row in tbl.rows]
                if t_rows:
                    hdr = t_rows[0]
                    rows = [{hdr[i]: r[i] for i in range(min(len(hdr), len(r)))} for r in t_rows[1:]]
                    tables.append({"name": f"table_{idx+1}", "columns": hdr, "rows": rows})
            base.update({"kind": "docx", "text": text, "tables": tables, "provenance": {"adapter": "python-docx", "location": rel_path}})
        elif ext in {".txt", ".md"}:
            base.update({"kind": ext.lstrip("."), "text": path.read_text(encoding="utf-8", errors="replace"), "provenance": {"adapter": "text", "location": rel_path}})
        elif ext in {".png", ".jpg", ".jpeg", ".webp"}:
            from PIL import Image
            with Image.open(path) as img:
                meta = {"width": img.width, "height": img.height, "format": img.format, "mode": img.mode}
            ocr_text = ""
            try:
                import pytesseract
                with Image.open(path) as img:
                    ocr_text = pytesseract.image_to_string(img)
            except Exception:
                pass
            base.update({"kind": "image", "text": ocr_text, "metadata": meta, "provenance": {"adapter": "pillow", "location": rel_path}})
        elif ext in {".wav", ".mp3", ".mp4", ".mov"}:
            base.update({
                "kind": "media",
                "status": "unavailable",
                "metadata": {"extension": ext},
                "provenance": {"adapter": "media_stub", "location": rel_path, "note": "Whisper/FFmpeg binary not configured in local environment"},
            })
        else:
            base.update({"kind": "binary", "status": "unavailable"})
    except Exception as exc:
        base.update({"kind": ext.lstrip(".") or "unknown", "status": "error", "metadata": {"error": f"{type(exc).__name__}: {exc}"}})
    return base
