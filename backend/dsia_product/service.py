"""Project workflow, incremental execution and source-only handoff export."""
import csv,io,json,threading,time,zipfile
from pathlib import Path
from collections import Counter
from . import __version__,algorithm_discovery,datasets,discovery,multimodal_reasoner,rules,marketing
from .store import Store,encode,now
from .providers import Discovery

ROOT=Path(__file__).resolve().parents[2]
DEFAULT_SETTINGS={"provider_enabled":False,"automatic_discovery":False,"model":"","token_budget":0,"cost_budget_usd":0.0,"max_output_tokens":512,"input_price_per_million":0.0,"output_price_per_million":0.0,"marketing_scope":"whole_request"}
def project_fingerprint(project):
    return datasets.fingerprint([project["problem"],project["rules"],project["adapter"],project["settings"]["marketing_scope"]])

def validate_settings(settings):
    result={**DEFAULT_SETTINGS,**settings}
    if set(result)!=set(DEFAULT_SETTINGS):raise ValueError("Unsupported setting")
    for key in ("token_budget","max_output_tokens"):
        if type(result[key]) is not int or result[key]<0:raise ValueError(f"Invalid {key}")
    for key in ("cost_budget_usd","input_price_per_million","output_price_per_million"):
        if not isinstance(result[key],(float,int)) or not 0<=result[key]<1_000_000:raise ValueError(f"Invalid {key}")
    if not isinstance(result["automatic_discovery"],bool) or not isinstance(result["provider_enabled"],bool) or not isinstance(result["model"],str) or not 1<=result["max_output_tokens"]<=4096 or result["marketing_scope"] not in {"whole_request","reference_only"}:raise ValueError("Invalid provider or verification settings")
    return result
