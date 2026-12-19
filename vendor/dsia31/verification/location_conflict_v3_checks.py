import json,re
from decimal import Decimal
from dsia import F
from metric_assertions import verify_metrics
from compile_reference import base,finish,refs,metric
from algorithms import union_count_bounds

from location_conflict_v3 import *
def verify(sql,r,row,receipt,hashes,family):
 issues=[]
 def need(x,m):
  if not x:issues.append(m)
 data={k:json.loads(v) if k.endswith("_json") else v for k,v in row.items()};d=lambda n:Decimal(str(n))
 issues.extend(verify_metrics(sql,r,data,sql.placements(r)))
 need(hashes.get(receipt["asset"])==receipt["asset_sha256"],"source hash")
 actual=[(a["ad_variant_id"],a["scope"]["scope_id"],d(a["allocation_usd"])) for a in data["allocations_json"]]
 if family=="explicit_location_conflict":
  pp=sql.placements(r);need(len(pp)==2 and any(p["media_path"]==receipt["asset"] and "Nashik" in p["ad_copy"] for p in pp) and any("Parbhani" in p["ad_copy"] for p in pp),"current location conflict")
  need(not actual and d(row["unallocated_budget_usd"])==d(r["budget_usd"]),"hold all funding")
  return issues
 cc=data["comparisons_json"][0];assign=sql.all("SELECT * FROM ab_tests.ab_tests WHERE comparison_id=? AND reported_on<=? ORDER BY arm_id",cc["comparison_id"],r["as_of"])
 need(len(assign)>=3 and all("random" in a["assignment_method"].lower() for a in assign),"assigned arms")
 ids=[a["delivery_id"] for a in assign if a["arm_id"]==cc["arms"][1]];n=[];num=[];den=[];spend=d(0)
 for did in ids:
  p=sql.first("SELECT * FROM delivery_report.delivery_report WHERE delivery_id=?",did)
  o=sql.snapshot("outcome_reports",did,r["as_of"],"event",r["success_event"],"outcome");g=sql.snapshot("secondary_reports",did,r["as_of"],"metric",r["secondary_metric"])
  n.append(o["count"]);num.append(g["numerator"]);den.append(g["denominator"]);spend+=d(p["spend_usd"])
 b=cc["conditional_treatment_bounds"];need(b["reported_sum"]==sum(n) and b["unique_outcome_lower"]==max(n) and b["conditional_only"] and abs(d(b["conditional_cpa"])-spend/sum(n))<d(".00000001") and abs(d(b["guardrail_upper_bound_pct"])-d(sum(num))*100/max(den))<d(".00000001"),"conditional count/rate bounds")
 first=next(a["delivery_id"] for a in assign if a["arm_id"]==cc["arms"][0]);p=next(x for x in sql.placements(r) if x["delivery_id"]==first);g=sql.snapshot("secondary_reports",first,r["as_of"],"metric",r["secondary_metric"])
 expected=[]
 if "top 76% of the image" in r["question"].lower():
  need(d(g["numerator"])*100/g["denominator"]<=d(r["secondary_limit_pct"]),"control guardrail")
  expected=[(p["ad_id"],p["scope_id"],min(d(r["budget_usd"]),d(p["scope_cap"])))]
 need(actual==expected,"crop permitted or full image locked")
 need(d(row["unallocated_budget_usd"])+sum((a[2] for a in actual),d(0))==d(r["budget_usd"]),"budget")
 return issues
