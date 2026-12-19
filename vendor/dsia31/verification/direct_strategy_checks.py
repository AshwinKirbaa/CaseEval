import re
from decimal import Decimal
from dsia import F
from compile_reference import base,finish,refs,metric

from direct_strategy import *
def verify_direct(sql,req,row,family):
    import json
    d=lambda v:Decimal(str(v));errors=[]
    def require(x,m):
        if not x:errors.append(m)
    data={k:json.loads(v) if k.endswith("_json") else v for k,v in row.items()};positions=sql.placements(req)
    metrics={(m["ad_variant_id"],m["scope"]["scope_id"]):m for m in data["decision_metrics_json"]}
    citations={r["source_id"] for r in data["evidence_refs_json"]}
    require(len(metrics)==len(positions),"all eligible alternatives")
    budget=d(req["budget_usd"]);remaining=budget;local={};candidates=[];terms={}
    if family=="signed_observed_contribution":
        s=SIGNED.search(req["question"]);terms={a:d(n) for n,a in re.findall(r"\$(\d+(?:\.\d+)?)(?: per qualifying unit)? for (ad_\d+)",s[2])}
    for p in positions:
        did=p["delivery_id"];aid=p["ad_id"];sid=p["scope_id"]
        o=sql.snapshot("outcome_reports",did,req["as_of"],"event",req["success_event"],"outcome")
        g=sql.snapshot("secondary_reports",did,req["as_of"],"metric",req["secondary_metric"])
        if not o or not g or not o["count"] or g["numerator"] is None:return errors+["incomplete evidence"]
        n=d(o["count"]);spend=d(p["spend_usd"]);rate=d(g["numerator"])*100/d(g["denominator"]);threshold=d(req["secondary_limit_pct"])
        passed={"<=":rate<=threshold,">=":rate>=threshold,"<":rate<threshold,">":rate>threshold}[req["secondary_operator"]]
        primary=n*terms[aid]-spend if terms else spend/n
        m=metrics[(aid,sid)]
        require(abs(d(m["primary"]["value"])-primary)<d(".00000001") and abs(d(m["secondary"]["value"])-rate)<d(".00000001") and m["secondary"]["meets_limit"] is passed,"source metrics")
        require({o["report_id"],g["report_id"]}<=citations,"evidence citations")
        if family=="planning_attribution":
            deck=sql.snapshot("outcome_reports",did,req["as_of"],"event","planning_deck_credited_outcomes")
            if deck:require(deck["report_id"] in citations and "Do not use planning credit as an outcome" in data["rationale"],"deck source relevance")
        local[sid]=d(p["scope_cap"]) if p["scope_cap"] is not None else budget
        cur=sql.limits(p,req["as_of"]);cap=min(local[sid],budget,d(cur[0]["max_spend_usd"]) if cur else budget)
        if passed and (not terms or primary>0):candidates.append((-(n*terms[aid]/spend) if terms else spend/n,p,cap))
    expected=[]
    for _,p,cap in sorted(candidates,key=lambda x:x[0]):
        a=min(remaining,local[p["scope_id"]],cap)
        if a>0:expected.append((p["ad_id"],p["scope_id"],a));remaining-=a;local[p["scope_id"]]-=a
        if terms:break
    actual=[(a["ad_variant_id"],a["scope"]["scope_id"],d(a["allocation_usd"])) for a in data["allocations_json"]]
    require(actual==expected,"ranked allocation")
    require(d(data["unallocated_budget_usd"])+sum((a[2] for a in actual),d(0))==budget,"budget")
    return errors
