"""Check the overlapping crop trial using separately queried rows."""
import json
from decimal import Decimal
from metric_assertions import verify_metrics
def verify(sql,r,row,receipt,hashes):
 d=lambda v:Decimal(str(v));data={k:json.loads(v) if k.endswith("_json") else v for k,v in row.items()};errors=[]
 def need(v,msg):
  if not v:errors.append(msg)
 if hashes.get(receipt["asset"])!=receipt["asset_sha256"]:return ["crop asset hash mismatch"]
 a,b=data["comparisons_json"];assign=sql.all("SELECT * FROM ab_tests.ab_tests WHERE comparison_id=? AND reported_on<=? ORDER BY arm_id",a["comparison_id"],r["as_of"])
 need(len(assign)>=3 and all("no cross-list receipt or shopper key" in x["assignment_method"].lower() for x in assign),"explicit overlapping population")
 positions=[]
 for x in assign:
  p=sql.first("SELECT d.*,s.eligible,s.max_spend_usd AS scope_cap,a.media_path,a.ad_copy,a.cta FROM delivery_report.delivery_report d JOIN case_scopes.case_scopes s USING(scope_id) JOIN ads.ads a USING(ad_id) WHERE delivery_id=?",x["delivery_id"]);positions.append(p)
  need(p["media_path"]==receipt["asset"],"shared asset")
 errors.extend(verify_metrics(sql,r,data,positions))
 eligible=[p for p in positions if p["eligible"]];need(len(eligible)==2,"two eligible lines")
 c=positions[0];need(c["eligible"] and all(x["arm_id"]==assign[0]["arm_id"] for x in assign[:1]),"incumbent scope")
 l=sql.limits(c,r["as_of"])[0];need("top 76% of its height" in l["reason"],"current crop")
 amount=min(d(r["budget_usd"]),d(c["scope_cap"]),d(l["max_spend_usd"]))
 expected=[(c["ad_id"],c["scope_id"],amount)]
 actual=[(x["ad_variant_id"],x["scope"]["scope_id"],d(x["allocation_usd"])) for x in data["allocations_json"]];need(actual==expected and d(row["unallocated_budget_usd"])+amount==d(r["budget_usd"]),"incumbent booking")
 need("deduplicate" in b["decision_rule"] and b["varied"]==["opening line"] and "approved crop" in b["held_fixed"],"independent follow-up")
 need("top 76%" in row["rationale"] and "do not sum" in row["rationale"],"crop and overlap explanation")
 return errors
