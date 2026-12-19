"""Fixed-option portfolio, bounded audit, settled zero, quoted experiment."""
import re,math
from datetime import date,datetime,timedelta
from dsia import F
from compile_reference import base,finish,refs,metric
from algorithms import portfolio,bounded_rate,result_date

def identify(q):
 q=q.lower()
 if "signed media plan offers three fixed booking options" in q:return "fixed_option_portfolio"
 if "worst-case rate" in q and "fixed 100-checkout cohort" in q:return "bounded_pending_audit"
 if "only if the current cohort has a settled count of zero" in q:return "settled_zero_trigger"
 if "use the mature evidence to fund the approved rollout placements" in q and "media per arm" in q:return "quoted_test_balance"
 if ("current signed quote" in q and "model-check opening test" in q) or ("signed new york placement quote" in q and "dresser model check" in q):return "signed_test_timeline"
 if "london video experiment" in q or "latest signed timeline" in q and "poster instructions" in q:return "signed_test_timeline"

def eligible(c):return [p for p in c["evidence"] if p["reference"]["eligible_campaign_scope"]]
def cap(p,r):
 if any(x["remaining_capacity"] is not None for x in p["current_limits"]):raise ValueError("unsupported capacity")
 return min([F(r["budget_usd"]),F(p["scope"]["max_spend_usd"]) if p["scope"]["max_spend_usd"] is not None else F(r["budget_usd"])]+[F(x["max_spend_usd"]) for x in p["current_limits"] if x["max_spend_usd"] is not None])
def all_refs(c):return [x for p in c["evidence"] for x in refs(p)]
def allocation(p,n):return {"ad_variant_id":p["ad"]["ad_id"],"scope":{"scope_id":p["scope"]["scope_id"]},"allocation_usd":float(n)}
def metrics(c):
 r=c["request"];out=[]
 for p in eligible(c):
  n=p["reference"]["qualifying_count"];v=p["reference"]["cost_per_outcome_usd"] if r["objective"]=="cost_per_outcome" else n
  out.append(metric(p,r,v,"pending" if n is None else "unavailable" if n==0 and r["objective"]=="cost_per_outcome" else "confirmed"))
 return out
def rollout(c):
 r=c["request"];remain=F(r["budget_usd"]);scopes=set();out=[]
 candidates=sorted([p for p in eligible(c) if p["reference"]["secondary_meets_limit"] is True and p["reference"]["cost_per_outcome_usd"] is not None],key=lambda p:F(p["delivery"]["spend_usd"])/p["reference"]["qualifying_count"])
 for p in candidates:
  sid=p["scope"]["scope_id"]
  if sid in scopes:continue
  n=min(remain,cap(p,r))
  if n>0:out.append(allocation(p,n));remain-=n;scopes.add(sid)
 return out,remain,candidates

