"""Independent check for ordinary single-delivery allocations and signed reconciliation."""
import json,re
from decimal import Decimal, ROUND_FLOOR
from collections import Counter
D=lambda n:Decimal(str(n))
APPROVALS={"placement approval for this variant and segment.","current signed spend clearance for this placement.","current approved ceiling for this delivery line.","approved local backup capacity.","signed placement clearance for the current rollout."}
def verify(sql,r,row,family):
    data={k:json.loads(v) if k.endswith("_json") else v for k,v in row.items()}
    q=r["question"].lower();issues=[];pp=sql.placements(r);budget=D(r["budget_usd"]);remaining=budget
    def need(ok,msg):
        if not ok:issues.append(msg)
    if family=="scope_breakdown":
        pp=sql.all("SELECT d.*,s.eligible,s.max_spend_usd AS scope_cap,a.ad_copy,a.cta,a.media_path FROM case_scopes.case_scopes s JOIN delivery_report.delivery_report d USING(scope_id) JOIN ads.ads a USING(ad_id) WHERE s.case_id=? AND d.delivery_date<=? AND s.eligible=1 AND a.ad_source='campaign' AND a.campaign_id=? ORDER BY d.delivery_id",r["case_id"],r["as_of"],r["campaign_id"])
    if not pp:return ["no independent eligible placement"]
    if len({(p["scope_id"],p["ad_id"]) for p in pp})!=len(pp):return ["ambiguous multi-delivery placement"]
    metrics={(m["ad_variant_id"],m["scope"]["scope_id"]):m for m in data["decision_metrics_json"]}
    need(set(metrics)=={(p["ad_id"],p["scope_id"]) for p in pp},"complete independent metric coverage")
    cited={x["source_id"] for x in data["evidence_refs_json"]};candidates=[];caps={}
    minmatch=re.search(r"require at least (\d+) confirmed outcomes",q);minimum=int(minmatch[1]) if minmatch else 0
    for p in pp:
        did=p["delivery_id"];aid=p["ad_id"];sid=p["scope_id"]
        if family=="signed_reconciliation":
            o=sql.first("SELECT * FROM outcome_reports.outcome_reports WHERE delivery_id=? AND event=? AND stage='outcome' AND reported_on<=? AND lower(measurement_definition) LIKE 'signed seven-day reconciliation%' ORDER BY reported_on DESC LIMIT 1",did,r["success_event"],r["as_of"])
        else:o=sql.snapshot("outcome_reports",did,r["as_of"],"event",r["success_event"],"outcome")
        g=sql.snapshot("secondary_reports",did,r["as_of"],"metric",r["secondary_metric"])
        m=metrics.get((aid,sid))
        if not m or not o or not g:return issues+["source or metric record absent"]
        n=o["count"];spend=D(p["spend_usd"]);cpa=spend/n if n and spend else None
        rate=D(g["numerator"])*100/g["denominator"] if g["numerator"] is not None and g["denominator"] else None
        passed=None if rate is None else (rate<=D(r["secondary_limit_pct"]) if r["secondary_operator"]=="<=" else rate>=D(r["secondary_limit_pct"]))
        objective=r["objective"];rank=cpa;primary=cpa
        if objective=="max_confirmed_outcomes":primary=n
        elif objective=="net_value":
            if not r["outcome_value_usd"]:return issues+["per-ad contribution outside routine"]
            primary=(D(r["outcome_value_usd"])-D(r["incentive_cost_usd"] or 0))*n-spend if cpa is not None else None
            rank=-primary/spend if primary is not None and primary>0 else None
        def same(x,y):return x is None and y is None or x is not None and y is not None and abs(D(x)-D(y))<D(".00000001")
        need(same(m["primary"]["value"],primary) and same(m["secondary"]["value"],rate) and m["secondary"]["meets_limit"]==passed,"independent metric "+did)
        need({o["report_id"],g["report_id"]}<=cited,"report provenance "+did)
        caps[sid]=D(p["scope_cap"]) if p["scope_cap"] is not None else budget
        if cpa is None or rank is None or not passed or n<minimum:continue
        cap=budget;ls=sql.limits(p,r["as_of"])
        if ls:
            l=ls[0]
            if len(ls)>1 and (l["effective_on"],l["reported_on"])==(ls[1]["effective_on"],ls[1]["reported_on"]):return issues+["conflicting current terms"]
            if l["max_spend_usd"]==0 or l["remaining_capacity"]==0:continue
            reason=l["reason"].lower()
            known=reason in APPROVALS or (reason.startswith("updated operations approval for ") and reason.endswith("availability is local and cannot be transferred.")) or re.fullmatch(r"signed .+ rollout clearance for the [\w-]+ ad\.",reason)
            quoted=re.search(r"(?:cleared up to|supports only|can support) \$([\d.]+) of additional spend",reason)
            if quoted:known=D(quoted[1])==D(l["max_spend_usd"])
            if not known or l["max_spend_usd"] is None:return issues+["unsupported signed term "+l["limit_id"]]
            cap=D(l["max_spend_usd"])
            if l["remaining_capacity"] is not None:cap=min(cap,(cpa*l["remaining_capacity"]*100).to_integral_value(rounding=ROUND_FLOOR)/100)
            need(l["limit_id"] in cited,"limit provenance")
        candidates.append((rank,sid,aid,cap))
    expected=[]
    for _,sid,aid,cap in sorted(candidates):
        amount=min(remaining,caps[sid],cap)
        if amount>0:expected.append((aid,sid,amount));remaining-=amount;caps[sid]-=amount
    actual=[(a["ad_variant_id"],a["scope"]["scope_id"],D(a["allocation_usd"])) for a in data["allocations_json"]]
    need(sorted(actual)==sorted(expected) and D(row["unallocated_budget_usd"])==remaining,"independent allocation and caps")
    if family=="reference_comparability":
        match=re.search(r"use (delivery_\d+) as the reference extract",q)
        if not match:return issues+["named reference unavailable"]
        did=match[1]
        ref=sql.first("SELECT d.*,s.eligible FROM delivery_report.delivery_report d JOIN case_scopes.case_scopes s USING(scope_id) WHERE delivery_id=? AND delivery_date<=?",did,r["as_of"])
        if not ref or ref["eligible"]:return issues+["reference outside campaign scope not established"]
        o=sql.snapshot("outcome_reports",did,r["as_of"],"event",r["success_event"],"outcome")
        if o:return issues+["matching reference outcome requires definition comparison"]
        reports=sql.all("SELECT * FROM outcome_reports.outcome_reports WHERE delivery_id=? AND reported_on<=? ORDER BY reported_on DESC",did,r["as_of"])
        latest={}
        for report in reports:latest.setdefault(report["event"],report)
        observed=[x for x in latest.values() if x["count"] is not None]
        need(bool(observed) and all(x["report_id"] in cited for x in observed),"reference reports cited")
        need(did in row["rationale"] and "cannot benchmark cost per qualifying outcome" in row["rationale"] and "outside the eligible spend scopes" in row["rationale"],"benchmark conclusion")
        for x in observed:need(str(x["count"]) in row["rationale"],"reference count explained")
        if "engaged_session" in latest and "landing_page_session" in latest:
            n=latest["engaged_session"]["count"];den=latest["landing_page_session"]["count"]
            if n is not None and den:need(f"{100*n/den:.2f}%" in row["rationale"],"engagement rate")
    return issues

