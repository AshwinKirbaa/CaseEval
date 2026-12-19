"""Test identifier invariance, ordering invariance, and source counterfactuals."""
import argparse,ast,csv,json,shutil,sqlite3,sys,tempfile
from pathlib import Path
from datetime import date,timedelta
from fractions import Fraction
ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT/"generator"))
from standalone import Engine,read
from dsia import analyze
from algorithms import portfolio,bounded_rate,result_date,union_count_bounds
def decode(row,key):return json.loads(row[key])
def allocations(row):return sorted((v["ad_variant_id"],v["scope"]["scope_id"],float(v["allocation_usd"])) for v in decode(row,"allocations_json"))
def decisions(row):return allocations(row),sorted(decode(row,"decision_metrics_json"),key=lambda m:(m["ad_variant_id"],m["scope"]["scope_id"]))
def generated(dataset,request):
    engine=Engine(dataset)
    try:return engine.generate(request)
    finally:engine.archive.db.close()
def main():
 p=argparse.ArgumentParser();p.add_argument("--dataset",type=Path,required=True);p.add_argument("--output",type=Path,required=True);a=p.parse_args();tests=[]
 def check(name,condition,details=None):
  tests.append({"test":name,"pass":bool(condition),"details":details})
  assert condition,name
 # Static AST detects literal case identifiers in executable selection and answer reads.
 bad=[]
 for path in (ROOT/"generator").rglob("*.py"):
  tree=ast.parse(path.read_text(encoding="utf-8-sig"))
  for n in ast.walk(tree):
   if isinstance(n,ast.Constant) and isinstance(n.value,str):
    import re
    if re.fullmatch(r"case_\d+",n.value) or n.value in {"sample_output.csv","local-verdicts.csv","reference-output.csv","VERIFICATION_CACHE.jsonl"}:bad.append([path.name,n.value])
 check("no literal test ID or historical answer filenames",not bad,bad)
 receipts=[]
 for path in (ROOT/"generator/evidence").glob("*.json"):
  def scan(x):
   if isinstance(x,dict):
    receipts.extend(k for k in x if k in {"case_id","allocations_json","output_row","verdict","hypothesis","test_hypothesis","next_edit","recommendation","idea"})
    for y in x.values():scan(y)
   elif isinstance(x,list):
    for y in x:scan(y)
  scan(json.loads(path.read_text(encoding="utf-8-sig")))
 check("no final answer or proposal keys in observation caches",not receipts,receipts)
 check("unknown request lacks narrow applicability",not list(Engine(a.dataset).candidates({"request":{"question":"Unknown external problem","objective":"cost_per_outcome"},"reference_results":{},"evidence":[]})))
 base=Engine(a.dataset);source=read(a.dataset/"marketing_requests.csv");selected=None
 for r in source:
  if not r["question"].lower().startswith("which creative earns the next") or r["objective"]!="cost_per_outcome":continue
  c=analyze(base.archive,r);pp=[x for x in c["evidence"] if x["reference"]["eligible_campaign_scope"]]
  if len(pp)==2 and len({x["scope"]["scope_id"] for x in pp})==1 and all(x["reference"]["secondary_meets_limit"] is True and x["reference"]["qualifying_count"] and not x["current_limits"] for x in pp):
   selected=r;break
 assert selected is not None,"Need two independently rankable alternatives"
 r=selected;row,trace=base.generate(r);assert trace["strategy"]=="direct_budget"
 # Select expected winner from exact source rows, with different case identifier, budget and order.
 ps=[p for p in analyze(base.archive,r)["evidence"] if p["reference"]["eligible_campaign_scope"]]
 ps.sort(key=lambda x:Fraction(str(x["delivery"]["spend_usd"]))/x["reference"]["qualifying_count"])
 w,l=ps;winner=w["ad"]["ad_id"];other=l["ad"]["ad_id"]
 check("original independent rank",allocations(row)[0][0]==winner)
 budgetrow,_=base.generate(dict(r,budget_usd="1"))
 check("budget counterfactual",allocations(budgetrow)==[(winner,w["scope"]["scope_id"],1.0)])
 for items in base.archive.deliveries.values():items.reverse()
 for items in base.archive.scopes.values():items.reverse()
 rr,_=base.generate(dict(reversed(list(r.items()))))
 check("equivalent record and input key ordering",decisions(rr)==decisions(row))
 with tempfile.TemporaryDirectory() as tmp:
  dst=Path(tmp)/"dataset";shutil.copytree(a.dataset,dst,ignore=shutil.ignore_patterns("output.csv","sample_output.csv","sample_marketing_requests.csv"))
  new_id="unseen-order-alpha"
  with sqlite3.connect(dst/"case_scopes.sqlite") as con:con.execute("UPDATE case_scopes SET case_id=? WHERE case_id=?",(new_id,r["case_id"]))
  con.close()
  eng=Engine(dst);renamed=dict(r,case_id=new_id);newrow,newtrace=eng.generate(renamed);eng.archive.db.close()
  check("identifier invariance with source foreign-key relink",decisions(newrow)==decisions(row) and newtrace["strategy"]==trace["strategy"])
  new_count=int(Fraction(str(l["delivery"]["spend_usd"]))*w["reference"]["qualifying_count"]/Fraction(str(w["delivery"]["spend_usd"])))+100
  with sqlite3.connect(dst/"outcome_reports.sqlite") as con:con.execute("UPDATE outcome_reports SET count=? WHERE report_id=?",(new_count,l["qualifying_report"]["report_id"]))
  con.close()
  changed,_=generated(dst,renamed)
  check("changed qualifying count selects new lower CPA",allocations(changed)[0][0]==other,{"new_count":new_count,"expected":other})
  # Make that report visible only after cutoff; no future snapshot may control ranking.
  future=(date.fromisoformat(r["as_of"])+timedelta(days=1)).isoformat()
  with sqlite3.connect(dst/"outcome_reports.sqlite") as con:con.execute("UPDATE outcome_reports SET reported_on=? WHERE report_id=?",(future,l["qualifying_report"]["report_id"]))
  con.close()
  changed,_=generated(dst,renamed)
  check("future outcome cannot retain mutated ranking",not allocations(changed) or allocations(changed)[0][0]!=other)
  # Restore count/date, then independently disqualify incumbent through rate.
  with sqlite3.connect(dst/"outcome_reports.sqlite") as con:con.execute("UPDATE outcome_reports SET reported_on=?,count=? WHERE report_id=?",(l["qualifying_report"]["reported_on"],l["qualifying_report"]["count"],l["qualifying_report"]["report_id"]))
  con.close()
  g=w["secondary_report"];num=g["denominator"] if r["secondary_operator"]=="<=" else 0
  with sqlite3.connect(dst/"secondary_reports.sqlite") as con:con.execute("UPDATE secondary_reports SET numerator=? WHERE report_id=?",(num,g["report_id"]))
  con.close()
  changed,_=generated(dst,renamed)
  check("changed guardrail disqualifies incumbent",allocations(changed)[0][0]==other)
  # Exact receipt hashes must invalidate a stale asset; use an automatically selected visual strategy.
  visual=next((x for x in source if any(name=="signed_multimodal_clearance" for name,_ in base.candidates(analyze(base.archive,x))) and base.generate(x)[1]["strategy"]=="signed_multimodal_clearance"),None)
  assert visual
  vrow,vtrace=base.generate(visual);assert vtrace["strategy"]=="signed_multimodal_clearance"
  asset=next(iter(decode(vrow,"decision_metrics_json")[0]["creative_clearance"]["asset_hashes"]))
  with (dst/asset).open("ab") as f:f.write(b"counterfactual")
  vchanged,vnew=generated(dst,visual)
  check("changed asset bytes invalidate exact clearance strategy",vnew["strategy"]!="signed_multimodal_clearance")
  # Change a signed fixed-option constraint in a separate generated request.
  plan=next(x for x in source if "signed media plan offers three fixed booking options" in x["question"].lower())
  pc,_=base.generate(dict(plan,budget_usd="1"))
  check("fixed indivisible portfolio cannot prorate a small budget",allocations(pc)==[])
 check("unseen generic fixed-denominator bounds",bounded_rate(50,0,1)==(0,2))
 check("unseen generic dates",result_date(date(2024,2,27),13,5,2)==(3,date(2024,3,3)))
 check("unseen generic union bounds",union_count_bounds([5,8,2])==(8,15))
 output={"passed":sum(x["pass"] for x in tests),"total":len(tests),"tests":tests}
 a.output.write_text(json.dumps(output,indent=2)+"\n",encoding="utf-8");print(json.dumps(output,indent=2))
if __name__=="__main__":main()

