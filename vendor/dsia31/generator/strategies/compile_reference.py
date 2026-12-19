"""Compile evidence-backed reference rows for three narrowly matched strategy families."""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path
import re
from fractions import Fraction

from dsia import F, read, write_jsonl

FIELDS = ["case_id", "allocations_json", "unallocated_budget_usd", "decision_metrics_json",
          "creative_recommendations_json", "comparisons_json", "evidence_refs_json", "rationale"]

def metric(p, req, primary, status, secondary=None):
    r = p["reference"]
    guard = secondary or p["secondary_report"]
    rate = (F(guard["numerator"]) * 100 / guard["denominator"]
            if guard and guard["numerator"] is not None and guard["denominator"] else None)
    return {"ad_variant_id": p["ad"]["ad_id"], "scope": {"scope_id": p["scope"]["scope_id"]},
            "spend_usd": p["delivery"]["spend_usd"], "qualifying_outcomes": r["qualifying_count"],
            "primary": {"name": req["objective"], "value": primary,
                        "unit": "count" if req["objective"] == "max_confirmed_outcomes" else "USD", "status": status},
            "secondary": {"name": req["secondary_metric"], "value": None if rate is None else float(rate),
                          "unit": "percent", "status": "confirmed" if rate is not None else
                              ("pending" if guard and guard["settles_on"] else "unavailable"),
                          "operator": req["secondary_operator"], "limit": float(req["secondary_limit_pct"]),
                          "meets_limit": r["secondary_meets_limit"]}}

def refs(p):
    result = [
        {"source_id": p["delivery"]["delivery_id"], "detail": f"Observed spend {p['delivery']['spend_usd']}; ad {p['ad']['ad_id']} in scope {p['scope']['scope_id']}."},
        {"source_id": p["scope"]["scope_id"], "detail": f"Eligibility {p['scope']['eligible']}; scope cap {p['scope']['max_spend_usd']}."},
    ]
    for r in [p["qualifying_report"], p["secondary_report"]]:
        if r:
            result.append({"source_id": r["report_id"], "detail": json.dumps(r, ensure_ascii=False, separators=(",", ":"))})
    for r in p["current_limits"]:
        result.append({"source_id": r["limit_id"], "detail": r["reason"]})
    return result

def allocate_one(req, eligible, score=lambda p: p["reference"]["cost_per_outcome_usd"]):
    # This family has one open market, no ad-specific restrictions and divisible budget.
    if not eligible:
        return []
    best = min(eligible, key=score)
    cap = F(best["scope"]["max_spend_usd"])
    spend = min(F(req["budget_usd"]), cap)
    return [{"ad_variant_id": best["ad"]["ad_id"], "scope": {"scope_id": best["scope"]["scope_id"]},
             "allocation_usd": float(spend)}] if spend > 0 else []

def simple_scope(records):
    return (bool(records) and len({p["scope"]["scope_id"] for p in records}) == 1
            and len({p["ad"]["ad_id"] for p in records}) == len(records)
            and all(p["scope"]["max_spend_usd"] is not None and not p["current_limits"] for p in records))

def base(case):
    req = case["request"]
    return {"case_id": case["case_id"], "allocations_json": [], "unallocated_budget_usd": float(req["budget_usd"]),
            "decision_metrics_json": [], "creative_recommendations_json": [], "comparisons_json": [],
            "evidence_refs_json": [{"source_id": case["case_id"], "detail": req["question"]}], "rationale": ""}

def finish(row, req, allocations, metrics, evidence, rationale):
    row.update({"allocations_json": allocations, "unallocated_budget_usd": float(F(req["budget_usd"]) -
            sum((F(a["allocation_usd"]) for a in allocations), F(0))),
            "decision_metrics_json": metrics, "rationale": rationale})
    row["evidence_refs_json"] += list({r["source_id"]:r for r in evidence}.values())
    assert F(row["unallocated_budget_usd"]) >= 0
    return row

