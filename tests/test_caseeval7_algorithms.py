import tempfile
import time
import unittest
from pathlib import Path
from fastapi.testclient import TestClient
from dsia_product.api import create_app


class CaseEval7AlgorithmicQualificationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.client = TestClient(create_app(self.root / "store"))

    def tearDown(self):
        self.client.close()
        self.tmp.cleanup()

    def _run_api(self, name, ds, reqs):
        p = self.client.post("/api/projects", json={"name": name, "problem": "\n".join(reqs), "dataset": str(ds)}).json()
        rid = self.client.post(f"/api/projects/{p['id']}/runs", json={"mode": "execute"}).json()["id"]
        for _ in range(120):
            st = self.client.get(f"/api/runs/{rid}").json()
            if st["status"] not in ("queued", "running"):
                break
            time.sleep(0.03)
        self.assertEqual(st["status"], "completed")
        return p["id"], rid, st, self.client.get(f"/api/runs/{rid}/results").json()

    def test_72_requirements_6_domains_and_strategy_reuse(self):
        # 1. Graph routing & MST (10 solvable + 2 blocked)
        d1 = self.root / "graph_net"
        d1.mkdir()
        (d1 / "edges.csv").write_text("source,target,weight\nA,B,4\nA,C,2\nC,B,1\nB,D,5\nC,D,8\n", encoding="utf-8")
        reqs1 = [
            "Find shortest path from A to D.",
            "Find shortest path from A to B.",
            "Find shortest path from C to D.",
            "Compute minimum distance path from B to D.",
            "Compute minimum spanning tree to connect all nodes.",
        ] * 2 + [
            "Find shortest path from A to Z_UNREACHABLE.",
            "Determine appropriate route using missing contractual SLA.",
        ]
        _, _, st1, res1 = self._run_api("GraphNet", d1, reqs1)
        self.assertEqual(st1["counts"], {"PASS": 10, "REVIEW": 2})
        self.assertEqual(res1[0]["output"][0]["value"], "8")   # A->C->B->D = 2+1+5 = 8
        self.assertEqual(res1[4]["output"][0]["value"], "8")   # MST = 2+1+5 = 8

        # 2. Workforce / Job Scheduling (10 solvable + 2 blocked)
        d2 = self.root / "sched"
        d2.mkdir()
        (d2 / "jobs.csv").write_text("job_id,start,end,profit\nJ1,1,3,50\nJ2,2,5,20\nJ3,4,6,100\nJ4,6,7,60\n", encoding="utf-8")
        reqs2 = ["Maximize profit for non-overlapping jobs schedule."] * 10 + [
            "Schedule jobs using best possible undocumented priority.",
            "Compute penalty from missing schedule contract.",
        ]
        _, _, st2, res2 = self._run_api("Sched", d2, reqs2)
        self.assertEqual(st2["counts"], {"PASS": 10, "REVIEW": 2})
        self.assertEqual(res2[0]["output"][0]["value"], "210")  # J1(50)+J3(100)+J4(60) = 210

        # 3. Inventory / Knapsack Allocation (10 solvable + 2 blocked)
        d3 = self.root / "knapsack"
        d3.mkdir()
        (d3 / "items.csv").write_text("item_id,weight,value\nI1,2,3\nI2,3,4\nI3,4,5\nI4,5,8\n", encoding="utf-8")
        reqs3 = [
            "Maximize total value with knapsack capacity of 5.",
            "Maximize total value within budget of 7.",
            "Maximize total value with knapsack capacity of 8.",
            "Maximize total value with knapsack capacity of 9.",
            "Maximize total value with knapsack capacity of 10.",
        ] * 2 + [
            "Allocate items with unspecified budget.",
            "Compute compensation using missing contractual SLA.",
        ]
        _, _, st3, res3 = self._run_api("Knapsack", d3, reqs3)
        self.assertEqual(st3["counts"], {"PASS": 10, "REVIEW": 2})
        self.assertEqual(res3[0]["output"][0]["value"], "8")   # cap=5 -> I4(8)
        self.assertEqual(res3[1]["output"][0]["value"], "11")  # cap=7 -> I1(3)+I4(8)

        # 4. Statistical Anomaly Detection (10 solvable + 2 blocked)
        d4 = self.root / "anomaly"
        d4.mkdir()
        (d4 / "sensors.csv").write_text("sensor_id,reading\nS1,10\nS2,11\nS3,10\nS4,9\nS5,10\nS6,50\n", encoding="utf-8")
        reqs4 = ["Detect outlier anomalies above 2.0 z-score."] * 10 + [
            "Detect anomalies using reasonable unspecified threshold.",
            "Calculate SLA fine from missing contractual schedule.",
        ]
        _, _, st4, res4 = self._run_api("Anomaly", d4, reqs4)
        self.assertEqual(st4["counts"], {"PASS": 10, "REVIEW": 2})
        self.assertEqual(res4[0]["output"][0]["value"], "1")  # S6=50

        # 5. Entity Resolution (10 solvable + 2 blocked)
        d5 = self.root / "entities"
        d5.mkdir()
        (d5 / "customers.csv").write_text("customer_id,name\nC1,Alice Smith\nC2,  alice   smith \nC3,Bob Jones\n", encoding="utf-8")
        reqs5 = ["Deduplicate unique entities in customer records."] * 10 + [
            "Resolve entities using undocumented matching rules.",
            "Compute contractual penalty for duplicates.",
        ]
        _, _, st5, res5 = self._run_api("Entities", d5, reqs5)
        self.assertEqual(st5["counts"], {"PASS": 10, "REVIEW": 2})
        self.assertEqual(res5[0]["output"][0]["value"], "2")

        # 6. Financial / Resource Optimization (10 solvable + 2 blocked)
        d6 = self.root / "fin_opt"
        d6.mkdir()
        (d6 / "projects.csv").write_text("project_id,cost,benefit\nP1,3,10\nP2,4,14\nP3,5,16\n", encoding="utf-8")
        reqs6 = ["Maximize total utility within budget of 7."] * 10 + [
            "Select best possible portfolio without budget.",
            "Determine tariff from missing contractual schedule.",
        ]
        _, _, st6, res6 = self._run_api("FinOpt", d6, reqs6)
        self.assertEqual(st6["counts"], {"PASS": 10, "REVIEW": 2})
        self.assertEqual(res6[0]["output"][0]["value"], "24")  # P1(10)+P2(14) = 24

        # Verify StrategyRepository recorded reuse hits
        repo_stats = self.client.get("/api/strategies/repository").json()
        self.assertGreater(len(repo_stats["strategies"]), 0)
        self.assertGreater(repo_stats["hits"], 0)

    def test_heldout_unseen_generalization_and_false_pass_prevention(self):
        d = self.root / "heldout_net"
        d.mkdir()
        (d / "links.csv").write_text("origin,destination,latency\nN1,N2,5\nN2,N3,7\nN1,N3,20\n", encoding="utf-8")
        _, _, st, res = self._run_api("HeldoutNet", d, [
            "Find shortest path from N1 to N3.",
            "Find shortest path from N1 to N99.",
        ])
        self.assertEqual(st["counts"], {"PASS": 1, "REVIEW": 1})
        self.assertEqual(res[0]["output"][0]["value"], "12")
        self.assertEqual(res[1]["status"], "REVIEW")


if __name__ == "__main__":
    unittest.main()
