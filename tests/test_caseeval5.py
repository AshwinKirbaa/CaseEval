import json,tempfile,unittest
from pathlib import Path
from dsia_product.service import Service

class FakeProvider:
    model="fixture-provider"
    calls=0
    def suggest(self,prompt,max_output):
        self.calls+=1
        return {"text":"Investigate the unsupported objective.","input_tokens":12,"output_tokens":5,"provider":self.model}

class TestComposableStrategies(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.data=self.root/"data";self.data.mkdir()
        self.provider=FakeProvider()
        self.service=Service(self.root/"store",self.provider)

    def project(self,text,settings=None):
        return self.service.create("New schema",problem=text,dataset=str(self.data),settings=settings)

    def run_case(self,p):
        run=self.service.start(p["id"],background=False)
        self.assertEqual(run["status"],"completed")
        return run,self.service.store.results(run["id"])

    def test_cross_format_counterfactual_and_cache(self):
        file=self.data/"measurements.json"
        file.write_text(json.dumps([{"value":"1.5","weight":2},{"value":"3.5","weight":4}]))
        p=self.project("From measurements.json, calculate weighted mean of value weighted by weight.\nFrom measurements.json, calculate median of value.")
        run,rows=self.run_case(p)
        self.assertEqual([r["status"] for r in rows],["PASS","PASS"])
        self.assertEqual([r["output"][0]["value"] for r in rows],["17/6","5/2"])
        run,_=self.run_case(p);self.assertEqual(run["cached"],2)
        file.write_text(json.dumps([{"value":"1.5","weight":2},{"value":"5.5","weight":4}]))
        run,rows=self.run_case(p)
        self.assertEqual(run["cached"],0)
        self.assertEqual([r["output"][0]["value"] for r in rows],["25/6","7/2"])
        file.write_text(json.dumps([{"value":"5.5","weight":4},{"value":"1.5","weight":2}]))
        _,reordered=self.run_case(p)
        self.assertEqual([r["output"] for r in reordered],[r["output"] for r in rows])

    def test_unsupported_and_independent_candidate_rejection(self):
        file=self.data/"numbers.csv";file.write_text("amount,weight\n2,0\n4,0\n")
        p=self.project("From numbers.csv, calculate weighted mean of amount weighted by weight.\nFrom numbers.csv, calculate variance of amount.\nFrom numbers.csv, calculate median of amount.")
        _,rows=self.run_case(p)
        self.assertEqual([r["status"] for r in rows],["REVIEW","REVIEW","PASS"])
        candidate=self.root/"candidate.csv"
        candidate.write_text('rule_id,values_json\nauto-r3,"[{""group"": [], ""value"": ""999""}]"\n')
        self.service.import_results(p["id"],str(candidate))
        run=self.service.start(p["id"],mode="verify_import",background=False)
        r=self.service.store.results(run["id"])
        self.assertEqual(r[-1]["status"],"FAIL")

    def test_provider_fallback_is_cached_and_advisory(self):
        (self.data/"numbers.csv").write_text("amount\n1\n2\n")
        settings={"provider_enabled":True,"automatic_discovery":True,"token_budget":2000,"cost_budget_usd":1,"max_output_tokens":50,"input_price_per_million":1,"output_price_per_million":1}
        p=self.project("From numbers.csv, calculate variance of amount.",settings)
        _,rows=self.run_case(p)
        self.assertEqual(rows[0]["status"],"REVIEW")
        self.assertEqual(self.provider.calls,1)
        self.assertEqual(rows[0]["provider_advisory"]["status"],"unverified_suggestion")
        _,rows=self.run_case(p)
        self.assertEqual(self.provider.calls,1)
        self.assertTrue(rows[0]["provider_advisory"]["cached"])
