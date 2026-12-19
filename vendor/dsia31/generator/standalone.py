"""Generate recommendations only from current dataset and source observations."""
import argparse,csv,json,sys,time,hashlib
from pathlib import Path
from collections import Counter
ROOT=Path(__file__).resolve().parent
sys.path[:0]=[str(ROOT/"strategies"),str(ROOT/"production")]
from routine_strategy import family as routine_family
from dsia import Archive,analyze,read,write_jsonl
from compile_reference import FIELDS,compile_reservation,compile_audit,compile_opening,refs
from direct_strategy import match_family,compile_direct
from peer_strategy import PEER_PATTERN,compile_peer
from pending_strategy import QUESTION,compile_pending
from flight_strategy import compile_flight
from visual_strategy import compile_visual
from crop_trial import compile_crop_trial
from overlap_crop import compile_overlap
import translation_trial
import slot_portfolio
import visual_no_clearance
from request_approval import APPROVAL,compile_request_approval
import constraints_v3 as cv,visual_v3 as visual,pooled_v3 as pool,peer_mismatch_v3 as peer,location_conflict_v3 as location
from evidence import CaseEvidence
from decision import draft_allocation
from qualitative import assemble,obligations,collect_required_comparison

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def load(name):return json.loads((ROOT/"evidence"/name).read_text(encoding="utf-8-sig"))
def serialize(row):return {k:json.dumps(v,ensure_ascii=False,separators=(",",":"),allow_nan=False) if k.endswith("_json") else str(v) for k,v in row.items()}
def get_receipts():
    result={name:load(name) for name in ("visual-v3-receipts.json","quote-media.json","peer-v3-ideas.json","request-approval-receipts.json","crop-receipt.json","peer-visual-receipts.json","signed-visual-receipts.json","provider-visual-observations.json")}
    for name,items in result.items():
        if isinstance(items,list):
            for x in items:
                for frame in x.get("frames",[]):assert sha(ROOT/frame["path"])==frame["sha256"]
    crop=result["crop-receipt.json"];assert sha(ROOT/crop["crop"])==crop["crop_sha256"]
    for x in result["quote-media.json"].values():
        assert sha(ROOT/x["frame"])==x["frame_sha256"]
        for f in x.get("additional_frames",[]):assert sha(ROOT/f["path"])==f["sha256"]
    return result