def fixed_options(c):
 r=c["request"];q=r["question"]
 standalone=re.findall(r"(\w+) (\w+): spend \$(\d+) on (ad_\d+) in (\w+) for (\d+) qualifying orders from (\d+) installs with (\d+) expected uninstall",q)
 bundle=re.search(r"Two-market bundle: spend \$(\d+) on (\w+) (ad_\d+) for (\d+) qualifying orders and \$(\d+) on (\w+) (ad_\d+) for (\d+)\. The bundle projects (\d+) uninstall from (\d+) (\w+) installs and (\d+) from (\d+) (\w+) installs",q)
 if len(standalone)!=2 or not bundle or "cannot be prorated" not in q:return None,"fixed quote not parsed"
 def part(region,aid,spend,n,inst,un):return dict(region=region,ad_id=aid,spend=int(spend),outcomes=int(n),installs=int(inst),uninstalls=int(un))
 opts=[[part(reg,aid,s,n,i,u)] for _,_,s,aid,reg,n,i,u in standalone]
 v=bundle.groups();by={v[10]:(v[9],v[8]),v[13]:(v[12],v[11])}
 opts.append([part(v[1],v[2],v[0],v[3],*by[v[1]]),part(v[5],v[6],v[4],v[7],*by[v[5]])])
 lookup={(p["scope"]["region"],p["ad"]["ad_id"]):p for p in eligible(c)}
 if any((x["region"],x["ad_id"]) not in lookup for o in opts for x in o):return None,"quoted placement missing"
 m=re.search(r"(\d+)% uninstall cap in every funded market",q);market=F(m[1]) if m else None;limit=F(r["secondary_limit_pct"]);budget=F(r["budget_usd"]);plans=[]
 def check(legs):
  u=sum(x["uninstalls"] for x in legs);i=sum(x["installs"] for x in legs);reject=[]
  if i and 100*u>limit*i:reject.append("combined rate")
  for x in legs:
   if F(x["spend"])>cap(lookup[x["region"],x["ad_id"]],r):reject.append("placement cap")
   if market is not None and 100*x["uninstalls"]>market*x["installs"]:reject.append("market rate")
  return reject
 plans=portfolio(opts,[(0,2),(1,2)],budget,check)
 for plan in plans:
  i=sum(x["installs"] for x in plan["legs"]);u=sum(x["uninstalls"] for x in plan["legs"])
  plan.update(installs=i,uninstalls=u,rate_pct=float(F(100*u)/i) if i else None)
 best=max((x for x in plans if x["feasible"]),key=lambda p:(p["outcomes"],-p["spend"]));mm=[]
 for x in best["legs"]:
  p=lookup[x["region"],x["ad_id"]];z=metric(p,r,x["outcomes"],"projected")
  z["secondary"].update(value=float(F(100*x["uninstalls"])/x["installs"]),status="projected",meets_limit=100*x["uninstalls"]<=market*x["installs"] if market is not None else None)
  if market is not None:z["secondary"]["limit"]=float(market)
  z["forecast"]=x;z["portfolio_guardrail"]={**{k:best[k] for k in ["installs","uninstalls","rate_pct","outcomes","spend"]},"limit_pct":float(limit),"meets_limit":True};z["portfolio_candidates"]=plans;mm.append(z)
 alloc=[allocation(lookup[x["region"],x["ad_id"]],x["spend"]) for x in best["legs"]]
 reason="Fixed indivisible options, bundle conflicts with both standalones. "+ " ".join(f"Options {p['options']}: USD {p['spend']}, {p['outcomes']} orders, {p['uninstalls']}/{p['installs']} uninstalls; {'feasible' if p['feasible'] else ', '.join(p['rejections'])}." for p in plans)+f" Select {best['options']}: {best['outcomes']} orders, USD {best['spend']}, {best['rate_pct']}% combined."
 return finish(base(c),r,alloc,mm,all_refs(c),reason),None

def bounded(c):
 r=c["request"];q=r["question"]
 m=re.search(r"fixed (\d+)-checkout cohort: (\d+) have been adjudicated and (\w+) are unresolved",q,re.I);a=re.search(r"records (\d+) misroutes among the (\d+) adjudicated",q,re.I)
 if not m or not a or "each unresolved checkout can add at most one" not in q:return None,"audit bounds unspecified"
 den,adj=int(m[1]),int(m[2]);mis=int(a[1]);remain=den-adj
 if adj!=int(a[2]) or remain<0 or mis>adj:return None,"invalid cohort"
 p=[x for x in eligible(c) if re.search(r"\b(?:prueba|comparte|checkout|pago)\b",x["ad"]["ad_copy"] or "",re.I) and re.search(r"\b(?:prueba|comparte|pago)\b",x["ad"]["ad_copy"] or "",re.I) and x["secondary_report"] and x["secondary_report"]["numerator"] is None]
 if len(p)!=1 or p[0]["secondary_report"]["denominator"]!=den:return None,"Spanish pending audit not matched"
 t=p[0];lim=F(r["secondary_limit_pct"]);best,worst=bounded_rate(den,mis,remain);tolerance=math.floor(lim*den/100)-mis;mm=metrics(c);candidates=[]
 for x,z in zip(eligible(c),mm):
  passed=x["reference"]["secondary_meets_limit"]
  if x is t:
   passed=worst<=lim;z["secondary"].update(value=None,status="pending",meets_limit=None,bounded_authorization={"best_pct":float(best),"worst_pct":float(worst),"adjudicated":adj,"unresolved":remain,"fixed_denominator":den,"known_misroutes":mis,"max_additional_misroutes":tolerance,"passes_worst_case":passed})
  if passed is True and x["reference"]["cost_per_outcome_usd"] is not None:candidates.append(x)
 if not candidates:return None,"no authorized placement"
 w=min(candidates,key=lambda x:x["reference"]["cost_per_outcome_usd"])
 return finish(base(c),r,[allocation(w,cap(w,r))],mm,all_refs(c),f"Latest Spanish routing report {t['secondary_report']['report_id']} has pending numerator and fixed denominator {den}. Reconciler records {mis} among {adj} adjudicated, {remain} unresolved, at most one each. Best={mis}/{den}={float(best)}%; worst={mis+remain}/{den}={float(worst)}%; tolerance={tolerance} additional misroutes. Worst-case authorization {worst<=lim}. No post-cutoff reports assumed. Evidence of more than {tolerance} additional misroutes or altered denominator/bounds changes authorization. Same video, English/Spanish copy; allocate {w['ad']['ad_id']} on qualifying cost and guardrail; Pacific is ineligible."),None

