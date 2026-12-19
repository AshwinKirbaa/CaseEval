"""Direct budget, planning-attribution and signed contribution strategies."""
import re
from decimal import Decimal
from dsia import F
from compile_reference import base,finish,refs,metric

SIGNED=re.compile(r"The signed contribution terms published and effective on (\d{4}-\d{2}-\d{2}) are (.+?)\. These amounts already reflect returns and offer credits\.",re.I)
BLOCK=re.compile(r"can run one more \$(\d+(?:\.\d+)?) block",re.I)

def match_family(request):
    q=request["question"].lower()
    if q.startswith("which creative earns the next") and "caps the" in q:return "direct_budget"
    if q.startswith("the latest performance deck credits one creative") and "use the available room in each approved market" in q:return "planning_attribution"
    if SIGNED.search(request["question"]) and BLOCK.search(request["question"]):return "signed_observed_contribution"
    return None

def compile_direct(case,family):
    req=case["request"];q=req["question"];budget=F(req["budget_usd"])
    if family in {"direct_budget","planning_attribution"} and req["objective"]!="cost_per_outcome":return None,"unsupported direct objective"
    eligible=[p for p in case["evidence"] if p["reference"]["eligible_campaign_scope"]]
    if not eligible or len({(p["ad"]["ad_id"],p["scope"]["scope_id"]) for p in eligible})!=len(eligible):return None,"ambiguous eligible delivery"
    terms={}
    if family=="signed_observed_contribution":
        clause=SIGNED.search(q);block=BLOCK.search(q)
        if clause[1]>req["as_of"] or F(block[1])!=budget or req["objective"]!="net_value" or len({p["scope"]["scope_id"] for p in eligible})!=1:return None,"signed block applicability"
        terms={a:F(n) for n,a in re.findall(r"\$(\d+(?:\.\d+)?)(?: per qualifying unit)? for (ad_\d+)",clause[2])}
        if set(terms)!={p["ad"]["ad_id"] for p in eligible}:return None,"signed unit coverage"
    metrics=[];citations=[];reasons=[];candidates=[];scope_left={}
    for p in eligible:
        r=p["reference"];d=p["delivery"];scope=p["scope"];sid=scope["scope_id"];aid=d["ad_id"]
        if r["cost_per_outcome_usd"] is None or r["secondary_meets_limit"] is None:return None,"missing settled performance"
        limits=p["current_limits"]
        if any(l["reason"] not in {"Placement approval for this variant and segment.","Current signed spend clearance for this placement.","Current approved ceiling for this delivery line."} or l["remaining_capacity"] is not None for l in limits):return None,"unsupported current approval"
        scope_left[sid]=F(scope["max_spend_usd"]) if scope["max_spend_usd"] is not None else budget
        cap=min([budget,scope_left[sid]]+[F(l["max_spend_usd"]) for l in limits if l["max_spend_usd"] is not None])
        count=r["qualifying_count"];spend=F(d["spend_usd"])
        primary=spend/count
        if family=="signed_observed_contribution":
            total=count*terms[aid]; primary=total-spend
            if cap<budget:return None,"full block exceeds cap"
            reasons.append(f"{aid} ({p['ad']['ad_copy']}): {count} qualifying units × signed ${float(terms[aid]):.2f} = ${float(total):.2f} contribution; after historical spend ${float(spend):.2f}, net ${float(primary):.2f}. The equal-price new block estimates ${float(budget*total/spend):.2f} contribution before media cost at the observed rate.")
        else:
            reasons.append(f"{aid} in {sid} / {d['delivery_id']}: {count} qualifying outcomes on ${float(spend):.2f}; cost ${float(primary):.4f}.")
        reasons.append(f"Secondary {p['secondary_report']['numerator']}/{p['secondary_report']['denominator']}={r['secondary_rate_pct']}%, meets={r['secondary_meets_limit']}; available cap ${float(cap):.2f}.")
        m=metric(p,req,float(primary),"confirmed")
        if family=="signed_observed_contribution":m["observed_contribution"]={"unit_value_usd":float(terms[aid]),"gross_contribution_usd":float(total),"historical_media_cost_usd":float(spend),"equal_block_contribution_estimate_usd":float(budget*total/spend)}
        metrics.append(m);citations.extend(refs(p))
        if r["secondary_meets_limit"] is True and cap>0:
            if family!="signed_observed_contribution" or primary>0:candidates.append((-(count*terms[aid]/spend) if family=="signed_observed_contribution" else spend/count,p,cap))
        if family=="planning_attribution":
            planning=[x for x in p["all_event_snapshots"] if x["event"]=="planning_deck_credited_outcomes"]
            for x in planning:
                reasons.append(f"The planning deck {x['report_id']} credits {x['count']} to {aid}; its definition is '{x['measurement_definition']}'. Served delivery {d['delivery_id']} has {count} qualifying outcomes under {p['qualifying_report']['report_id']}. Do not use planning credit as an outcome.")
                citations.append({"source_id":x["report_id"],"detail":str(x)})
    if family=="planning_attribution" and not any("planning deck" in r for r in reasons):return None,"planning credit absent"
    allocation=[];remain=budget
    for _,p,cap in sorted(candidates,key=lambda x:x[0]):
        sid=p["scope"]["scope_id"];amount=min(remain,cap,scope_left[sid])
        if amount>0:
            allocation.append({"ad_variant_id":p["ad"]["ad_id"],"scope":{"scope_id":sid},"allocation_usd":float(amount)})
            remain-=amount;scope_left[sid]-=amount
        if family=="signed_observed_contribution":break
    for p in case["evidence"]:
        if not p["scope"]["eligible"]:
            citations.extend(refs(p));reasons.append(f"Exclude {p['scope']['scope_id']} from the eligible booking.")
    reasons.append("Fund "+", ".join(f"{a['ad_variant_id']} in {a['scope']['scope_id']} for ${a['allocation_usd']:.2f}" for a in allocation)+"." if allocation else "No supported booking; leave money open.")
    reasons.append(f"Unallocated ${float(remain):.2f}.")
    return finish(base(case),req,allocation,metrics,citations," ".join(reasons)),None