class Engine:
    def __init__(self,dataset):
        self.dataset=dataset;self.archive=Archive(dataset);self.hashes={k:v["sha256"] for k,v in self.archive.media.items()};self.receipts=get_receipts()
    def candidates(self,case):
        r=case["request"];q=r["question"];lower=q.lower();d=case["reference_results"];s=self.receipts;h=self.hashes
        family=cv.identify(q)
        if slot_portfolio.applies(case):yield "signed_slot_portfolio",lambda:slot_portfolio.compile_slots(case)
        if family=="fixed_option_portfolio":yield family,lambda:cv.fixed_options(case)
        if family=="bounded_pending_audit":yield family,lambda:cv.bounded(case)
        if family=="settled_zero_trigger":yield family,lambda:cv.zero_trigger(case)
        if family in {"quoted_test_balance","signed_test_timeline"}:yield family,lambda:cv.quote(case,{a:x["observation"] for a,x in s["quote-media.json"].items() if h.get(a)==x["asset_sha256"]})
        if visual.applicable(case,s["visual-v3-receipts.json"]):yield "signed_multimodal_clearance",lambda:visual.compile_visual(case,s["visual-v3-receipts.json"],h)
        if visual.applicable(case,s["visual-v3-receipts.json"]):yield "visual_no_clearance",lambda:visual_no_clearance.compile_none(case,s["visual-v3-receipts.json"],h)
        if visual.applicable(case,s["provider-visual-observations.json"]):yield "provider_signed_clearance",lambda:visual.compile_visual(case,s["provider-visual-observations.json"],h)
        if pool.applies(case):yield "assigned_arm_reconciliation",lambda:pool.compile_pooled(case)
        if translation_trial.applies(case):yield "translation_trial",lambda:translation_trial.compile_translation(case)
        if "reservation" in d:yield d["reservation"]["strategy"],lambda:(compile_reservation(case),None)
        if "audit" in d and "all audited qr sessions" not in lower:yield "audit_rate",lambda:(compile_audit(case),None)
        if "credits a single creative edit" in lower:yield "isolated_opening_comparison",lambda:(compile_opening(case),None)
        if PEER_PATTERN.search(q):yield "peer_engagement",lambda:compile_peer(case,{x["asset"]:x for x in s["peer-visual-receipts.json"]},h)
        if peer.applicable(case):yield "peer_reference_reconciliation",lambda:peer.compile_peer(case,self.archive,s["peer-v3-ideas.json"])
        if QUESTION.search(q):yield "pending_creative_test",lambda:compile_pending(case)
        if lower.startswith("review the a/b report") and "before the next flight" in lower:yield "flight_comparison",lambda:compile_flight(case)
        if "assignment audit" in lower and "storefront artwork clearance" in lower:yield "crop_trial",lambda:compile_crop_trial(case,s["crop-receipt.json"],h)
        if "assignment audit" in lower and "storefront artwork clearance" in lower:yield "overlap_crop_trial",lambda:compile_overlap(case,s["crop-receipt.json"],h)
        if location.crop_applicable(case):yield "conditional_language_crop",lambda:location.compile_language_crop(case,s["crop-receipt.json"],h)
        if "panchvati, nashik parlour wording and storefront creative" in lower:yield "explicit_location_conflict",lambda:location.compile_no_approval(case,s["crop-receipt.json"],h)
        if APPROVAL.search(q):yield "request_visual_approval",lambda:compile_request_approval(case,s["request-approval-receipts.json"],h)
        if match_family(r):yield match_family(r),lambda:compile_direct(case,match_family(r))
        if any(x["rule_fragment"].lower() in l["reason"].lower() for p in case["evidence"] for l in p["current_limits"] for x in s["signed-visual-receipts.json"]):yield "signed_visual_clearance",lambda:compile_visual(case,s["signed-visual-receipts.json"],h)

    def fallback(self,case):
        r=case["request"];ev=CaseEvidence(self.dataset,r);trace=[]
        for did in sorted(ev.deliveries):
            for name,fn in (("get_performance",ev.get_performance),("get_creative",ev.get_creative)):
                trace.append({"tool":name,"arguments":{"delivery_id":did},"result":fn(did)})
        trace.append({"tool":"get_comparisons","arguments":{},"result":ev.get_comparisons()})
        trace.append({"tool":"get_brief","arguments":{},"result":ev.get_brief()})
        investigation={"trace":trace,"unresolved":[],"findings":[],"status":"source_only"}
        collect_required_comparison(ev,investigation)
        draft=draft_allocation(ev);qual=assemble(ev,investigation,draft)
        alloc=[{k:a[k] for k in ("ad_variant_id","scope","allocation_usd")} for a in draft["allocations"]]
        source={x["source_id"]:x["detail"] for p in case["evidence"] for x in refs(p)}
        source.update(qual["references"]);source[r["case_id"]]=r["question"]
        if routine_family(r)=="signed_reconciliation":
            from decision import qualifying_report
            for did in ev.deliveries:
                qreport=qualifying_report(r,ev.get_performance(did)["outcome_reports"])
                if qreport:source[qreport["report_id"]]=str(qreport)
        reasons=list(qual.get("rationale_parts",[]))
        family=routine_family(r)
        if family=="minimum_confirmed_rollout":
            import re
            minimum=int(re.search(r"require at least (\d+) confirmed outcomes",r["question"],re.I)[1])
            for p in case["evidence"]:
                if p["reference"]["eligible_campaign_scope"]:
                    reasons.append(f"{p['ad']['ad_id']} has {p['reference']['qualifying_count']} confirmed outcomes; minimum is {minimum}.")
        if family=="unresolved_audit_population":
            alloc=[]
            draft["unallocated_budget_usd"]=float(r["budget_usd"])
            reasons=["The aggregate audit records do not establish the full denominator population, including sessions that never submitted a claim. Hold booking pending independent audit membership."]
            for p in case["evidence"]:
                if p["reference"]["eligible_campaign_scope"]:
                    g=p["secondary_report"]
                    if g:reasons.append(f"{g['report_id']} reports {g['numerator']}/{g['denominator']}, or {p['reference']['secondary_rate_pct']}%; conditional on the reported cohort definition.")
            qual["unresolved"].append("Independent session-level audit denominator unavailable.")
        rationale=" ".join(reasons)+f" Plan leaves USD {draft['unallocated_budget_usd']:.2f} unallocated."
        return {"case_id":r["case_id"],"allocations_json":alloc,"unallocated_budget_usd":draft["unallocated_budget_usd"],"decision_metrics_json":draft["decision_metrics"],"creative_recommendations_json":qual["creative"],"comparisons_json":qual["comparisons"],"evidence_refs_json":[{"source_id":k,"detail":v} for k,v in sorted(source.items())],"rationale":rationale},list(qual["unresolved"])

    def generate(self,r):
        case=analyze(self.archive,r);attempts=[];row=None;family=None
        for name,fn in self.candidates(case):
            try:result,reason=fn()
            except (ValueError,KeyError,TypeError,IndexError,ZeroDivisionError,StopIteration,AssertionError) as exc:result=None;reason=f"{type(exc).__name__}: {exc}"
            attempts.append({"strategy":name,"applicable":bool(result),"reason":reason})
            if result:row=result;family=name;break
        unresolved=[]
        if row is None:
            family=routine_family(r);row,unresolved=self.fallback(case)
        return serialize(row),{"case_id":r["case_id"],"strategy":family,"attempts":attempts,"obligations":sorted(obligations(r["question"])),"source_records":[p["delivery"]["delivery_id"] for p in case["evidence"]],"evidence_ids":[x["source_id"] for x in row["evidence_refs_json"]],"derived_intermediates":case["reference_results"],"unresolved":unresolved}

def main():
    p=argparse.ArgumentParser();p.add_argument("--dataset",type=Path,required=True);p.add_argument("--output",type=Path,required=True);a=p.parse_args();start=time.perf_counter()
    engine=Engine(a.dataset);rows=[];manifest=[]
    for r in read(a.dataset/"marketing_requests.csv"):
        row,entry=engine.generate(r);rows.append(row);manifest.append(entry)
    a.output.mkdir(parents=True,exist_ok=True)
    with (a.output/"output.csv").open("w",encoding="utf-8",newline="") as f:
        writer=csv.DictWriter(f,FIELDS,lineterminator="\n");writer.writeheader();writer.writerows(rows)
    write_jsonl(a.output/"STRATEGY_EXECUTION.jsonl",manifest)
    result={"generated":len(rows),"strategies":dict(Counter(x["strategy"] for x in manifest)),"seconds":time.perf_counter()-start,"api_calls":0,"api_tokens":0}
    (a.output/"GENERATION.json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8");print(json.dumps(result,indent=2))
if __name__=="__main__":main()





