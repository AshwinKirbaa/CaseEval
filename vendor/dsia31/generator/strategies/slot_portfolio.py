"""Roll out approved document and compare mutually exclusive signed test slots."""
from decimal import Decimal
from dsia import F
from compile_reference import base,finish,refs
from constraints_v3 import metrics,allocation
from feasibility import approved_slots,assess_slots
def applies(c):
    q=c["request"]["question"].lower()
    return ("approved slot quotes" in q or "signed test inventory" in q) and "general" in q and "pdf" in q
def compile_slots(c):
    r=c["request"];choices=[]
    for p in c["evidence"]:
        if not p["reference"]["eligible_campaign_scope"] or p["reference"]["secondary_meets_limit"] is not True:continue
        for l in p["current_limits"]:
            slots=approved_slots(l["reason"],r["as_of"][:4])
            if len(slots)==2:choices.append((p,l,slots))
    if len(choices)!=1:return None,"unique signed general-guide test inventory absent"
    p,l,slots=choices[0]
    if l["max_spend_usd"] is None or l["remaining_capacity"] is not None:return None,"unsupported rollout cap"
    budget=F(r["budget_usd"]);amount=min(budget,F(l["max_spend_usd"]),F(p["scope"]["max_spend_usd"]) if p["scope"]["max_spend_usd"] is not None else budget)
    balance=budget-amount;assess=assess_slots(slots,r["decision_deadline"],str(float(balance)),r["as_of"])
    chosen=max((x for x in assess if x["eligible"]),key=lambda x:(x["samples"],-x["cost"]),default=None)
    row=base(c);comp=[]
    for x in assess:
        comp.append({"status":"proposed","comparison_id":None,"arms":["current general-guide opening","opening directed at platform engineering leads"],"varied":["opening copy"],"held_fixed":["general PDF","CTA","placement","eligible audience","offer","spend per arm"],"decision_rule":f"Adopt only if settled cost per {r['success_event']} improves and {r['secondary_metric']} {r['secondary_operator']} {r['secondary_limit_pct']}%.","slot":x["name"],"estimated_cost_usd":float(x["cost"]),"available_for_test_usd":float(balance),"minimum_per_arm":x["minimum"],"approved_per_arm":x["capacity"],"per_arm_per_day":x["daily"],"delivery_days":x["delivery_days"],"review_days":x["lag"],"result_date":x["earliest"].isoformat(),"max_per_arm_by_deadline":x["samples"],"fits_budget":x["fits_budget"],"fits_roster":x["fits_roster"],"fits_deadline":x["fits_deadline"],"qualifies":x["eligible"],"selected":x is chosen})
    row["comparisons_json"]=comp
    reason=f"Fund the signed general-guide rollout USD {float(amount):.2f}; USD {float(balance):.2f} remains. Start and review dates use day zero and full delivery/review days. "+("Choose "+chosen["name"]+" with "+str(chosen["samples"])+" eligible people per arm." if chosen else "Neither signed slot qualifies. Earlier start, additional approved unique enrollment, or a later deadline is required.")+" "+str(comp)
    return finish(row,r,[allocation(p,amount)],metrics(c),[v for pp in c["evidence"] for v in refs(pp)],reason),None
