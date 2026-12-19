"""Assigned-arm reconciliation with disjoint, pending, or contaminated cohorts."""
import json
from decimal import Decimal
from dsia import F
from compile_reference import base,finish,refs

def applies(c):
 q=c["request"]["question"].lower()
 return any(k in q for k in ["reconstruct the assigned-arm readout","household eligibility audit","latest returns review","reconstruct the opening-line experiment","two delivery blocks behind the reported caption lift"])
def classify(assign):
 texts=" ".join(a["assignment_method"].lower() for a in assign)
 if any(x in texts for x in ("cannot clear household overlap","legacy crm","automatic audience expansion","unlinked roster of returning practice workspaces")):return "contaminated"
 if "publisher check" in texts and "still open" in texts:return "pending"
 if "disjoint subjects" in texts and "distinct eligible keys" in texts or "roster passed deduplication" in texts and "no replacements" in texts:return "deduplicated"
 return None

def arm_metrics(p,req,spend,n,num,den,delivery_ids,mode):
 rate=F(100*num)/den if num is not None and den else None
 return {"ad_variant_id":p["ad"]["ad_id"],"scope":{"scope_id":p["scope"]["scope_id"]},"delivery_ids":delivery_ids,"spend_usd":float(spend),"qualifying_outcomes":n,
 "primary":{"name":req["objective"],"value":float(spend/n) if n else None,"unit":"USD","status":"confirmed" if n is not None else "pending" if mode=="pending" else "unavailable"},
 "secondary":{"name":req["secondary_metric"],"value":float(rate) if rate is not None else None,"unit":"percent","status":"confirmed" if rate is not None else "unavailable","operator":req["secondary_operator"],"limit":float(req["secondary_limit_pct"]),"meets_limit":rate<=F(req["secondary_limit_pct"]) if rate is not None else None}}
