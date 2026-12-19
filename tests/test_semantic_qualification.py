import unittest
from dsia_product.semantic import verify_semantics

class SemanticTests(unittest.TestCase):
    def test_wrong_plan_rejected(self):
        schema={"tables":{"events.csv":{"columns":["state","region","units"],"profiles":{"state":{"numeric":False},"region":{"numeric":False},"units":{"numeric":True}}}},"joins":[]}
        req={"text":"From events.csv, count records where state = approved grouped by region."}
        plan={"file":"events.csv","operation":"count","filters":{"state":"approved"},"group_by":["region"]}
        self.assertEqual(verify_semantics(req,plan,schema)[0],"PASS")
        for changed in ({"operation":"sum"},{"filters":{"state":"rejected"}},{"group_by":[]}):
            self.assertEqual(verify_semantics(req,{**plan,**changed},schema)[0],"REVIEW")
