"""Marketing domain adapter for verified peer engagement analysis."""
import re
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from dsia import F
from creative_rules import peer_edit
from compile_reference import base, finish, refs, metric, simple_scope

DIMENSIONS = ("country","region","audience","platform","channel","device","os","language","age_band")
PEER_PATTERN = re.compile(r"^Can we use (.+?) to set an engagement target for the next creative test\?.*?Use (delivery_\d+) as the reference extract for this review\. Suggest one idea from the peer creative and cite the detail that inspired it\.", re.I|re.S)

def compile_peer(case, visual_receipts, asset_hashes):
    req = case["request"]; match = PEER_PATTERN.search(req["question"])
    if not match:
        return None, "request is outside the peer engagement family"
    name, did = match.groups()
    ref = next((p for p in case["evidence"] if p["delivery"]["delivery_id"]==did),None)
    if not ref or ref["ad"]["ad_source"]!="peer" or ref["ad"]["brand"].casefold()!=name.casefold():
        return None, f"{did} does not resolve to the named peer brand {name}"
    path=ref["ad"]["media_path"]
    receipt=visual_receipts.get(path)
    if not receipt or asset_hashes.get(path)!=receipt["sha256"]:
        return None, f"verified visual receipt missing for {path}"
    eligible=[p for p in case["evidence"] if p["reference"]["eligible_campaign_scope"]]
    if not simple_scope(eligible) or len(eligible)!=2 or req["objective"] not in {"cost_per_outcome","max_confirmed_outcomes"}:
        return None,"needs general inventory or objective strategy"
    anchors=[p for p in eligible if any(r["event"]=="outbound_click" for r in p["all_event_snapshots"])]
    peer_events=[r for r in ref["all_event_snapshots"] if r["event"] in {"outbound_click","engagement_interaction"}]
    if len(anchors)!=1 or len(peer_events)!=1:
        return None,"unique client and peer engagement snapshots required"
    anchor=anchors[0]
    client_click=next(r for r in anchor["all_event_snapshots"] if r["event"]=="outbound_click")
    peer_click=peer_events[0]
    if client_click["count"] is None or peer_click["count"] is None or not anchor["delivery"]["impressions"] or not ref["delivery"]["impressions"]:
        return None,"engagement snapshot lacks settled numerator/denominator"
    c_rate=F(client_click["count"])*100/anchor["delivery"]["impressions"]
    p_rate=F(peer_click["count"])*100/ref["delivery"]["impressions"]
    dims={k: [anchor["scope"][k],ref["scope"][k]] for k in DIMENSIONS}
    mismatches={k:v for k,v in dims.items() if v[0]!=v[1]}
    same_metric=client_click["event"]==peer_click["event"] and client_click["measurement_definition"]==peer_click["measurement_definition"]
    comparable=same_metric and not mismatches
    evidence=[*refs(ref),*refs(anchor),{"source_id":client_click["report_id"],"detail":str(client_click)},
              {"source_id":peer_click["report_id"],"detail":str(peer_click)},
              {"source_id":ref["ad"]["ad_id"],"detail":f"Peer creative {path}; inspected still with SHA-256 {receipt['sha256']}. {receipt['observation']}"}]
    numeric={"reference_delivery":did,"local_delivery":anchor["delivery"]["delivery_id"],
             "client_event":client_click["event"],"peer_event":peer_click["event"],
             "client_numerator":client_click["count"],"client_impressions":anchor["delivery"]["impressions"],
             "peer_numerator":peer_click["count"],"peer_impressions":ref["delivery"]["impressions"],
             "client_rate_pct":float(c_rate),"peer_rate_pct":float(p_rate),
             "client_definition":client_click["measurement_definition"],"peer_definition":peer_click["measurement_definition"],
             "source_scope_differences":mismatches,"comparable_for_engagement":comparable,
             "client_report_id":client_click["report_id"],"peer_report_id":peer_click["report_id"]}
    row=base(case); metrics=[]; candidates=[]; reasons=[]
    for p in eligible:
        n=p["reference"]["qualifying_count"]; cp=p["reference"]["cost_per_outcome_usd"]
        primary=cp if req["objective"]=="cost_per_outcome" else n
        if primary is None: return None,"missing current outcome"
        m=metric(p,req,primary,"confirmed")
        if p is anchor:m["engagement_benchmark"]=numeric
        metrics.append(m); evidence.extend(refs(p))
        if p["reference"]["secondary_meets_limit"] is True and n and p["reference"]["cost_per_outcome_usd"] is not None:
            score=F(cp) if req["objective"]=="cost_per_outcome" else -F(n)/F(p["delivery"]["spend_usd"])
            candidates.append((score,p))
        reasons.append(f"{p['ad']['ad_id']} / {p['delivery']['delivery_id']} observed {n} qualifying outcomes on ${p['delivery']['spend_usd']:.2f}; cost per outcome ${cp:.4f}; protected rate {p['reference']['secondary_rate_pct']}%, meets={p['reference']['secondary_meets_limit']}.")
    allocations=[]; winner=None
    if candidates:
        winner=min(candidates,key=lambda x:x[0])[1]
        cap=min(F(req["budget_usd"]),F(winner["scope"]["max_spend_usd"]))
        allocations=[{"ad_variant_id":winner["ad"]["ad_id"],"scope":{"scope_id":winner["scope"]["scope_id"]},"allocation_usd":float(cap)}]
    other_outcomes=[r for r in ref["all_event_snapshots"] if r["stage"]=="outcome"]
    evidence.extend({"source_id":r["report_id"],"detail":str(r)} for r in other_outcomes)
    reasons.append(f"Named reference {did} is {name}, peer catalog source. Client {client_click['report_id']}: {client_click['count']}/{anchor['delivery']['impressions']} = {float(c_rate):.4f}% ({client_click['measurement_definition']}). Peer {peer_click['report_id']}: {peer_click['count']}/{ref['delivery']['impressions']} = {float(p_rate):.4f}% ({peer_click['measurement_definition']}).")
    reasons.append("Matched dimensions: "+", ".join(k for k,v in dims.items() if v[0]==v[1])+".")
    if mismatches: reasons.append("Different scope dimensions: "+str(mismatches)+".")
    if comparable:
        reasons.append(f"Use {float(p_rate):.4f}% as a directional outbound-click target for a controlled creative test; same metric definition, window and delivery dimensions. It is not an outcome forecast.")
    else:
        reasons.append("The metric definition, reporting window or scope differs; do not use the peer rate as a comparable engagement target. Use the client outbound-click rate as the test baseline.")
    reasons.append("Peer qualifying results use their own measurement definitions and brand; they cannot establish client outcome economics. Client spending uses campaign-only qualifying reports and secondary limits.")
    reasons.append("Peer outcome evidence: "+("; ".join(f"{r['report_id']} {r['event']} count {r['count']}, {r['measurement_definition']}" for r in other_outcomes) or "No cutoff-visible outcome report")+".")
    for p in case["evidence"]:
        if p["ad"]["ad_source"]=="campaign" and not p["scope"]["eligible"]:
            evidence.extend(refs(p)); reasons.append(f"Exclude {p['scope']['scope_id']} ({p['scope']['region']}) because the scope is ineligible.")
    if winner:
        receipt=dict(receipt, test_hypothesis=peer_edit(receipt["observation"],winner["ad"]["ad_copy"]))
        row["creative_recommendations_json"]=[{"ad_variant_id":winner["ad"]["ad_id"],"element":"peer-inspired visual presentation",
            "reference":receipt["observation"],"proposed_change":receipt["test_hypothesis"],"source_id":ref["ad"]["ad_id"],
            "reason":"A creative hypothesis from the inspected peer still; establish results with controlled client evidence."}]
        row["comparisons_json"]=[{"status":"proposed","comparison_id":None,"arms":["existing client presentation","peer-inspired client presentation"],
            "varied":["visual presentation"],"held_fixed":["audience","placement","offer","CTA","spend per arm","measurement definitions"],
            "decision_rule":f"After both arms settle, assess outbound-click rate relative to the {'directional peer target' if comparable else 'client baseline'}, and switch funding only if the client {req['objective']} improves and {req['secondary_metric']} {req['secondary_operator']} {req['secondary_limit_pct']}%."}]
        reasons.append(f"Fund {winner['ad']['ad_id']} using eligible client delivery performance; test idea: {receipt['test_hypothesis']}")
    return finish(row,req,allocations,metrics,evidence," ".join(reasons)), None


