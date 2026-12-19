"""Explicit conflict and conditional evidence for unverified multi-delivery language trials."""
import json,re
from decimal import Decimal
from dsia import F
from compile_reference import base,finish,refs,metric
from algorithms import union_count_bounds

def crop_applicable(c):return "panchvati, nashik amul parlour needs a rollout decision" in c["request"]["question"].lower()
def compile_language_crop(c,receipt,hashes):
 r=c["request"];q=r["question"].lower();comps=c["reference_results"].get("comparisons",{})
 if len(comps)!=1 or hashes.get(receipt["asset"])!=receipt["asset_sha256"]:return None,"missing comparison or source crop evidence"
 ident,t=next(iter(comps.items()));assign=t["assignments"];arms=sorted({a["arm_id"] for a in assign})
 if len(arms)!=2 or not all("random" in a["assignment_method"].lower() and "marathi" in a["assignment_method"].lower() and "language from english to marathi" in a["changed_element"].lower() for a in assign):return None,"language assignment not established"
 by={p["delivery"]["delivery_id"]:p for p in c["evidence"]}
 allps=[by[a["delivery_id"]] for a in assign]
 if len({p["ad"]["media_path"] for p in allps})!=1 or allps[0]["ad"]["media_path"]!=receipt["asset"] or len({p["ad"]["cta"] for p in allps})!=1:return None,"shared source/copy controls unresolved"
 if any(not p["reference"]["eligible_campaign_scope"] or not p["qualifying_report"] or p["qualifying_report"]["count"] is None or not p["secondary_report"] or p["secondary_report"]["numerator"] is None for p in allps):return None,"missing eligible outcomes"
 crop="top 76% of the image" in q;locked="must run in full" in q and "no alternate artwork, crop, or text-only" in q
 if not crop and not locked:return None,"production rule ambiguous"
 control=[by[a["delivery_id"]] for a in assign if a["arm_id"]==arms[0]];treatment=[by[a["delivery_id"]] for a in assign if a["arm_id"]==arms[1]]
 if len(control)!=1 or len(treatment)<2:return None,"unsupported arm shape"
 cp=control[0];n=[p["qualifying_report"]["count"] for p in treatment];num=[p["secondary_report"]["numerator"] for p in treatment];den=[p["secondary_report"]["denominator"] for p in treatment]
 spend=sum(F(p["delivery"]["spend_usd"]) for p in treatment);conditional={"reported_sum":sum(n),"conditional_cpa":float(spend/sum(n)),"conditional_guardrail_rate":100*sum(num)/sum(den),"unique_outcome_lower":union_count_bounds(n)[0],"unique_outcome_upper":union_count_bounds(n)[1],"guardrail_upper_bound_pct":100*sum(num)/max(den),"conditional_only":True}
 mm=[];ev=[]
 for p in allps:
  z=metric(p,r,p["reference"]["cost_per_outcome_usd"],"confirmed")
  z["delivery_id"]=p["delivery"]["delivery_id"];z["creative_clearance"]={"full_asset":"wrong address","approved_render":"top 76% only" if crop else "none"}
  if p in treatment:z["conditional_arm_bounds"]=conditional
  mm.append(z);ev.extend(refs(p))
 ev.append({"source_id":ident,"detail":"Assignment randomized audience preferred language Marathi; treatment batches not explicitly deduplicated."})
 ev.append({"source_id":cp["ad"]["ad_id"],"detail":receipt["full_observation"]+" "+receipt["crop_observation"]})
 for p in treatment:ev.append({"source_id":p["ad"]["ad_id"],"detail":p["ad"]["ad_copy"]})
 reason=receipt["full_observation"]+" "+receipt["crop_observation"]+" Historical trial used same image, audience Marathi preference, offer, placement, CTA and equal arm spend, and isolated English vs Marathi body copy by assigned arms. Multiple treatment deliveries lack explicit disjoint outcome-key audit. Control "+str(cp["reference"])+f". Treatment reports {n} outcomes and {num}/{den} rejected; conditional sums {conditional}. Do not treat reported sum as verified unique count or infer a safe combined rate."
 alloc=[]
 if crop:
  if cp["reference"]["secondary_meets_limit"] is not True:return None,"control does not qualify"
  amount=min(F(r["budget_usd"]),F(cp["scope"]["max_spend_usd"]))
  alloc=[{"ad_variant_id":cp["ad"]["ad_id"],"scope":{"scope_id":cp["scope"]["scope_id"]},"allocation_usd":float(amount)}]
  reason+=" Signed top 76% crop removes the conflicting address; retain exact Panchvati caption and original CTA. Control is confirmed eligible. Do not authorize treatment until distinct outcome/secondary cohort keys establish the combined rate at or below limit."
 else:reason+=" Full image is locked and displays another store address. Neither caption makes that compliant; no spend, no unapproved crop or alternate artwork."
 row=base(c);row["comparisons_json"]=[{"status":"analyzed","comparison_id":ident,"arms":arms,"varied":["body-copy language"],"held_fixed":["Marathi-preferred audience","media","offer","CTA","placement","destination","dates","equal arm spend"],"finding":reason,"conditional_treatment_bounds":conditional}]
 if crop:row["creative_recommendations_json"]=[{"ad_variant_id":cp["ad"]["ad_id"],"element":"signed top crop","reference":receipt["crop_observation"],"proposed_change":"Ship top 76% only with unchanged Panchvati copy and CTA; wait for treatment roster audit.","source_id":cp["ad"]["ad_id"]}]
 return finish(row,r,alloc,mm,ev,reason),None

