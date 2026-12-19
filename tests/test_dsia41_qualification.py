import csv
import json
import shutil
import tempfile
import time
import unittest
from pathlib import Path
from fastapi.testclient import TestClient
from dsia_product.api import create_app

ROOT = Path(__file__).resolve().parents[1]
UNSEEN_DS = ROOT / "unseen_dataset" / "source" / "dataset"
UNSEEN_PROB = ROOT / "unseen_dataset" / "source" / "problem.md"


class DSIA41QualificationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.ds = self.root / "dataset"
        shutil.copytree(UNSEEN_DS, self.ds)
        self.client = TestClient(create_app(self.root / "store"))

    def tearDown(self):
        self.client.close()
        self.tmp.cleanup()

    def _run(self, pid, mode="execute"):
        rid = self.client.post(f"/api/projects/{pid}/runs", json={"mode": mode}).json()["id"]
        for _ in range(100):
            st = self.client.get(f"/api/runs/{rid}").json()
            if st["status"] not in ("queued", "running"):
                break
            time.sleep(0.03)
        return st, self.client.get(f"/api/runs/{rid}/results").json()

    def test_autonomous_qualification_9_pass_1_review(self):
        p = self.client.post("/api/projects", json={"name": "Qual", "problem_path": str(UNSEEN_PROB), "dataset": str(self.ds)}).json()
        st, res = self._run(p["id"])
        self.assertEqual(st["status"], "completed")
        self.assertEqual(st["counts"], {"PASS": 9, "REVIEW": 1})
        self.assertEqual(res[-1]["status"], "REVIEW")

    def test_counterfactuals_and_anti_hardcoding(self):
        p = self.client.post("/api/projects", json={"name": "CF", "problem_path": str(UNSEEN_PROB), "dataset": str(self.ds)}).json()
        pid = p["id"]
        self._run(pid)

        # 1. Added hub with no shipments & equal utilization tie-breaking
        with (self.ds / "hubs.csv").open("a", encoding="utf-8", newline="") as f:
            f.write("H0,north,10\n")
        st, res = self._run(pid)
        self.assertEqual(st["cached"], 7)  # R7, R9, R10 invalidated; 7 unaffected rules cached
        r9 = next(r for r in res if r["id"] == "auto-r9")["output"]
        zero_hubs = [x["group"][0] for x in r9 if x["value"] == "0"]
        self.assertEqual(zero_hubs, ["H0", "H5"])  # H0 < H5 ascending tie-break

        # 2. Reordered input records
        with (self.ds / "shipments.csv").open("r", encoding="utf-8", newline="") as f:
            lines = f.readlines()
        with (self.ds / "shipments.csv").open("w", encoding="utf-8", newline="") as f:
            f.writelines([lines[0]] + list(reversed(lines[1:])))
        _, res_reordered = self._run(pid)
        self.assertEqual(next(r for r in res_reordered if r["id"] == "auto-r1")["output"][0]["value"], "10")

        # 3. Zero denominator handled cleanly as REVIEW (not crash)
        with (self.ds / "hubs.csv").open("a", encoding="utf-8", newline="") as f:
            f.write("H9,east,0\n")
        st_z, res_z = self._run(pid)
        self.assertEqual(st_z["status"], "completed")
        self.assertEqual(next(r for r in res_z if r["id"] == "auto-r9")["status"], "REVIEW")


if __name__ == "__main__":
    unittest.main()
