import re
from decimal import Decimal
from dsia import F
from creative_rules import next_edit
from compile_reference import base,finish,refs,metric

from request_approval import *
def verify_request_approval(sql,req,row,receipts,hashes):
    import json
    issues=[];d=lambda v:Decimal(str(v))
    def require(x,m):
        if not x:issues.append(m)
    match=APPROVAL.search(req["question"])
    if not match:return ["request pattern"]
    required=match[1].lower()
    data={k:json.loads(v) if k.endswith("_json") else v for k,v in row.items()}
    positions=sql.placements(req);metrics={(m["ad_variant_id"],m["scope"]["scope_id"]):m for m in data["decision_metrics_json"]}
    if len(positions)!=2 or len(metrics)!=2:return ["two complete eligible candidates required"]
    candidates=[];approved_ids=[];citations={r["source_id"] for r in data["evidence_refs_json"]}
    for p in positions:
        aid,sid,did=p["ad_id"],p["scope_id"],p["delivery_id"]
        found=[r for r in receipts if r["asset"]==p["media_path"] and r["ad_copy"]==p["ad_copy"] and r["cta"]==p["cta"] and (not r["asset"] or hashes.get(r["asset"])==r["asset_sha256"])]
        if len(found)!=1:return ["creative binding failed"]
        r=found[0];allowed=required in r["approved_requirements"]
        if allowed:approved_ids.append(aid)
        m=metrics[(aid,sid)];a=m["creative_clearance"]
        require(a["approved"] is allowed and a["observation"]==r["observation"] and aid in citations,"approved cue binding")
        o=sql.snapshot("outcome_reports",did,req["as_of"],"event",req["success_event"],"outcome");g=sql.snapshot("secondary_reports",did,req["as_of"],"metric",req["secondary_metric"])
        if not o or not g or not o["count"] or g["numerator"] is None:return issues+["missing numeric evidence"]
        primary=d(p["spend_usd"])/d(o["count"]) if req["objective"]=="cost_per_outcome" else d(o["count"]) if req["objective"]=="max_confirmed_outcomes" else d(o["count"])*(d(req["outcome_value_usd"])-d(req["incentive_cost_usd"] or 0))-d(p["spend_usd"]);rate=d(g["numerator"])*100/d(g["denominator"]);lim=d(req["secondary_limit_pct"])
        passed={"<=":rate<=lim,">=":rate>=lim,"<":rate<lim,">":rate>lim}[req["secondary_operator"]]
        require(abs(d(m["primary"]["value"])-primary)<d(".00000001") and abs(d(m["secondary"]["value"])-rate)<d(".00000001") and m["secondary"]["meets_limit"] is passed,"metric verification")
        require({o["report_id"],g["report_id"]}<=citations,"source citations")
        if allowed and passed and (req["objective"]!="net_value" or primary>0):
            cap=min(d(req["budget_usd"]),d(p["scope_cap"]) if p["scope_cap"] is not None else d(req["budget_usd"]))
            if cap>0:candidates.append((aid,sid,cap))
    actual=[(a["ad_variant_id"],a["scope"]["scope_id"],d(a["allocation_usd"])) for a in data["allocations_json"]]
    require(len(approved_ids)==1 and actual==candidates,"request-approved placement allocation")
    require(d(data["unallocated_budget_usd"])+sum((a[2] for a in actual),d(0))==d(req["budget_usd"]),"budget")
    rec=data["creative_recommendations_json"];comp=data["comparisons_json"]
    require(len(rec)==1 and rec[0]["ad_variant_id"] in approved_ids and len(comp)==1 and comp[0]["status"]=="proposed" and "approved cue" in comp[0]["held_fixed"] and len(comp[0]["varied"])==1,"approved cue preserved in future test")
    return issues
