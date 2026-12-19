"""No positive clearance under a signed actual-artwork requirement."""
from dsia import F
from compile_reference import base,finish,metric,refs
from visual_v3 import binding
def compile_none(case,receipts,hashes):
    r=case["request"];ps=[p for p in case["evidence"] if p["reference"]["eligible_campaign_scope"]]
    if len(ps)!=2:return None,"two candidates required"
    xs=[binding(p,receipts,hashes) for p in ps]
    if any(x is None or x["approved"] for x in xs):return None,"not all candidates explicitly lack clearance"
    mm=[];ev=[];reasons=[]
    for p,x in zip(ps,xs):
        if p["reference"]["cost_per_outcome_usd"] is None:return None,"missing outcome"
        m=metric(p,r,p["reference"]["cost_per_outcome_usd"],"confirmed")
        m["creative_clearance"]={"approved":False,"observation":x["observation"],"limit_id":p["current_limits"][0]["limit_id"]};mm.append(m)
        ev.extend(refs(p));ev.append({"source_id":p["ad"]["ad_id"],"detail":x["observation"]+" Actual catalog CTA "+p["ad"]["cta"]})
        reasons.append(f"{p['ad']['ad_id']}: {x['observation']} Catalog CTA {p['ad']['cta']}; cost per qualifying outcome {p['reference']['cost_per_outcome_usd']}, secondary {p['reference']['secondary_rate_pct']}%.")
    p=ps[0];term=p["current_limits"][0]["reason"]
    row=base(case);row["creative_recommendations_json"]=[{"ad_variant_id":p["ad"]["ad_id"],"element":"signed artwork and CTA clearance","reference":term,"proposed_change":"For a future approved refresh, show the actual required breakdown in the artwork and keep the signed CTA. Submit the corrected render for clearance before funding.","source_id":p["current_limits"][0]["limit_id"]}]
    return finish(row,r,[],mm,ev," ".join(reasons)+" Signed rule: "+term+" Neither actual artwork establishes compliance, so hold the full budget until a compliant refresh is approved."),None
