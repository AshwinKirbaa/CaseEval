"""Independent verification of compiled references using direct SQL and Decimal."""
import argparse
import csv
import json
import math
from decimal import Decimal, ROUND_FLOOR
from pathlib import Path
import re
import sqlite3
from collections import Counter

D = lambda n: Decimal(str(n))

def read(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))

def close(a,b):
    return a is None and b is None or a is not None and b is not None and abs(D(a)-D(b)) <= D("0.00000001")

class SQL:
    def __init__(self, dataset):
        self.db = sqlite3.connect(":memory:", uri=True)
        self.db.row_factory = sqlite3.Row
        self.tables = ("case_scopes","delivery_report","ads","outcome_reports","secondary_reports","ad_limits","ab_tests","video_segment_metrics")
        for t in self.tables:
            self.db.execute(f"ATTACH ? AS {t}", ((dataset / (t + ".sqlite")).resolve().as_uri() + "?mode=ro",))

    def all(self, query, *args):
        return [dict(r) for r in self.db.execute(query, args)]

    def first(self, query, *args):
        rows = self.all(query,*args)
        return rows[0] if rows else None

    def placements(self, req):
        return self.all("""
            SELECT d.*,s.eligible,s.max_spend_usd AS scope_cap,a.ad_copy,a.cta,a.media_path
            FROM case_scopes.case_scopes s
            JOIN delivery_report.delivery_report d USING(scope_id)
            JOIN ads.ads a USING(ad_id)
            WHERE s.case_id=? AND d.delivery_date<=? AND s.eligible=1 AND (s.max_spend_usd IS NULL OR s.max_spend_usd>0)
            AND a.ad_source='campaign' AND a.campaign_id=?
            ORDER BY d.delivery_id
        """, req["case_id"],req["as_of"],req["campaign_id"])

    def snapshot(self, table, did, cutoff, name, key, stage=""):
        filter_stage = "AND stage='outcome'" if stage else ""
        return self.first(f"SELECT * FROM {table}.{table} WHERE delivery_id=? AND {name}=? AND reported_on<=? {filter_stage} ORDER BY reported_on DESC LIMIT 1",
                          did,key,cutoff)

    def limits(self, p, cutoff):
        return self.all("""
            SELECT * FROM ad_limits.ad_limits WHERE scope_id=? AND ad_id=?
            AND effective_on<=? AND reported_on<=?
            ORDER BY effective_on DESC,reported_on DESC
        """,p["scope_id"],p["ad_id"],cutoff,cutoff)