def compile_reservation(case):
    r = case["reference_results"]["reservation"]
    if r["expected_allocations"] is None:
        return None
    req = case["request"]
    evidence = {p["delivery"]["delivery_id"]: p for p in case["evidence"]}
    metrics, citations, reasons = [], [], []
    for c in r["alternatives"]:
        p = evidence[c["delivery_id"]]
        projected = c["projected_whole_outcomes"]
        net = c.get("net_value")
        primary = net if r["strategy"] == "finance_reservation" else projected
        item = metric(p, req, primary, "projected")
        item["projection"] = {"quote_usd": c["quote_usd"], "historical_spend_usd": c["historical_spend"],
                              "historical_qualifying_outcomes": c["historical_count"],
                              "projected_qualifying_outcomes": projected}
        reasons.append(f"{c['ad_id']} ({c['delivery_id']}): floor({c['quote_usd']:.2f} × {c['historical_count']} / {c['historical_spend']:.2f}) = {projected} qualifying outcomes.")
        if net is not None:
            item["projection"].update({"contribution_per_outcome_usd": c["contribution_per_outcome"],
                                        "incentive_per_outcome_usd": c["incentive"], "projected_net_value_usd": net})
            reasons.append(f"Net = {projected} × ({c['contribution_per_outcome']:.2f} − {c['incentive']:.2f}) − {c['quote_usd']:.2f} = ${net:.2f}.")
        guard = p["secondary_report"]
        if guard:
            reasons.append(f"Guardrail {guard['numerator']}/{guard['denominator']} = {p['reference']['secondary_rate_pct']:.6g}%; meets limit={p['reference']['secondary_meets_limit']}.")
        metrics.append(item)
        citations.extend(refs(p))
    allocations = r["expected_allocations"]
    reasons.append("Fund " + allocations[0]["ad_variant_id"] + " at its complete signed price." if allocations else "Leave the budget open because no feasible alternative clears the objective.")
    reasons.append(f"Unallocated budget ${r['expected_unallocated_usd']:.2f}.")
    return finish(base(case), req, allocations, metrics, citations, " ".join(reasons))

def compile_audit(case):
    req = case["request"]
    eligible = [p for p in case["evidence"] if p["reference"]["eligible_campaign_scope"]]
    if not simple_scope(eligible) or req["objective"] != "cost_per_outcome":
        return None
    audits = {r["delivery_id"]:r for r in case["reference_results"]["audit"]}
    if len(audits) != len(eligible) or any(a.get("metric") != req["secondary_metric"] for a in audits.values()):
        return None
    zero = "require zero live-mode misroutes" in req["question"].lower()
    viable, metrics, citations, reasons = [], [], [], []
    for p in eligible:
        d = p["delivery"]
        a = audits[d["delivery_id"]]
        row = metric(p, req, p["reference"]["cost_per_outcome_usd"], "confirmed" if p["reference"]["cost_per_outcome_usd"] is not None else
                     ("pending" if p["qualifying_report"] and p["qualifying_report"]["settles_on"] else "unavailable"))
        assert a["meets_audit"] == row["secondary"]["meets_limit"]
        allowed = a["meets_audit"] is True and row["primary"]["value"] is not None
        reasons.append(f"{d['ad_id']} audit {a['report_id']}: {a['numerator']}/{a['denominator']}, rate {a['rate_pct']}%, floor {a['threshold_pct']}%, meets={a['meets_audit']}.")
        if a["settles_on"]:
            reasons.append(f"Pending at cutoff; expected {a['settles_on']}.")
        if zero:
            live = [g for g in p["all_secondary_snapshots"] if g["metric"] == "live_mode_misrouting_rate"]
            if len(live) != 1:
                return None
            live = live[0]
            safe = live["numerator"] == 0 and live["denominator"] is not None and live["denominator"] > 0
            allowed &= safe
            row["additional_guardrail"] = {"metric": live["metric"], "numerator": live["numerator"], "denominator": live["denominator"],
                                            "required_numerator": 0, "meets_limit": safe, "report_id": live["report_id"]}
            citations.append({"source_id": live["report_id"], "detail": f"Separate live-mode audit {live['numerator']}/{live['denominator']}; zero misroutes required."})
            reasons.append(f"Separate live-mode audit {live['report_id']}: {live['numerator']}/{live['denominator']}; zero-misroute requirement clears={safe}.")
        if allowed:
            viable.append(p)
        cpa = row["primary"]["value"]
        reasons.append(f"Observed spend ${d['spend_usd']:.2f}, qualifying outcomes {p['reference']['qualifying_count']}, cost per outcome {cpa}.")
        metrics.append(row)
        citations.extend(refs(p))
    allocation = allocate_one(req, viable)
    reasons.append(f"Fund {allocation[0]['ad_variant_id']} as the lowest cost clearing every guardrail." if allocation else "No eligible settled option clears every guardrail; leave budget unallocated.")
    return finish(base(case), req, allocation, metrics, citations, " ".join(reasons))

