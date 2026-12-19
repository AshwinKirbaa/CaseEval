import json,re
from routine_checks import verify as routine_verify
def verify(sql,r,row):
 issues=routine_verify(sql,r,row,"translation_trial")
 data={k:json.loads(v) for k,v in row.items() if k.endswith("_json")};c=data["comparisons_json"][0]
 arms=sql.all("SELECT * FROM ab_tests.ab_tests WHERE comparison_id=? AND reported_on<=? ORDER BY arm_id",c["comparison_id"],r["as_of"])
 if len(arms)!=2 or not all("random" in x["assignment_method"].lower() for x in arms):return issues+["randomized two-arm assignment absent"]
 p=[sql.first("SELECT a.* FROM delivery_report.delivery_report d JOIN ads.ads a USING(ad_id) WHERE delivery_id=?",x["delivery_id"]) for x in arms]
 if not p[0]["media_path"]==p[1]["media_path"] or not re.search(r"[\u0c00-\u0c7f]",p[1]["ad_copy"]):issues.append("actual language/source relationship")
 expected=["body-copy language"]+(["CTA"] if p[0]["cta"]!=p[1]["cta"] else [])
 if c["varied"]!=expected or c["arms"]!=[x["arm_id"] for x in arms]:issues.append("actual changed variables")
 for arm in c["arm_metrics"]:
  did=arm["delivery_ids"][0];o=sql.snapshot("outcome_reports",did,r["as_of"],"event",r["success_event"],"outcome");g=sql.snapshot("secondary_reports",did,r["as_of"],"metric",r["secondary_metric"])
  if arm["qualifying_count"]!=o["count"] or arm["secondary_numerator"]!=g["numerator"] or arm["secondary_denominator"]!=g["denominator"]:issues.append("arm counts")
 if len(expected)>1 and (len(data["comparisons_json"])!=2 or data["comparisons_json"][1]["varied"]!=["body-copy language"]):issues.append("confounded comparison requires controlled retest")
 return issues
