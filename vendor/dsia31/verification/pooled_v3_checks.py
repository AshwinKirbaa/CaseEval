import json
from decimal import Decimal
from dsia import F
from compile_reference import base,finish,refs

from pooled_v3 import *
def verify_pooled(sql,r,row):
 d=lambda v:Decimal(str(v));data={k:json.loads(v) if k.endswith("_json") else v for k,v in row.items()};errors=[]
 def need(x,m):
  if not x:errors.append(m)
 comp=data["comparisons_json"][0];assign=sql.all("SELECT * FROM ab_tests.ab_tests WHERE comparison_id=? AND reported_on<=?",comp["comparison_id"],r["as_of"]);mode=classify(assign)
 if not mode:return ["assignment audit not decisive"]
 allarms=sorted(set(a["arm_id"] for a in assign));need(comp["arms"]==allarms,"arm coverage")
 pp={}
 for a in assign:
  did=a["delivery_id"];p=sql.first("SELECT d.*,s.eligible,s.max_spend_usd AS scope_cap,ad.ad_copy,ad.cta,ad.media_path FROM delivery_report.delivery_report d JOIN case_scopes.case_scopes s USING(scope_id) JOIN ads.ads ad USING(ad_id) WHERE delivery_id=?",did)
  o=sql.snapshot("outcome_reports",did,r["as_of"],"event",r["success_event"],"outcome");g=sql.snapshot("secondary_reports",did,r["as_of"],"metric",r["secondary_metric"])
  if not p or not o or not g:return errors+["source missing"]
  pp[did]=(p,o,g)
 candidates=[]
 for m in data["decision_metrics_json"]:
  ids=m["delivery_ids"];selected=[pp[x] for x in ids]
  n=sum(o["count"] for _,o,_ in selected) if all(o["count"] is not None for _,o,_ in selected) else None;spend=sum((d(p["spend_usd"]) for p,_,_ in selected),d(0))
  num=sum(g["numerator"] for _,_,g in selected);den=sum(g["denominator"] for _,_,g in selected);rate=d(100*num)/den;cpa=spend/n if n else None
  need(m["qualifying_outcomes"]==n and abs(d(m["secondary"]["value"])-rate)<d(".00000001") and (m["primary"]["value"] is None if cpa is None else abs(d(m["primary"]["value"])-cpa)<d(".00000001")),"grouped metrics")
  if mode=="contaminated":need(len(ids)==1,"do not pool contaminated arm")
  if n and rate<=d(r["secondary_limit_pct"]) and all(p["eligible"] for p,_,_ in selected) and (mode!="contaminated" or ids==[a["delivery_id"] for a in assign if a["arm_id"]==allarms[0]]):
   candidates.append((cpa,selected[0][0]))
 need({x for m in data["decision_metrics_json"] for x in m["delivery_ids"]}==set(pp),"all delivery records")
 winner=min(candidates,key=lambda z:z[0])[1] if candidates else None
 expected=[] if not winner else [(winner["ad_id"],winner["scope_id"],min(d(r["budget_usd"]),d(winner["scope_cap"]) if winner["scope_cap"] is not None else d(r["budget_usd"])))]
 actual=[(x["ad_variant_id"],x["scope"]["scope_id"],d(x["allocation_usd"])) for x in data["allocations_json"]];need(actual==expected,"funding under assignment validity")
 need(d(row["unallocated_budget_usd"])+sum((x[2] for x in actual),d(0))==d(r["budget_usd"]),"budget")
 return errors
