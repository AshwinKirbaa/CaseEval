import json
from decimal import Decimal
from dsia import F
from creative_rules import next_edit
from compile_reference import base,finish,refs,metric

from visual_v3 import *
def verify_visual(sql,r,row,receipts,hashes):
 errors=[]
 def need(v,m):
  if not v:errors.append(m)
 d=lambda n:Decimal(str(n));data={k:json.loads(v) if k.endswith("_json") else v for k,v in row.items()}
 pp=sql.placements(r);mm={(m["ad_variant_id"],m["scope"]["scope_id"]):m for m in data["decision_metrics_json"]};cited={x["source_id"] for x in data["evidence_refs_json"]}
 if len(pp)!=2 or len(mm)!=2:return ["two candidates needed"]
 expected=[];approved=[];observed=[]
 for p in pp:
  did=p["delivery_id"];ls=sql.limits(p,r["as_of"])
  if not ls:return ["current signed terms unavailable"]
  l=ls[0];assets=p["media_path"].splitlines() if p["media_path"] else []
  window=sql.db.execute("SELECT min(segment_start_ms),max(segment_end_ms) FROM video_segment_metrics.video_segment_metrics WHERE delivery_id=? AND reported_on<=?",(did,r["as_of"])).fetchone()
  matches=[x for x in receipts if x["rule_fragment"].casefold() in l["reason"].casefold() and assets==x["assets"] and all(hashes.get(a)==h for a,h in x["asset_hashes"].items()) and (x["window"] is None or list(window)==x["window"]) and (not x["copy_contains"] or x["copy_contains"] in p["ad_copy"]) and (x["cta"] is None or x["cta"]==p["cta"])]
  if len(matches)!=1:return ["ambiguous visual receipt"]
  x=matches[0];m=mm[p["ad_id"],p["scope_id"]];need(m["creative_clearance"]["approved"]==x["approved"] and m["creative_clearance"]["observation"]==x["observation"] and l["limit_id"] in cited,"exact receipt")
  o=sql.snapshot("outcome_reports",did,r["as_of"],"event",r["success_event"],"outcome");g=sql.snapshot("secondary_reports",did,r["as_of"],"metric",r["secondary_metric"])
  if not o or not g or not o["count"] or g["numerator"] is None:return errors+["unsettled metric"]
  cpa=d(p["spend_usd"])/o["count"];rate=d(g["numerator"])*100/g["denominator"];passed=rate<=d(r["secondary_limit_pct"])
  need(abs(d(m["primary"]["value"])-cpa)<d(".00000001") and abs(d(m["secondary"]["value"])-rate)<d(".00000001") and m["secondary"]["meets_limit"]==passed,"numerical metric")
  need({o["report_id"],g["report_id"]}<=cited,"source IDs")
  if x["approved"]:
   approved.append(p["ad_id"])
   if passed:expected.append((p["ad_id"],p["scope_id"],min(d(r["budget_usd"]),d(l["max_spend_usd"]),d(p["scope_cap"]) if p["scope_cap"] is not None else d(r["budget_usd"]))))
  observed.append((p,x))
 actual=[(x["ad_variant_id"],x["scope"]["scope_id"],d(x["allocation_usd"])) for x in data["allocations_json"]]
 need(len(approved)==1 and actual==expected,"only signed approved candidate funded")
 need(d(row["unallocated_budget_usd"])+sum((x[2] for x in actual),d(0))==d(r["budget_usd"]),"budget")
 need(data["creative_recommendations_json"][0]["ad_variant_id"] in approved,"retain approved cue")
 if "report both completed arms" in r["question"].lower():
  cc=data["comparisons_json"]
  if len(cc)!=2:return errors+["completed and proposed arms missing"]
  a,b=observed;changes=[]
  if a[0]["media_path"]!=b[0]["media_path"] or a[1]["window"]!=b[1]["window"]:changes.append("served presentation / playback")
  if a[0]["ad_copy"]!=b[0]["ad_copy"]:changes.append("body-copy language/message")
  if a[0]["cta"]!=b[0]["cta"]:changes.append("CTA")
  need(cc[0]["varied"]==changes and cc[1]["varied"]==["opening copy cue"] and "approved cue" in cc[1]["held_fixed"],"actual changed elements and isolated proposed edit")
  arms=sql.all("SELECT * FROM ab_tests.ab_tests WHERE comparison_id=? AND reported_on<=? ORDER BY arm_id",cc[0]["comparison_id"],r["as_of"])
  need(len(arms)==2 and cc[0]["arms"]==[z["arm_id"] for z in arms],"assignment coverage")
  for arm in cc[0]["arm_metrics"]:
   did=arm["delivery_ids"][0];o=sql.snapshot("outcome_reports",did,r["as_of"],"event",r["success_event"],"outcome");g=sql.snapshot("secondary_reports",did,r["as_of"],"metric",r["secondary_metric"])
   need(arm["qualifying_count"]==o["count"] and arm["secondary_numerator"]==g["numerator"] and arm["secondary_denominator"]==g["denominator"],"arm snapshot")
 return errors
