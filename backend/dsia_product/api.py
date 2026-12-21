"""FastAPI transport for the local workbench."""
import os
from pathlib import Path
from fastapi import FastAPI,HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from pydantic import BaseModel,Field
from .service import Service
from .datasets import evidence
from . import __version__
import csv,io,json

class CreateProject(BaseModel):
    name:str=Field(min_length=1,max_length=200)
    problem:str=""
    problem_path:str|None=None
    dataset:str
    adapter:str="auto"
    repository:str|None=None
    settings:dict={}

class RunRequest(BaseModel):
    mode:str="execute"
    limit:int|None=None

def create_app(directory=None,provider=None):
    app=FastAPI(title="DSIA",version=__version__)
    service=Service(directory or os.environ.get("DSIA_DATA_DIR",".dsia"),provider,recover=True)
    app.state.service=service
    app.add_middleware(CORSMiddleware,allow_origins=["http://127.0.0.1:3000","http://localhost:3000"],allow_methods=["GET","POST","PATCH"],allow_headers=["Content-Type"])
    @app.exception_handler(ValueError)
    async def value_error(request,exc):
        from fastapi.responses import JSONResponse
        return JSONResponse({"detail":str(exc)},status_code=400)
    @app.exception_handler(KeyError)
    async def key_error(request,exc):
        from fastapi.responses import JSONResponse
        return JSONResponse({"detail":str(exc)},status_code=404)
    @app.get("/api/health")
    def health():return {"status":"ok","version":__version__,"storage":"sqlite","provider_configured":bool(os.environ.get("DSIA_LLM_API_KEY"))}
    @app.get("/api/projects")
    def projects():return service.store.projects()
    @app.post("/api/projects",status_code=201)
    def create(body:CreateProject):return service.create(**body.model_dump())
    @app.get("/api/projects/{project}")
    def project(project:str):return service.project(project)
    @app.patch("/api/projects/{project}")
    def update(project:str,body:dict):return service.update(project,body)
    @app.post("/api/projects/{project}/inspect")
    def inspect(project:str):return service.inspect(project)
    @app.get("/api/projects/{project}/requirements")
    def requirements(project:str):return service.requirements(project)
    @app.get("/api/projects/{project}/strategies")
    def strategies(project:str):return service.strategies(project)
    @app.get("/api/projects/{project}/evidence")
    def get_evidence(project:str,path:str,table:str|None=None):return evidence(service.project(project)["dataset"],path,table)
    @app.get("/api/projects/{project}/runs")
    def runs(project:str):service.project(project);return service.store.runs(project)
    @app.post("/api/projects/{project}/runs",status_code=202)
    def start(project:str,body:RunRequest):return service.start(project,body.mode,body.limit)
    @app.get("/api/runs/{run}")
    def run(run:str):return service.store.run(run)
    @app.post("/api/runs/{run}/cancel")
    def cancel(run:str):return service.cancel(run)
    @app.get("/api/runs/{run}/results")
    def results(run:str):service.store.run(run);return service.store.results(run)
    @app.get("/api/runs/{run}/output.csv")
    def output(run:str):
        state=service.store.run(run)
        if state["status"]!="completed":raise ValueError("Run is not complete")
        rows=service.store.results(run);p=service.project(state["project_id"])
        handle=io.StringIO(newline="")
        if p["adapter"]=="marketing":
            items=[x["output"] for x in rows if isinstance(x.get("output"),dict)]
            if not items:raise ValueError("No generated marketing rows")
            writer=csv.DictWriter(handle,fieldnames=list(items[0]));writer.writeheader();writer.writerows(items)
        else:
            writer=csv.DictWriter(handle,fieldnames=["rule_id","values_json","status"]);writer.writeheader()
            for row in rows:
                if "output" in row:writer.writerow({"rule_id":row["id"],"values_json":json.dumps(row["output"],ensure_ascii=False),"status":row["status"]})
        return Response(handle.getvalue(),media_type="text/csv",headers={"Content-Disposition":"attachment; filename=output.csv"})
    @app.post("/api/projects/{project}/import-results")
    def import_results(project:str,body:dict):return service.import_results(project,body["path"])
    @app.get("/api/projects/{project}/usage")
    def usage(project:str):
        p=service.project(project);events=service.store.usage(project)
        return {"events":events,"calls":len(events),"reported_tokens":sum((x["input_tokens"] or 0)+(x["output_tokens"] or 0) for x in events),"unknown_usage":sum(x["input_tokens"] is None or x["output_tokens"] is None for x in events),"calculated_cost_usd":sum(x.get("cost_usd") or 0 for x in events),"settings":p["settings"]}
    @app.post("/api/projects/{project}/discover")
    def discover(project:str):return service.discover(project)
    @app.get("/api/projects/{project}/handoff/{run}")
    def handoff(project:str,run:str):return Response(service.export(project,run),media_type="application/zip",headers={"Content-Disposition":"attachment; filename=dsia-handoff.zip"})
    @app.get("/api/strategies/repository")
    def strategy_repository():return {"strategies":service._strategy_repo.list_all(),"hits":service._strategy_repo.hits,"misses":service._strategy_repo.misses}
    return app

app=create_app()
