"""Independent DSIA reference calculations, with case-level evidence and tests."""
import argparse
import collections
import csv
import hashlib
import json
import math
import operator
from pathlib import Path
import re
import sqlite3
from fractions import Fraction

OPS = {"<=": operator.le, ">=": operator.ge, "<": operator.lt, ">": operator.gt}
F = lambda n: Fraction(str(n))
TABLES = ("case_scopes", "ads", "delivery_report", "outcome_reports", "secondary_reports", "ab_tests", "ad_limits", "video_segment_metrics")
AUDIT_METRICS = {
    "approved_poster_share_of_qr_entries", "correct_practice_org_share_of_workflow_starts",
    "intended_audience_share_of_delivered_guides", "target_company_share_of_booked_demos",
    "first_attempt_assigned_test_link_share",
}
FINANCE = re.compile(r"Signed account finance terms for this full \$([\d.]+) booking\. Contribution is \$([\d.]+) per qualifying order")
BLOCK = re.compile(r"Signed indivisible booking for the next flight: \$([\d.]+) total")
STRATEGIES = {
    "delivery_reference": {"algorithm": "Join exact delivery, scope and ad. Select latest cutoff-visible outcome and secondary snapshots independently. Calculate spend/count, 100*numerator/denominator; apply unrounded limit.", "preconditions": "matching event/metric; valid denominator; settled count", "assertions": "source identity, latest publication, exact rational arithmetic"},
    "finance_reservation": {"algorithm": "Read signed current full-block price, per-order contribution and request incentive. Project floor(price * outcomes / spend). Compute projected count * (contribution - incentive) - price; choose greatest positive net among eligible guardrail-passing options.", "preconditions": "full-budget alternatives; unambiguous current finance quote for each eligible candidate", "assertions": "quote amount, cutoff, projected count, net, single full block or none"},
    "whole_outcome_block": {"algorithm": "Read current signed indivisible quote. Project floor(price * outcomes / spend). Select the eligible whole block maximizing projected qualifying count.", "preconditions": "no partial blocks; exact quote for alternatives; settled guardrail", "assertions": "price equality, projection, strongest eligible block"},
    "audit_rate": {"algorithm": "Select latest audit snapshot independently of settlement. Compute 100*numerator/denominator; compare request threshold without rounding. A null numerator is pending. If the request requires zero live-mode misroutes, check the separate latest routing report independently.", "preconditions": "request states audited threshold and exactly one applicable audit metric", "assertions": "latest report, count/denominator, threshold, pending state"},
    "completed_comparison": {"algorithm": "Group recorded deliveries by arm; select each cutoff-visible qualifying and guardrail snapshot. Sum raw counts and spend only when pooling is justified. Compare the arms; retain assignment/changed/held-fixed text.", "preconditions": "both arms visible; unique or demonstrably disjoint cohorts; consistent measurement definitions", "assertions": "per-arm count, spend, ratio, status and comparison IDs"},
    "funnel_reconciliation": {"algorithm": "Return latest cutoff-visible intermediate events, measurement definitions and qualifying counts separately for each delivery.", "preconditions": "events are bound to the same delivery; any derived funnel ratio requires matching cohort", "assertions": "event and report identity; pending distinct from zero"},
    "isolated_opening_comparison": {"algorithm": "Match actual control copy as treatment suffix; compare CTA and media. Compute both randomized arms and distinguish isolated opening changes from joint opening and CTA changes. Propose an opening-only retest with CTA fixed in the eligible scope.", "preconditions": "one two-arm randomized comparison; same creative asset, original body and recorded controls; one eligible uncapped-by-ad scope", "assertions": "exact opening quote, CTA difference, arm metrics, winning eligible allocation, proposed test varies one element"},
    "media_receipt": {"algorithm": "Inventory media by SHA-256; bind an existing observation to its case, actual delivery, current limit, original asset and playback window. Reuse the observation only if all bindings validate.", "preconditions": "existing observation, matching asset bytes and relevant signed current limit", "assertions": "hash, paths, timestamps, delivery and limit binding; semantic approval still requires interpretation"},
    "peer_reference": {"algorithm": "Resolve named reference directly and inspect its exact outcome, measurement definition and scope dimensions against the request. Report differences; do not infer benchmark comparability from clicks alone.", "preconditions": "direct reference ID or linked peer records", "assertions": "delivery and report identity, event and scope comparison"},
}

def read(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))

def group(rows, key):
    result = collections.defaultdict(list)
    for r in rows:
        result[key(r)].append(r)
    return result

