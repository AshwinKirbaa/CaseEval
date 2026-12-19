"""Multimodal approval across package, body language, CTA, playback and signed limits."""
import json
from decimal import Decimal
from dsia import F
from creative_rules import next_edit
from compile_reference import base,finish,refs,metric

def binding(p,receipts,hashes):
 if len(p["current_limits"])!=1:return None
 l=p["current_limits"][0];ad=p["ad"];paths=ad["media_path"].splitlines() if ad["media_path"] else []
 seg=p["segments"];window=[min(x["segment_start_ms"] for x in seg),max(x["segment_end_ms"] for x in seg)] if seg else None
 matches=[x for x in receipts if x["rule_fragment"].lower() in l["reason"].lower() and x["assets"]==paths and all(hashes.get(a)==b for a,b in x["asset_hashes"].items()) and (x["window"] is None or x["window"]==window) and (not x["copy_contains"] or x["copy_contains"] in ad["ad_copy"]) and (x["cta"] is None or x["cta"]==ad["cta"])]
 return matches[0] if len(matches)==1 else None

def applicable(c,receipts):
 return any(x["rule_fragment"].lower() in l["reason"].lower() for p in c["evidence"] for l in p["current_limits"] for x in receipts)

def compile_visual(c,receipts,hashes):
 r=c["request"];q=r["question"].lower()
 ep=[p for p in c["evidence"] if p["reference"]["eligible_campaign_scope"]]
 if len(ep)!=2 or r["objective"]!="cost_per_outcome":return None,"unsupported placement alternatives"
 obs=[binding(p,receipts,hashes) for p in ep]
 if any(x is None for x in obs) or sum(x["approved"] for x in obs)!=1:return None,"exact signed creative clearance not unique"
 mm=[];ev=[];reason=[];funded=[];target=None
 for p,x in zip(ep,obs):
  ref=p["reference"];l=p["current_limits"][0]
  if ref["cost_per_outcome_usd"] is None or ref["secondary_meets_limit"] is None or l["max_spend_usd"] is None or l["remaining_capacity"] is not None:return None,"outcome, guardrail or cap unavailable"
  item=metric(p,r,ref["cost_per_outcome_usd"],"confirmed")
  item["creative_clearance"]={"limit_id":l["limit_id"],"approved":x["approved"],"observation":x["observation"],"window":x["window"],"asset_hashes":x["asset_hashes"]}
  mm.append(item);ev.extend(refs(p));ev.append({"source_id":p["ad"]["ad_id"],"detail":x["observation"]+"; copy "+str(p["ad"]["ad_copy"])+"; CTA "+str(p["ad"]["cta"])})
  for seg in p["segments"]:ev.append({"source_id":seg["segment_report_id"],"detail":str(seg)})
  if x.get("provider_observation"):
   source=x["provider_observation"];ev.append({"source_id":source["source_id"],"detail":f"Review window {source['review_scope']}, observed timestamp {source['timestamp_ms']}; {x['observation']}"})
  reason.append(f"{p['ad']['ad_id']} / {p['delivery']['delivery_id']}: {x['observation']} Scope language {p['scope']['language']}; signed {l['limit_id']} approval={x['approved']}. {ref['qualifying_count']} outcomes, CPA {ref['cost_per_outcome_usd']:.4g}, guardrail {ref['secondary_rate_pct']:.5g}%, meets={ref['secondary_meets_limit']}.")
  if x["approved"]:
   target=(p,x)
   if ref["secondary_meets_limit"]:
    amount=min(F(r["budget_usd"]),F(l["max_spend_usd"]),F(p["scope"]["max_spend_usd"]) if p["scope"]["max_spend_usd"] is not None else F(r["budget_usd"]))
    if amount>0:funded=[{"ad_variant_id":p["ad"]["ad_id"],"scope":{"scope_id":p["scope"]["scope_id"]},"allocation_usd":float(amount)}]
 p,x=target;row=base(c)
 x=dict(x,next_edit=next_edit(r["question"],x["observation"],x["rule_fragment"]))
 row["creative_recommendations_json"]=[{"ad_variant_id":p["ad"]["ad_id"],"element":"signed clearance cue","reference":x["observation"],"proposed_change":x["next_edit"],"source_id":p["ad"]["ad_id"]}]
 if "working pickup-time choice" in x["rule_fragment"].lower():
  segments=p["segments"];winner=max(segments,key=lambda s:F(s["cta_clicks"])/s["playbacks_at_start"] if s["playbacks_at_start"] else F(0))
  reason.append(f"Segment {winner['segment_report_id']} at {winner['segment_start_ms']}–{winner['segment_end_ms']}ms has {winner['cta_clicks']} CTA clicks / {winner['playbacks_at_start']} starts = {100*winner['cta_clicks']/winner['playbacks_at_start']:.3f}%; strongest observed click rate. Opening-cue change is a hypothesis, not causal proof.")
 if "report both completed arms" in q:
  comps=c["reference_results"].get("comparisons",{})
  if len(comps)!=1:return None,"comparison missing"
  ident,test=next(iter(comps.items()))
  if test["status"]!="numeric_reference" or len(test["arms"])!=2 or any(len(a["delivery_ids"])!=1 for a in test["arms"]):return None,"comparison arms unsupported"
  if not all("random" in a["assignment_method"].lower() and "mutually exclusive" in a["assignment_method"].lower() for a in test["assignments"]):return None,"assignment audit incomplete"
  a,b=ep;changes=[];fixed=["eligible audience","placement","dates","qualifying cohort","offer","destination"]
  if a["ad"]["media_path"]!=b["ad"]["media_path"] or obs[0]["window"]!=obs[1]["window"]:changes.append("served presentation / playback")
  else:fixed.append("media asset")
  if a["ad"]["ad_copy"]!=b["ad"]["ad_copy"]:changes.append("body-copy language/message")
  else:fixed.append("body copy")
  if a["ad"]["cta"]!=b["ad"]["cta"]:changes.append("CTA")
  else:fixed.append("CTA")
  if not changes:return None,"no actual difference"
  armtext=" ".join(f"{z['arm_id']} {z['delivery_ids'][0]}: {z['qualifying_count']} outcomes on USD {z['spend_usd']:.2f}, CPA {z['cost_per_outcome_usd']:.4f}, secondary {z['secondary_numerator']}/{z['secondary_denominator']}={z['secondary_rate_pct']:.5g}%." for z in test["arms"])
  finding=armtext+" Actual changes: "+", ".join(changes)+". "+("Multiple elements changed; compare packages, no isolated causal credit." if len(changes)>1 else "Randomized same-cohort comparison supports the recorded presentation or copy difference only; it does not establish every individual visual feature.")
  row["comparisons_json"]=[{"status":"analyzed","comparison_id":ident,"arms":[z["arm_id"] for z in test["arms"]],"varied":changes,"held_fixed":fixed,"finding":finding,"arm_metrics":test["arms"]},{"status":"proposed","comparison_id":None,"arms":["approved package unchanged","approved package with one concise new opening eligibility cue"],"varied":["opening copy cue"],"held_fixed":["approved media or served window","approved cue","audience","placement","offer","destination","CTA","all other wording","spend per arm"],"decision_rule":f"After settlement adopt only if cost per {r['success_event']} improves and {r['secondary_metric']} {r['secondary_operator']} {r['secondary_limit_pct']}%."}]
  if x["next_edit"]:row["comparisons_json"][1]["arms"][1]=x["next_edit"]
  ev.append({"source_id":ident,"detail":"Owner-signed randomized mutually exclusive assignment; actual catalog and served windows compared."})
  reason.append(finding)
 reason.append(f"Approved {p['ad']['ad_id']}; {x['next_edit']}. "+("Fund it within cap." if funded else "No funding because approved option fails guardrail or cap."))
 return finish(row,r,funded,mm,ev," ".join(reason)),None


