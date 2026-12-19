from decimal import Decimal
from dsia import F
from compile_reference import base,finish,refs,metric,simple_scope

from flight_strategy import *
def verify_flight(sql,req,row):
    import json
    issues=[]
    def require(x,m):
        if not x:issues.append(m)
    d=lambda x:Decimal(str(x))
    data={k:json.loads(v) if k.endswith("_json") else v for k,v in row.items()}
    positions=sql.placements(req)
    if len(positions)!=2:return ["exactly two eligible arms required"]
    assignments=sql.all("""SELECT * FROM ab_tests.ab_tests WHERE delivery_id IN (?,?) AND reported_on<=? ORDER BY arm_id""",positions[0]["delivery_id"],positions[1]["delivery_id"],req["as_of"])
    if len(assignments)!=2 or assignments[0]["comparison_id"]!=assignments[1]["comparison_id"]:return ["comparison unavailable"]
    by_delivery={p["delivery_id"]:p for p in positions};old,new=[by_delivery[a["delivery_id"]] for a in assignments]
    comps=data["comparisons_json"];creative=data["creative_recommendations_json"]
    if not comps or not creative:return ["comparison or creative reference missing"]
    c=comps[0];cta=old["cta"]!=new["cta"]
    require(c["comparison_id"]==assignments[0]["comparison_id"] and c["arms"]==[a["arm_id"] for a in assignments],"trial identity")
    require(new["ad_copy"].endswith(old["ad_copy"]) and new["media_path"]==old["media_path"],"asset and body match")
    require(creative[0]["reference"]==new["ad_copy"][:-len(old["ad_copy"])].strip() and creative[0]["source_id"]==new["ad_id"],"actual opening quote")
    require(set(c["varied"])==({"opening line","CTA label"} if cta else {"opening line"}),"measured change")
    metrics={(m["ad_variant_id"],m["scope"]["scope_id"]):m for m in data["decision_metrics_json"]};citations={r["source_id"] for r in data["evidence_refs_json"]}
    require(len(metrics)==2 and c["comparison_id"] in citations,"metrics and comparison citations")
    candidates=[]
    for p in positions:
        did=p["delivery_id"]
        o=sql.snapshot("outcome_reports",did,req["as_of"],"event",req["success_event"],"outcome");g=sql.snapshot("secondary_reports",did,req["as_of"],"metric",req["secondary_metric"])
        if not o or not g or not o["count"]:return issues+["outcome or guardrail unavailable"]
        n=d(o["count"]);spend=d(p["spend_usd"]);obj=req["objective"]
        value=spend/n if obj=="cost_per_outcome" else n if obj=="max_confirmed_outcomes" else n*(d(req["outcome_value_usd"])-d(req["incentive_cost_usd"] or 0))-spend
        rate=d(g["numerator"])*100/d(g["denominator"]) if g["numerator"] is not None and g["denominator"] else None
        limit=d(req["secondary_limit_pct"]);passing=None if rate is None else {"<=":rate<=limit,">=":rate>=limit,"<":rate<limit,">":rate>limit}[req["secondary_operator"]]
        m=metrics[(p["ad_id"],p["scope_id"])]
        require(abs(d(m["primary"]["value"])-value)<d(".00000001"),"primary calculation")
        require((m["secondary"]["value"] is None if rate is None else abs(d(m["secondary"]["value"])-rate)<d(".00000001")) and m["secondary"]["meets_limit"] is passing,"secondary settlement")
        require({o["report_id"],g["report_id"]}<=citations,"source citation")
        arm=next((a for a in c["arm_metrics"] if a["delivery_ids"]==[did]),None)
        require(bool(arm and arm["qualifying_count"]==o["count"] and arm["secondary_numerator"]==g["numerator"] and arm["secondary_denominator"]==g["denominator"]),"recorded arm counts")
        if passing is None:require(g["settles_on"] in data["rationale"] and req["decision_deadline"] in data["rationale"],"settlement/deadline")
        if passing is True and (obj!="net_value" or value>0):candidates.append((value if obj=="cost_per_outcome" else -value,p))
    winner=min(candidates,key=lambda x:x[0])[1] if candidates else None
    actual=[(a["ad_variant_id"],a["scope"]["scope_id"],d(a["allocation_usd"])) for a in data["allocations_json"]]
    expected=[] if not winner else [(winner["ad_id"],winner["scope_id"],min(d(req["budget_usd"]),d(winner["scope_cap"])))]
    require(expected==actual,"rollout decision")
    require(d(data["unallocated_budget_usd"])+sum((a[2] for a in actual),d(0))==d(req["budget_usd"]),"budget")
    return issues
