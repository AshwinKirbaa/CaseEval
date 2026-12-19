"""Source-only integration of the preserved DSIA 3.1 marketing engine."""
import csv,json,sys
from pathlib import Path
from decimal import Decimal
from .datasets import fingerprint,sha_file

VENDOR=Path(__file__).resolve().parents[2]/"vendor"/"dsia31"

def registry():
    return json.loads((VENDOR/"STRATEGY_REGISTRY.json").read_text(encoding="utf-8-sig"))
def version():
    paths=[p for folder in ("generator","verification") for p in (VENDOR/folder).rglob("*") if p.is_file() and p.suffix!=".pyc" and "__pycache__" not in p.parts]
    return fingerprint({p.relative_to(VENDOR).as_posix():sha_file(p) for p in sorted(paths)})

def load_requests(root):
    with (Path(root)/"marketing_requests.csv").open(encoding="utf-8-sig",newline="") as stream:
        return list(csv.DictReader(stream))

class Marketing:
    def __init__(self,root):
        sys.path[:0]=[str(VENDOR/"generator"),str(VENDOR/"verification")]
        from standalone import Engine
        from qualify import Checker
        self.engine=Engine(Path(root))
        # Only source observations are supplied. The legacy equality check receives
        # a null prior hypothesis and invokes its separate semantic cue check.
        self.checker=Checker(Path(root),VENDOR/"verification"/"source_inputs")
    def close(self):
        self.engine.archive.db.close()
        self.checker.sql.db.close()
    def analyze(self,request):
        from dsia import analyze
        from qualitative import obligations
        case=analyze(self.engine.archive,request)
        from routine_strategy import family as routine_family
        candidates=[name for name,_ in self.engine.candidates(case)]
        routine=routine_family(request)
        if routine!="production_source_only" and routine not in candidates:candidates.append(routine)
        return {"id":request["case_id"],"requirement":request["question"],"obligations":sorted(obligations(request["question"])),"strategy_candidates":candidates,"evidence":[{"source":p["delivery"]["delivery_id"],"detail":p["reference"]} for p in case["evidence"]],"intermediates":case["reference_results"]}
    def execute(self,request,candidate=None,scope="whole_request"):
        row,manifest=self.engine.generate(request)
        if candidate is not None:row=candidate
        family=manifest["strategy"]
        issues=[]
        try:
            allocations=json.loads(row["allocations_json"])
            balance=Decimal(row["unallocated_budget_usd"])
            if row["case_id"]!=request["case_id"] or balance<0 or any(Decimal(str(x["allocation_usd"]))<=0 for x in allocations) or sum(Decimal(str(x["allocation_usd"])) for x in allocations)+balance!=Decimal(request["budget_usd"]):issues.append("Invalid case identity or budget conservation.")
            for k in ("decision_metrics_json","creative_recommendations_json","comparisons_json","evidence_refs_json"):
                if not isinstance(json.loads(row[k]),list):issues.append("Invalid JSON list: "+k)
            numeric=self.checker.verify(request,row,family)
        except Exception as exc:numeric=[f"Reference check unavailable: {type(exc).__name__}: {exc}"]
        reference_status="FAIL" if issues else "REVIEW" if numeric else "PASS"
        blockers=list(manifest.get("unresolved",[]))
        if family in {"audit_rate","unresolved_audit_population"}:blockers.append("Independent audit population membership is unavailable from aggregate reports.")
        if scope=="whole_request":blockers.append("Whole-request semantic review requires a fresh verified audit; historical PASS receipts are excluded.")
        if candidate is not None and scope=="whole_request":blockers.append("Imported recommendation requires independent semantic review.")
        status="FAIL" if issues else "REVIEW" if numeric or blockers or scope=="whole_request" else "PASS"
        return {"id":request["case_id"],"requirement":request["question"],"strategy":family,"status":status,"reference_status":reference_status,"verification_scope":scope,"issues":issues+numeric+blockers,"output":row,"reference":{"assertions":numeric,"intermediates":manifest["derived_intermediates"]},"evidence":json.loads(row.get("evidence_refs_json","[]")) if not issues else [],"source_records":manifest["source_records"],"obligations":manifest["obligations"]}