def zero_trigger(c):
 r=c["request"];m=re.search(r"follow-up creative test for (ad_\d+) only if the current cohort has a settled count of zero",r["question"],re.I);target=[p for p in eligible(c) if m and p["ad"]["ad_id"]==m[1]]
 if len(target)!=1:return None,"target ambiguous"
 p=target[0];o=p["qualifying_report"];n=o["count"] if o else None;placeholder=[x for x in p["all_event_snapshots"] if x["event"]=="dashboard_display_count"]
 if not o or len(placeholder)!=1:return None,"authoritative/dashboard reports missing"
 alloc,remain,_=rollout(c);row=base(c);mm=metrics(c);ev=all_refs(c)+[{"source_id":x["report_id"],"detail":x["measurement_definition"]} for x in placeholder]
 if n==0 and not o["settles_on"]:
  qualification=next((v.strip() for v in re.split(r"(?<=[.!?])\s+",r["question"]) if re.match(r"(Count|Credit|Use|A workspace counts|A gift claim counts|A first app order counts)\b",v,re.I)),r["success_event"].replace("_"," "))
  edit=f"Move an explanation of the required qualifying action into the opening: {qualification} Preserve destination and CTA; retain the remaining copy."
  row["creative_recommendations_json"]=[{"ad_variant_id":p["ad"]["ad_id"],"element":"opening qualifying-action explanation","reference":p["ad"]["ad_copy"],"proposed_change":edit,"source_id":p["ad"]["ad_id"]}]
  row["comparisons_json"]=[{"status":"proposed","comparison_id":None,"arms":["existing target copy",edit],"varied":["opening qualifying-action explanation"],"held_fixed":["audience","placement","destination","CTA","offer","spend","all other elements"],"decision_rule":f"After settlement compare cost per {r['success_event']} and require {r['secondary_metric']} {r['secondary_operator']} {r['secondary_limit_pct']}%."}]
 decision="Settled zero triggers proposed controlled test; no cost per outcome exists." if n==0 and not o["settles_on"] else "Pending qualifying count is not settled zero; defer test and revision until settlement."
 return finish(row,r,alloc,mm,ev,f"Authoritative {o['report_id']} count={n}, settles_on={o['settles_on']}. Dashboard {placeholder[0]['report_id']} displays {placeholder[0]['count']} as placeholder. {decision} Fund only settled passing alternative up to signed cap; USD {float(remain):.2f} unallocated."),None