class Service:
    def __init__(self,directory,provider=None,recover=False):
        self.store=Store(Path(directory))
        if recover:self.store.recover()
        self.discovery=Discovery(self.store,provider)
        self._evidence_repo=multimodal_reasoner.EvidenceRepository()
        self._strategy_repo=algorithm_discovery.StrategyRepository(Path(directory)/"strategy_repo.db")
        self.lock=threading.Lock()
    def project(self,ident):return self.store.project(ident)
    def create(self,name,problem="",problem_path=None,dataset=None,adapter="auto",repository=None,settings=None):
        if not name.strip():raise ValueError("Project name is required")
        if problem_path:
            p=Path(problem_path).expanduser().resolve()
            if not p.is_file():raise ValueError("Problem statement file not found")
            problem=p.read_text(encoding="utf-8-sig")
        if not problem.strip():raise ValueError("Problem statement is required")
        if not dataset:raise ValueError("Dataset path is required")
        root=datasets.root_for(dataset)
        detected=datasets.detect_adapter(root)
        if adapter=="auto":adapter=detected
        if adapter not in {"generic","marketing"} or adapter=="marketing" and detected!="marketing":raise ValueError("Marketing adapter requires its original archive schema")
        if repository:
            repo=Path(repository).expanduser().resolve()
            if not repo.is_dir():raise ValueError("Solution repository must be a directory")
            repository=str(repo)
        repo_inventory=datasets.inspect_repository(repository) if repository else None
        return self.store.create({"name":name.strip(),"problem":problem,"dataset":str(root),"adapter":adapter,"repository":repository,"repository_inventory":repo_inventory,"rules":[],"settings":validate_settings(settings or {}),"imported_results":None,"inventory":None})
    def inspect(self,ident):
        p=self.project(ident);inventory=datasets.inspect_dataset(p["dataset"],p["adapter"])
        self.store.update_project(ident,{"inventory":inventory})
        return inventory
    def update(self,ident,changes):
        p=self.project(ident)
        if set(changes)-{"name","problem","dataset","repository","rules","settings"}:raise ValueError("Unsupported project field")
        if "settings" in changes:changes["settings"]=validate_settings({**p["settings"],**changes["settings"]})
        if "dataset" in changes:
            path=datasets.root_for(changes["dataset"])
            if p["adapter"]=="marketing" and datasets.detect_adapter(path)!="marketing":raise ValueError("Dataset does not satisfy marketing adapter")
            changes["dataset"]=str(path);changes["inventory"]=None
        if "problem" in changes and not changes["problem"].strip():raise ValueError("Problem required")
        if "problem" in changes and changes["problem"]!=p["problem"] and "rules" not in changes:
            old={x["id"]:x["fingerprint"] for x in rules.requirements(p["problem"])}
            new={x["id"]:x["fingerprint"] for x in rules.requirements(changes["problem"])}
            changes["rules"]=[x for x in p["rules"] if old.get(x["requirement_id"])==new.get(x["requirement_id"])]
        if "name" in changes and not changes["name"].strip():raise ValueError("Name required")
        if "repository" in changes and changes["repository"]:
            path=Path(changes["repository"]).expanduser().resolve()
            if not path.is_dir():raise ValueError("Solution repository not found")
            changes["repository"]=str(path)
        if "repository" in changes:changes["repository_inventory"]=datasets.inspect_repository(changes["repository"]) if changes["repository"] else None
        if "rules" in changes:
            checked=[rules.validate_rule(x) for x in changes["rules"]]
            if len(set(x["id"] for x in checked))!=len(checked):raise ValueError("Rule IDs must be unique")
            known={x["id"] for x in rules.requirements(changes.get("problem",p["problem"]))}
            if any(x["requirement_id"] not in known for x in checked):raise ValueError("Rule must target an existing requirement ID")
            if any(x["id"] in known for x in checked):raise ValueError("Rule IDs must be distinct from requirement IDs")
            changes["rules"]=checked
        return self.store.update_project(ident,changes)
    def requirements(self,ident):
        p=self.project(ident)
        if p["adapter"]=="marketing":return [{"id":x["case_id"],"text":x["question"]} for x in marketing.load_requests(p["dataset"])]
        return rules.requirements(p["problem"])
    def strategies(self,ident):
        p=self.project(ident)
        if p["adapter"]=="marketing":return list(marketing.registry().values())
        return [{"strategy_id":"compositional_tabular","version":"5.0","description":"Explicit cross-format aggregate composition, grouped numeric predicates and exact independent SQL checks.","operations":sorted(discovery.tabular.OPS),"algorithm":"backend/dsia_product/tabular.py:execute","independent_verifier":"backend/dsia_product/tabular.py:reference","scope":"Schema-bound bounded grammar"},{"strategy_id":"media_measurement","version":"5.0","description":"PNG dimensions and PCM WAV measurements.","operations":sorted(discovery.media.OPS),"algorithm":"backend/dsia_product/media.py:execute","independent_verifier":"backend/dsia_product/media.py:reference","scope":"Container metadata only"},{"strategy_id":"csv_aggregate","version":"4.0","description":"Explicit count, sum, mean, min or max with exact filters and optional groups; independent SQL/Fraction reference.","input_contract":{"id":"unique string","requirement_id":"extracted requirement ID","file":"dataset-relative CSV","operation":"count | sum | mean | min | max","column":"required for numeric operations","group_by":"column-name array","filters":"exact string equality map","expected":"optional group/value array"},"algorithm":"backend/dsia_product/rules.py:execute","independent_verifier":"backend/dsia_product/rules.py:reference and check","scope":"Configured rule only","rules":p["rules"]}]
    def import_results(self,ident,path):
        p=self.project(ident);path=Path(path).expanduser().resolve()
        if not path.is_file() or path.suffix.lower()!=".csv":raise ValueError("Import a CSV file")
        with path.open(encoding="utf-8-sig",newline="") as stream:
            reader=csv.DictReader(stream);key="case_id" if p["adapter"]=="marketing" else "rule_id"
            if key not in (reader.fieldnames or []):raise ValueError("Imported CSV requires "+key)
            data={}
            for row in reader:
                if not row[key] or row[key] in data:raise ValueError("Blank or duplicate imported identifier")
                if p["adapter"]=="generic":json.loads(row["values_json"])
                data[row[key]]=row
        return self.store.update_project(ident,{"imported_results":{"source":str(path),"sha256":datasets.sha_file(path),"rows":data}})
    def start(self,ident,mode="execute",limit=None,background=True):
        if mode not in {"analyze","execute","verify_import"}:raise ValueError("Unknown run mode")
        if limit is not None and (type(limit)is not int or limit<1):raise ValueError("Positive case limit required")
        p=self.project(ident)
        if mode=="verify_import" and not p["imported_results"]:raise ValueError("Import candidate results first")
        with self.lock:
            if any(r["status"] in {"queued","running"} for r in self.store.runs(ident)):raise ValueError("Project already has an active run")
            run=self.store.create_run(ident,mode,project_fingerprint(p))
            if background:threading.Thread(target=self._run,args=(p,run["id"],mode,limit),daemon=True).start()
        if not background:self._run(p,run["id"],mode,limit)
        return self.store.run(run["id"])
    def cancel(self,run):
        item=self.store.run(run)
        if item["status"] in {"queued","running"}:return self.store.update_run(run,cancel_requested=True,phase="Cancellation requested")
        return item
    def _prepare(self,p,mode,inventory):
        if p["adapter"]=="marketing":
            for req in marketing.load_requests(p["dataset"]):yield req["case_id"],req,None
        else:
            active_rules=p["rules"] if p["rules"] else discovery.discover_rules(p["problem"],inventory,p["dataset"])
            for requirement in rules.requirements(p["problem"]):
                matching=[r for r in active_rules if r["requirement_id"]==requirement["id"]]
                if matching:
                    for rule in matching:yield rule["id"],requirement,rule
                else:yield requirement["id"],requirement,None
    def _run(self,p,ident,mode,limit):
        engine=None;start=time.perf_counter()
        try:
            self.store.update_run(ident,status="running",phase="Fingerprinting dataset")
            inventory=datasets.inspect_dataset(p["dataset"],p["adapter"])
            self.store.update_project(p["id"],{"inventory":inventory})
            items=list(self._prepare(p,mode,inventory));total_available=len(items)
            if limit:items=items[:limit]
            self.store.update_run(ident,total=len(items),available=total_available,phase="Resolving strategies and evidence",dataset_fingerprint=inventory["fingerprint"])
            strategy_version=marketing.version() if p["adapter"]=="marketing" else datasets.fingerprint([__version__,*[datasets.sha_file(Path(module.__file__)) for module in (rules,discovery,discovery.schema_intel,discovery.tabular,discovery.media)],datasets.sha_file(Path(discovery.__file__).with_name("semantic.py"))])
            advisory=None
            if p["adapter"]=="generic" and mode=="execute" and p["settings"].get("automatic_discovery") and p["settings"].get("provider_enabled"):
                unresolved=[req["text"] for _,req,rule in items if rule is None]
                if unresolved and not self.store.run(ident)["cancel_requested"]:
                    try:advisory=self.discovery.run({**p,"problem":"\n".join(unresolved)},inventory)
                    except Exception as exc:advisory={"status":"unavailable","reason":type(exc).__name__}
            cached_count=0;pending_cache=[]
            for index,(item_id,req,rule) in enumerate(items):
                if self.store.run(ident)["cancel_requested"]:
                    if datasets.fingerprint({rel:datasets.sha_file(path) for rel,path in datasets.files(p["dataset"],p["adapter"])})==inventory["fingerprint"]:
                        for cache_key,cache_item in pending_cache:self.store.save_cache(p["id"],cache_key,cache_item)
                    self.store.update_run(ident,status="cancelled",phase="Cancelled",finished_at=now(),seconds=time.perf_counter()-start);return
                candidate=p["imported_results"]["rows"].get(item_id) if mode=="verify_import" else None
                if p["adapter"]=="marketing" or not rule:dependency=inventory["fingerprint"]
                else:
                    file_hashes={x["path"]:x["sha256"] for x in inventory["files"]}
                    dependency=datasets.fingerprint([file_hashes.get(rule["file"]),file_hashes.get(rule.get("join_file"))])
                key=datasets.fingerprint([mode,req,rule,dependency,strategy_version,p["settings"]["marketing_scope"],candidate])
                result=self.store.cached(p["id"],key)
                if result is not None:cached_count+=1;result={**result,"cached":True}
                else:
                    try:
                        if mode=="verify_import" and candidate is None:result={"id":item_id,"requirement":req.get("text",req.get("question")),"strategy":"unavailable","status":"REVIEW","reference_status":"REVIEW","issues":["Imported result missing."],"evidence":[]}
                        elif p["adapter"]=="marketing":
                            if engine is None:engine=marketing.Marketing(p["dataset"])
                            if mode=="analyze":
                                analysis=engine.analyze(req)
                                supported=bool(analysis["strategy_candidates"])
                                result={**analysis,"strategy":"discovery","status":"ANALYZED" if supported else "REVIEW","reference_status":"NOT_RUN","issues":[] if supported else ["No supported strategy identified."]}
                            else:result=engine.execute(req,candidate,p["settings"]["marketing_scope"])
                        elif not rule:
                            mm=multimodal_reasoner.evaluate_cross_format(self._evidence_repo,p["dataset"],req["text"])
                            if mm.get("status")=="PASS":
                                result={"id":item_id,"requirement":req["text"],"strategy":mm["strategy"],"status":"PASS","reference_status":"PASS","verification_scope":"cross-format multimodal verification","issues":[],"output":[{"group":[],"value":mm["value"]}],"evidence":mm["evidence"]}
                            else:
                                recs=self._evidence_repo.ingest_directory(p["dataset"])
                                tbls={f"{r['path']}::{t['name']}":t for r in recs if r["status"]=="extracted" for t in r.get("tables",[])}
                                spec,decomp=algorithm_discovery.discover_algorithm(req["text"],tbls)
                                if spec is not None:
                                    pkey=algorithm_discovery._norm_key(req["text"]);ssig=inventory["fingerprint"]
                                    cached_spec=self._strategy_repo.lookup(pkey,ssig)
                                    if cached_spec is None:self._strategy_repo.save(pkey,ssig,spec)
                                    else:spec=cached_spec
                                    av=algorithm_discovery.execute_and_verify(spec,tbls)
                                    if av.get("status")=="PASS":
                                        result={"id":item_id,"requirement":req["text"],"strategy":spec["algorithm_id"],"status":"PASS","reference_status":"PASS","verification_scope":av.get("verification_type","independent"),"issues":[],"output":[{"group":[],"value":av["value"]}],"algorithm_spec":spec,"decomposition":decomp,"evidence":[{"source":spec["params"]["table"]}]}
                                    else:
                                        result={"id":item_id,"requirement":req["text"],"strategy":spec["algorithm_id"],"status":av.get("status","REVIEW"),"reference_status":"NOT_RUN","issues":[av.get("reason","Verification failed.")],"algorithm_spec":spec,"decomposition":decomp,"evidence":[]}
                                else:
                                    result={"id":item_id,"requirement":req["text"],"strategy":"unsupported","status":"REVIEW","reference_status":"NOT_RUN","issues":[mm.get("reason","No executable rule assigned.")],"decomposition":decomp,"evidence":mm.get("evidence",[])}
                        elif mode=="analyze":result={"id":item_id,"requirement":req["text"],"strategy":"csv_aggregate","status":"ANALYZED","reference_status":"NOT_RUN","issues":[],"rule":rule,"evidence":[{"source":rule["file"],"sha256":dependency}]}
                        else:
                            generated=rules.execute(p["dataset"],rule)
                            values=json.loads(candidate["values_json"]) if candidate is not None else generated["values"]
                            expected,issues=rules.check(p["dataset"],rule,values)
                            result={"id":item_id,"requirement":req["text"],"strategy":rule["operation"],"status":"FAIL" if issues else "PASS","reference_status":"FAIL" if issues else "PASS","verification_scope":"configured executable rule" if p["rules"] else "schema-bound semantic and independent numeric reference","issues":issues,"rule":rule,"output":values,"reference":expected,"evidence":generated["evidence"],"matched_rows":generated["matched_rows"],"source_fingerprint":generated["sha256"]}
                    except Exception as exc:
                        result={"id":item_id,"requirement":req.get("text",req.get("question")),"strategy":"unavailable","status":"REVIEW","reference_status":"REVIEW","issues":[f"{type(exc).__name__}: {exc}"],"evidence":[]}
                    result={**result,"cached":False,"dependency_fingerprint":dependency}
                    # Cache verified or deterministically resolved results, including explicit blockers.
                    if result.get("strategy")!="unavailable":pending_cache.append((key,result))
                if rule is None and advisory is not None:result={**result,"provider_advisory":advisory}
                self.store.save_result(ident,result)
                self.store.update_run(ident,progress=index+1,cached=cached_count,phase=f"Processed {index+1} of {len(items)}")
            final_inventory= {rel:datasets.sha_file(path) for rel,path in datasets.files(p["dataset"],p["adapter"])}
            if datasets.fingerprint(final_inventory)!=inventory["fingerprint"]:raise ValueError("Dataset changed during run; results are provisional. Restart against stable source.")
            for cache_key,cache_item in pending_cache:self.store.save_cache(p["id"],cache_key,cache_item)
            self.store.update_run(ident,status="completed",phase="Complete",finished_at=now(),seconds=time.perf_counter()-start,counts=dict(Counter(x["status"] for x in self.store.results(ident))))
        except Exception as exc:self.store.update_run(ident,status="failed",phase="Stopped",error=f"{type(exc).__name__}: {exc}",finished_at=now(),seconds=time.perf_counter()-start)
        finally:
            if engine:engine.close()
    def discover(self,ident):
        p=self.project(ident);return self.discovery.run(p,self.inspect(ident))
    def export(self,ident,run_id):
        p=self.project(ident);run=self.store.run(run_id)
        if run["project_id"]!=ident:raise ValueError("Run belongs to a different project")
        if run["status"]!="completed":raise ValueError("Export requires a completed run")
        if project_fingerprint(p)!=run["fingerprint"]:raise ValueError("Project requirements or verification criteria changed; reverify before export")
        results=self.store.results(run_id);inventory=p.get("inventory")
        if not inventory or inventory["fingerprint"]!=run["dataset_fingerprint"] or datasets.fingerprint({rel:datasets.sha_file(path) for rel,path in datasets.files(p["dataset"],p["adapter"])})!=run["dataset_fingerprint"]:raise ValueError("Dataset changed since run; reverify before export")
        out=io.BytesIO()
        with zipfile.ZipFile(out,"w",zipfile.ZIP_DEFLATED) as archive:
            def put(name,value):archive.writestr(name,json.dumps(value,ensure_ascii=False,indent=2,default=str))
            archive.writestr("PROBLEM.md",p["problem"])
            archive.writestr("START_HERE.md","Use the provided source dataset and applicable strategies to derive recommendations. Review REQUIREMENTS.json, DATASET_MAP.json, STRATEGIES.json, RESULTS.json and BLOCKERS.json. Execute the supplied rules and independent checks. Keep unsupported requirements open; do not reuse recommendations as final-answer lookups. See ARCHITECTURE.md for scope.\n")
            put("REQUIREMENTS.json",self.requirements(ident));put("DATASET_MAP.json",inventory);put("SOLUTION_REPOSITORY_MAP.json",p.get("repository_inventory"));put("STRATEGIES.json",self.strategies(ident));put("RULES.json",[x["rule"] for x in results if x.get("rule")]);put("RUN.json",run)
            put("RESULTS.json",[{k:v for k,v in x.items() if k!="output"} for x in results])
            put("BLOCKERS.json",[{k:v for k,v in x.items() if k!="output"} for x in results if x["status"] not in {"PASS","ANALYZED"}]);put("USAGE.json",self.store.usage(ident))
            put("EVIDENCE.json",[{"id":x["id"],"references":x.get("evidence",[])} for x in results]);put("REFERENCE_ASSERTIONS.json",[{"id":x["id"],"reference":x.get("reference"),"reference_status":x["reference_status"],"issues":x.get("issues",[])} for x in results])
            for rel in ("ARCHITECTURE.md","README.md","requirements.txt","pyproject.toml","tests/test_smoke.py"):
                path=ROOT/rel
                if path.is_file():archive.write(path,rel)
            for path in (ROOT/"examples").rglob("*"):
                if path.is_file():archive.write(path,path.relative_to(ROOT).as_posix())
            for path in (ROOT/"backend"/"dsia_product").glob("*.py"):archive.write(path,path.relative_to(ROOT).as_posix())
            if p["adapter"]=="marketing":
                for path in (ROOT/"vendor"/"dsia31").rglob("*"):
                    if path.is_file() and "__pycache__" not in path.parts and path.suffix!=".pyc":archive.write(path,path.relative_to(ROOT).as_posix())
        return out.getvalue()
