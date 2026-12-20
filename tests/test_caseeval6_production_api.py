import tempfile
import time
import unittest
import wave
from contextlib import closing
from decimal import Decimal
from pathlib import Path

import docx
import openpyxl
import pymupdf
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from dsia_product.api import create_app
from dsia_product.multimodal import extract_file


class ProductionAPIAcceptanceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.client = TestClient(create_app(self.root / "store"))

    def tearDown(self):
        self.client.close()
        self.tmp.cleanup()

    def _run_api(self, pid):
        resp = self.client.post(f"/api/projects/{pid}/runs", json={"mode": "execute"})
        self.assertEqual(resp.status_code, 202, resp.text)
        rid = resp.json()["id"]
        for _ in range(100):
            st = self.client.get(f"/api/runs/{rid}").json()
            if st["status"] not in ("queued", "running"):
                break
            time.sleep(0.03)
        self.assertEqual(st["status"], "completed")
        return rid, st, self.client.get(f"/api/runs/{rid}/results").json()

    def test_24_requirements_via_production_http_api_and_independent_oracle(self):
        domains = [
            ("construction_billing", 100, 50, "10%", "10.0", [8.0, 12.0, 15.0]),
            ("renewable_maintenance", 200, 30, "5%", "20.0", [18.0, 25.0]),
            ("lab_calibration", 50, 80, "20%", "5.0", [3.0, 6.0, 7.0, 8.0]),
            ("university_procurement", 400, 15, "15%", "100.0", [90.0, 110.0]),
        ]
        oracle_matches = 0
        review_matches = 0
        for name, qty, rate, disc, thresh, vals in domains:
            d = self.root / name
            d.mkdir(parents=True, exist_ok=True)
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.append(["entity_id", "quantity"])
            ws.append(["E1", qty])
            wb.save(d / "quantities.xlsx")

            pdf = pymupdf.open()
            pdf.new_page().insert_text((72, 72), f"rate: {rate}\nmax_threshold: {thresh}\n")
            pdf.save(d / "terms.pdf")
            pdf.close()

            doc = docx.Document()
            doc.add_paragraph(f"discount: {discount if False else disc}")
            doc.save(d / "approval.docx")

            img = Image.new("RGB", (260, 80), color=(255, 255, 255))
            ImageDraw.Draw(img).text((15, 25), f"REF {qty}", fill=(0, 0, 0))
            img.save(d / "scan.png")

            with (d / "readings.csv").open("w", encoding="utf-8", newline="") as f:
                f.write("item_id,measurement\n")
                for idx, v in enumerate(vals, 1):
                    f.write(f"I{idx},{v}\n")

            problem = "\n".join([
                "1. Calculate authorized payment from quantity, rate, and discount.",
                "2. Compute authorized payment combining quantity, rate, and discount.",
                "3. Determine rejected items exceeding threshold.",
                "4. Count rejected items above threshold.",
                "5. Reconcile authorized payment using quantity, rate, and discount.",
                "6. Calculate penalty using missing contractual SLA schedule.",
            ])
            p = self.client.post("/api/projects", json={"name": name, "problem": problem, "dataset": str(d)}).json()
            rid, st, results = self._run_api(p["id"])
            self.assertEqual(st["counts"], {"PASS": 5, "REVIEW": 1})

            # Independent oracle (reads only source values)
            disc_d = Decimal(disc.rstrip("%")) / Decimal(100)
            oracle_pay = str((Decimal(qty) * Decimal(rate) * (Decimal(1) - disc_d)).quantize(Decimal("0.01")))
            oracle_rej = str(sum(1 for v in vals if Decimal(str(v)) > Decimal(thresh)))

            for r in results[:5]:
                self.assertEqual(r["status"], "PASS")
                expected = oracle_rej if "threshold" in r["requirement"] else oracle_pay
                self.assertEqual(r["output"][0]["value"], expected)
                oracle_matches += 1
            self.assertEqual(results[5]["status"], "REVIEW")
            review_matches += 1

            # Verify handoff ZIP export
            hz = self.client.get(f"/api/projects/{p['id']}/handoff/{rid}")
            self.assertEqual(hz.status_code, 200)
            self.assertTrue(hz.content.startswith(b"PK"))

        self.assertEqual(oracle_matches, 20)
        self.assertEqual(review_matches, 4)

    def test_speech_timestamp_alignment_and_boundaries(self):
        # Create a 3.0s WAV (1.0s silence + 1.0s silence + 1.0s silence) and verify bounds
        wav_path = self.root / "silence_bounds.wav"
        with closing(wave.open(str(wav_path), "wb")) as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(16000)
            wf.writeframes(b"\x00\x00" * 48000)
        res = extract_file(self.root, "silence_bounds.wav")
        self.assertEqual(res["metadata"]["duration_sec"], 3.0)
        for seg in res["metadata"]["segments"]:
            self.assertGreaterEqual(seg["start"], 0.0)
            self.assertLessEqual(seg["end"], 3.0)
            self.assertLessEqual(seg["start"], seg["end"])


if __name__ == "__main__":
    unittest.main()
