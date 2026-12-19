"""One source-case smoke check, without running the benchmark."""
import argparse,csv,json,shutil,sqlite3,tempfile
from contextlib import closing
from pathlib import Path
from dsia_product.service import Service
from dsia_product.datasets import MARKETING_TABLES

def rows(db,table,column=None,values=()):
    query="SELECT * FROM "+table
    if column:
        if not values:return []
        query+=" WHERE "+column+" IN ("+",".join("?" for _ in values)+")"
    return list(db.execute(query,values))
def fixture(source,target):
    target.mkdir()
    with (source/"marketing_requests.csv").open(encoding="utf-8-sig",newline="") as f:request=next(csv.DictReader(f))
    with (target/"marketing_requests.csv").open("w",encoding="utf-8",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(request));w.writeheader();w.writerow(request)
    filters={"case_scopes":("case_id",[request["case_id"]])};records={}
    for table in ("case_scopes","delivery_report","ads","outcome_reports","secondary_reports","ab_tests","ad_limits","video_segment_metrics"):
        if table=="delivery_report":filters[table]=("scope_id",[x["scope_id"] for x in records["case_scopes"]])
        elif table=="ads":filters[table]=("ad_id",[x["ad_id"] for x in records["delivery_report"]])
        elif table=="ad_limits":filters[table]=("scope_id",[x["scope_id"] for x in records["case_scopes"]])
        elif table not in filters:filters[table]=("delivery_id",[x["delivery_id"] for x in records["delivery_report"]])
        with closing(sqlite3.connect((source/(table+".sqlite")).as_uri()+"?mode=ro",uri=True)) as db:
            db.row_factory=sqlite3.Row
            records[table]=rows(db,table,*filters[table])
            schema=db.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name=?",(table,)).fetchone()[0]
        with closing(sqlite3.connect(target/(table+".sqlite"))) as db:
            db.execute(schema)
            if records[table]:db.executemany("INSERT INTO "+table+" VALUES("+",".join("?" for _ in records[table][0])+")",[tuple(x) for x in records[table]])
            db.commit()
    for row in records["ads"]:
        for name in (row["media_path"] or "").splitlines():
            path=source/name
            if path.is_file():
                dest=target/name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(path,dest)
    return request

def main():
    parser=argparse.ArgumentParser();parser.add_argument("source",type=Path);args=parser.parse_args()
    with tempfile.TemporaryDirectory() as t:
        root=Path(t);req=fixture(args.source.resolve(),root/"dataset");s=Service(root/"store")
        p=s.create("Single campaign smoke",problem=req["question"],dataset=str(root/"dataset"),adapter="marketing",settings={"marketing_scope":"reference_only"})
        run=s.start(p["id"],background=False);results=s.store.results(run["id"])
        assert run["status"]=="completed",run
        assert len(results)==1 and results[0]["reference_status"]=="PASS",results
        assert results[0]["output"]["case_id"]==req["case_id"]
        print(json.dumps({"run_status":run["status"],"count":len(results),"strategy":results[0]["strategy"],"reference_status":results[0]["reference_status"],"status":results[0]["status"],"scope":results[0]["verification_scope"]},indent=2))
if __name__=="__main__":main()