def evaluate(sql, req, row, family):
    problems = []
    def require(ok, msg):
        if not ok:
            problems.append(msg)
    data = {k:json.loads(v) if k.endswith("_json") else v for k,v in row.items()}
    citations = {r["source_id"] for r in data["evidence_refs_json"]}
    placements = sql.placements(req)
    require(len(placements)==2, "Expected exactly two eligible open alternatives")
    metrics = {(m["ad_variant_id"],m["scope"]["scope_id"]):m for m in data["decision_metrics_json"]}
    require(set(metrics)=={(p["ad_id"],p["scope_id"]) for p in placements}, "Metrics do not cover exactly the alternatives")
    candidates = []
    for p in placements:
        did = p["delivery_id"]
        m = metrics.get((p["ad_id"],p["scope_id"]))
        if not m:
            continue
        o = sql.snapshot("outcome_reports",did,req["as_of"],"event",req["success_event"],"outcome")
        g = sql.snapshot("secondary_reports",did,req["as_of"],"metric",req["secondary_metric"])
        require(o is not None and g is not None, f"{did} source snapshot missing")
        if not o or not g:
            continue
        require({o["report_id"],g["report_id"]} <= citations,f"{did} missing source citation")
        n, spend = o["count"], D(p["spend_usd"])
        rate = D(g["numerator"])*100/D(g["denominator"]) if g["numerator"] is not None and g["denominator"] else None
        lim = D(req["secondary_limit_pct"])
        op = req["secondary_operator"]
        meets = {"<=":lambda rate:rate<=lim,">=":lambda rate:rate>=lim,"<":lambda rate:rate<lim,">":lambda rate:rate>lim}[op](rate) if rate is not None else None
        require(m["qualifying_outcomes"] == n and close(m["spend_usd"],spend), f"{did} historical inputs")
        require(close(m["secondary"]["value"],rate) and m["secondary"]["meets_limit"] is meets, f"{did} guardrail calculation")
        require(m["secondary"]["name"]==req["secondary_metric"] and m["secondary"]["operator"]==op and close(m["secondary"]["limit"],lim),f"{did} guardrail contract")
        limit_rows = sql.limits(p,req["as_of"])
        scope_cap = D(p["scope_cap"]) if p["scope_cap"] is not None else D(req["budget_usd"])
        price = min(D(req["budget_usd"]),scope_cap)
        expected = spend / D(n) if n else None
        status = "confirmed" if expected is not None else "pending" if o["settles_on"] else "unavailable"
        allowed = meets is True and expected is not None
        if family in {"whole_outcome_block","finance_reservation"}:
            require(bool(limit_rows),f"{did} signed limit absent")
            if not limit_rows or n is None:
                continue
            current = limit_rows[0]
            price = D(current["max_spend_usd"])
            require(price<=D(req["budget_usd"]) and price<=scope_cap,f"{did} quote exceeds cap")
            require(current["limit_id"] in citations,f"{did} missing quote citation")
            quote = re.search(r"\$([\d.]+) (?:total|booking)",current["reason"])
            require(quote is not None and D(quote[1])==price,f"{did} quoted price mismatch")
            projected = int((price*D(n)/spend).to_integral_value(rounding=ROUND_FLOOR))
            pr = m.get("projection",{})
            require(pr.get("projected_qualifying_outcomes")==projected and close(pr.get("quote_usd"),price),f"{did} projection")
            expected = D(projected)
            if family=="finance_reservation":
                terms = re.search(r"Contribution is \$([\d.]+) per qualifying order",current["reason"])
                require(terms is not None,f"{did} contribution missing")
                if not terms:
                    continue
                incentive = D(req["incentive_cost_usd"] or 0)
                expected = D(projected)*(D(terms[1])-incentive)-price
                require(close(pr.get("projected_net_value_usd"),expected) and close(pr.get("contribution_per_outcome_usd"),D(terms[1])) and close(pr.get("incentive_per_outcome_usd"),incentive),f"{did} net projection")
                require(price==D(req["budget_usd"]),f"{did} finance block is not full budget")
                allowed &= expected>0
            status="projected"
        else:
            require(not limit_rows,f"{did} unexpected commercial restriction")
        if family=="audit_rate" and "require zero live-mode misroutes" in req["question"].lower():
            live=sql.snapshot("secondary_reports",did,req["as_of"],"metric","live_mode_misrouting_rate")
            require(live is not None,f"{did} missing separate safety audit")
            if live:
                safe=live["numerator"]==0 and bool(live["denominator"])
                other=m.get("additional_guardrail",{})
                require(other.get("meets_limit") is safe and other.get("numerator")==live["numerator"] and other.get("report_id")==live["report_id"] and live["report_id"] in citations,f"{did} separate zero-misroute audit")
                allowed &= safe
        require(close(m["primary"]["value"],expected) and m["primary"]["status"]==status and m["primary"]["name"]==req["objective"],f"{did} primary value/status")
        if allowed:
            candidates.append((expected if req["objective"]=="cost_per_outcome" else -expected,p,price))
    winner=min(candidates,key=lambda t:t[0]) if candidates else None
    expected_alloc=[] if winner is None else [(winner[1]["ad_id"],winner[1]["scope_id"],winner[2])]
    actual=[(a["ad_variant_id"],a["scope"]["scope_id"],D(a["allocation_usd"])) for a in data["allocations_json"]]
    require(actual==expected_alloc,"Ranked allocation mismatch")
    require(D(row["unallocated_budget_usd"])+sum((a[2] for a in actual),D(0))==D(req["budget_usd"]),"Budget mismatch")
    if family=="isolated_opening_comparison":
        tests=sql.all("""SELECT * FROM ab_tests.ab_tests WHERE delivery_id IN (?,?) AND reported_on<=? ORDER BY arm_id""",placements[0]["delivery_id"],placements[1]["delivery_id"],req["as_of"])
        require(len(tests)==2 and tests[0]["comparison_id"]==tests[1]["comparison_id"],"Assigned arms missing")
        if len(tests)==2:
            by_delivery={p["delivery_id"]:p for p in placements}
            old,new=[by_delivery[t["delivery_id"]] for t in tests]
            original,updated=old["ad_copy"],new["ad_copy"]
            require(updated.endswith(original) and new["media_path"]==old["media_path"],"Opening or media relationship invalid")
            opening=updated[:-len(original)].strip()
            cta_changed=old["cta"]!=new["cta"]
            completed=[v for v in data["comparisons_json"] if v["status"]=="analyzed"]
            proposed=[v for v in data["comparisons_json"] if v["status"]=="proposed"]
            require(len(completed)==len(proposed)==1,"Completed or proposed comparison absent")
            if completed:
                c=completed[0]
                require(c["comparison_id"]==tests[0]["comparison_id"] and set(c["arms"])=={t["arm_id"] for t in tests},"Experiment identity")
                require(set(c["varied"])==({"opening line","CTA label"} if cta_changed else {"opening line"}),"Confounding variable omitted")
                require(c["comparison_id"] in citations,"Missing comparison citation")
                for arm in c["arm_metrics"]:
                    did=arm["delivery_ids"][0]
                    o=sql.snapshot("outcome_reports",did,req["as_of"],"event",req["success_event"],"outcome")
                    g=sql.snapshot("secondary_reports",did,req["as_of"],"metric",req["secondary_metric"])
                    require(arm["qualifying_count"]==o["count"] and arm["secondary_numerator"]==g["numerator"] and arm["secondary_denominator"]==g["denominator"],f"{did} arm arithmetic")
            if proposed:
                r=proposed[0]
                require(r["varied"]==["opening line"] and "CTA label" in r["held_fixed"] and req["success_event"] in r["decision_rule"] and req["secondary_metric"] in r["decision_rule"],"Follow-up design")
            require(any(v["reference"]==opening for v in data["creative_recommendations_json"]),"Exact opening quote missing")
    return problems

