import json
from decimal import Decimal
from metric_assertions import verify_metrics
def verify(sql,r,row,receipts,hashes):
    data={k:json.loads(v) for k,v in row.items() if k.endswith("_json")};pp=sql.placements(r)
    errors=verify_metrics(sql,r,data,pp)
    if len(pp)!=2:return errors+["two eligible alternatives"]
    for p in pp:
        l=sql.limits(p,r["as_of"])[0]
        obs=[x for x in receipts if x["rule_fragment"] in l["reason"] and x["assets"]==p["media_path"].splitlines() and all(hashes.get(k)==v for k,v in x["asset_hashes"].items()) and x["copy_contains"] in p["ad_copy"] and x["cta"]==p["cta"]]
        if len(obs)!=1 or obs[0]["approved"]:errors.append("actual nonclearance not established")
        if l["limit_id"] not in {x["source_id"] for x in data["evidence_refs_json"]}:errors.append("signed rule provenance")
    if data["allocations_json"] or Decimal(row["unallocated_budget_usd"])!=Decimal(r["budget_usd"]):errors.append("all budget must be held")
    if len(data["creative_recommendations_json"])!=1 or "before funding" not in data["creative_recommendations_json"][0]["proposed_change"]:errors.append("future approved refresh missing")
    return errors