def compile_no_approval(c,receipt,hashes):
 r=c["request"];q=r["question"].lower()
 if "panchvati, nashik parlour wording and storefront creative" not in q or hashes.get(receipt["asset"])!=receipt["asset_sha256"]:return None,"unresolved approval"
 ep=[p for p in c["evidence"] if p["reference"]["eligible_campaign_scope"]]
 if len(ep)!=2 or len([p for p in ep if p["ad"]["media_path"]==receipt["asset"]])!=1:return None,"storefront match ambiguous"
 n=next(p for p in ep if p["ad"]["media_path"]==receipt["asset"]);other=next(p for p in ep if p is not n)
 if "Parbhani" not in other["ad"]["ad_copy"] or "Nashik" not in n["ad"]["ad_copy"]:return None,"location copy not clear"
 mm=[metric(p,r,p["reference"]["cost_per_outcome_usd"],"confirmed") for p in ep]
 row=base(c);row["creative_recommendations_json"]=[{"ad_variant_id":n["ad"]["ad_id"],"element":"location-correct storefront","reference":receipt["full_observation"],"proposed_change":"For a later approved refresh, use a verified Panchvati storefront with correct address/no conflicting location, keep Panchvati wording and CTA, then test moving the correct name earlier.","source_id":n["ad"]["ad_id"]}]
 row["comparisons_json"]=[{"status":"proposed","comparison_id":None,"arms":["approved future corrected storefront with existing Panchvati text","same approved storefront with Panchvati name first"],"varied":["location name timing"],"held_fixed":["verified location asset","CTA","offer","audience","placement","spend"],"decision_rule":f"Only after artwork approval, improve cost per {r['success_event']} with {r['secondary_metric']} {r['secondary_operator']} {r['secondary_limit_pct']}%."}]
 ev=[v for p in ep for v in refs(p)]+[{"source_id":n["ad"]["ad_id"],"detail":receipt["full_observation"]},{"source_id":other["ad"]["ad_id"],"detail":"actual still and copy identify Parbhani, not Panchvati Nashik"}]
 reason=f"Neither current approved location is supported: {n['ad']['ad_id']} copy says Panchvati, Nashik but image displays {receipt['full_observation']}; {other['ad']['ad_id']} is Parbhani wording and storefront. No crop approval given for this request. Rates are {n['reference']['secondary_rate_pct']}% and {other['reference']['secondary_rate_pct']}%, but eligible performance cannot override creative/location exclusion. Leave full budget unallocated; only a location-correct signed refresh could authorize a future test."
 return finish(row,r,[],mm,ev,reason),None


