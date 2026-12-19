"""Post-generation qualification against independent SQL, original checks and immutable comparison fixtures."""
import argparse,csv,json,sys,time,tempfile,zipfile
from pathlib import Path
from collections import Counter
ROOT=Path(__file__).resolve().parent.parent
sys.path[:0]=[str(ROOT/"generator/strategies"),str(ROOT/"generator/production"),str(ROOT/"verification")]
from core import compare_rows,digest,normalized_row,file_hash
from dsia import Archive
from verify_reference import SQL,evaluate
import verify_constraints_v3 as cv
import visual_v3_checks as visual,pooled_v3_checks as pool,peer_mismatch_v3_checks as peer,location_conflict_v3_checks as location
from peer_strategy_checks import verify_peer
from pending_strategy_checks import verify_pending
from flight_strategy_checks import verify_flight
from direct_strategy_checks import verify_direct
from request_approval_checks import verify_request_approval
from visual_strategy_checks import verify_visual
from crop_trial_checks import verify_crop_trial
import routine_checks as routine
import overlap_crop_checks
import creative_checks
import peer_semantic_checks
import translation_checks
import slot_checks
import visual_no_clearance_checks

CONSTRAINTS={"fixed_option_portfolio","bounded_pending_audit","settled_zero_trigger","quoted_test_balance","signed_test_timeline"}
ROUTINE={"minimum_confirmed_rollout","scope_breakdown","funnel_reconciliation","capacity_rollout","direct_objective","planning_objective","signed_reconciliation","reference_comparability"}
BASE_NUMERIC={"direct_budget","planning_attribution","signed_observed_contribution","finance_reservation","whole_outcome_block"}
MEDIA={"provider_signed_clearance","signed_multimodal_clearance","peer_reference_reconciliation","peer_engagement","request_visual_approval","signed_visual_clearance"}
def read(path):
    with path.open(encoding="utf-8-sig",newline="") as f:return {r["case_id"]:r for r in csv.DictReader(f)}
def jsonl(path):return [json.loads(l) for l in path.read_text(encoding="utf-8-sig").splitlines()]
def write_jsonl(path,rows):
    with path.open("w",encoding="utf-8",newline="\n") as f:
        for x in rows:f.write(json.dumps(x,ensure_ascii=False,separators=(",",":"))+"\n")
def alloc(row):return sorted((a["ad_variant_id"],a["scope"]["scope_id"],round(float(a["allocation_usd"]),2)) for a in json.loads(row["allocations_json"]))
def load(name):return json.loads((ROOT/"generator/evidence"/name).read_text(encoding="utf-8-sig"))
class Checker:
    def __init__(self,dataset,fixtures):
        self.sql=SQL(dataset)
        archive=Archive(dataset)
        try:self.hashes={k:v["sha256"] for k,v in archive.media.items()}
        finally:archive.db.close()
        self.vr=load("visual-v3-receipts.json");self.provider=load("provider-visual-observations.json");self.ideas=load("peer-v3-ideas.json");self.approval=load("request-approval-receipts.json");self.crop=load("crop-receipt.json");self.signed=load("signed-visual-receipts.json")
        self.peer_receipts={x["asset"]:x for x in json.loads((fixtures/"original-peer-receipts.json").read_text(encoding="utf-8-sig"))}
    def verify(self,r,row,f,hashes=None):
        h=self.hashes if hashes is None else hashes;s=self.sql
        if f in CONSTRAINTS:return cv.verify(s,r,row,f)
        if f=="signed_multimodal_clearance":return visual.verify_visual(s,r,row,self.vr,h)
        if f=="visual_no_clearance":return visual_no_clearance_checks.verify(s,r,row,self.vr,h)
        if f=="provider_signed_clearance":return visual.verify_visual(s,r,row,self.provider,h)
        if f=="assigned_arm_reconciliation":return pool.verify_pooled(s,r,row)
        if f=="peer_reference_reconciliation":return peer.verify_peer(s,r,row,self.ideas,h)
        if f=="request_visual_approval":return verify_request_approval(s,r,row,self.approval,h)
        if f in {"conditional_language_crop","explicit_location_conflict"}:return location.verify(s,r,row,self.crop,h,f)
        if f=="peer_engagement":
            old=verify_peer(s,r,row,self.peer_receipts,h)
            if old==["Verified peer idea"]:
                rec=json.loads(row["creative_recommendations_json"])[0]
                ad=s.first("SELECT * FROM ads.ads WHERE ad_id=?",rec["source_id"])
                fresh=peer_semantic_checks.check(s,r,row,self.peer_receipts.get(ad["media_path"]) if ad else None)
                return fresh
            return old
        if f=="pending_creative_test":return verify_pending(s,r,row)
        if f=="flight_comparison":return verify_flight(s,r,row)
        if f in {"direct_budget","planning_attribution","signed_observed_contribution"}:return verify_direct(s,r,row,f)
        if f=="signed_visual_clearance":return verify_visual(s,r,row,self.signed,h)
        if f=="crop_trial":return verify_crop_trial(s,r,row,self.crop,h)
        if f=="overlap_crop_trial":return overlap_crop_checks.verify(s,r,row,self.crop,h)
        if f=="translation_trial":return translation_checks.verify(s,r,row)
        if f=="signed_slot_portfolio":return slot_checks.verify(s,r,row)
        if f in {"finance_reservation","whole_outcome_block","audit_rate","isolated_opening_comparison"}:return evaluate(s,r,row,f)
        if f in ROUTINE:return routine.verify(s,r,row,f)
        return ["No whole-request independent strategy assertions for this family"]
