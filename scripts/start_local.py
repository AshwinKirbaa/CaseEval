"""Start the local FastAPI and Next.js servers; optional live proxy smoke test."""
import argparse,json,os,subprocess,sys,tempfile,time,urllib.request
from contextlib import ExitStack
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def request(url,body=None,method=None):
    req=urllib.request.Request(url,data=json.dumps(body).encode() if body is not None else None,headers={"Content-Type":"application/json"},method=method)
    with urllib.request.urlopen(req,timeout=5) as response:
        raw=response.read()
        return json.loads(raw) if "application/json" in response.headers.get("Content-Type","") else raw
def wait(url,process,log):
    for _ in range(80):
        if process.poll() is not None:raise RuntimeError(f"Server exited: {process.returncode}; {log.read_text(encoding='utf-8',errors='replace')}")
        try:return request(url)
        except (OSError,ValueError):time.sleep(.25)
    raise RuntimeError("Server health request timed out: "+url)
def smoke():
    url="http://127.0.0.1:3000/api"
    assert request(url+"/health")["status"]=="ok"
    assert b"DSIA" in request("http://127.0.0.1:3000")
    folder=ROOT/"examples/inventory"
    p=request(url+"/projects",{"name":"Live smoke","problem_path":str(folder/"problem.md"),"dataset":str(folder)})
    base=url+"/projects/"+p["id"]
    assert request(base+"/inspect",{})["files"]
    request(base,{"rules":json.loads((folder/"rules.json").read_text(encoding="utf-8-sig"))},"PATCH")
    result=request(base+"/runs",{"mode":"execute"})
    run_url=url+"/runs/"+result["id"]
    for _ in range(100):
        state=request(run_url)
        if state["status"] not in {"queued","running"}:break
        time.sleep(.1)
    assert state["status"]=="completed",state
    rows=request(run_url+"/results");assert [i["status"] for i in rows]==["PASS","PASS"],rows
    assert request(base+"/handoff/"+result["id"]).startswith(b"PK")
    print(json.dumps({"frontend":"HTTP 200","backend":"healthy through Next.js proxy","project":"created","dataset":"inspected","run":"completed","verified":len(rows),"handoff":"ZIP returned"},indent=2))

def main():
    p=argparse.ArgumentParser();p.add_argument("--smoke",action="store_true");args=p.parse_args()
    env=os.environ.copy();env["PYTHONPATH"]=str(ROOT/"backend");env["NEXT_TELEMETRY_DISABLED"]="1"
    flags=subprocess.CREATE_NO_WINDOW if sys.platform=="win32" else 0
    with ExitStack() as stack:
        if args.smoke:
            smoke_root=ROOT/".dsia"/"smoke-runs";smoke_root.mkdir(parents=True,exist_ok=True)
            env["DSIA_DATA_DIR"]=tempfile.mkdtemp(prefix="run-",dir=smoke_root)
        else:env.setdefault("DSIA_DATA_DIR",str(ROOT/".dsia"))
        log_dir=Path(env["DSIA_DATA_DIR"]);log_dir.mkdir(parents=True,exist_ok=True)
        backend_log=log_dir/"backend.log";frontend_log=log_dir/"frontend.log"
        backend_handle=stack.enter_context(backend_log.open("w",encoding="utf-8"))
        backend=subprocess.Popen([sys.executable,"-m","uvicorn","dsia_product.api:app","--host","127.0.0.1","--port","8000"],cwd=ROOT,env=env,creationflags=flags,stdout=backend_handle,stderr=subprocess.STDOUT)
        stack.callback(lambda:stop(backend))
        wait("http://127.0.0.1:8000/api/health",backend,backend_log)
        frontend_handle=stack.enter_context(frontend_log.open("w",encoding="utf-8"))
        frontend=subprocess.Popen(["node",str(ROOT/"frontend/node_modules/next/dist/bin/next"),"start","--hostname","127.0.0.1","--port","3000"],cwd=ROOT/"frontend",env=env,creationflags=flags,stdout=frontend_handle,stderr=subprocess.STDOUT)
        stack.callback(lambda:stop(frontend))
        wait("http://127.0.0.1:3000",frontend,frontend_log)
        print("DSIA dashboard: http://127.0.0.1:3000 | API: http://127.0.0.1:8000/docs",flush=True)
        if args.smoke:smoke()
        else:
            while frontend.poll() is None and backend.poll() is None:time.sleep(1)
def stop(process):
    if process.poll() is None:
        process.terminate()
        try:process.wait(timeout=5)
        except subprocess.TimeoutExpired:process.kill();process.wait()
if __name__=="__main__":
    try:main()
    except KeyboardInterrupt:pass


