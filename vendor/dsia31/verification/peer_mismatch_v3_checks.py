import re,json
from decimal import Decimal
from dsia import F
from creative_rules import peer_edit
from metric_assertions import verify_metrics
from compile_reference import base,finish,refs,metric
from constraints_v3 import rollout,metrics,all_refs

from peer_mismatch_v3 import *
def verify_peer(sql,r,row,ideas,asset_hashes):
 errors=[]
 def need(v,m):
  if not v:errors.append(m)
 d=lambda n:Decimal(str(n));data={k:json.loads(v) if k.endswith("_json") else v for k,v in row.items()};q=r["question"];pp=sql.placements(r)
 rec=data["creative_recommendations_json"][0];ad=sql.first("SELECT * FROM ads.ads WHERE ad_id=?",rec["source_id"])
 if not ad or ad["ad_source"]!="peer":return ["peer source invalid"]
 receipt=ideas.get(ad["media_path"])
 need(bool(receipt and asset_hashes.get(ad["media_path"])==receipt["sha256"] and rec["reference"]==receipt["observation"]),"peer image evidence")
 cited={x["source_id"] for x in data["evidence_refs_json"]};need(ad["ad_id"] in cited,"peer citation")
 if "engagement target" in q:
  did=re.search(r"Use (delivery_\d+) as the reference extract",q)[1];named=sql.first("SELECT d.*,a.brand FROM delivery_report.delivery_report d JOIN ads.ads a USING(ad_id) WHERE delivery_id=?",did)
  need(named and named["brand"]!=ad["brand"],"actual reference mismatch")
  bm=next((m.get("engagement_evidence") for m in data["decision_metrics_json"] if "engagement_evidence" in m),None)
  need(bool(bm and bm["named_reference_del"]==did and not bm["comparable"]),"no unsupported target")
  e=sql.snapshot("outcome_reports",did,r["as_of"],"event","outbound_click")
  need(e and e["report_id"] in cited and bm["named_reference_count"]==e["count"] and abs(d(bm["named_reference_rate"])-d(e["count"])*100/d(named["impressions"]))<d(".00000001"),"reference ratio")
 errors.extend(verify_metrics(sql,r,data,pp))
 candidates=[]
 for p in pp:
  o=sql.snapshot("outcome_reports",p["delivery_id"],r["as_of"],"event",r["success_event"],"outcome");g=sql.snapshot("secondary_reports",p["delivery_id"],r["as_of"],"metric",r["secondary_metric"])
  if o and o["count"] and g and g["numerator"] is not None and d(g["numerator"])*100/g["denominator"]<=d(r["secondary_limit_pct"]):
   candidates.append((d(p["spend_usd"])/o["count"],p))
 if not candidates:return errors+["no confirmed campaign allocation"]
 winner=min(candidates,key=lambda x:x[0])[1];limits=sql.limits(winner,r["as_of"]);cap=min([d(r["budget_usd"]),d(winner["scope_cap"]) if winner["scope_cap"] is not None else d(r["budget_usd"])]+[d(l["max_spend_usd"]) for l in limits[:1] if l["max_spend_usd"] is not None])
 actual=[(a["ad_variant_id"],a["scope"]["scope_id"],d(a["allocation_usd"])) for a in data["allocations_json"]]
 need(actual==[(winner["ad_id"],winner["scope_id"],cap)],"client-only allocation");need(d(row["unallocated_budget_usd"])+cap==d(r["budget_usd"]),"budget")
 return errors
