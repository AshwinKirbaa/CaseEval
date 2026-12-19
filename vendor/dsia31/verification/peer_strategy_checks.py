import re
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from dsia import F
from creative_rules import peer_edit
from compile_reference import base, finish, refs, metric, simple_scope

from peer_strategy import *
def verify_peer(sql, req, row, receipts, asset_hashes):
    """Recompute source snapshots and independently check the generated plan."""
    errors=[]
    def require(ok,message):
        if not ok:errors.append(message)
    data={k:__import__("json").loads(v) if k.endswith("_json") and isinstance(v,str) else v for k,v in row.items()}
    match=PEER_PATTERN.search(req["question"])
    if not match:return ["Not an exact peer engagement request"]
    named, did=match.groups()
    peer=sql.first("""SELECT d.*,s.country,s.region,s.audience,s.platform,s.channel,s.device,s.os,s.language,s.age_band,
                      a.brand,a.ad_source,a.media_path FROM delivery_report.delivery_report d
                      JOIN case_scopes.case_scopes s USING(scope_id) JOIN ads.ads a USING(ad_id) WHERE delivery_id=? AND delivery_date<=?""",did,req["as_of"])
    if not peer or peer["ad_source"]!="peer" or peer["brand"].casefold()!=named.casefold():
        return ["Reference is not the named peer"]
    placements=sql.placements(req)
    metrics={(m["ad_variant_id"],m["scope"]["scope_id"]):m for m in data["decision_metrics_json"]}
    require(len(placements)==2 and len(metrics)==2,"Alternative coverage")
    cited={x["source_id"] for x in data["evidence_refs_json"]}
    benchmarks=[m["engagement_benchmark"] for m in metrics.values() if "engagement_benchmark" in m]
    if len(benchmarks)!=1:return errors+["Benchmark evidence missing or ambiguous"]
    b=benchmarks[0]; anchor_id=b["local_delivery"]
    anchor=sql.first("""SELECT d.*,s.country,s.region,s.audience,s.platform,s.channel,s.device,s.os,s.language,s.age_band
                        FROM delivery_report.delivery_report d JOIN case_scopes.case_scopes s USING(scope_id) WHERE delivery_id=?""",anchor_id)
    if not anchor:return errors+["Client anchor missing"]
    cr=sql.snapshot("outcome_reports",anchor_id,req["as_of"],"event","outbound_click")
    pr=sql.snapshot("outcome_reports",did,req["as_of"],"event",b["peer_event"])
    if not cr or not pr:return errors+["Engagement report missing"]
    dc=lambda n:Decimal(str(n))
    for prefix,r,d in [("client",cr,anchor),("peer",pr,peer)]:
        require(b[prefix+"_report_id"]==r["report_id"] and r["report_id"] in cited,f"{prefix} report identity")
        require(b[prefix+"_definition"]==r["measurement_definition"] and b[prefix+"_event"]==r["event"],f"{prefix} definition")
        require(b[prefix+"_numerator"]==r["count"] and b[prefix+"_impressions"]==d["impressions"],f"{prefix} denominator")
        require(abs(dc(b[prefix+"_rate_pct"])-dc(r["count"])*100/dc(d["impressions"]))<dc("0.00000001"),f"{prefix} rate")
    matched=all(anchor[k]==peer[k] for k in DIMENSIONS) and cr["event"]==pr["event"] and cr["measurement_definition"]==pr["measurement_definition"]
    require(b["comparable_for_engagement"] is matched,"Comparability")
    require(b["source_scope_differences"]=={k:[anchor[k],peer[k]] for k in DIMENSIONS if anchor[k]!=peer[k]},"Scope differences")
    candidates=[]
    for p in placements:
        m=metrics.get((p["ad_id"],p["scope_id"]))
        if not m:errors.append("Missing client metric");continue
        o=sql.snapshot("outcome_reports",p["delivery_id"],req["as_of"],"event",req["success_event"],"outcome")
        g=sql.snapshot("secondary_reports",p["delivery_id"],req["as_of"],"metric",req["secondary_metric"])
        if not o or not g or not o["count"] or g["numerator"] is None or not g["denominator"]:
            errors.append("Missing settled client performance");continue
        require({o["report_id"],g["report_id"]}<=cited,"Client report citation")
        n=dc(o["count"]); spend=dc(p["spend_usd"]); rate=dc(g["numerator"])*100/dc(g["denominator"])
        limit=dc(req["secondary_limit_pct"])
        passing={"<=":rate<=limit,">=":rate>=limit,"<":rate<limit,">":rate>limit}[req["secondary_operator"]]
        value=spend/n if req["objective"]=="cost_per_outcome" else n
        require(abs(dc(m["primary"]["value"])-value)<dc("0.00000001") and abs(dc(m["secondary"]["value"])-rate)<dc("0.00000001"),"Client metrics")
        require(m["secondary"]["meets_limit"] is passing and m["qualifying_outcomes"]==o["count"],"Guardrail and outcome")
        if passing:
            candidates.append((value if req["objective"]=="cost_per_outcome" else -n/spend,p))
    winner=min(candidates,key=lambda t:t[0])[1] if candidates else None
    expected=[] if not winner else [(winner["ad_id"],winner["scope_id"],min(dc(req["budget_usd"]),dc(winner["scope_cap"])))]
    actual=[(x["ad_variant_id"],x["scope"]["scope_id"],dc(x["allocation_usd"])) for x in data["allocations_json"]]
    require(expected==actual,"Eligible client allocation")
    require(dc(row["unallocated_budget_usd"])+sum((v[2] for v in actual),dc(0))==dc(req["budget_usd"]),"Budget")
    rec=receipts.get(peer["media_path"])
    require(bool(rec and asset_hashes.get(peer["media_path"])==rec["sha256"]),"Visual receipt validity")
    creative=data["creative_recommendations_json"]; proposed=data["comparisons_json"]
    require(len(creative)==1 and bool(rec) and creative[0]["reference"]==rec["observation"] and creative[0]["proposed_change"]==rec["test_hypothesis"],"Verified peer idea")
    require(len(proposed)==1 and proposed[0]["status"]=="proposed" and req["objective"] in proposed[0]["decision_rule"] and req["secondary_metric"] in proposed[0]["decision_rule"],"Controlled client test")
    return errors
