import re
from decimal import Decimal
from dsia import F
from compile_reference import base, finish, refs, metric

from pending_strategy import *
def verify_pending(sql,req,row):
    import json
    issues=[]
    def require(x,m):
        if not x:issues.append(m)
    q=req["question"];h=QUESTION.search(q);shared=SHARED.search(q)
    if not h or h[1].lower() not in HYPOTHESES:return ["unsupported hypothesis"]
    d=lambda n:Decimal(str(n))
    data={k:json.loads(v) if k.endswith("_json") else v for k,v in row.items()}
    citations={r["source_id"] for r in data["evidence_refs_json"]}
    metrics={(m["ad_variant_id"],m["scope"]["scope_id"]):m for m in data["decision_metrics_json"]}
    placements=sql.placements(req)
    require(len(metrics)==len(placements),"placement metric coverage")
    budget=d(req["budget_usd"]);available=budget
    if shared:
        current=sorted((date,d(amount)) for date,amount in CAP.findall(q) if date<=req["as_of"])
        if not current:return ["cutoff shared cap absent"]
        available=min(available,current[-1][1])
    candidates=[];scope_left={}
    for p in placements:
        did=p["delivery_id"];o=sql.snapshot("outcome_reports",did,req["as_of"],"event",req["success_event"],"outcome")
        g=sql.snapshot("secondary_reports",did,req["as_of"],"metric",req["secondary_metric"])
        if not o or not g or not o["count"] or g["numerator"] is None or not g["denominator"]:return issues+["missing settled data"]
        rate=d(g["numerator"])*100/d(g["denominator"]);cpa=d(p["spend_usd"])/d(o["count"])
        threshold=d(req["secondary_limit_pct"]);passed={"<=":rate<=threshold,">=":rate>=threshold,"<":rate<threshold,">":rate>threshold}[req["secondary_operator"]]
        m=metrics.get((p["ad_id"],p["scope_id"]),{})
        require(bool(m) and abs(d(m["primary"]["value"])-cpa)<d(".00000001") and abs(d(m["secondary"]["value"])-rate)<d(".00000001") and m["secondary"]["meets_limit"] is passed,"source metrics")
        require({o["report_id"],g["report_id"]}<=citations,"source citations")
        current=sql.limits(p,req["as_of"])
        if current:
            latest=current[0];require(latest["limit_id"] in citations and latest["reason"]=="Current signed spend clearance for this placement.","current signed clearance")
        if passed:
            if not current:return issues+["passing placement lacks clearance"]
            scope_left[p["scope_id"]]=d(p["scope_cap"]) if p["scope_cap"] is not None else budget
            candidates.append((cpa,p,d(current[0]["max_spend_usd"])))
    expected=[]
    for _,p,cap in sorted(candidates,key=lambda x:x[0]):
        a=min(available,cap,scope_left[p["scope_id"]])
        if a>0:
            expected.append((p["ad_id"],p["scope_id"],a));available-=a;scope_left[p["scope_id"]]-=a
    actual=[(a["ad_variant_id"],a["scope"]["scope_id"],d(a["allocation_usd"])) for a in data["allocations_json"]]
    require(expected==actual,"shared and local cap allocation")
    require(d(data["unallocated_budget_usd"])+sum((x[2] for x in actual),d(0))==budget,"budget")
    comparisons=data["comparisons_json"];creative=data["creative_recommendations_json"]
    if len(comparisons)!=1 or len(creative)!=1:return issues+["pending hypothesis not addressed"]
    c=comparisons[0]
    required_target=shared[2] if shared else expected[0][0] if expected else None
    require(c["test_ad_variant_id"]==required_target and creative[0]["ad_variant_id"]==required_target,"target variant")
    require(c["approval_status"]=="pending" and c["status"]=="proposed" and c["comparison_id"] is None,"approval state")
    element,control,treatment=HYPOTHESES[h[1].lower()]
    require(c["varied"]==[element] and c["arms"]==[required_target+": "+control,required_target+": "+treatment] and control!=treatment,"distinct controlled arms")
    require(req["success_event"] in c["decision_rule"] and req["secondary_metric"] in c["decision_rule"],"decision rule")
    return issues
