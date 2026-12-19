"""Conservative crop-approved rollout when a receipt trial contains overlapping batches."""
from decimal import Decimal
from dsia import F
from compile_reference import base,finish,metric,refs

def compile_overlap(case,receipt,hashes):
    r=case["request"];comparisons=case["reference_results"].get("comparisons",{})
    if len(comparisons)!=1 or hashes.get(receipt["asset"])!=receipt["asset_sha256"]:return None,"crop source unavailable"
    ident,test=next(iter(comparisons.items()));assign=test["assignments"];arms=sorted(set(x["arm_id"] for x in assign))
    if len(arms)!=2 or not all("no cross-list receipt or shopper key" in x["assignment_method"].lower() and "repeat shoppers" in x["assignment_method"].lower() for x in assign):return None,"overlap audit not explicit"
    positions={p["delivery"]["delivery_id"]:p for p in case["evidence"]}
    ps=[positions[x["delivery_id"]] for x in assign]
    if any(p["ad"]["media_path"]!=receipt["asset"] for p in ps) or len({p["ad"]["cta"] for p in ps})!=1:return None,"shared source not proven"
    control=[positions[x["delivery_id"]] for x in assign if x["arm_id"]==arms[0]]
    treatment=[positions[x["delivery_id"]] for x in assign if x["arm_id"]==arms[1]]
    if len(control)!=1 or len(treatment)<2:return None,"arm structure"
    control=control[0];eligible=[p for p in ps if p["reference"]["eligible_campaign_scope"]]
    if len(eligible)!=2 or control not in eligible:return None,"eligible base and treatment not established"
    if any(len(p["current_limits"])!=1 or "top 76% of its height" not in p["current_limits"][0]["reason"] for p in eligible):return None,"current crop approval not established"
    if any(p["reference"]["qualifying_count"] is None or p["reference"]["secondary_meets_limit"] is None for p in ps):return None,"outcomes missing"
    if not control["reference"]["secondary_meets_limit"]:return None,"control guardrail"
    local=next(p for p in eligible if p is not control)
    if control["reference"]["cost_per_outcome_usd"]>local["reference"]["cost_per_outcome_usd"]:return None,"control efficiency is not supported"
    mm=[];ev=[];details=[]
    for p in ps:
        m=metric(p,r,p["reference"]["cost_per_outcome_usd"],"confirmed");m["delivery_id"]=p["delivery"]["delivery_id"];mm.append(m);ev.extend(refs(p))
        g=p["secondary_report"];details.append(f"{p['delivery']['delivery_id']} {p['ad']['ad_id']}: {p['reference']['qualifying_count']} paid verified receipts, USD {p['reference']['cost_per_outcome_usd']:.4f} each, rejected codes {g['numerator']}/{g['denominator']}, scope eligible={p['reference']['eligible_campaign_scope']}.")
    ev.append({"source_id":ident,"detail":"Explicit repeat-shopper overlap; no signed cross-list key."})
    ev.append({"source_id":control["ad"]["ad_id"],"detail":receipt["crop_observation"]})
    amt=min(F(r["budget_usd"]),F(control["scope"]["max_spend_usd"]),F(control["current_limits"][0]["max_spend_usd"]))
    reason=" ".join(details)+" The open countertop QR refill overlaps the assigned panel and is outside the eligible booking scope; do not sum receipt totals or attribute apparent gain to the new opening. Keep the more efficient eligible incumbent. "+receipt["full_observation"]+" "+receipt["crop_observation"]+" Ship only the signed top 76% crop, exact current Nashik caption and CTA."
    row=base(case)
    row["creative_recommendations_json"]=[{"ad_variant_id":control["ad"]["ad_id"],"element":"approved crop and exact caption","reference":receipt["crop_observation"],"proposed_change":"Use signed crop and current caption for rollout; after approval test adding the treatment's actual opening line with all else fixed.","source_id":control["ad"]["ad_id"]}]
    row["comparisons_json"]=[{"status":"analyzed","comparison_id":ident,"arms":arms,"varied":["opening line"],"held_fixed":["body copy","media","CTA","offer","market","dates"],"finding":reason},{"status":"proposed","comparison_id":None,"arms":["approved crop and original caption","approved crop and added location opening"],"varied":["opening line"],"held_fixed":["approved crop","CTA","offer","eligible shopper roster","placement","spend","measurement window"],"decision_rule":f"Randomize eligible shoppers once; deduplicate receipt and shopper keys across both arms, excluding refill overlaps. Adopt only if cost per {r['success_event']} decreases and {r['secondary_metric']} {r['secondary_operator']} {r['secondary_limit_pct']}%."}]
    return finish(row,r,[{"ad_variant_id":control["ad"]["ad_id"],"scope":{"scope_id":control["scope"]["scope_id"]},"allocation_usd":float(amt)}],mm,ev,reason),None
