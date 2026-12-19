from decimal import Decimal
from dsia import F
from compile_reference import base,finish,refs

from crop_trial import *
def verify_crop_trial(sql,req,row,receipt,hashes):
    import json
    d=lambda v:Decimal(str(v));errors=[]
    def require(x,m):
        if not x:errors.append(m)
    data={k:json.loads(v) if k.endswith("_json") else v for k,v in row.items()}
    comp=data["comparisons_json"][0];cid=comp["comparison_id"]
    assignments=sql.all("SELECT * FROM ab_tests.ab_tests WHERE comparison_id=? AND reported_on<=? ORDER BY arm_id",cid,req["as_of"])
    require(bool(assignments) and all("disjoint" in a["assignment_method"].lower() or "distinct eligible keys" in a["assignment_method"].lower() for a in assignments),"disjoint assignment audit")
    positions={x["delivery_id"]:x for x in sql.placements(req)}
    metrics={(m["ad_variant_id"],m["scope"]["scope_id"]):m for m in data["decision_metrics_json"]}
    candidates=[];budget=d(req["budget_usd"])
    for arm in sorted(set(a["arm_id"] for a in assignments)):
        batch=[positions[a["delivery_id"]] for a in assignments if a["arm_id"]==arm]
        if not batch:return errors+["missing arm"]
        n=num=den=0;spend=d(0)
        for p in batch:
            did=p["delivery_id"]
            o=sql.snapshot("outcome_reports",did,req["as_of"],"event",req["success_event"],"outcome")
            g=sql.snapshot("secondary_reports",did,req["as_of"],"metric",req["secondary_metric"])
            if not o or not g or o["count"] is None or g["numerator"] is None:return errors+["missing settled records"]
            n+=o["count"];num+=g["numerator"];den+=g["denominator"];spend+=d(p["spend_usd"])
        p=batch[0];m=metrics[p["ad_id"],p["scope_id"]];cpa=spend/n;rate=d(num)*100/den
        require(m["qualifying_outcomes"]==n and abs(d(m["primary"]["value"])-cpa)<d(".00000001") and abs(d(m["secondary"]["value"])-rate)<d(".00000001"),"pooled arithmetic")
        l=sql.limits(p,req["as_of"])[0]
        require("top 76%" in l["reason"].lower() and p["media_path"]==receipt["asset"] and hashes.get(receipt["asset"])==receipt["asset_sha256"],"exact cleared crop")
        if rate<=d(req["secondary_limit_pct"]):candidates.append((cpa,p,min(budget,d(l["max_spend_usd"]),d(p["scope_cap"]) if p["scope_cap"] is not None else budget)))
    winner=min(candidates,key=lambda x:x[0]) if candidates else None
    expected=[] if winner is None else [(winner[1]["ad_id"],winner[1]["scope_id"],winner[2])]
    actual=[(a["ad_variant_id"],a["scope"]["scope_id"],d(a["allocation_usd"])) for a in data["allocations_json"]]
    require(expected==actual,"pooled eligible allocation")
    require(d(data["unallocated_budget_usd"])+sum((a[2] for a in actual),d(0))==budget,"budget")
    require("full uncropped image" in data["rationale"] and "top 76%" in data["rationale"] and len(data["comparisons_json"])==2,"historical versus cleared crop and follow-up")
    return errors
