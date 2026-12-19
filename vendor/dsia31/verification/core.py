"""Domain-independent fingerprinting, comparison and isolated integration primitives."""
import hashlib
import json
from collections import Counter
from decimal import Decimal
from pathlib import Path

VERSION="2.0.0"
def canonical(value):
    return json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False)
def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()
def file_hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def fingerprint_tree(root):
    return {p.relative_to(root).as_posix():file_hash(p) for p in sorted(root.rglob("*")) if p.is_file()}
def number(value):
    return Decimal(str(value)).normalize().to_eng_string()

def normalized_row(row):
    def normalize(value):
        if isinstance(value,bool) or value is None:return value
        if isinstance(value,(int,float,Decimal)):return {"$number":number(value)}
        if isinstance(value,list):return [normalize(v) for v in value]
        if isinstance(value,dict):return {k:normalize(v) for k,v in value.items()}
        return value
    return {key:normalize(json.loads(value,parse_float=Decimal,parse_int=Decimal)) if key.endswith("_json") else
            {"$number":number(value)} if key=="unallocated_budget_usd" else value
            for key,value in row.items()}

def compare_rows(before,after):
    old,new=normalized_row(before),normalized_row(after)
    raw=[k for k in before if before[k]!=after[k]]
    changed=[k for k in old if old[k]!=new[k]]
    return {"raw_changed_fields":raw,"semantic_changed_fields":changed,
            "format_only":bool(raw and not changed),"exact":not raw,
            "equivalent_by_canonicalization":not changed,
            "before_hash":digest(old),"after_hash":digest(new)}

def cache_receipt(request,row,dataset_hash,solver_hash,evaluator_hash,provenance,verification,strategy="production-checkpoint"):
    return {"case_id":request.get("case_id"),"input_hash":digest(request),"evidence_hash":dataset_hash,
            "strategy_version":strategy,"solver_hash":solver_hash,"evaluator_hash":evaluator_hash,
            "output_hash":digest(normalized_row(row)), "verified_fields":list(row) if verification.get("verdict")=="PASS" else [],
            "verification_scope":"whole serialized row and recorded semantic checklist" if verification.get("verdict")=="PASS" else "unresolved",
            "conclusions":verification,"provenance":provenance}

def cache_valid(receipt,request,row,dataset_hash,solver_hash,evaluator_hash,strategy=None):
    return all((receipt["input_hash"]==digest(request),receipt["evidence_hash"]==dataset_hash,
                receipt["solver_hash"]==solver_hash,receipt["evaluator_hash"]==evaluator_hash,
                receipt["output_hash"]==digest(normalized_row(row)),strategy is None or receipt["strategy_version"]==strategy))

class Integration:
    """Run a strategy against a frozen baseline; only commit independently qualified rows."""
    def __init__(self,rows,verdicts):
        self.rows=rows.copy();self.verdicts=verdicts.copy();self.events=[]
    def apply(self,strategy,proposals,verify,semantic,impact):
        original_rows=self.rows.copy(); original_verdicts=self.verdicts.copy()
        approved={};blocked={}
        for cid,row in proposals.items():
            if cid not in impact:
                blocked[cid]=["outside declared impact"]
                continue
            if self.verdicts[cid]=="PASS":
                blocked[cid]=["preserve established whole-case PASS; no need to replace a verified solution"]
                continue
            problems=verify(cid,row)
            if problems:
                blocked[cid]=problems
                continue
            semantic_problems=semantic(cid,row)
            if semantic_problems:
                blocked[cid]=semantic_problems
                continue
            approved[cid]=row
        self.rows.update(approved)
        self.verdicts.update({cid:"PASS" for cid in approved})
        affected={cid for cid in self.rows if self.rows[cid]!=original_rows[cid]}
        if not affected<=set(impact) or any(original_verdicts[cid]=="PASS" and self.verdicts[cid]!="PASS" for cid in original_verdicts):
            self.rows,self.verdicts=original_rows,original_verdicts
            raise RuntimeError("regression gate rejected transaction")
        event={"strategy":strategy,"proposed":len(proposals),"affected_cases":sorted(affected),"approved":sorted(approved),"blocked":blocked,
               "before":dict(Counter(original_verdicts.values())),"after":dict(Counter(self.verdicts.values())),
               "regression_gate":"PASS"}
        self.events.append(event)
        return event
