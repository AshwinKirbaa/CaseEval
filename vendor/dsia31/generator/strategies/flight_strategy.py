"""Reference strategy for applying a completed creative edit before a booking cutoff."""
from decimal import Decimal
from dsia import F
from compile_reference import base,finish,refs,metric,simple_scope

def compile_flight(case):
    req=case["request"];q=req["question"].lower()
    if not q.startswith("review the a/b report") or "before the next flight" not in q:return None,"outside flight decision family"
    comps=case["reference_results"].get("comparisons",{})
    if len(comps)!=1:return None,"exactly one completed comparison needed"
    ident,comp=next(iter(comps.items()))
    if comp["status"]!="numeric_reference" or len(comp["arms"])!=2 or any(len(a["delivery_ids"])!=1 for a in comp["arms"]):return None,"ambiguous trial arms"
    records={p["delivery"]["delivery_id"]:p for p in case["evidence"]}
    arms=sorted(comp["arms"],key=lambda x:x["arm_id"]); first,second=[records[a["delivery_ids"][0]] for a in arms]
    old,new=first["ad"],second["ad"]
    if not old["ad_copy"] or not new["ad_copy"] or not new["ad_copy"].endswith(old["ad_copy"]) or old["media_path"]!=new["media_path"]:
        return None,"actual creative delta unsupported"
    opening=new["ad_copy"][:-len(old["ad_copy"])].strip();cta=old["cta"]!=new["cta"]
    if not opening or not all("random" in a["assignment_method"].lower() and "added an opening line" in a["changed_element"].lower() for a in comp["assignments"]):
        return None,"assignment or change not independently confirmed"
    eligible=[p for p in case["evidence"] if p["reference"]["eligible_campaign_scope"]]
    if not simple_scope(eligible) or len(eligible)!=2 or {p["delivery"]["delivery_id"] for p in eligible}!={first["delivery"]["delivery_id"],second["delivery"]["delivery_id"]}:return None,"scope alternatives unsupported"
    if req["objective"]=="net_value" and not req["outcome_value_usd"]:return None,"unit contribution missing"
    metrics=[];citations=[];reasons=[];values=[];score=[]
    for p,a in zip([first,second],arms):
        n=a["qualifying_count"];spend=F(a["spend_usd"])
        if n is None or not spend or not n:return None,"qualifying outcome missing"
        obj=req["objective"]
        v=spend/n if obj=="cost_per_outcome" else F(n) if obj=="max_confirmed_outcomes" else n*(F(req["outcome_value_usd"])-F(req["incentive_cost_usd"] or 0))-spend
        m=metric(p,req,float(v),"confirmed");metrics.append(m);values.append(v);citations.extend(refs(p))
        g=p["secondary_report"]
        if not g:return None,"secondary evidence missing"
        a["secondary_numerator"]=g["numerator"]
        a["secondary_denominator"]=g["denominator"]
        if g["numerator"] is None and not g["settles_on"]:return None,"unknown settlement timing"
        reasons.append(f"{a['arm_id']} / {p['ad']['ad_id']} spent ${float(spend):.2f}, {n} qualifying outcomes, {obj}={float(v):.6g}; guardrail {g['numerator']}/{g['denominator']} = {a['secondary_rate_pct']}%, meets={a['secondary_meets_limit']}."+
                       (f" Report settles {g['settles_on']}; decision deadline {req['decision_deadline']}; "+("after deadline." if g["settles_on"]>req["decision_deadline"] else "may be available by deadline, rerun then.") if g["settles_on"] else ""))
        a["primary_reference"]={"name":obj,"value":float(v)}
        if m["secondary"]["meets_limit"] is True and (obj!="net_value" or v>0):
            score.append((v if obj=="cost_per_outcome" else -v,p))
    change=values[1]-values[0]
    reasons.append(f"Treatment minus control in {req['objective']} = {float(change):.6g}; historical equal-arm comparison.")
    if values[0]:reasons.append(f"Relative change against control = {float(change/abs(values[0])*100):.4g}%.")
    explanation="The catalog confirms only the opening line changed; the CTA and asset are fixed." if not cta else "The catalog confirms the opening line and CTA both changed; the effect belongs to the package, not the opening alone."
    reasons.append(explanation)
    winner=min(score,key=lambda x:x[0])[1] if score else None
    budget=F(req["budget_usd"]);allocation=[]
    if winner:
        amount=min(budget,F(winner["scope"]["max_spend_usd"]))
        allocation=[{"ad_variant_id":winner["ad"]["ad_id"],"scope":{"scope_id":winner["scope"]["scope_id"]},"allocation_usd":float(amount)}]
    reasons.append(f"Use {winner['ad']['ad_id']} for today's eligible flight." if winner else "No eligible settled passing option; hold all spend.")
    if second["reference"]["secondary_meets_limit"] is None:reasons.append("Do not apply the edit today; wait for the treatment guardrail and reassess only when settled.")
    elif second["reference"]["secondary_meets_limit"] is False:reasons.append("Do not apply the edit while it violates the protected metric.")
    elif winner and winner["ad"]["ad_id"]==new["ad_id"]:reasons.append("Apply the treatment as the tested package in this eligible placement.")
    else:reasons.append("Keep the control on present evidence.")
    row=base(case)
    varied=["opening line"]+(["CTA label"] if cta else [])
    held=["eligible audience","placement","delivery dates","media asset","offer","original body copy","arm spend"]+([] if cta else ["CTA label"])
    row["comparisons_json"]=[{"status":"analyzed","comparison_id":ident,"arms":[a["arm_id"] for a in arms],
        "varied":varied,"held_fixed":held,"finding":" ".join(reasons),"arm_metrics":arms}]
    row["creative_recommendations_json"]=[{"ad_variant_id":new["ad_id"],"element":"added opening line","reference":opening,
        "proposed_change":"Keep the recorded treatment as a complete package only if its settled guardrail and primary decision qualify; otherwise wait or retain the control.",
        "source_id":new["ad_id"],"reason":explanation}]
    if cta:
        row["comparisons_json"].append({"status":"proposed","comparison_id":None,"arms":["existing body with fixed CTA","same body with fixed CTA and added opening"],
            "varied":["opening line"],"held_fixed":["CTA label","audience","placement","offer","asset","spend per arm"],
            "decision_rule":f"After both arms settle, adopt only if {req['objective']} improves and {req['secondary_metric']} {req['secondary_operator']} {req['secondary_limit_pct']}%."})
    citations.extend([{"source_id":ident,"detail":"Randomized comparison and documented controls."},
        {"source_id":old["ad_id"],"detail":old["ad_copy"]+"; CTA "+str(old["cta"])},
        {"source_id":new["ad_id"],"detail":new["ad_copy"]+"; CTA "+str(new["cta"])}])
    for p in case["evidence"]:
        if not p["scope"]["eligible"]:
            citations.extend(refs(p));reasons.append(f"Exclude {p['scope']['scope_id']}: ineligible for this buy.")
    return finish(row,req,allocation,metrics,citations," ".join(reasons)),None

