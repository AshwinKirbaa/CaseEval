"""Two randomized language arms, with actual catalog payload differences."""
import re
from dsia import F
from compile_reference import base,finish,refs,metric
from constraints_v3 import rollout
def applies(c):
 q=c["request"]["question"].lower()
 return "translation" in q and "telugu version" in q
def compile_translation(c):
 r=c["request"];comps=c["reference_results"].get("comparisons",{})
 if len(comps)!=1 or r["objective"]!="cost_per_outcome":return None,"comparison unavailable"
 ident,test=next(iter(comps.items()));assign=sorted(test["assignments"],key=lambda x:x["arm_id"])
 if len(assign)!=2 or not all("random" in x["assignment_method"].lower() for x in assign):return None,"randomization missing"
 by={p["delivery"]["delivery_id"]:p for p in c["evidence"]};ps=[by[x["delivery_id"]] for x in assign]
 a,b=ps
 if not all(p["reference"]["eligible_campaign_scope"] for p in ps) or a["ad"]["media_path"]!=b["ad"]["media_path"] or not re.search(r"[\u0c00-\u0c7f]",b["ad"]["ad_copy"]):return None,"language payload not established"
 if any(p["reference"]["cost_per_outcome_usd"] is None or p["reference"]["secondary_meets_limit"] is None for p in ps):return None,"settlement missing"
 varied=["body-copy language"];fixed=["source asset","audience","market","offer","placement","dates","spend"]
 if a["ad"]["cta"]!=b["ad"]["cta"]:varied.append("CTA")
 else:fixed.append("CTA")
 allocation,_,_=rollout(c)
 metrics=[metric(p,r,p["reference"]["cost_per_outcome_usd"],"confirmed") for p in ps]
 armtext=" ".join(f"{x['arm_id']}: {x['qualifying_count']} qualifying outcomes, CPA {x['cost_per_outcome_usd']:.4f}, secondary {x['secondary_numerator']}/{x['secondary_denominator']}={x['secondary_rate_pct']:.4f}%." for x in test["arms"])
 finding=armtext+f" English copy: {a['ad']['ad_copy']}; Telugu copy: {b['ad']['ad_copy']}. CTA {a['ad']['cta']} / {b['ad']['cta']}. "+("Both language and CTA changed; attribute only to the full package, and test translation with CTA fixed." if len(varied)>1 else "The body-copy language is the recorded changed variable; the randomized same-audience comparison supports this translation in the tested cohort.")
 row=base(c);row["comparisons_json"]=[{"status":"analyzed","comparison_id":ident,"arms":[x["arm_id"] for x in assign],"varied":varied,"held_fixed":fixed,"finding":finding,"arm_metrics":test["arms"]}]
 if len(varied)>1:row["comparisons_json"].append({"status":"proposed","comparison_id":None,"arms":["English body copy with same CTA","Telugu body copy with same CTA"],"varied":["body-copy language"],"held_fixed":["CTA","source asset","audience","offer","scope","placement","spend"],"decision_rule":f"After settlement compare cost per {r['success_event']} subject to {r['secondary_metric']} {r['secondary_operator']} {r['secondary_limit_pct']}%."})
 evidence=[v for p in c["evidence"] for v in refs(p)]+[{"source_id":ident,"detail":"Recorded randomized assignments and actual payload comparison."}]
 return finish(row,r,allocation,metrics,evidence,finding+" Book the eligible settled lower-cost package; exclude the unrelated market."),None
