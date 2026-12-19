"""Independent signed option date and enrollment calculations."""
import json,re
from datetime import datetime,date,timedelta
from decimal import Decimal
from metric_assertions import verify_metrics
def verify(sql,r,row):
 d=lambda x:Decimal(str(x));data={k:json.loads(v) for k,v in row.items() if k.endswith("_json")};issues=[]
 def need(x,m):
  if not x:issues.append(m)
 pp=sql.placements(r);quotes=[(p,l) for p in pp for l in sql.limits(p,r["as_of"])[:1] if "The slots are mutually exclusive" in l["reason"]]
 if len(quotes)!=1:return ["signed options absent"]
 p,l=quotes[0];t=l["reason"]
 errors=verify_metrics(sql,r,data,pp);issues.extend(errors)
 g=sql.snapshot("secondary_reports",p["delivery_id"],r["as_of"],"metric",r["secondary_metric"])
 need(g and g["numerator"] is not None and d(g["numerator"])*100/g["denominator"]<=d(r["secondary_limit_pct"]),"general guide guardrail")
 m=re.search(r"Start (\w+ \d+) and allow (\w+) more days",t);s=re.search(r"Standard costs \$(\d+) total, needs (\d+) assigned users per arm, has (\d+) available per arm in total, and delivers (\d+) per arm per day",t);a=re.search(r"Accelerated costs \$(\d+) total, needs (\d+) per arm, can deliver (\d+) per arm per day, and has (\d+) approved",t)
 if not m or not s or not a:return ["signed slot parse"]
 start=datetime.strptime(m[1]+" "+r["as_of"][:4],"%B %d %Y").date();lag={"one":1,"two":2,"three":3}[m[2]];deadline=date.fromisoformat(r["decision_deadline"]);amount=min(d(r["budget_usd"]),d(l["max_spend_usd"]),d(p["scope_cap"]));remaining=d(r["budget_usd"])-amount
 actual=[(v["ad_variant_id"],v["scope"]["scope_id"],d(v["allocation_usd"])) for v in data["allocations_json"]]
 need(actual==[(p["ad_id"],p["scope_id"],amount)] and d(row["unallocated_budget_usd"])==remaining,"signed rollout balance")
 comp={v["slot"]:v for v in data["comparisons_json"]};candidates=[]
 for name,cost,minimum,cap,daily in [("standard",int(s[1]),int(s[2]),int(s[3]),int(s[4])),("accelerated",int(a[1]),int(a[2]),int(a[4]),int(a[3]))]:
  days=(minimum+daily-1)//daily;end=start+timedelta(days=days+lag);sample=min(cap,max(0,(deadline-start).days-lag)*daily);fits=(d(cost)<=remaining,cap>=minimum,end<=deadline and start>=date.fromisoformat(r["as_of"]))
  c=comp[name];need((c["fits_budget"],c["fits_roster"],c["fits_deadline"])==fits and c["result_date"]==end.isoformat() and c["max_per_arm_by_deadline"]==sample and c["estimated_cost_usd"]==cost and c["qualifies"]==all(fits),"independent slot arithmetic "+name)
  if all(fits):candidates.append((sample,-cost,name))
  need(c["varied"]==["opening copy"] and "general PDF" in c["held_fixed"] and r["secondary_metric"] in c["decision_rule"],"controlled slot")
 chosen=max(candidates)[2] if candidates else None;need([k for k,v in comp.items() if v["selected"]]==([chosen] if chosen else []),"largest feasible mutually exclusive slot")
 return issues

