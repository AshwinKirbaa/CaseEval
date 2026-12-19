"""Local CLI entry point for the same project workflow as the API."""
import argparse,json,os
from pathlib import Path
from .service import Service

def main():
    parser=argparse.ArgumentParser(prog="dsia")
    parser.add_argument("--data-dir",default=os.environ.get("DSIA_DATA_DIR",".dsia"))
    sub=parser.add_subparsers(dest="command",required=True)
    new=sub.add_parser("create");new.add_argument("--name",required=True);new.add_argument("--problem",required=True);new.add_argument("--dataset",required=True);new.add_argument("--adapter",default="auto");new.add_argument("--repository")
    sub.add_parser("list")
    for name in ("inspect","requirements","strategies","run","rules","import","export"):
        cmd=sub.add_parser(name);cmd.add_argument("project")
        if name=="run":cmd.add_argument("--mode",default="execute");cmd.add_argument("--limit",type=int)
        if name in {"rules","import"}:cmd.add_argument("file")
        if name=="export":cmd.add_argument("run");cmd.add_argument("destination")
    args=parser.parse_args();service=Service(args.data_dir)
    command=args.command
    if command=="create":result=service.create(args.name,problem_path=args.problem,dataset=args.dataset,adapter=args.adapter,repository=args.repository)
    elif command=="list":result=service.store.projects()
    elif command=="inspect":result=service.inspect(args.project)
    elif command=="requirements":result=service.requirements(args.project)
    elif command=="strategies":result=service.strategies(args.project)
    elif command=="rules":result=service.update(args.project,{"rules":json.loads(Path(args.file).read_text(encoding="utf-8-sig"))})
    elif command=="import":result=service.import_results(args.project,args.file)
    elif command=="run":
        run=service.start(args.project,args.mode,args.limit,background=False)
        result={"run":run,"results":service.store.results(run["id"])}
    else:
        Path(args.destination).write_bytes(service.export(args.project,args.run));result={"exported":args.destination}
    print(json.dumps(result,ensure_ascii=False,indent=2,default=str))
if __name__=="__main__":main()
