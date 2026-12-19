"""Reference for a signed crop and explicitly deduplicated multi-batch experiment."""
from decimal import Decimal
from dsia import F
from compile_reference import base,finish,refs

def compile_crop_trial(case,receipt,hashes):
    req=case["request"];q=req["question"].lower()
    if "assignment audit" not in q or "storefront artwork clearance" not in q or req["objective"]!="cost_per_outcome":return None,"outside crop assignment family"
    comps=case["reference_results"].get("comparisons",{})
    if len(comps)!=1:return None,"missing exact experiment"
    ident,c=next(iter(comps.items()))
    if c["status"]!="numeric_reference" or len(c["arms"])!=2 or not all(a["pooling_supported_by_assignment"] for a in c["arms"]):return None,"assignment batches not demonstrably disjoint"
    if not all(a["qualifying_count"] is not None and a["secondary_rate_pct"] is not None for a in c["arms"]):return None,"unsettled arm evidence"
    if not all("disjoint" in a["assignment_method"].lower() or "distinct eligible keys" in a["assignment_method"].lower() for a in c["assignments"]):return None,"deduplication audit not established"
    byid={p["delivery"]["delivery_id"]:p for p in case["evidence"]}
    metrics=[];citations=[];reasons=[];candidates=[];budget=F(req["budget_usd"])
    for a in sorted(c["arms"],key=lambda a:a["arm_id"]):
        batch=[byid[did] for did in a["delivery_ids"]]
        if len({(p["ad"]["ad_id"],p["scope"]["scope_id"]) for p in batch})!=1:return None,"arm maps to multiple booked placements"
        p=batch[0];aid=p["ad"]["ad_id"];sid=p["scope"]["scope_id"]
        if not all(x["reference"]["eligible_campaign_scope"] and x["ad"]["media_path"]==receipt["asset"] for x in batch):return None,"scope/asset mismatch"
        if hashes.get(receipt["asset"])!=receipt["asset_sha256"] or len(p["current_limits"])!=1:return None,"crop source identity"
        l=p["current_limits"][0]
        if not all(s in l["reason"].lower() for s in ["top 76%","copy","cta","full uncropped image"]) and not all(s in l["reason"].lower() for s in ["top 76%","caption","cta","full uncropped image"]):return None,"signed crop conditions not available"
        if l["remaining_capacity"] is not None or l["max_spend_usd"] is None:return None,"unresolved limit"
        count=a["qualifying_count"];cost=a["cost_per_outcome_usd"];rate=a["secondary_rate_pct"]
        metrics.append({"ad_variant_id":aid,"scope":{"scope_id":sid},"spend_usd":a["spend_usd"],"qualifying_outcomes":count,
           "primary":{"name":req["objective"],"value":cost,"unit":"USD","status":"confirmed"},
           "secondary":{"name":req["secondary_metric"],"value":rate,"unit":"percent","status":"confirmed","operator":req["secondary_operator"],"limit":float(req["secondary_limit_pct"]),"meets_limit":a["secondary_meets_limit"]},
           "delivery_ids":a["delivery_ids"],"pooling":"disjoint preassigned subjects and distinct eligible event keys"})
        for x in batch:citations.extend(refs(x))
        reasons.append(f"{a['arm_id']} {aid}, deliveries {', '.join(a['delivery_ids'])}: ${a['spend_usd']:.2f}, {count} qualifying purchases, cost ${cost:.4f}, {a['secondary_numerator']}/{a['secondary_denominator']}={rate:.5g}% rejected, meets={a['secondary_meets_limit']}.")
        if a["secondary_meets_limit"] is True:
            cap=min(budget,F(l["max_spend_usd"]),F(p["scope"]["max_spend_usd"]) if p["scope"]["max_spend_usd"] is not None else budget)
            candidates.append((F(a["spend_usd"])/count,p,cap))
    if len(candidates)==0:return None,"no passing arm"
    control,treatment=sorted(c["arms"],key=lambda a:a["arm_id"])
    old=byid[control["delivery_ids"][0]];new=byid[treatment["delivery_ids"][0]]
    if not new["ad"]["ad_copy"].endswith(old["ad"]["ad_copy"]) or new["ad"]["cta"]!=old["ad"]["cta"]:return None,"opening-only delta not supported"
    opening=new["ad"]["ad_copy"][:-len(old["ad"]["ad_copy"])].strip()
    if not opening:return None,"opening line missing"
    _,winner,cap=min(candidates,key=lambda x:x[0]);aid=winner["ad"]["ad_id"]
    allocation=[{"ad_variant_id":aid,"scope":{"scope_id":winner["scope"]["scope_id"]},"allocation_usd":float(cap)}]
    reasons.append("Disjoint preassigned treatment batches and distinct eligible keys justify summing counts, spend, rejected counts, and reviewed denominators, then computing rates. The historical assignment holds offer, CTA, same media and body copy, market/channel/dates and audit window fixed; the added opening is the recorded isolated change.")
    reasons.append(receipt["full_observation"]+" "+receipt["crop_observation"]+" The signed next-booking rule requires the exact top 76% crop with the supplied Nashik caption and CTA unchanged. Historical arms used the full uncropped image; the measured improvement does not establish cropped creative performance.")
    reasons.append(f"Fund {aid} at ${float(cap):.2f} only using that cleared crop; leave the remainder unallocated.")
    row=base(case)
    row["creative_recommendations_json"]=[{"ad_variant_id":aid,"element":"signed top 76% crop","reference":receipt["crop_observation"],"proposed_change":"Use only the top 76% crop; keep Nashik caption and CTA unchanged.","source_id":winner["current_limits"][0]["limit_id"]}]
    row["comparisons_json"]=[{"status":"analyzed","comparison_id":ident,"arms":[control["arm_id"],treatment["arm_id"]],"varied":["added opening line"],"held_fixed":["offer","CTA","full media asset","body copy","market","channel","dates","mutually exclusive roster","audit window"],"finding":" ".join(reasons),"arm_metrics":c["arms"]},
        {"status":"proposed","comparison_id":None,"arms":["original Nashik caption on approved crop","added Panchvati opening on identical approved crop"],"varied":["opening line"],"held_fixed":["approved top 76% crop","CTA","offer","audience","placement","spend per arm","measurement window"],"decision_rule":f"After both arms settle, adopt only if cost per {req['success_event']} decreases and {req['secondary_metric']} {req['secondary_operator']} {req['secondary_limit_pct']}%."}]
    citations.extend([{"source_id":ident,"detail":"Independent post-flight assignment and disjoint event-key reconciliation."},
       {"source_id":old["ad"]["ad_id"],"detail":old["ad"]["ad_copy"]},{"source_id":new["ad"]["ad_id"],"detail":new["ad"]["ad_copy"]}])
    return finish(row,req,allocation,metrics,citations," ".join(reasons)),None

