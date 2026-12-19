"""Independent SQL/Decimal verification of constraint strategies."""
import json,re,math
from decimal import Decimal
from datetime import date,datetime,timedelta
D=lambda v:Decimal(str(v))

def verify(sql,r,row,family):
 issues=[]
 def need(x,msg):
  if not x:issues.append(msg)
 data={k:json.loads(v) if k.endswith("_json") else v for k,v in row.items()}
 pp=sql.placements(r); budget=D(r["budget_usd"]);actual=[(v["ad_variant_id"],v["scope"]["scope_id"],D(v["allocation_usd"])) for v in data["allocations_json"]];q=r["question"]
 need(sum((x[2] for x in actual),D(0))+D(row["unallocated_budget_usd"])==budget,"budget conservation")
 def ceiling(p):
  ls=sql.limits(p,r["as_of"]);return min([budget,D(p["scope_cap"]) if p["scope_cap"] is not None else budget]+[D(x["max_spend_usd"]) for x in ls[:1] if x["max_spend_usd"] is not None])
 if family=="fixed_option_portfolio":
  # Independent extraction and exhaustive decision table.
  stand=re.findall(r"spend \$(\d+) on (ad_\d+) in (\w+) for (\d+) qualifying orders from (\d+) installs with (\d+) expected uninstall",q)
  bund=re.search(r"bundle: spend \$(\d+) on (\w+) (ad_\d+) for (\d+) qualifying orders and \$(\d+) on (\w+) (ad_\d+) for (\d+)",q)
  counts=re.findall(r"(\d+) (?:uninstall from|from) (\d+) (\w+) installs",q[q.index("The bundle projects"):])
  if len(stand)!=2 or not bund or len(counts)!=2:return issues+["quote verification"]
  roles={reg:(int(inst),int(u)) for u,inst,reg in counts};v=bund.groups()
  legs=[[(aid,reg,int(s),int(n),int(i),int(u))] for s,aid,reg,n,i,u in stand]
  legs.append([(v[2],v[1],int(v[0]),int(v[3]),*roles[v[1]]),(v[6],v[5],int(v[4]),int(v[7]),*roles[v[5]])])
  lookup={}
  for p in pp:
   scope=sql.first("select region from case_scopes.case_scopes where scope_id=?",p["scope_id"])
   lookup[p["ad_id"],scope["region"]]=p
  ml=re.search(r"(\d+)% uninstall cap in every funded market",q);local=D(ml[1]) if ml else None;plans=[]
  for choice in [(),(0,),(1,),(0,1),(2,)]:
   selected=[x for j in choice for x in legs[j]];cost=sum(x[2] for x in selected);outcomes=sum(x[3] for x in selected);inst=sum(x[4] for x in selected);un=sum(x[5] for x in selected)
   good=cost<=budget and (not inst or D(un)*100<=D(r["secondary_limit_pct"])*inst) and all((x[0],x[1]) in lookup and D(x[2])<=ceiling(lookup[x[0],x[1]]) and (local is None or D(x[5])*100<=local*x[4]) for x in selected)
   plans.append((good,outcomes,cost,selected,inst,un))
  winner=max((v for v in plans if v[0]),key=lambda v:(v[1],-v[2]));expected=[(x[0],lookup[x[0],x[1]]["scope_id"],D(x[2])) for x in winner[3]]
  need(sorted(actual)==sorted(expected),"optimal indivisible allocation")
  for m in data["decision_metrics_json"]:
   g=m["portfolio_guardrail"];need(g["installs"]==winner[4] and g["uninstalls"]==winner[5] and g["outcomes"]==winner[1],"portfolio projected counts")
   leg=next(x for x in winner[3] if x[0]==m["ad_variant_id"]);need(m["primary"]["value"]==leg[3] and abs(D(m["secondary"]["value"])-D(leg[5])*100/leg[4])<D(".00000001"),"leg forecast")
  return issues
 # SQL snapshots and settled cap decisions, not the reference compiler.
 mm={(m["ad_variant_id"],m["scope"]["scope_id"]):m for m in data["decision_metrics_json"]};candidates=[];cited={x["source_id"] for x in data["evidence_refs_json"]}
 for p in pp:
  did=p["delivery_id"];o=sql.snapshot("outcome_reports",did,r["as_of"],"event",r["success_event"],"outcome");g=sql.snapshot("secondary_reports",did,r["as_of"],"metric",r["secondary_metric"])
  if not o or not g:return issues+["source reports missing"]
  n=o["count"];rate=D(g["numerator"])*100/D(g["denominator"]) if g["numerator"] is not None and g["denominator"] else None
  passed=None if rate is None else {"<=":rate<=D(r["secondary_limit_pct"]),">=":rate>=D(r["secondary_limit_pct"])}[r["secondary_operator"]]
  m=mm.get((p["ad_id"],p["scope_id"]))
  if not m:return issues+["metric row missing"]
  cpa=D(p["spend_usd"])/n if n else None
  need(m["qualifying_outcomes"]==n and (m["primary"]["value"] is None if cpa is None else abs(D(m["primary"]["value"])-cpa)<D(".00000001")),"qualifying metric")
  need({o["report_id"],g["report_id"]}<=cited,"source citations")
  if family=="bounded_pending_audit" and g["numerator"] is None:
   a=re.search(r"fixed (\d+)-checkout cohort: (\d+) have been adjudicated",q);b=re.search(r"records (\d+) misroutes",q)
   if not a or not b:return issues+["bound terms"]
   den,adj,known=int(a[1]),int(a[2]),int(b[1]);u=den-adj;worst=D(known+u)*100/den;best=D(known)*100/den;tol=int(D(r["secondary_limit_pct"])*den/100)-known;v=m["secondary"]["bounded_authorization"]
   need(g["denominator"]==den and D(v["worst_pct"])==worst and D(v["best_pct"])==best and v["max_additional_misroutes"]==tol and v["unresolved"]==u,"bounded audit arithmetic")
   passed=worst<=D(r["secondary_limit_pct"]);need(v["passes_worst_case"] is passed and m["secondary"]["status"]=="pending","authorization separate from settlement")
  else:
   need(m["secondary"]["meets_limit"] is passed,"settled guardrail")
  if passed and cpa is not None:candidates.append((cpa,p,ceiling(p)))
 remain=budget;scopes=set();expected=[]
 for _,p,limit in sorted(candidates,key=lambda x:x[0]):
  if p["scope_id"] in scopes:continue
  amount=min(remain,limit)
  if amount>0:expected.append((p["ad_id"],p["scope_id"],amount));remain-=amount;scopes.add(p["scope_id"])
  if family=="bounded_pending_audit":break
 need(sorted(actual)==sorted(expected),"scoped eligible allocation")
 if family=="settled_zero_trigger":
  target=re.search(r"follow-up creative test for (ad_\d+)",q)[1];p=next(x for x in pp if x["ad_id"]==target)
  o=sql.snapshot("outcome_reports",p["delivery_id"],r["as_of"],"event",r["success_event"],"outcome");display=sql.snapshot("outcome_reports",p["delivery_id"],r["as_of"],"event","dashboard_display_count")
  need(display and display["report_id"] in cited,"placeholder evidence");trigger=o["count"]==0 and not o["settles_on"]
  need(bool(data["comparisons_json"])==trigger and bool(data["creative_recommendations_json"])==trigger,"settled zero gate")
 elif family in {"quoted_test_balance","signed_test_timeline"}:
  c=data["comparisons_json"][0];m=re.search(r"at least \$(\d+) of media per arm(?: plus a one-time \$(\d+) setup fee)?",q)
  if m:arm,fee=D(m[1]),D(m[2] or 0)
  else:
   ls=[l for p in pp for l in sql.limits(p,r["as_of"])[:1] if "readout setup" in l["reason"] or "talent clearance" in l["reason"]]
   if len(ls)!=1:return issues+["signed test quote absent"]
   text=ls[0]["reason"];nums=re.search(r"floor is \$(\d+) for each arm.*?setup is \$(\d+) once",text) or re.search(r"Media is \$(\d+) per arm with no setup charge",text)
   if not nums:return issues+["quote price missing"]
   arm=D(nums[1]);fee=D(nums[2]) if len(nums.groups())==2 else D(0)
   need(ls[0]["limit_id"] in cited,"quote citation")
   # Parse the signed roster and start date independently rather than accepting candidate parameters.
   roster=re.search(r"book (\d+) distinct eligible recipients, with (\d+) available per arm in total and (\d+) assigned per arm per day\. Allow (\w+) days",text) or re.search(r"takes (\d+) unique eligible people per arm, with (\d+) available per arm and room to assign (\d+) per arm each day\. Allow (\w+) days",text)
   start_text=re.search(r"test slot is ([A-Za-z]+ \d+)",text)
   start_iso=re.search(r"clearance for the new overlay begins (\d{4}-\d{2}-\d{2})",text)
   if not roster or not (start_text or start_iso):return issues+["independent signed roster or start missing"]
   expected_start=datetime.strptime(start_text[1]+" "+r["as_of"][:4],"%B %d %Y").date().isoformat() if start_text else start_iso[1]
   expected_lag={"one":1,"two":2,"three":3}.get(roster[4])
   deadline_match=re.search(r"(?:by|on|the) (January|December) (\d+)",q,re.I)
   if not deadline_match:return issues+["independent deadline absent"]
   expected_deadline=datetime.strptime(deadline_match[1]+" "+deadline_match[2]+" "+r["as_of"][:4],"%B %d %Y").date().isoformat()
   need((c["minimum_per_arm"],c["approved_per_arm"],c["per_arm_per_day"],c["review_days"],c["start_date"],c["deadline"])==(int(roster[1]),int(roster[2]),int(roster[3]),expected_lag,expected_start,expected_deadline),"signed roster, review lag, start and deadline")
   need(c["minimum_per_arm"]<=c["approved_per_arm"] if c["fits_roster"] else c["minimum_per_arm"]>c["approved_per_arm"],"roster")
   need(c["delivery_days"]==(c["minimum_per_arm"]+c["per_arm_per_day"]-1)//c["per_arm_per_day"],"delivery days")
   end=date.fromisoformat(c["start_date"])+timedelta(days=c["delivery_days"]+c["review_days"])
   need(end.isoformat()==c["earliest_result_date"] and c["fits_deadline"]==(end<=date.fromisoformat(c["deadline"]) and date.fromisoformat(c["start_date"])>=date.fromisoformat(r["as_of"])),"deadline math")
  need(D(c["estimated_cost_usd"])==2*arm+fee and D(c["available_for_test_usd"])==remain and c["fits_budget"]==(2*arm+fee<=remain),"two-arm test cost and balance")
  need(c["status"]=="proposed" and len(c["arms"])==2 and c["arms"][0]!=c["arms"][1] and len(c["varied"])==1,"controlled design")
 return issues