def main():
    p=argparse.ArgumentParser();p.add_argument("--dataset",type=Path,required=True);p.add_argument("--run",type=Path,required=True);p.add_argument("--fixtures",type=Path,default=ROOT/"fixtures");a=p.parse_args();start=time.perf_counter()
    req=read(a.dataset/"marketing_requests.csv");base=read(a.fixtures/"output.csv");previous=read(a.fixtures/"local-verdicts.csv");final=read(a.run/"output.csv");manifest={x["case_id"]:x for x in jsonl(a.run/"STRATEGY_EXECUTION.jsonl")}
    assert list(req)==list(base)==list(previous)==list(final)==list(manifest)
    snapshot=json.loads((a.fixtures/"BASELINE_SNAPSHOT.json").read_text(encoding="utf-8"))
    assert all(file_hash(a.dataset/name)==sha for name,sha in snapshot["dataset_files"].items() if name not in {"output.csv","sample_output.csv","sample_marketing_requests.csv"})
    receipt={}
    for name in ("VERIFICATION_CACHE.jsonl","v2-new-cache.jsonl","NEW_VERIFICATION_CACHE.jsonl"):receipt.update({x["case_id"]:x for x in jsonl(a.fixtures/name)})
    checker=Checker(a.dataset,a.fixtures)
    oldrefs={r["case_id"]:r for r in jsonl(a.fixtures/"REFERENCE_RESULTS.jsonl")}
    with tempfile.TemporaryDirectory() as t:
        with zipfile.ZipFile(a.fixtures/"original-code.zip") as z:
            for n in z.namelist():
                if n.endswith(".py"):z.extract(n,t)
        sys.path.insert(0,t)
        from evaluation.batch_checks import verify_csv,check_metrics
        from qualitative import proposed_test_valid
        from evidence import CaseEvidence
        from decision import draft_allocation
        structural=verify_csv(a.run/"output.csv",req,final,proposed_test_valid)
        structural_cases={i.split(":")[0] for i in structural}
        results=[];diffs=[];negative=[];old_metric_exceptions=[];negative_failures=[]
        for cid,r in req.items():
            row=final[cid];m=manifest[cid];f=m["strategy"];prior=previous[cid]["local_verdict"];diff=compare_rows(base[cid],row)
            old_metrics=check_metrics(CaseEvidence(a.dataset,r),json.loads(row["decision_metrics_json"]))
            try:issues=checker.verify(r,row,f)
            except Exception as exc:issues=[f"Independent verifier error {type(exc).__name__}: {exc}"]
            if old_metrics:old_metric_exceptions.append({"case_id":cid,"strategy":f,"issues":old_metrics,"independent_check_pass":not issues})
            sem=[];data={k:json.loads(v) for k,v in row.items() if k.endswith("_json")}
            olddata={k:json.loads(v) for k,v in base[cid].items() if k.endswith("_json")}
            missing=[]
            if "creative" in m["obligations"] and olddata["creative_recommendations_json"] and not data["creative_recommendations_json"]:missing.append("explicit creative recommendation")
            if "completed" in m["obligations"] and any(x["status"]=="analyzed" for x in olddata["comparisons_json"]) and not any(x["status"]=="analyzed" for x in data["comparisons_json"]):missing.append("explicit completed comparison")
            if "proposed" in m["obligations"] and any(x["status"]=="proposed" for x in olddata["comparisons_json"]) and not any(x["status"]=="proposed" for x in data["comparisons_json"]):missing.append("explicit proposed comparison")
            if "all audited qr sessions" in r["question"].lower():sem.append("Independent audit definition and non-submitter session population unavailable")
            elif f=="audit_rate":sem.append("Aggregate audit denominator methodology has no independent source definition")
            elif prior=="PASS" and diff["equivalent_by_canonicalization"] and cid in receipt and receipt[cid]["input_hash"]==digest(r) and receipt[cid]["output_hash"]==digest(normalized_row(row)):
                sem=[]
            elif f in {"signed_multimodal_clearance","provider_signed_clearance","request_visual_approval","signed_visual_clearance"}:
                sem.extend(creative_checks.check(r,data,row,prior=="PASS" and alloc(row)==alloc(base[cid]),f))
            elif f=="peer_engagement":
                if prior!="PASS" or alloc(row)!=alloc(base[cid]):sem.append("Peer campaign booking differs from previously verified booking")
            elif f=="peer_reference_reconciliation":
                rec=data["creative_recommendations_json"][0]
                ad=checker.sql.first("SELECT * FROM ads.ads WHERE ad_id=?",rec["source_id"])
                sem.extend(peer_semantic_checks.check(checker.sql,r,row,checker.ideas.get(ad["media_path"]) if ad else None))
                if prior!="PASS" or alloc(row)!=alloc(base[cid]):sem.append("Peer campaign booking differs from previously verified booking")
                if "brief for one new still-image ad" in r["question"].lower():
                    winning=next(iter(data["allocations_json"]),None)
                    campaign=checker.sql.first("SELECT * FROM ads.ads WHERE ad_id=?",winning["ad_variant_id"]) if winning else None
                    idea=rec["proposed_change"]
                    if not campaign or "Headline:" not in idea or "Body: "+campaign["ad_copy"] not in idea or "CTA: "+campaign["cta"] not in idea or "cargo area" not in idea:sem.append("Full still-image brief does not contain source-supported image, headline, body and CTA")
            elif f in MEDIA and (data["creative_recommendations_json"]!=olddata["creative_recommendations_json"] or data["comparisons_json"]!=olddata["comparisons_json"]):
                sem.append("Changed semantic creative or proposed comparison needs independent case-specific review")
            elif f in BASE_NUMERIC|ROUTINE:
                if prior!="PASS" or alloc(row)!=alloc(base[cid]):sem.append("Decision differs from semantically verified baseline or prior obligation unresolved")
                if missing:sem.extend(missing)
                if f=="funnel_reconciliation" and not any(x["source_id"].startswith("outcome-report") for x in data["evidence_refs_json"]):sem.append("Reconciled intermediate evidence not cited")
                if f in ROUTINE and m["unresolved"]:sem.extend(m["unresolved"])
                if f in ROUTINE and any(x in m["obligations"] for x in ("creative","completed","proposed","feasibility")):sem.append("Additional qualitative obligation not independently reviewed")
            elif cid in oldrefs and oldrefs[cid]["family"]==f and f not in {"flight_comparison","settled_zero_trigger","quoted_test_balance","signed_test_timeline","bounded_pending_audit","assigned_arm_reconciliation"}:
                if any(k in diff["semantic_changed_fields"] for k in ("creative_recommendations_json","comparisons_json")):sem.append("Changed qualitative strategy output requires fresh semantic verification")
            elif f in {"pending_creative_test","isolated_opening_comparison","overlap_crop_trial","translation_trial","signed_slot_portfolio","visual_no_clearance"}:
                if prior!="PASS" or alloc(row)!=alloc(base[cid]):sem.append("Changed booking or unresolved prior case requires fresh semantic review")
            elif f in {"flight_comparison","settled_zero_trigger","quoted_test_balance","signed_test_timeline","bounded_pending_audit","assigned_arm_reconciliation"}:
                if prior!="PASS" or alloc(row)!=alloc(base[cid]):sem.append("Changed booking or unresolved prior case requires fresh semantic review")
                if f=="settled_zero_trigger" and data["comparisons_json"]:
                    c=data["comparisons_json"][0];rec=data["creative_recommendations_json"][0]
                    if len(c["varied"])!=1 or "qualifying action" not in rec["proposed_change"] or r["success_event"] not in c["decision_rule"] or r["secondary_metric"] not in c["decision_rule"]:sem.append("Settled-zero follow-up does not isolate actual qualifying action")
                elif f in {"quoted_test_balance","signed_test_timeline"}:
                    c=data["comparisons_json"][0]
                    if len(c["varied"])!=1 or not all(k in c["held_fixed"] for k in ["CTA","offer","audience","placement"]) or r["success_event"] not in c["decision_rule"] or r["secondary_metric"] not in c["decision_rule"]:sem.append("Quoted comparison lacks independent design coverage")
                elif f=="flight_comparison" and "opening line" not in str(data["creative_recommendations_json"]):sem.append("Actual opening delta not explained")
                elif f=="assigned_arm_reconciliation" and not data["comparisons_json"]:sem.append("Required assignment analysis missing")
            else:sem.append("Whole-case semantic contract unavailable for standalone candidate")
            exact=prior=="PASS" and diff["equivalent_by_canonicalization"] and cid in receipt and receipt[cid]["input_hash"]==digest(r) and receipt[cid]["output_hash"]==digest(normalized_row(row))
            if missing:sem.extend(missing)
            if cid in structural_cases:status="FAIL"
            elif not sem and (not issues or exact):status="PASS"
            else:status="REVIEW"
            if prior=="PASS" and status!="PASS" and missing:classification="Genuine missing obligation"
            elif prior=="PASS" and status!="PASS":classification="Verification invalidated"
            elif prior=="PASS" and status=="PASS":classification="Preserved PASS" if exact else "Independently requalified PASS"
            elif status=="PASS":classification="Genuine improvement"
            else:classification="Existing unresolved issue"
            results.append({"case_id":cid,"strategy":f,"baseline_verdict":prior,"local_verdict":status,"numeric_reference_issues":issues,"semantic_issues":list(dict.fromkeys(sem)),"original_metric_issues":old_metrics,"evidence_ids":len(m["evidence_ids"]),"classification":classification})
            diffs.append({"case_id":cid,"strategy":f,"baseline_verdict":prior,"local_verdict":status,"allocation_changed":alloc(row)!=alloc(base[cid]),"classification":classification,**diff})
            if not issues and f!="production_source_only":
                mutant=dict(row);mutant["unallocated_budget_usd"]=str(float(row["unallocated_budget_usd"])+1)
                try:bad=checker.verify(r,mutant,f)
                except Exception as exc:bad=[str(exc)]
                (negative if bad else negative_failures).append({"case_id":cid,"mutation":"altered budget","strategy":f})
                mutant=dict(row);changed_metrics=json.loads(row["decision_metrics_json"])
                primary=next((m["primary"] for m in changed_metrics if m["primary"]["value"] is not None),None)
                if primary:
                    primary["value"]+=1;mutant["decision_metrics_json"]=json.dumps(changed_metrics)
                    try:bad=checker.verify(r,mutant,f)
                    except Exception as exc:bad=[str(exc)]
                    (negative if bad else negative_failures).append({"case_id":cid,"mutation":"altered primary metric","strategy":f})
        # Original worked sample fixture is introduced after generation.
        sample=read(a.dataset/"sample_marketing_requests.csv");worked=read(a.dataset/"sample_output.csv")
        def norm(v):return sorted((x["ad_variant_id"],x["scope"]["scope_id"],float(x["allocation_usd"])) for x in v)
        workmatch=sum(norm(draft_allocation(CaseEvidence(a.dataset,r))["allocations"])==norm(json.loads(worked[c]["allocations_json"])) for c,r in sample.items())
    write_jsonl(a.run/"INDEPENDENT_VERIFICATION.jsonl",results);write_jsonl(a.run/"DIFFERENTIAL.jsonl",diffs)
    write_jsonl(a.run/"REGRESSION_DETAILS.jsonl",[x for x in results if x["local_verdict"]!="PASS"])
    write_jsonl(a.run/"OLD_METRIC_EXCEPTIONS.jsonl",old_metric_exceptions)
    write_jsonl(a.run/"NEGATIVE_CONTROL_RESULTS.jsonl",[dict(x,passed=True) for x in negative]+[dict(x,passed=False) for x in negative_failures])
    with (a.run/"local-verdicts.csv").open("w",encoding="utf-8",newline="") as file:
        w=csv.DictWriter(file,["case_id","strategy","baseline_verdict","local_verdict","classification"],extrasaction="ignore",lineterminator="\n");w.writeheader();w.writerows(results)
    result={"generated":len(final),"verdicts":dict(Counter(x["local_verdict"] for x in results)),"classification":dict(Counter(x["classification"] for x in results)),"numeric_reference_pass":sum(not x["numeric_reference_issues"] for x in results),"original_metric_pass":sum(not x["original_metric_issues"] for x in results),"allocation_changed":sum(x["allocation_changed"] for x in diffs),"structural_errors":structural,"worked_allocations":workmatch,"worked_total":len(worked),"negative_controls_pass":len(negative),"negative_controls_fail":negative_failures,"evidence_provenance_cases":sum(x["evidence_ids"]>0 for x in results),"execution_seconds":time.perf_counter()-start}
    (a.run/"QUALIFICATION.json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8");print(json.dumps(result,indent=2))
if __name__=="__main__":main()






