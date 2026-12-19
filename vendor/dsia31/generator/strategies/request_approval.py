"""Request-specified creative approval from actual catalog copy and inspected media."""
import re
from decimal import Decimal
from dsia import F
from creative_rules import next_edit
from compile_reference import base,finish,refs,metric

APPROVAL=re.compile(r"^Which existing ad can we fund under the placement review, and what exactly should we keep visible\?.*?Placement approval requires the shipped creative to use (.+?)\. (?:Count|Use|Credit|A workspace counts)\b",re.I|re.S)

def matches(p,receipts,hashes):
    ad=p["ad"];path=ad["media_path"]
    for r in receipts:
        if (r["asset"]==path and r["ad_copy"]==ad["ad_copy"] and r["cta"]==ad["cta"]
                and (not path or hashes.get(path)==r["asset_sha256"])):
            if p["segments"] and r["frames"] and not any(s["segment_start_ms"]<=f["timestamp_ms"]<=s["segment_end_ms"] for s in p["segments"] for f in r["frames"]):
                continue
            return r
    return None

def compile_request_approval(case,receipts,hashes):
    req=case["request"];match=APPROVAL.search(req["question"])
    if not match or req["objective"] not in {"cost_per_outcome","max_confirmed_outcomes","net_value"}:return None,"unsupported exact approval request"
    if req["objective"]=="net_value" and not req["outcome_value_usd"]:return None,"missing unit contribution"
    required=match[1].lower()
    eligible=[p for p in case["evidence"] if p["reference"]["eligible_campaign_scope"]]
    if len(eligible)!=2 or any(p["current_limits"] for p in eligible):return None,"complex placement limits"
    records=[matches(p,receipts,hashes) for p in eligible]
    if any(r is None for r in records):return None,"actual creative receipt missing or outside served playback"
    approved=[required in r["approved_requirements"] for r in records]
    if sum(approved)!=1:
        return None, "No uniquely approved asset/copy for '"+required+"': "+"; ".join(r["observation"] for r in records)
    metrics=[];citations=[];reasons=[];allocation=[];target=None;budget=F(req["budget_usd"])
    for p,r,allowed in zip(eligible,records,approved):
        d=p["delivery"];ref=p["reference"]
        if ref["cost_per_outcome_usd"] is None or ref["secondary_meets_limit"] is None:return None,"pending or unavailable performance"
        value=ref["cost_per_outcome_usd"] if req["objective"]=="cost_per_outcome" else ref["qualifying_count"] if req["objective"]=="max_confirmed_outcomes" else float(ref["qualifying_count"]*(F(req["outcome_value_usd"])-F(req["incentive_cost_usd"] or 0))-F(d["spend_usd"]))
        item=metric(p,req,value,"confirmed")
        item["creative_clearance"]={"approval_requirement":match[1],"approved":allowed,"observation":r["observation"],"asset_sha256":r["asset_sha256"]}
        metrics.append(item);citations.extend(refs(p))
        citations.append({"source_id":d["ad_id"],"detail":f"Catalog copy: {r['ad_copy']}; CTA {r['cta']}. Actual visual/text observation: {r['observation']}."})
        for s in p["segments"]:
            citations.append({"source_id":s["segment_report_id"],"detail":f"Delivered window {s['segment_start_ms']}–{s['segment_end_ms']} ms"})
        reasons.append(f"{d['ad_id']}: {r['observation']} Approved for '{match[1]}'={allowed}; {ref['qualifying_count']} qualifying outcomes on ${d['spend_usd']:.2f}, {req['objective']}={value:.6g}, secondary {ref['secondary_rate_pct']}%, meets={ref['secondary_meets_limit']}.")
        if allowed:
            target=(p,r)
            if ref["secondary_meets_limit"] is True and (req["objective"]!="net_value" or value>0):
                amount=min(budget,F(p["scope"]["max_spend_usd"]) if p["scope"]["max_spend_usd"] is not None else budget)
                if amount>0:allocation=[{"ad_variant_id":d["ad_id"],"scope":{"scope_id":d["scope_id"]},"allocation_usd":float(amount)}]
    p,r=target
    r=dict(r,hypothesis=next_edit(req['question'],r['observation'],required))
    row=base(case)
    row["creative_recommendations_json"]=[{"ad_variant_id":p["ad"]["ad_id"],"element":"approved cue and visible presentation","reference":r["observation"],
        "proposed_change":r["hypothesis"],"source_id":p["ad"]["ad_id"],"reason":"Preserve the client-requested approved visual or copy and test only the specified new message."}]
    row["comparisons_json"]=[{"status":"proposed","comparison_id":None,"arms":["approved original placement copy and visual","approved placement with one requested edit: "+r["hypothesis"]],
        "varied":["requested message timing or wording"],"held_fixed":["approved cue","asset","offer","CTA","audience","placement","spend per arm","destination","all other creative content"],
        "decision_rule":f"After both arms settle, adopt only if {req['objective']} for {req['success_event']} improves and {req['secondary_metric']} {req['secondary_operator']} {req['secondary_limit_pct']}%."}]
    reasons.append(f"The approved package is {p['ad']['ad_id']}. Preserve {r['observation']} "+("Fund it within the available scope cap." if allocation else "Hold all spend because the approved package does not clear the settled guardrail or cap."))
    reasons.append(f"Proposed controlled comparison: {r['hypothesis']}")
    return finish(row,req,allocation,metrics,citations," ".join(reasons)),None


