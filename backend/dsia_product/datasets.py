"""Read-only dataset inventory and evidence resolution."""
from pathlib import Path
import csv, hashlib, json, sqlite3
from collections import defaultdict
from contextlib import closing

MARKETING_TABLES=("case_scopes","ads","delivery_report","outcome_reports","secondary_reports","ab_tests","ad_limits","video_segment_metrics")
EXCLUDED={"output.csv","sample_output.csv","sample_marketing_requests.csv"}

def sha_file(path):
    digest=hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda:stream.read(1024*1024),b""):digest.update(block)
    return digest.hexdigest()

def fingerprint(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(",",":"),default=str).encode()).hexdigest()

def root_for(path):
    root=Path(path).expanduser().resolve()
    if not root.exists():raise ValueError("Dataset path does not exist")
    return root

def asset(root,relative):
    root=root_for(root)
    path=(root/relative).resolve() if root.is_dir() else root
    if root.is_dir() and not path.is_relative_to(root):raise ValueError("Evidence path is outside dataset")
    if root.is_file() and relative not in ("",root.name):raise ValueError("Unknown dataset file")
    if not path.is_file():raise ValueError("Evidence file does not exist")
    return path

def files(root, adapter="generic"):
    root=root_for(root)
    if root.is_file():return [(root.name,root)]
    return [(p.relative_to(root).as_posix(),p) for p in sorted(root.rglob("*")) if p.is_file() and not p.is_symlink() and p.resolve().is_relative_to(root) and not (adapter=="marketing" and p.name in EXCLUDED)]

def quote(name):
    return '"' + name.replace('"','""') + '"'

def inspect_one(path):
    kind=path.suffix.lower()
    result={"kind":kind.lstrip(".") or "file"}
    try:
        if kind==".csv":
            with path.open(encoding="utf-8-sig",newline="") as stream:
                reader=csv.reader(stream);headers=next(reader,[])
                sample=[];count=0
                for row in reader:
                    count+=1
                    if len(sample)<5:sample.append(dict(zip(headers,row)))
            result.update(columns=headers,rows=count,preview=sample)
        elif kind in {".sqlite",".db",".sqlite3"}:
            tables=[]
            with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)) as db:
                db.row_factory=sqlite3.Row
                for table, in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"):
                    columns=[dict(r) for r in db.execute("PRAGMA table_info("+quote(table)+")")]
                    foreign=[dict(r) for r in db.execute("PRAGMA foreign_key_list("+quote(table)+")")]
                    count=db.execute("SELECT count(*) FROM "+quote(table)).fetchone()[0]
                    tables.append({"name":table,"columns":[c["name"] for c in columns],"column_details":columns,"rows":count,"foreign_keys":foreign})
            result.update(tables=tables)
        elif kind==".json":
            if path.stat().st_size<=5_000_000:
                data=json.loads(path.read_text(encoding="utf-8-sig"))
                result.update(rows=len(data) if isinstance(data,list) else None,columns=list(data[0]) if isinstance(data,list) and data and isinstance(data[0],dict) else list(data) if isinstance(data,dict) else [],preview=data[:5] if isinstance(data,list) else data)
            else:result["note"]="Large JSON; metadata only."
        elif kind in {".txt",".md",".yaml",".yml",".log"}:
            with path.open(encoding="utf-8",errors="replace") as stream:result["preview"]=stream.read(3000)
        else:result["note"]="Asset fingerprint available; no generic semantic interpretation."
    except (OSError,ValueError,sqlite3.Error,UnicodeError) as exc:result["error"]=str(exc)
    return result

def inspect_dataset(root,adapter="generic"):
    items=[];columns=defaultdict(list);relations=[]
    for rel,path in files(root,adapter):
        item={"path":rel,"bytes":path.stat().st_size,"sha256":sha_file(path),**inspect_one(path)}
        items.append(item)
        for col in item.get("columns",[]):
            if col.lower().endswith("_id") or col.lower()=="id":columns[col].append(rel)
        for table in item.get("tables",[]):
            for col in table["columns"]:
                if col.lower().endswith("_id") or col.lower()=="id":columns[col].append(rel+"::"+table["name"])
            for fk in table["foreign_keys"]:relations.append({"kind":"foreign_key","from":rel+"::"+table["name"],"column":fk["from"],"to":fk["table"],"target_column":fk["to"]})
    for col,owners in columns.items():
        if len(set(owners))>1:relations.append({"kind":"shared_column_hint","column":col,"sources":sorted(set(owners))})
    return {"files":items,"relationships":relations,"fingerprint":fingerprint({x["path"]:x["sha256"] for x in items}),"total_bytes":sum(x["bytes"] for x in items)}

def evidence(root,relative,table=None):
    path=asset(root,relative);data=inspect_one(path)
    if table:
        with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)) as db:
            db.row_factory=sqlite3.Row
            names={x[0] for x in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if table not in names:raise ValueError("Unknown table")
            data["preview"]=[{k:(v.hex() if isinstance(v,bytes) else v) for k,v in dict(r).items()} for r in db.execute("SELECT * FROM "+quote(table)+" LIMIT 20")]
    return {"path":relative,"sha256":sha_file(path),"bytes":path.stat().st_size,**data}

def detect_adapter(root):
    root=root_for(root)
    if root.is_dir() and (root/"marketing_requests.csv").is_file() and all((root/(t+".sqlite")).is_file() for t in MARKETING_TABLES):return "marketing"
    return "generic"


def inspect_repository(root):
    """Index source code metadata without executing imported repository files."""
    import os
    path=Path(root).resolve();entries=[]
    skip={".git",".venv","venv","node_modules","__pycache__",".next","dist","build"}
    code={".py",".js",".ts",".tsx",".jsx",".java",".cpp",".c",".h",".cs",".go",".rs",".rb",".php",".sql",".toml",".json",".yaml",".yml",".md"}
    for directory,dirs,names in os.walk(path):
        dirs[:]=sorted(x for x in dirs if x not in skip and not x.startswith("."))
        for name in sorted(names):
            file=Path(directory)/name
            if file.is_symlink() or name.startswith(".") or file.suffix.lower() not in code or not file.resolve().is_relative_to(path):continue
            entries.append({"path":file.relative_to(path).as_posix(),"bytes":file.stat().st_size,"sha256":sha_file(file)})
    return {"file_count":len(entries),"files":entries,"fingerprint":fingerprint(entries)}