def compile_opening(case):
    req = case["request"]
    if "credits a single creative edit" not in req["question"].lower() or req["objective"] != "cost_per_outcome":
        return None
    comparisons = case["reference_results"].get("comparisons", {})
    if len(comparisons) != 1:
        return None
    ident, test = next(iter(comparisons.items()))
    if test["status"] != "numeric_reference" or len(test["arms"]) != 2 or any(len(a["delivery_ids"]) != 1 for a in test["arms"]):
        return None
    by_id = {p["delivery"]["delivery_id"]:p for p in case["evidence"]}
    arms = sorted(test["arms"], key=lambda a:a["arm_id"])
    control, treatment = [by_id[a["delivery_ids"][0]] for a in arms]
    p, t = control["ad"], treatment["ad"]
    old, new = p["ad_copy"] or "", t["ad_copy"] or ""
    if not old or not new.endswith(old) or not new[:-len(old)].strip() or p["media_path"] != t["media_path"]:
        return None
    if not all("random" in a["assignment_method"].lower() and "added an opening line" in a["changed_element"].lower()
               and "original body copy" in a["held_fixed"].lower() for a in test["assignments"]):
        return None
    eligible = [v for v in case["evidence"] if v["reference"]["eligible_campaign_scope"]]
    if not simple_scope(eligible) or {v["delivery"]["delivery_id"] for v in eligible} != {control["delivery"]["delivery_id"], treatment["delivery"]["delivery_id"]}:
        return None
    if any(a["qualifying_count"] is None or a["secondary_rate_pct"] is None for a in arms):
        return None
    opening = new[:-len(old)].strip()
    changed_cta = p["cta"] != t["cta"]
    varied = ["opening line"] + (["CTA label"] if changed_cta else [])
    controls = ["eligible audience", "placement", "delivery dates", "media asset", "offer", "original body copy", "total arm spend"]
    if not changed_cta:
        controls.append("CTA label")
    if any("cta changed" in a["changed_element"].lower() for a in test["assignments"]) != changed_cta:
        return None
    numbers = []
    for a in arms:
        numbers.append(f"{a['arm_id']} {a['delivery_ids'][0]}: spend ${a['spend_usd']:.2f}, {a['qualifying_count']} qualifying outcomes, cost ${a['cost_per_outcome_usd']:.4f}, guardrail {a['secondary_numerator']}/{a['secondary_denominator']} = {a['secondary_rate_pct']:.6g}%, meets={a['secondary_meets_limit']}.")
    outcome = " ".join(numbers)
    conclusion = ("Both opening and CTA changed; the randomized comparison supports a full-package comparison only. Isolate the opening in a follow-up with CTA fixed." if changed_cta else
                  "The added opening is the isolated recorded change: body, CTA and asset match, and assignment is randomized. The result supports that opening in the tested eligible placement.")
    booking = allocate_one(req, [v for v in eligible if v["reference"]["secondary_meets_limit"] is True and v["reference"]["cost_per_outcome_usd"] is not None])
    scope = control["scope"]
    row = base(case)
    row["comparisons_json"] = [
        {"status":"analyzed","comparison_id":ident,"arms":[a["arm_id"] for a in arms],
         "varied":varied,"held_fixed":controls,"finding":outcome + " " + conclusion,
         "arm_metrics": arms},
        {"status":"proposed","comparison_id":None,"arms":["same body and selected CTA without added line", "same body and selected CTA with added line"],
         "varied":["opening line"],"held_fixed": ["CTA label", "original body copy", "media asset", "offer", "audience", "placement", "spend per arm"],
         "decision_rule":f"After both arms settle, adopt if cost per {req['success_event']} improves and {req['secondary_metric']} {req['secondary_operator']} {req['secondary_limit_pct']}% in the eligible {scope['region']} placement."}
    ]
    row["creative_recommendations_json"] = [{"ad_variant_id":t["ad_id"],"element":"opening line",
         "reference":opening,"proposed_change":"Repeat the line as a controlled opening-only test with one fixed CTA.",
         "reason":conclusion,"source_id":t["ad_id"]}]
    citations = [*refs(control), *refs(treatment),
        {"source_id":ident,"detail":"Randomized assignment and documented controls."},
        {"source_id":p["ad_id"],"detail":f"Control copy: {old}; CTA: {p['cta']}; asset: {p['media_path']}."},
        {"source_id":t["ad_id"],"detail":f"Treatment copy: {new}; CTA: {t['cta']}; asset: {t['media_path']}."}]
    # Explicitly identify closed comparison markets from the scoped evidence.
    excluded = sorted({v["scope"]["region"] for v in case["evidence"] if not v["scope"]["eligible"]})
    for v in case["evidence"]:
        if not v["scope"]["eligible"]:
            citations.extend(refs(v))
    rationale = outcome + " " + conclusion + f" Retest in eligible {scope['region']}."
    if excluded:
        rationale += " Other observed markets (" + ", ".join(excluded) + ") are ineligible for this buy."
    rationale += " Fund " + booking[0]["ad_variant_id"] + " on settled qualifying efficiency and the guardrail." if booking else " Hold the budget because neither option qualifies."
    metrics = [metric(v,req,v["reference"]["cost_per_outcome_usd"],"confirmed") for v in eligible]
    return finish(row, req, booking, metrics, citations, rationale)


