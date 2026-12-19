"""Reference strategy for an approval-pending creative test and today's funding."""
import re
from decimal import Decimal
from dsia import F
from compile_reference import base, finish, refs, metric

QUESTION = re.compile(r"the draft creative question is [‘'](.+?)[’']\s*The test is awaiting approval",re.I)
SHARED = re.compile(r"shared cap covers (ad_\d+) and (ad_\d+) together", re.I)
CAP = re.compile(r"shared cap published and effective on (\d{4}-\d{2}-\d{2}) (?:is|was) \$(\d+(?:\.\d+)?)", re.I)
HYPOTHESES = {
"should the ad show a passing test result before the demo preview?":("passing-test cue timing","demo first, passing test result later","passing test result first, same demo afterward"),
"when should the workflow check appear in the ad?":("workflow-check timing","workflow check after main benefit","workflow check before main benefit"),
"could an isolated first-flavor shot improve qualified orders?":("first flavor presentation","existing first shot","first shot isolates the featured Creme Bar flavor"),
"would explaining the first session more plainly improve verified opens?":("first-session wording","existing first-session wording","plain-language first-session instruction"),
"can a result verification cue improve completed practice runs?":("result verification cue","no explicit expected-result cue","explicit instruction to verify assigned output against expected result"),
"does moving the first-order cue earlier reduce low-intent installs?":("first-order cue timing","existing first-order cue later","same first-order cue at opening"),
"could finance-specific examples make the right guide easier to recognize?":("example specificity","general examples","finance-specific examples identifying the intended guide"),
"should the zip availability check appear before the basket example?":("ZIP-check timing","basket example first","same ZIP eligibility check before basket example"),
"would a more explicit model check avoid low-quality starts?":("model eligibility wording","existing model check","explicit supported-device model and condition check"),
"can the first shot show the ear fit while holding the use case fixed?":("opening shot framing","existing opening framing","first shot close-up of actual ear-clip fit, same use case"),
"would showing the correct parlour name first reduce location errors?":("parlour-name timing","correct parlour name appears later","same correct participating parlour name at opening"),
"should test mode be shown before the first payment interaction?":("test-mode cue timing","test-mode cue after first interaction","same test-mode cue before first payment interaction"),
"should the sizing guide show its audience more explicitly?":("intended audience cue","existing guide audience wording","explicit eligible intended audience on sizing guide"),
"should retailer availability appear before the festive montage?":("availability cue timing","festive montage first","same verified retailer availability before festive montage"),
"should the draft-to-publish step appear before the high-level benefit?":("workflow step timing","high-level benefit first","show sandbox draft-to-publish step before benefit"),
"would stating pin-code eligibility reduce mismatched clicks?":("PIN-code eligibility wording","existing offer wording","explicit delivery PIN-code eligibility condition"),
"would showing the exact workflow earlier change qualified orders?":("workflow cue timing","existing workflow demonstration later","same exact eligible switcher workflow at opening"),
}