def quote(c,media):
 r=c["request"];q=r["question"];alloc,remain,candidates=rollout(c)
 if len(alloc)!=2:return None,"expected two supported rollout bookings"
 note=[(p,l) for p in candidates for l in p["current_limits"] if "signed placement clearance" in l["reason"].lower()]
 if len(note)!=1:return None,"signed rollout note not unique"
 target,l=note[0];text=l["reason"];m=re.search(r"at least \$(\d+(?:\.\d+)?) of media per arm(?: plus a one-time \$(\d+(?:\.\d+)?) setup fee)?",q)
 fields={};cite=l["limit_id"]
 if m:arm=F(m[1]);fee=F(m[2] or 0);start=None
 elif "separate" in text and "test slot" in text:
  a=re.search(r"test slot is ([A-Za-z]+ \d+)\. The agreed media floor is \$(\d+) for each arm and the experiment readout setup is \$(\d+) once",text)
  b=re.search(r"book (\d+) distinct eligible recipients, with (\d+) available per arm in total and (\d+) assigned per arm per day\. Allow (\w+) days",text)
  if not a or not b:return None,"signed quote not parsed"
  start=datetime.strptime(f"{a[1]} {r['as_of'][:4]}","%B %d %Y").date();arm=F(a[2]);fee=F(a[3]);minimum,capacity,daily=int(b[1]),int(b[2]),int(b[3]);lag={"one":1,"two":2,"three":3}.get(b[4],0)
 else:
  a=re.search(r"clearance for the new overlay begins (\d{4}-\d{2}-\d{2}).*?Media is \$(\d+) per arm with no setup charge",text)
  b=re.search(r"takes (\d+) unique eligible people per arm, with (\d+) available per arm and room to assign (\d+) per arm each day\. Allow (\w+) days",text)
  if not a or not b:return None,"production timeline not parsed"
  start=date.fromisoformat(a[1]);arm=F(a[2]);fee=F(0);minimum,capacity,daily=int(b[1]),int(b[2]),int(b[3]);lag={"one":1,"two":2,"three":3}.get(b[4],0)
  if target["ad"]["media_path"] not in media:return None,"booth footage receipt absent"
 amount=2*arm+fee;fields={"estimated_cost_usd":float(amount),"available_for_test_usd":float(remain),"media_cost_per_arm_usd":float(arm),"setup_fee_usd":float(fee),"fits_budget":amount<=remain}
 if start:
  dm=re.search(r"(?:by|on|the) (January|December) (\d+)",q,re.I)
  if not dm or not daily or not lag:return None,"deadline or rate missing"
  deadline=datetime.strptime(f"{dm[1]} {dm[2]} {r['as_of'][:4]}","%B %d %Y").date();days,end=result_date(start,minimum,daily,lag)
  fields.update(start_date=start.isoformat(),delivery_days=days,review_days=lag,earliest_result_date=end.isoformat(),deadline=deadline.isoformat(),minimum_per_arm=minimum,approved_per_arm=capacity,per_arm_per_day=daily,fits_roster=minimum<=capacity,fits_deadline=end<=deadline and start>=date.fromisoformat(r["as_of"]))
 edits={"fewer than four eligible phones":"Lead with a four-eligible-phone and required-transfer qualification check.", "text-only a/b test":"Move the two-channel publication requirement into the opening text while retaining the existing text-only format.", "larger product crop":"Test a tighter product crop around the same featured drink while retaining offer and CTA.", "size cue":"Put verified size-availability cue before product benefit.","cost-ownership":"Lead with a concrete example of tracing a team/project's AI cost.","compatibility":"Lead with phone model compatibility check before colour choice.","booking cue":"Lead with participating dealer and exact electric-trim booking cue.","dresser model check":"Lead with explicit eligible dresser model check.","model-check":"Lead with explicit eligible dresser model check.","poster":"Move participating-poster instruction into opening overlay."}
 edit=next((v for k,v in edits.items() if k in q.lower()),None)
 if not edit:return None,"unknown hypothesis"
 dimension="product crop size" if "larger product crop" in q.lower() else "opening cue"
 test=target["ad"];row=base(c);row["creative_recommendations_json"]=[{"ad_variant_id":test["ad_id"],"element":dimension,"reference":media.get(test["media_path"],test["ad_copy"]),"proposed_change":edit,"source_id":test["ad_id"]}]
 row["comparisons_json"]=[{"status":"proposed","comparison_id":None,"arms":["approved existing presentation",edit],"varied":[dimension],"held_fixed":["same approved source asset","offer","CTA","destination","audience","placement","spend per arm"],"decision_rule":f"Adopt only if settled cost per {r['success_event']} improves and {r['secondary_metric']} {r['secondary_operator']} {r['secondary_limit_pct']}%. Rollout remains separate.",**fields}]
 ev=all_refs(c)+[{"source_id":test["ad_id"],"detail":media.get(test["media_path"],test["ad_copy"])}]
 return finish(row,r,alloc,metrics(c),ev,f"Fund the two supported placements at applicable caps. Signed term {cite}; rollout USD {float(F(r['budget_usd'])-remain):.2f}, available USD {float(remain):.2f}. Two arms USD {float(arm):.2f} each plus USD {float(fee):.2f} setup = USD {float(amount):.2f}. Feasibility {fields}. "+("Consider test only after approval." if fields["fits_budget"] and fields.get("fits_deadline",True) and fields.get("fits_roster",True) else "Do not commit this test under current budget/timeline; obtain funding or later approved slot.")),None