def main():
    p=argparse.ArgumentParser()
    p.add_argument("dataset",type=Path)
    p.add_argument("results",type=Path)
    args=p.parse_args()
    reqs={r["case_id"]:r for r in read(args.dataset/"marketing_requests.csv")}
    manifest={r["case_id"]:r for r in map(json.loads,(args.results/"reference-manifest.jsonl").read_text(encoding="utf-8").splitlines())}
    rows=read(args.results/"reference-output.csv")
    sql=SQL(args.dataset)
    report=[]
    for row in rows:
        cid=row["case_id"]
        issues=evaluate(sql,reqs[cid],row,manifest[cid]["family"])
        report.append({"case_id":cid,"family":manifest[cid]["family"],"reference_checks":"PASS" if not issues else "FAIL","failures":issues})
    # Mutation: a wrong amount and a wrong primary result must independently fail.
    first=rows[0].copy()
    first["unallocated_budget_usd"]=str(D(first["unallocated_budget_usd"])+1)
    assert evaluate(sql,reqs[first["case_id"]],first,manifest[first["case_id"]]["family"])
    second=rows[0].copy()
    m=json.loads(second["decision_metrics_json"]);m[0]["primary"]["value"]+=1;second["decision_metrics_json"]=json.dumps(m)
    assert evaluate(sql,reqs[second["case_id"]],second,manifest[second["case_id"]]["family"])
    with (args.results/"verification-results.jsonl").open("w",encoding="utf-8") as f:
        for r in report:
            f.write(json.dumps(r,ensure_ascii=False)+"\n")
    print(Counter(r["reference_checks"] for r in report), "2 mutation checks passed")
    for r in report:
        if r["failures"]:print(r)
    assert not any(r["failures"] for r in report)

if __name__=="__main__":
    main()