def compile_pending(case):
    req=case["request"];q=req["question"];match=QUESTION.search(q)
    if not match or "give the current rollout allocation" not in q.lower() or req["objective"]!="cost_per_outcome":
        return None,"request outside exact approval-pending family"
    hypothesis=match[1].lower()
    if hypothesis not in HYPOTHESES:
        return None,"draft hypothesis has no verified controlled variation"
    shared=SHARED.search(q); budget=F(req["budget_usd"])
    terms=[(date,F(amount)) for date,amount in CAP.findall(q) if date<=req["as_of"]]
    if shared and not terms:return None,"shared cap unavailable at cutoff"
    cap=min(v for date,v in terms if date==max(d for d,_ in terms)) if shared else budget
    if shared and len({v for d,v in terms if d==max(d for d,_ in terms)})!=1:return None,"conflicting current shared cap"
    eligible=[p for p in case["evidence"] if p["reference"]["eligible_campaign_scope"]]
    if not eligible or len({(p["ad"]["ad_id"],p["scope"]["scope_id"]) for p in eligible})!=len(eligible):
        return None,"duplicate or missing placement evidence"
    if shared and {p["ad"]["ad_id"] for p in eligible}!=set(shared.groups()):return None,"unexpected shared-cap candidate"
    candidates=[];metrics=[];citations=[];reasons=[]
    for p in eligible:
        r=p["reference"];d=p["delivery"];lims=p["current_limits"]
        if any(l["reason"]!="Current signed spend clearance for this placement." or l["remaining_capacity"] is not None for l in lims):return None,"unsupported current booking condition"
        if r["secondary_meets_limit"] is True and not lims:return None,"passing placement lacks current signed clearance"
        scope_cap=F(p["scope"]["max_spend_usd"]) if p["scope"]["max_spend_usd"] is not None else budget
        max_spend=min([scope_cap,budget]+[F(l["max_spend_usd"]) for l in lims if l["max_spend_usd"] is not None])
        if r["cost_per_outcome_usd"] is None:return None,"qualifying outcome unavailable for ranking"
        m=metric(p,req,r["cost_per_outcome_usd"],"confirmed")
        metrics.append(m);citations.extend(refs(p))
        reasons.append(f"{d['ad_id']} / {d['scope_id']}: {r['qualifying_count']} qualifying outcomes for ${d['spend_usd']:.2f}; cost ${r['cost_per_outcome_usd']:.4f}; guardrail {r['secondary_rate_pct']}%, passes={r['secondary_meets_limit']}; current placement ceiling ${float(max_spend):.2f}.")
        if r["secondary_meets_limit"] is True:candidates.append((F(d["spend_usd"])/r["qualifying_count"],p,max_spend))
    remain=min(budget,cap);scope_left={p["scope"]["scope_id"]: F(p["scope"]["max_spend_usd"]) if p["scope"]["max_spend_usd"] is not None else budget for p in eligible}
    allocation=[]
    for _,p,max_spend in sorted(candidates,key=lambda x:x[0]):
        sid=p["scope"]["scope_id"];amount=min(remain,max_spend,scope_left[sid])
        if amount>0:
            allocation.append({"ad_variant_id":p["ad"]["ad_id"],"scope":{"scope_id":sid},"allocation_usd":float(amount)})
            remain-=amount;scope_left[sid]-=amount
    if not allocation:return None,"no settled eligible rollout"
    target=next((p for p in eligible if p["ad"]["ad_id"]==shared[2]),None) if shared else next(p for p in eligible if p["ad"]["ad_id"]==allocation[0]["ad_variant_id"])
    if not target:return None,"second variant not located"
    element,control,treatment=HYPOTHESES[hypothesis]
    row=base(case)
    row["creative_recommendations_json"]=[{"ad_variant_id":target["ad"]["ad_id"],"element":element,"reference":match[1],
        "proposed_change":treatment,"source_id":case["case_id"],"reason":"A proposed controlled edit addressing the client's draft question; approval pending."}]
    row["comparisons_json"]=[{"status":"proposed","comparison_id":None,"arms":[target["ad"]["ad_id"]+": "+control,target["ad"]["ad_id"]+": "+treatment],
        "varied":[element],"held_fixed":["same ad variant and all other creative elements","CTA","offer","audience eligibility","placement","test period","spend per arm"],
        "decision_rule":f"Only run after approval. After both arms settle, adopt if cost per {req['success_event']} decreases and {req['secondary_metric']} {req['secondary_operator']} {req['secondary_limit_pct']}%.",
        "approval_status":"pending","test_ad_variant_id":target["ad"]["ad_id"],"test_scope_id":target["scope"]["scope_id"]}]
    citations.append({"source_id":target["ad"]["ad_id"],"detail":f"Existing candidate for proposed comparison: {target['ad']['ad_copy']}; CTA {target['ad']['cta']}."})
    if shared:
        effective=max(d for d,_ in terms)
        reasons.append(f"Shared cap for {shared[1]} and {shared[2]} is ${float(cap):.2f}, published/effective {effective}; earlier terms superseded.")
    reasons.append(f"Approval-pending test of {target['ad']['ad_id']} in {target['scope']['scope_id']} changes only {element} and does not affect today's rollout or spend. The proposed comparison has no approved budget or observed outcome.")
    return finish(row,req,allocation,metrics,citations," ".join(reasons)),None

