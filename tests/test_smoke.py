import unittest, tempfile, time, json, csv, shutil, os, zipfile, io
from pathlib import Path
from fastapi.testclient import TestClient
from dsia_product.api import create_app

ROOT=Path(__file__).resolve().parents[1]
class FakeProvider:
    model="local-fake"
    calls=0
    def suggest(self,prompt,max_output):
        self.calls+=1
        return {"text":"[]","input_tokens":20,"output_tokens":2,"provider":self.model}

class Smoke(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.fixture=self.root/"dataset";shutil.copytree(ROOT/"examples"/"inventory",self.fixture)
        self.fake=FakeProvider();self.app=create_app(self.root/"store",self.fake);self.client=TestClient(self.app)
        self.project=self.client.post("/api/projects",json={"name":"Smoke","problem_path":str(self.fixture/"problem.md"),"dataset":str(self.fixture)}).json()
        self.pid=self.project["id"];self.base="/api/projects/"+self.pid
    def tearDown(self):self.client.close();self.tmp.cleanup()
    def run_job(self,mode="execute"):
        resp=self.client.post(self.base+"/runs",json={"mode":mode})
        self.assertEqual(resp.status_code,202,resp.text);rid=resp.json()["id"]
        for _ in range(200):
            state=self.client.get("/api/runs/"+rid).json()
            if state["status"] not in {"queued","running"}:break
            time.sleep(.025)
        self.assertEqual(state["status"],"completed",state)
        return state,self.client.get("/api/runs/"+rid+"/results").json()
    def test_product_workflow(self):
        self.assertEqual(self.client.get("/api/health").json()["status"],"ok")
        inv=self.client.post(self.base+"/inspect").json();self.assertEqual(len(inv["files"]),3)
        e=self.client.get(self.base+"/evidence",params={"path":"orders.csv"}).json();self.assertEqual(e["rows"],4)
        self.assertEqual(self.client.get(self.base+"/evidence",params={"path":"../outside"}).status_code,400)
        rules=json.loads((self.fixture/"rules.json").read_text(encoding="utf-8-sig"))
        self.assertEqual(self.client.patch(self.base,json={"rules":rules}).status_code,200)
        _,analysis=self.run_job("analyze");self.assertEqual([r["status"] for r in analysis],["ANALYZED","ANALYZED"])
        run,items=self.run_job();self.assertEqual([x["status"] for x in items],["PASS","PASS"])
        self.assertEqual(items[0]["output"],[{"group":[],"value":"3"}])
        self.assertEqual(items[1]["output"],[{"group":["hardware"],"value":"8"},{"group":["software"],"value":"2"}])
        again,_=self.run_job();self.assertEqual(again["cached"],2)
        (self.fixture/"unrelated.txt").write_text("unrelated source",encoding="utf-8")
        unaffected,_=self.run_job();self.assertEqual(unaffected["cached"],2)
        with (self.fixture/"orders.csv").open("a",encoding="utf-8") as f:f.write("o-5,hardware,4,fulfilled\n")
        updated,items=self.run_job();self.assertEqual(updated["cached"],0);self.assertEqual(items[0]["output"][0]["value"],"4")
        candidate=self.root/"candidate.csv"
        with candidate.open("w",newline="",encoding="utf-8") as f:
            writer=csv.DictWriter(f,fieldnames=["rule_id","values_json"]);writer.writeheader()
            for i,item in enumerate(items):writer.writerow({"rule_id":item["id"],"values_json":json.dumps([{"group":[],"value":"999"}] if i==0 else item["output"])})
        self.assertEqual(self.client.post(self.base+"/import-results",json={"path":str(candidate)}).status_code,200)
        imported,items=self.run_job("verify_import");self.assertEqual([x["status"] for x in items],["FAIL","PASS"])
        output=self.client.get("/api/runs/"+imported["id"]+"/output.csv");self.assertEqual(output.status_code,200)
        handoff=self.client.get(self.base+"/handoff/"+imported["id"]);self.assertEqual(handoff.status_code,200)
        with zipfile.ZipFile(io.BytesIO(handoff.content)) as z:self.assertTrue({"START_HERE.md","PROBLEM.md","STRATEGIES.json","REFERENCE_ASSERTIONS.json","BLOCKERS.json","backend/dsia_product/rules.py"}<=set(z.namelist()))
        self.assertEqual(create_app(self.root/"store").state.service.store.run(imported["id"])["status"],"completed")
    def test_budget_and_cache(self):
        self.assertEqual(self.client.post(self.base+"/discover").status_code,400)
        self.assertEqual(self.fake.calls,0)
        self.client.patch(self.base,json={"settings":{"provider_enabled":True,"token_budget":10,"cost_budget_usd":1}})
        self.assertEqual(self.client.post(self.base+"/discover").status_code,400);self.assertEqual(self.fake.calls,0)
        self.client.patch(self.base,json={"settings":{"token_budget":10000,"cost_budget_usd":1,"input_price_per_million":1,"output_price_per_million":2}})
        self.assertEqual(self.client.post(self.base+"/discover").status_code,200)
        self.assertTrue(self.client.post(self.base+"/discover").json()["cached"]);self.assertEqual(self.fake.calls,1)
        usage=self.client.get(self.base+"/usage").json();self.assertEqual(usage["reported_tokens"],22);self.assertAlmostEqual(usage["calculated_cost_usd"],0.000024)
    def test_cancellation_and_resume(self):
        import threading
        from unittest.mock import patch
        from dsia_product import rules as core_rules
        configured=json.loads((self.fixture/"rules.json").read_text(encoding="utf-8-sig"))
        self.client.patch(self.base,json={"rules":configured})
        entered=threading.Event();release=threading.Event();original=core_rules.execute
        def delayed(*args):
            entered.set();release.wait(3);return original(*args)
        with patch.object(core_rules,"execute",delayed):
            started=self.client.post(self.base+"/runs",json={"mode":"execute"}).json()
            self.assertTrue(entered.wait(3))
            self.client.post("/api/runs/"+started["id"]+"/cancel")
            release.set()
            for _ in range(100):
                state=self.client.get("/api/runs/"+started["id"]).json()
                if state["status"]=="cancelled":break
                time.sleep(.025)
            self.assertEqual(state["status"],"cancelled",state)
            self.assertEqual(state["progress"],1)
        resumed,_=self.run_job();self.assertEqual(resumed["cached"],1)
    def test_unsupported(self):
        # Supported inventory requirements are now autonomously discovered
        _, items = self.run_job()
        self.assertEqual([r["status"] for r in items], ["PASS", "PASS"])
        # Genuinely unsupported / missing-evidence requirement remains REVIEW
        p2 = self.client.post("/api/projects", json={
            "name": "Unsupported",
            "problem": "Determine total monetary compensation owed using contractual SLA.",
            "dataset": str(self.fixture),
        }).json()
        resp = self.client.post(f"/api/projects/{p2['id']}/runs", json={"mode": "execute"})
        rid = resp.json()["id"]
        for _ in range(100):
            st = self.client.get(f"/api/runs/{rid}").json()
            if st["status"] not in {"queued", "running"}: break
            time.sleep(0.025)
        items2 = self.client.get(f"/api/runs/{rid}/results").json()
        self.assertEqual([r["status"] for r in items2], ["REVIEW"])

if __name__=="__main__":unittest.main()