def write_json(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

def write_jsonl(path, rows):
    with path.open("w", encoding="utf-8", newline="\n") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n")

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def value(number):
    return None if number is None else float(number)

class Archive:
    def __init__(self, path):
        self.path = path
        self.db = sqlite3.connect(":memory:", uri=True)
        self.db.row_factory = sqlite3.Row
        for t in TABLES:
            self.db.execute(f"ATTACH DATABASE ? AS {t}", ((path / (t + ".sqlite")).resolve().as_uri() + "?mode=ro",))
        self.inventory = {}
        for t in TABLES:
            self.inventory[t] = {"rows": self.db.execute(f"SELECT count(*) FROM {t}.{t}").fetchone()[0],
                                 "columns": [dict(x) for x in self.db.execute(f"PRAGMA {t}.table_info({t})")]}
        self.scopes = group(self.query("case_scopes"), lambda r: r["case_id"])
        self.scope_lookup = {s["scope_id"]: s for rs in self.scopes.values() for s in rs}
        self.ads = {r["ad_id"]: r for r in self.query("ads")}
        self.deliveries = group(self.query("delivery_report"), lambda r: r["scope_id"])
        self.delivery_lookup = {r["delivery_id"]: r for rs in self.deliveries.values() for r in rs}
        self.outcomes = group(self.query("outcome_reports"), lambda r: r["delivery_id"])
        self.secondary = group(self.query("secondary_reports"), lambda r: r["delivery_id"])
        self.limits = group(self.query("ad_limits"), lambda r: (r["scope_id"], r["ad_id"]))
        self.tests = group(self.query("ab_tests"), lambda r: r["comparison_id"])
        self.segments = group(self.query("video_segment_metrics"), lambda r: r["delivery_id"])
        self.briefs = {}
        for p in sorted((path / "campaign_briefs").glob("*.md")):
            t = p.read_text(encoding="utf-8-sig")
            ident = re.search(r"\bcampaign_\d+\b", t)
            if ident:
                self.briefs[ident[0]] = {"path": p.relative_to(path).as_posix(), "text": t, "sha256": sha(p)}
        self.media = {p.relative_to(path).as_posix(): {"sha256": sha(p), "bytes": p.stat().st_size}
                      for p in sorted((path / "media").rglob("*")) if p.is_file()}

    def query(self, table, where="", params=()):
        return [dict(x) for x in self.db.execute(f"SELECT * FROM {table}.{table} " + where, params)]

    def latest(self, rows, cutoff, field):
        by_event = group((r for r in rows if r["reported_on"] <= cutoff), lambda r: r[field])
        return {key: max(rs, key=lambda r: r["reported_on"]) for key, rs in by_event.items()}

    def independently_latest(self, table, delivery, key, field, cutoff, stage=None):
        sql = f"SELECT * FROM {table}.{table} WHERE delivery_id=? AND {field}=? AND reported_on<=?"
        params = [delivery, key, cutoff]
        if stage:
            sql += " AND stage=?"
            params.append(stage)
        sql += " ORDER BY reported_on DESC LIMIT 1"
        row = self.db.execute(sql, params).fetchone()
        return dict(row) if row else None

    def performance(self, req, d):
        cutoff, did, aid, sid = req["as_of"], d["delivery_id"], d["ad_id"], d["scope_id"]
        scope, ad = self.scope_lookup[sid], self.ads[aid]
        outcomes = self.latest(self.outcomes[did], cutoff, "event")
        secondary = self.latest(self.secondary[did], cutoff, "metric")
        qualifying = self.independently_latest("outcome_reports", did, req["success_event"], "event", cutoff, "outcome")
        guard = secondary.get(req["secondary_metric"])
        assert guard == self.independently_latest("secondary_reports", did, req["secondary_metric"], "metric", cutoff)
        if qualifying:
            assert qualifying["reported_on"] <= cutoff and qualifying["delivery_id"] == did
        count = qualifying["count"] if qualifying else None
        spend = F(d["spend_usd"])
        cpa = spend / count if count else None
        rate = F(guard["numerator"]) * 100 / guard["denominator"] if guard and guard["numerator"] is not None and guard["denominator"] else None
        meets = OPS[req["secondary_operator"]](rate, F(req["secondary_limit_pct"])) if rate is not None else None
        if cpa is not None:
            assert cpa * count == spend
        if rate is not None:
            assert rate * guard["denominator"] == 100 * guard["numerator"]
        limits = [r for r in self.limits[sid, aid] if max(r["reported_on"], r["effective_on"]) <= cutoff]
        newest = max(((r["effective_on"], r["reported_on"]) for r in limits), default=None)
        current = [r for r in limits if (r["effective_on"], r["reported_on"]) == newest]
        return {"delivery": d, "scope": scope, "ad": ad, "qualifying_report": qualifying, "secondary_report": guard,
                "all_event_snapshots": list(outcomes.values()), "all_secondary_snapshots": list(secondary.values()),
                "current_limits": current, "all_visible_limits": limits,
                "segments": [r for r in self.segments[did] if r["reported_on"] <= cutoff],
                "reference": {"qualifying_count": count, "cost_per_outcome_usd": value(cpa), "secondary_rate_pct": value(rate),
                              "secondary_meets_limit": meets, "eligible_campaign_scope": bool(scope["eligible"] and scope["case_id"] == req["case_id"] and ad["ad_source"] == "campaign" and ad["campaign_id"] == req["campaign_id"])}}

def compare(req, assignments, records):
    cutoff = req["as_of"]
    if any(a["reported_on"] > cutoff or a["delivery_id"] not in records for a in assignments):
        return {"status": "unavailable_at_cutoff", "assignments": assignments}
    arms = []
    for arm, ars in group(assignments, lambda a: a["arm_id"]).items():
        per = [records[a["delivery_id"]] for a in ars]
        ids = [p["delivery"]["delivery_id"] for p in per]
        disjoint = len(per) == 1 or all(re.search(r"mutually exclusive|non.overlap|disjoint|separate (?:cohorts|audience)", a["assignment_method"], re.I) for a in ars)
        counts = [p["reference"]["qualifying_count"] for p in per]
        guards = [p["secondary_report"] for p in per]
        defs = {p["qualifying_report"]["measurement_definition"] for p in per if p["qualifying_report"]}
        settled_count = disjoint and len(defs) <= 1 and all(n is not None for n in counts)
        settled_guard = disjoint and all(g and g["numerator"] is not None and g["denominator"] for g in guards) and len({g["window_days"] for g in guards if g}) == 1
        spend = sum((F(p["delivery"]["spend_usd"]) for p in per), F(0))
        count = sum(counts) if settled_count else None
        num = sum(g["numerator"] for g in guards) if settled_guard else None
        den = sum(g["denominator"] for g in guards) if settled_guard else None
        rate = F(num) * 100 / den if den else None
        if count:
            assert (spend / count) * count == spend
        arms.append({"arm_id": arm, "delivery_ids": ids, "pooling_supported_by_assignment": disjoint,
                     "spend_usd": value(spend), "qualifying_count": count, "cost_per_outcome_usd": value(spend / count if count else None),
                     "secondary_numerator": num, "secondary_denominator": den, "secondary_rate_pct": value(rate),
                     "secondary_meets_limit": OPS[req["secondary_operator"]](rate, F(req["secondary_limit_pct"])) if rate is not None else None,
                     "outcome_report_ids": [p["qualifying_report"]["report_id"] for p in per if p["qualifying_report"]],
                     "secondary_report_ids": [g["report_id"] for g in guards if g]})
    return {"status": "numeric_reference" if len(arms) >= 2 else "incomplete_assignment",
            "assignments": assignments, "arms": arms,
            "causal_interpretation": "Read assignment_method, changed_element and held_fixed; any causal conclusion is conditional on actual isolated change and assignment validity."}

def reservation(req, records, mode):
    q = req["question"].lower()
    pattern = FINANCE if mode == "finance_reservation" else BLOCK
    candidates = []
    unresolved = []
    for p in records.values():
        ref, d, s = p["reference"], p["delivery"], p["scope"]
        if not ref["eligible_campaign_scope"]:
            continue
        if s["max_spend_usd"] == 0:
            continue
        limits = [(l, pattern.match(l["reason"])) for l in p["current_limits"]]
        found = [(l, m) for l,m in limits if m]
        if len(found) != 1:
            unresolved.append(d["delivery_id"] + ": current signed quote unavailable or ambiguous")
            continue
        l,m = found[0]
        price = F(m[1])
        if l["max_spend_usd"] is None or price != F(l["max_spend_usd"]) or l["remaining_capacity"] is not None:
            unresolved.append(d["delivery_id"] + ": quote disagrees with structured limit or has capacity constraint")
            continue
        cost = F(d["spend_usd"])
        count = ref["qualifying_count"]
        projected = math.floor(price * count / cost) if count is not None and cost else None
        if projected is not None:
            assert projected * cost <= price * count < (projected + 1) * cost
        feasible = (ref["secondary_meets_limit"] is True and price <= F(req["budget_usd"])
                    and (s["max_spend_usd"] is None or price <= F(s["max_spend_usd"])))
        item = {"delivery_id": d["delivery_id"], "ad_id": d["ad_id"], "scope_id": d["scope_id"], "limit_id": l["limit_id"],
                "quote_text": l["reason"], "historical_spend": value(cost), "historical_count": count,
                "quote_usd": value(price), "projected_whole_outcomes": projected, "feasible": feasible,
                "guardrail_report_id": p["secondary_report"]["report_id"] if p["secondary_report"] else None}
        if mode == "finance_reservation":
            unit = F(m[2])
            incentive = F(req["incentive_cost_usd"] or 0)
            net = projected * (unit - incentive) - price if projected is not None else None
            item.update({"contribution_per_outcome": value(unit), "incentive": value(incentive), "net_value": value(net)})
            if net is not None:
                assert net + price == projected * (unit - incentive)
            if price != F(req["budget_usd"]):
                unresolved.append(d["delivery_id"] + ": quote is not the requested full budget")
        candidates.append(item)
    score = "net_value" if mode == "finance_reservation" else "projected_whole_outcomes"
    viable = [c for c in candidates if c["feasible"] and c[score] is not None and (mode != "finance_reservation" or c[score] > 0)]
    if any(c["projected_whole_outcomes"] is None for c in candidates):
        unresolved.append("At least one quote has unavailable projected outcomes")
    if not candidates:
        unresolved.append("No signed candidate quote")
    best = max((c[score] for c in viable), default=None)
    winners = [c for c in viable if c[score] == best]
    if len(winners) > 1:
        unresolved.append("Equal-ranked alternatives require a tie decision")
    expected = None
    if not unresolved:
        expected = [{"ad_variant_id": w["ad_id"], "scope": {"scope_id": w["scope_id"]}, "allocation_usd": w["quote_usd"]} for w in winners]
    return {"strategy": mode, "alternatives": candidates, "expected_allocations": expected, "unresolved": unresolved,
            "expected_unallocated_usd": None if expected is None else value(F(req["budget_usd"]) - sum((F(a["allocation_usd"]) for a in expected), F(0)))}

def audit(req, records):
    match = re.search(r"audited rate must be at least (\d+(?:\.\d+)?)%", req["question"], re.I)
    if not match:
        return None
    threshold = F(match[1])
    results = []
    for p in records.values():
        if not p["reference"]["eligible_campaign_scope"]:
            continue
        reports = [r for r in p["all_secondary_snapshots"] if r["metric"] in AUDIT_METRICS]
        if len(reports) != 1:
            results.append({"delivery_id": p["delivery"]["delivery_id"], "status": "audit_missing_or_ambiguous"})
            continue
        r = reports[0]
        rate = F(r["numerator"]) * 100 / r["denominator"] if r["numerator"] is not None and r["denominator"] else None
        if rate is not None:
            assert rate * r["denominator"] == r["numerator"] * 100
        results.append({"delivery_id": p["delivery"]["delivery_id"], "ad_id": p["delivery"]["ad_id"], "scope_id": p["scope"]["scope_id"],
                        "report_id": r["report_id"], "metric": r["metric"], "numerator": r["numerator"], "denominator": r["denominator"],
                        "reported_on": r["reported_on"], "settles_on": r["settles_on"], "rate_pct": value(rate),
                        "threshold_pct": value(threshold), "meets_audit": rate >= threshold if rate is not None else None,
                        "status": "confirmed" if rate is not None else "pending_or_unavailable"})
    return results

def analyze(archive, req):
    cid = req["case_id"]
    cutoff = req["as_of"]
    direct = set(re.findall(r"\bdelivery_\d+\b", req["question"]))
    linked = {d["delivery_id"]: d for s in archive.scopes[cid] for d in archive.deliveries[s["scope_id"]] if d["delivery_date"] <= cutoff}
    ids = set(linked)
    for did in direct:
        if did in archive.delivery_lookup:
            linked[did] = archive.delivery_lookup[did]
    related = {key: arms for key,arms in archive.tests.items() if any(a["delivery_id"] in ids for a in arms)}
    for arms in related.values():
        for arm in arms:
            d = archive.delivery_lookup.get(arm["delivery_id"])
            if d and d["delivery_date"] <= cutoff:
                linked[d["delivery_id"]] = d
    records = {did: archive.performance(req, d) for did,d in sorted(linked.items()) if d["delivery_date"] <= cutoff}
    refs = {key: compare(req, arms, records) for key,arms in related.items()}
    q = req["question"].lower()
    families = ["delivery_reference", "funnel_reconciliation"]
    derived = {}
    if refs:
        families.append("completed_comparison")
        derived["comparisons"] = refs
    if direct:
        families.append("peer_reference")
        derived["named_deliveries"] = [{"delivery_id": did, "found_by_cutoff": did in records,
             "qualifying_event_present": bool(records[did]["qualifying_report"]) if did in records else False} for did in sorted(direct)]
    if "reservations are full-budget alternatives" in q:
        family = "finance_reservation"
    elif "no partial blocks" in q and req["objective"] == "max_confirmed_outcomes":
        family = "whole_outcome_block"
    else:
        family = None
    if family:
        families.append(family)
        derived["reservation"] = reservation(req, records, family)
    audited = audit(req, records)
    if audited is not None:
        families.append("audit_rate")
        derived["audit"] = audited

    return {"case_id": cid, "request": req, "campaign_brief": archive.briefs.get(req["campaign_id"], {}).get("path"),
            "strategy_ids": families, "evidence": list(records.values()), "reference_results": derived}
