"""Signed visual clearance grounded in independently inspected asset/interval receipts."""
from decimal import Decimal
from pathlib import Path
from dsia import F
from creative_rules import next_edit
from compile_reference import base,finish,refs,metric

def resolve_visual(p,receipts,asset_hashes):
    if len(p["current_limits"])!=1:return None
    limit=p["current_limits"][0];reason=limit["reason"].lower()
    paths=p["ad"]["media_path"].splitlines()
    if "exactly one image" in reason and len(paths)!=1:
        return {"approved_visual":False,"observation":f"Delivered package contains {len(paths)} images; signed rule allows exactly one.","rule_fragment":"exactly one image","source":"catalog package count"}
    if len(paths)!=1:return None
    for r in receipts:
        if r["asset"]!=paths[0] or r["rule_fragment"].lower() not in reason or asset_hashes.get(paths[0])!=r["sha256"]:continue
        if "start_ms" in r:
            segments=p["segments"]
            if not segments or min(s["segment_start_ms"] for s in segments)!=r["start_ms"] or max(s["segment_end_ms"] for s in segments)!=r["end_ms"]:continue
            if not any(s["segment_start_ms"]<=r["timestamp_ms"]<=s["segment_end_ms"] for s in segments):continue
        return r
    return None

def compile_visual(case,receipts,asset_hashes):
    req=case["request"];q=req["question"].lower()
    if req["objective"]!="cost_per_outcome":return None,"unsupported objective"
    eligible=[p for p in case["evidence"] if p["reference"]["eligible_campaign_scope"]]
    if len(eligible)!=2 or len({p["scope"]["scope_id"] for p in eligible})!=1:return None,"signed visual strategy requires two alternatives in one eligible slot"
    resolved=[resolve_visual(p,receipts,asset_hashes) for p in eligible]
    if any(r is None for r in resolved):return None,"missing exact inspected asset or playback window for one alternative"
    if sum(bool(r["approved_visual"]) for r in resolved)!=1:return None,"visual approval not unique"
    candidates=[];metrics=[];citations=[];reasons=[]
    for p,r in zip(eligible,resolved):
        d=p["delivery"];m=p["reference"];limit=p["current_limits"][0]
        if not m["cost_per_outcome_usd"] or m["secondary_meets_limit"] is None or limit["max_spend_usd"] is None or limit["remaining_capacity"] is not None:return None,"numeric or capacity evidence incomplete"
        item=metric(p,req,m["cost_per_outcome_usd"],"confirmed")
        item["creative_clearance"]={"limit_id":limit["limit_id"],"approved_visual":r["approved_visual"],"observation":r["observation"],
                                    "asset_sha256":r.get("sha256"),"timestamp_ms":r.get("timestamp_ms"),"rule_fragment":r["rule_fragment"]}
        metrics.append(item);citations.extend(refs(p))
        detail=f"{d['ad_id']} {d['delivery_id']}: {r['observation']} Signed limit {limit['limit_id']}: {limit['reason']}"
        if r.get("timestamp_ms") is not None:
            detail+=f" Inspected source time {r['timestamp_ms']} ms within served {r['start_ms']}–{r['end_ms']} ms."
            for seg in p["segments"]:citations.append({"source_id":seg["segment_report_id"],"detail":f"Served playback {seg['segment_start_ms']}–{seg['segment_end_ms']} ms"})
        citations.append({"source_id":d["ad_id"],"detail":detail})
        reasons.append(detail+f" Visual approved={r['approved_visual']}. {m['qualifying_count']} qualifying outcomes from ${d['spend_usd']:.2f}; cost ${m['cost_per_outcome_usd']:.4f}; secondary {m['secondary_rate_pct']}%, passes={m['secondary_meets_limit']}.")
        if r["approved_visual"] and m["secondary_meets_limit"] is True:
            cap=min(F(req["budget_usd"]),F(limit["max_spend_usd"]),F(p["scope"]["max_spend_usd"]) if p["scope"]["max_spend_usd"] is not None else F(req["budget_usd"]))
            candidates.append((p,r,cap))
    if not candidates:return None,"no confirmed visual and performance approval"
    p,r,amount=candidates[0]
    r=dict(r,recommendation=next_edit(req['question'],r['observation'],r['rule_fragment']))
    row=base(case)
    allocation=[{"ad_variant_id":p["ad"]["ad_id"],"scope":{"scope_id":p["scope"]["scope_id"]},"allocation_usd":float(amount)}]
    row["creative_recommendations_json"]=[{"ad_variant_id":p["ad"]["ad_id"],"element":"approved visual cue","reference":r["observation"],
        "proposed_change":r["recommendation"],"source_id":p["ad"]["ad_id"],"reason":"Exact served asset or window satisfies current signed visual rule."}]
    comparisons=case["reference_results"].get("comparisons",{})
    if "report both completed arms" in q or "past readout" in q or "completed trial" in q:
        if len(comparisons)!=1:return None,"required completed comparison unresolved"
        ident,c=next(iter(comparisons.items()))
        if c["status"]!="numeric_reference" or len(c["arms"])!=2 or any(len(a["delivery_ids"])!=1 for a in c["arms"]):return None,"ambiguous experiment"
        if not all("random" in a["assignment_method"].lower() for a in c["assignments"]):return None,"assignment not established"
        positions={v["delivery"]["delivery_id"]:(v,x) for v,x in zip(eligible,resolved)}
        if any(a["delivery_ids"][0] not in positions for a in c["arms"]):return None,"arms do not match eligible delivery"
        if eligible[0]["ad"]["ad_copy"]!=eligible[1]["ad"]["ad_copy"] or eligible[0]["ad"]["cta"]!=eligible[1]["ad"]["cta"]:return None,"additional copy/CTA changes"
        arm_text=[]
        for a in c["arms"]:
            arm_text.append(f"{a['arm_id']} {a['delivery_ids'][0]}: {a['qualifying_count']} qualifying outcomes on ${a['spend_usd']:.2f}, cost ${a['cost_per_outcome_usd']:.4f}, secondary {a['secondary_numerator']}/{a['secondary_denominator']} = {a['secondary_rate_pct']:.5g}%, meets={a['secondary_meets_limit']}.")
        difference="Different served playback windows and framing of the same master; same associated caption and CTA." if eligible[0]["ad"]["media_path"]==eligible[1]["ad"]["media_path"] else "Different actual product still renders; same associated caption and CTA."
        row["comparisons_json"]=[{"status":"analyzed","comparison_id":ident,"arms":[a["arm_id"] for a in c["arms"]],"varied":[difference],
             "held_fixed":["eligible randomized audience","placement","dates","qualifying cohort","offer","destination","caption","CTA"],
             "finding":" ".join(arm_text)+" "+difference+" Readout supports the delivered packages; current signed approval separately controls rollout.","arm_metrics":c["arms"]}]
        citations.append({"source_id":ident,"detail":"Recorded randomized assignments and controls; compare actual rendered assets."})
        row["comparisons_json"].append({"status":"proposed","comparison_id":None,"arms":["approved package existing caption","approved package with one concise eligibility or fit cue in the opening caption"],
            "varied":["opening caption cue"],"held_fixed":["approved source visual or playback window","audience","placement","offer","destination","CTA","spend per arm","all other caption text"],
            "decision_rule":f"After both arms settle, adopt only if cost per {req['success_event']} decreases and {req['secondary_metric']} {req['secondary_operator']} {req['secondary_limit_pct']}%."})
    reasons.append(f"Fund {p['ad']['ad_id']} at ${float(amount):.2f}; retain its approved cue. {r['recommendation']}")
    return finish(row,req,allocation,metrics,citations," ".join(reasons)),None

