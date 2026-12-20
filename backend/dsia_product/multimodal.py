"""Unified multimodal evidence extraction engine for CaseEval 6.0."""
import csv
import json
import os
import sqlite3
import wave
from contextlib import closing
from pathlib import Path
from .datasets import sha_file

TESSERACT_DEFAULT = r"C:\Program Files\Tesseract-OCR\tesseract.exe"


def _ocr_image(img):
    import pytesseract
    if os.path.exists(TESSERACT_DEFAULT):
        pytesseract.pytesseract.tesseract_cmd = TESSERACT_DEFAULT
    text = pytesseract.image_to_string(img)
    data = pytesseract.image_to_data(img, output_type=pytesseract.Output.DICT)
    boxes = []
    for i, word in enumerate(data.get("text", [])):
        if word.strip():
            boxes.append({
                "text": word.strip(),
                "left": data["left"][i],
                "top": data["top"][i],
                "width": data["width"][i],
                "height": data["height"][i],
                "conf": data["conf"][i],
            })
    return text.strip(), boxes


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
            import pymupdf
            from PIL import Image
            doc = pymupdf.open(str(path))
            pages = []
            ocr_used = False
            for page in doc:
                txt = page.get_text("text").strip()
                if not txt:
                    pix = page.get_pixmap(dpi=150)
                    img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                    txt, _ = _ocr_image(img)
                    ocr_used = True
                pages.append(txt)
            base.update({
                "kind": "pdf",
                "text": "\n".join(pages),
                "metadata": {"pages": len(doc), "ocr_used": ocr_used},
                "provenance": {"adapter": "pymupdf+tesseract" if ocr_used else "pymupdf", "location": f"{rel_path}#pages=1-{len(doc)}"},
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
                ocr_text, boxes = _ocr_image(img)
            meta["boxes_count"] = len(boxes)
            base.update({"kind": "image", "text": ocr_text, "metadata": meta, "provenance": {"adapter": "pillow+tesseract", "location": rel_path}})
        elif ext == ".wav":
            with closing(wave.open(str(path), "rb")) as wf:
                frames = wf.getnframes()
                rate = wf.getframerate()
                duration = round(frames / float(rate), 3) if rate else 0.0
                meta = {"channels": wf.getnchannels(), "sample_rate": rate, "frames": frames, "duration_sec": duration}
            transcript_text = ""
            segments_out = []
            adapter_name = "wave"
            try:
                from faster_whisper import WhisperModel
                model = WhisperModel("tiny.en", device="cpu", compute_type="int8")
                segs, _ = model.transcribe(str(path), beam_size=1, vad_filter=True, word_timestamps=True)
                for seg in segs:
                    raw_s, raw_e = round(seg.start, 3), round(seg.end, 3)
                    s_bound = max(0.0, min(raw_s, duration))
                    e_bound = max(s_bound, min(raw_e, duration))
                    segments_out.append({
                        "start": s_bound,
                        "end": e_bound,
                        "raw_start": raw_s,
                        "raw_end": raw_e,
                        "text": seg.text.strip(),
                    })
                transcript_text = " ".join(s["text"] for s in segments_out).strip()
                adapter_name = "wave+faster-whisper"
            except Exception as exc:
                meta["transcript_error"] = f"{type(exc).__name__}: {exc}"
            meta["segments"] = segments_out
            base.update({"kind": "audio", "text": transcript_text, "metadata": meta, "provenance": {"adapter": adapter_name, "location": rel_path}})
        elif ext in {".mp4", ".mov"}:
            import cv2
            from PIL import Image
            cap = cv2.VideoCapture(str(path))
            fps = cap.get(cv2.CAP_PROP_FPS) or 0.0
            frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
            duration = round(frame_count / fps, 3) if fps else 0.0
            ok, frame = cap.read()
            ocr_text = ""
            if ok:
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                ocr_text, _ = _ocr_image(Image.fromarray(rgb))
            cap.release()
            base.update({
                "kind": "video",
                "text": ocr_text,
                "metadata": {"fps": fps, "frames": frame_count, "duration_sec": duration},
                "provenance": {"adapter": "opencv+tesseract", "location": f"{rel_path}#t=0s"},
            })
        elif ext == ".mp3":
            base.update({
                "kind": "audio",
                "status": "unavailable",
                "metadata": {"extension": ext},
                "provenance": {"adapter": "media_stub", "location": rel_path, "note": "ffmpeg/whisper not installed"},
            })
        else:
            base.update({"kind": "binary", "status": "unavailable"})
    except Exception as exc:
        base.update({"kind": ext.lstrip(".") or "unknown", "status": "error", "metadata": {"error": f"{type(exc).__name__}: {exc}"}})
    return base
