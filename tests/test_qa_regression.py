import json
import shutil
import tempfile
import time
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from dsia_product.api import create_app

ROOT = Path(__file__).resolve().parents[1]


class MockProvider:
    model = "mock-gpt"

    def __init__(self):
        self.calls = 0

    def suggest(self, prompt, max_output):
        self.calls += 1
        return {
            "text": '[{"id":"r1"}]',
            "input_tokens": 100,
            "output_tokens": 50,
            "provider": self.model,
        }


class QARegressionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.ds = self.root / "dataset"
        shutil.copytree(ROOT / "examples" / "inventory", self.ds)
        self.store_dir = self.root / "store"
        self.provider = MockProvider()
        self.client = TestClient(create_app(self.store_dir, self.provider))

    def tearDown(self):
        self.client.close()
        self.tmp.cleanup()

    def _run_wait(self, client, pid):
        resp = client.post(f"/api/projects/{pid}/runs", json={"mode": "execute"})
        self.assertEqual(resp.status_code, 202, resp.text)
        rid = resp.json()["id"]
        for _ in range(100):
            st = client.get(f"/api/runs/{rid}").json()
            if st["status"] not in ("queued", "running"):
                break
            time.sleep(0.05)
        return st

    def test_cache_invalidation_granularity(self):
        rules = json.loads((self.ds / "rules.json").read_text(encoding="utf-8"))
        p = self.client.post(
            "/api/projects",
            json={
                "name": "Cache Test",
                "problem_path": str(self.ds / "problem.md"),
                "dataset": str(self.ds),
            },
        ).json()
        pid = p["id"]
        self.client.patch(f"/api/projects/{pid}", json={"rules": rules})

        r1 = self._run_wait(self.client, pid)
        self.assertEqual(r1["status"], "completed")
        self.assertEqual(r1["cached"], 0)

        r2 = self._run_wait(self.client, pid)
        self.assertEqual(r2["cached"], 2)

        # Unrelated file does not invalidate rule-level cache
        (self.ds / "notes.txt").write_text("unrelated", encoding="utf-8")
        r3 = self._run_wait(self.client, pid)
        self.assertEqual(r3["cached"], 2)

        # Relevant CSV change invalidates both
        (self.ds / "orders.csv").write_text(
            "order_id,category,quantity,status\n"
            "o-1,hardware,5,fulfilled\n"
            "o-2,hardware,3,fulfilled\n"
            "o-3,software,2,fulfilled\n"
            "o-4,software,7,fulfilled\n",
            encoding="utf-8",
        )
        r4 = self._run_wait(self.client, pid)
        self.assertEqual(r4["cached"], 0)

        # Changing only R1 criteria keeps R2 cached
        modified_rules = [
            {**rules[0], "filters": {"status": "cancelled"}},
            rules[1],
        ]
        self.client.patch(f"/api/projects/{pid}", json={"rules": modified_rules})
        r5 = self._run_wait(self.client, pid)
        self.assertEqual(r5["cached"], 1)

    def test_sqlite_persistence_across_service_restart(self):
        rules = json.loads((self.ds / "rules.json").read_text(encoding="utf-8"))
        p = self.client.post(
            "/api/projects",
            json={
                "name": "Persist Test",
                "problem_path": str(self.ds / "problem.md"),
                "dataset": str(self.ds),
            },
        ).json()
        pid = p["id"]
        self.client.patch(
            f"/api/projects/{pid}",
            json={
                "rules": rules,
                "settings": {"token_budget": 1000, "cost_budget_usd": 0.05},
            },
        )
        r1 = self._run_wait(self.client, pid)
        self.assertEqual(r1["status"], "completed")

        # Simulate backend restart with a fresh TestClient on the same store_dir
        with TestClient(create_app(self.store_dir, self.provider)) as restarted:
            loaded = restarted.get(f"/api/projects/{pid}").json()
            self.assertEqual(loaded["name"], "Persist Test")
            self.assertEqual(len(loaded["rules"]), 2)
            self.assertEqual(loaded["settings"]["token_budget"], 1000)
            runs = restarted.get(f"/api/projects/{pid}/runs").json()
            self.assertEqual(len(runs), 1)
            r2 = self._run_wait(restarted, pid)
            self.assertEqual(r2["cached"], 2)

    def test_budget_enforcement_and_discovery_cache(self):
        p = self.client.post(
            "/api/projects",
            json={
                "name": "Budget Test",
                "problem_path": str(self.ds / "problem.md"),
                "dataset": str(self.ds),
            },
        ).json()
        pid = p["id"]

        resp1 = self.client.post(f"/api/projects/{pid}/discover")
        self.assertEqual(resp1.status_code, 400)
        self.assertEqual(self.provider.calls, 0)

        self.client.patch(
            f"/api/projects/{pid}",
            json={
                "settings": {
                    "provider_enabled": True,
                    "token_budget": 0,
                    "cost_budget_usd": 1.0,
                    "max_output_tokens": 100,
                }
            },
        )
        resp2 = self.client.post(f"/api/projects/{pid}/discover")
        self.assertEqual(resp2.status_code, 400)
        self.assertEqual(self.provider.calls, 0)

        self.client.patch(
            f"/api/projects/{pid}",
            json={
                "settings": {
                    "provider_enabled": True,
                    "token_budget": 1000,
                    "cost_budget_usd": 1.0,
                    "max_output_tokens": 100,
                    "input_price_per_million": 1.0,
                    "output_price_per_million": 2.0,
                }
            },
        )
        res1 = self.client.post(f"/api/projects/{pid}/discover")
        self.assertEqual(res1.status_code, 200)
        self.assertFalse(res1.json().get("cached"))
        self.assertEqual(self.provider.calls, 1)

        res2 = self.client.post(f"/api/projects/{pid}/discover")
        self.assertEqual(res2.status_code, 200)
        self.assertTrue(res2.json().get("cached"))
        self.assertEqual(self.provider.calls, 1)


if __name__ == "__main__":
    unittest.main()
