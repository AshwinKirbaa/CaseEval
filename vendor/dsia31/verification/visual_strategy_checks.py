from decimal import Decimal
from pathlib import Path
from dsia import F
from creative_rules import next_edit
from compile_reference import base,finish,refs,metric

from visual_strategy import *
def verify_visual(sql,req,row,receipts,asset_hashes):
    import json
    errors=[]
    def require(x,m):
        if not x:errors.append(m)
    decimal=lambda x:Decimal(str(x))
    data={k:json.loads(v) if k.endswith("_json") else v for k,v in row.items()}
    placements=sql.placements(req);metrics={(m["ad_variant_id"],m["scope"]["scope_id"]):m for m in data["decision_metrics_json"]}
    if len(placements)!=2 or len(metrics)!=2:return ["two alternative metrics required"]
    candidates=[];citations={r["source_id"] for r in data["evidence_refs_json"]}
    for p in placements:
        aid,sid,did=p["ad_id"],p["scope_id"],p["delivery_id"]
        current=sql.limits(p,req["as_of"])
        if not current:return ["signed placement limit missing"]
        l=current[0];m=metrics[aid,sid];clearance=m["creative_clearance"];paths=p["media_path"].splitlines()
        approved=None
        if "exactly one image" in l["reason"].lower() and len(paths)!=1:approved=False
        elif len(paths)==1:
            for r in receipts:
                if r["asset"]!=paths[0] or r["rule_fragment"].lower() not in l["reason"].lower() or asset_hashes.get(paths[0])!=r["sha256"]:continue
                if "start_ms" in r:
                    # Verifier reads playback table directly through its own connection.
                    seg=sql.db.execute("SELECT min(segment_start_ms),max(segment_end_ms) FROM video_segment_metrics.video_segment_metrics WHERE delivery_id=? AND reported_on<=?",(did,req["as_of"])).fetchone()
                    if tuple(seg)!=(r["start_ms"],r["end_ms"]):continue
                approved=r["approved_visual"];require(clearance["observation"]==r["observation"],"receipt observation")
        require(approved is not None and clearance["approved_visual"] is approved and clearance["limit_id"]==l["limit_id"] and l["limit_id"] in citations,"current asset approval")
        o=sql.snapshot("outcome_reports",did,req["as_of"],"event",req["success_event"],"outcome")
        g=sql.snapshot("secondary_reports",did,req["as_of"],"metric",req["secondary_metric"])
        if not o or not g or not o["count"] or g["numerator"] is None:return errors+["missing numeric evidence"]
        cpa=decimal(p["spend_usd"])/decimal(o["count"]);rate=decimal(g["numerator"])*100/decimal(g["denominator"]);lim=decimal(req["secondary_limit_pct"])
        passes={"<=":rate<=lim,">=":rate>=lim,"<":rate<lim,">":rate>lim}[req["secondary_operator"]]
        require(abs(decimal(m["primary"]["value"])-cpa)<decimal(".00000001") and abs(decimal(m["secondary"]["value"])-rate)<decimal(".00000001") and m["secondary"]["meets_limit"] is passes,"numeric metrics")
        require({o["report_id"],g["report_id"]}<=citations,"source records")
        if approved and passes:candidates.append((aid,sid,min(decimal(req["budget_usd"]),decimal(l["max_spend_usd"]),decimal(p["scope_cap"]) if p["scope_cap"] is not None else decimal(req["budget_usd"]))))
    actual=[(a["ad_variant_id"],a["scope"]["scope_id"],decimal(a["allocation_usd"])) for a in data["allocations_json"]]
    require(len(candidates)==1 and actual==candidates,"only cleared creative funded")
    require(decimal(data["unallocated_budget_usd"])+sum((a[2] for a in actual),decimal(0))==decimal(req["budget_usd"]),"budget")
    require(bool(data["creative_recommendations_json"]) and data["creative_recommendations_json"][0]["ad_variant_id"]==candidates[0][0] if candidates else False,"approved cue recommendation")
    if "report both completed arms" in req["question"].lower() or "past readout" in req["question"].lower() or "completed trial" in req["question"].lower():
        assignments=sql.all("SELECT * FROM ab_tests.ab_tests WHERE delivery_id IN (?,?) AND reported_on<=? ORDER BY arm_id",placements[0]["delivery_id"],placements[1]["delivery_id"],req["as_of"])
        c=data["comparisons_json"]
        require(len(assignments)==2 and len(c)==2 and c[0]["comparison_id"]==assignments[0]["comparison_id"] and c[0]["arms"]==[a["arm_id"] for a in assignments],"both experiment arms")
        if c:
            for arm in c[0]["arm_metrics"]:
                did=arm["delivery_ids"][0];o=sql.snapshot("outcome_reports",did,req["as_of"],"event",req["success_event"],"outcome");g=sql.snapshot("secondary_reports",did,req["as_of"],"metric",req["secondary_metric"])
                require(arm["qualifying_count"]==o["count"] and arm["secondary_numerator"]==g["numerator"] and arm["secondary_denominator"]==g["denominator"],"arm performance")
        require(len(c)==2 and "approved source visual or playback window" in c[1]["held_fixed"] and len(c[1]["varied"])==1,"clearance-preserving follow-up")
    return errors