def compile_pooled(c):
 r=c["request"];comps=c["reference_results"].get("comparisons",{})
 if len(comps)!=1 or r["objective"]!="cost_per_outcome":return None,"no supported comparison"
 ident,t=next(iter(comps.items()));assign=t["assignments"];mode=classify(assign)
 if mode is None:return None,"assignment audit not decisive"
 by={p["delivery"]["delivery_id"]:p for p in c["evidence"]};arms=sorted(set(a["arm_id"] for a in assign));metrics=[];evidence=[];reasons=[];av=[];raw=[]
 if len(arms)!=2:return None,"two arms required"
 for i,arm in enumerate(arms):
  ids=[a["delivery_id"] for a in assign if a["arm_id"]==arm];ps=[by[did] for did in ids];p=ps[0]
  if any(x["ad"]["ad_id"]!=p["ad"]["ad_id"] for x in ps):return None,"mixed ad variants"
  sums=[]
  for x in ps:
   o=x["qualifying_report"];g=x["secondary_report"]
   if not o or not g or g["numerator"] is None:return None,"source snapshot missing"
   summaries={"delivery_id":x["delivery"]["delivery_id"],"scope_id":x["scope"]["scope_id"],"eligible":x["scope"]["eligible"],"spend":x["delivery"]["spend_usd"],"count":o["count"],"numerator":g["numerator"],"denominator":g["denominator"],"outcome_report_id":o["report_id"],"secondary_report_id":g["report_id"],"settles_on":o["settles_on"]}
   sums.append(summaries);evidence.extend(refs(x));reasons.append(str(summaries))
   for event in x["all_event_snapshots"]:
    if "dashboard" in event["event"] or event["measurement_definition"]:
     evidence.append({"source_id":event["report_id"],"detail":str(event)});reasons.append(f"{event['report_id']} {event['event']}: {event['count']}; {event['measurement_definition']}.")
  if i==1 and mode=="contaminated":
   # Report separately, never combine the selected and overlapping refill cohorts.
   for x,s in zip(ps,sums):
    metrics.append(arm_metrics(x,r,F(s["spend"]),s["count"],s["numerator"],s["denominator"],[s["delivery_id"]],mode))
   raw.append({"arm_id":arm,"deliveries":sums,"pooling":"prohibited; selected and overlapping households"})
   continue
  spend=sum((F(x["spend"]) for x in sums),F(0));n=sum(x["count"] for x in sums) if all(x["count"] is not None for x in sums) else None;num=sum(x["numerator"] for x in sums);den=sum(x["denominator"] for x in sums)
  # Pending first-publication result remains null even though guard counts can be aggregated under mutually exclusive roster.
  if i==1 and mode=="pending" and not all("mutually exclusive" in a["held_fixed"].lower() for a in assign):return None,"pending arm roster not established"
  m=arm_metrics(p,r,spend,n,num,den,ids,mode);metrics.append(m);raw.append({"arm_id":arm,"deliveries":sums,"pooled":m})
  reasons.append(f"{arm}: spend USD {float(spend):.2f}, qualifying count {n}, cost {m['primary']['value']}, secondary {num}/{den} = {m['secondary']['value']}%.")
  if n and m["secondary"]["meets_limit"] and all(x["reference"]["eligible_campaign_scope"] for x in ps):av.append((spend/n,p))
 if not av:return None,"no supported incumbent"
 old=by[assign[0]["delivery_id"]];new=by[next(a["delivery_id"] for a in assign if a["arm_id"]!=arms[0])]
 if not new["ad"]["ad_copy"].endswith(old["ad"]["ad_copy"]) or old["ad"]["media_path"]!=new["ad"]["media_path"] or old["ad"]["cta"]!=new["ad"]["cta"]:return None,"actual opening delta not confirmed"
 added=new["ad"]["ad_copy"][:-len(old["ad"]["ad_copy"])].strip()
 if not added:return None,"opening missing"
 winner=min(av,key=lambda z:z[0])[1];amount=min(F(r["budget_usd"]),F(winner["scope"]["max_spend_usd"]) if winner["scope"]["max_spend_usd"] is not None else F(r["budget_usd"]))
 if any(x["current_limits"] for x in [winner]):return None,"ad-specific terms outside strategy"
 if mode=="deduplicated":finding="Independent roster/return reconciliation establishes mutually exclusive assignments and deduplicated qualifying keys; sum actual disjoint batch counts and denominators. The isolated copy change is the added opening. Historical result supports this cohort, while the secondary limit controls rollout."
 elif mode=="pending":finding="Treatment browser-session dashboard rows include previews and migrated drafts, not unique verified publications. Both publisher checks remain pending; no treatment CPA or lift. Wait for deduplicated eligible verified campaign IDs before deciding; retain control now."
 else:finding="The recorded assignment is contaminated: "+" ".join(a["assignment_method"] for a in assign)+". Do not sum potentially overlapping or ineligible batches or attribute the raw gain to the opening. Rerun randomized eligible subject-level assignments, exclude overlap, and deduplicate qualifying event keys."
 reason=" ".join(reasons)+" "+finding+f" Added line: {added}. Fund {winner['ad']['ad_id']} USD {float(amount):.2f} under settled guardrail."
 row=base(c);evidence.append({"source_id":ident,"detail":" ".join(a["assignment_method"]+" "+a["held_fixed"] for a in assign)})
 evidence.extend([{"source_id":old["ad"]["ad_id"],"detail":old["ad"]["ad_copy"]},{"source_id":new["ad"]["ad_id"],"detail":new["ad"]["ad_copy"]}])
 row["creative_recommendations_json"]=[{"ad_variant_id":new["ad"]["ad_id"],"element":"opening line","reference":added,"proposed_change":"Retain tested line only if current qualified evidence supports promotion; otherwise wait or rerun isolated cue.","source_id":new["ad"]["ad_id"]}]
 row["comparisons_json"]=[{"status":"analyzed","comparison_id":ident,"arms":arms,"varied":["opening line"],"held_fixed":["offer","CTA","media","original body copy","market","channel","dates"],"finding":finding,"arm_metrics":raw}]
 if mode!="deduplicated" or winner["ad"]["ad_id"]==old["ad"]["ad_id"]:
  variation="opening line" if mode!="deduplicated" else "size-fit guidance in opening"
  row["comparisons_json"].append({"status":"proposed","comparison_id":None,"arms":["incumbent copy",("same body with added opening on disjoint, deduplicated roster" if mode!="deduplicated" else "same body with explicit size/fit check before purchase")],"varied":[variation],"held_fixed":["eligible subject roster","media","offer","CTA","market","placement","spend per arm","measurement window"],"decision_rule":f"After both cohorts settle, adopt if cost per {r['success_event']} falls and {r['secondary_metric']} {r['secondary_operator']} {r['secondary_limit_pct']}%; require unique eligible outcome keys."})
 return finish(row,r,[{"ad_variant_id":winner["ad"]["ad_id"],"scope":{"scope_id":winner["scope"]["scope_id"]},"allocation_usd":float(amount)}],metrics,evidence,reason),None

