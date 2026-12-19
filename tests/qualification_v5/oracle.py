"""External source oracle; no import of CaseEval production code."""
import csv,json,sqlite3,statistics,operator,wave,struct
from collections import defaultdict,Counter
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
source=Path(".dsia/qualification_v5/caseeval5-new-source")
generated=json.loads(Path(".dsia/qualification_v5/caseeval5-generated.json").read_text())
def groups(rows,key,calc):
    partitions=defaultdict(list)
    for r in rows:partitions[r[key]].append(r)
    return {k:Fraction(calc(v)) for k,v in partitions.items()}
def scalar(v):return {"":Fraction(v)}
def median(rows,col):return statistics.median(Fraction(r[col]) for r in rows)
def weighted(rows,a,b):return sum(Fraction(r[a])*Fraction(r[b]) for r in rows)/sum(Fraction(r[b]) for r in rows)
def records(name):return list(csv.DictReader((source/name).open()))
r=records("observatory/exposures.csv")
o={"observatory":[groups(r,"instrument",lambda x:median(x,"brightness")),scalar(len({x["target"] for x in r if x["quality"]=="valid"})),scalar(sum(Fraction(x["brightness"])*int(x["seconds"]) for x in r if int(x["seconds"])>=10 and x["quality"]=="valid")),groups(r,"instrument",lambda x:weighted(x,"brightness","seconds")),scalar(sum(Decimal(x["brightness"])>Decimal("2.5") for x in r)),None]}
r=json.loads((source/"archaeology/artifacts.json").read_text())
o["archaeology"]=[groups(r,"material",lambda x:median(x,"age")),scalar(len({x["site"] for x in r if Decimal(x["confidence"])>=Decimal("0.8")})),scalar(sum(Fraction(str(x["mass"]))*Fraction(x["confidence"]) for x in r if x["material"]=="stone")),scalar(sum(x["age"]-x["revised_age"] for x in r)),scalar(sum(Decimal(x["confidence"])<Decimal("0.8") for x in r)),None]
with sqlite3.connect(source/"aquaculture/monitoring.sqlite") as db:
    db.row_factory=sqlite3.Row
    r=list(db.execute("SELECT pond,oxygen,litres FROM samples"))
o["aquaculture"]=[groups(r,"pond",lambda x:weighted(x,"oxygen","litres")),scalar(sum(Fraction(x["oxygen"])*x["litres"] for x in r if x["litres"]>5)),scalar(median(r,"oxygen")),scalar(len({x["pond"] for x in r if Decimal(x["oxygen"])>=4})),scalar(sum(Decimal(x["oxygen"])!=4 for x in r)),None]
p=source/"audio_visual_archive"
raw=(p/"scan.png").read_bytes();w,h=struct.unpack(">II",raw[16:24])
with wave.open(str(p/"recording.wav"),"rb") as f:
    o["audio_visual_archive"]=[{"width":Fraction(w),"height":Fraction(h)},scalar(Fraction(f.getnframes(),f.getframerate())),scalar(f.getframerate()),scalar(f.getnchannels()),None,None]
verdicts=[]
for domain,expected in o.items():
    for index,(record,answer) in enumerate(zip(generated[domain],expected),1):
        actual={",".join(x["group"]):Fraction(x["value"]) for x in record.get("output",[]) if x["value"] is not None}
        verdict="PASS" if answer is not None and record["status"]=="PASS" and actual==answer else "REVIEW" if answer is None and record["status"]=="REVIEW" else "FALSE_PASS" if record["status"]=="PASS" else "UNRESOLVED"
        verdicts.append({"domain":domain,"requirement":index,"verdict":verdict,"expected":{k:str(v) for k,v in answer.items()} if answer is not None else None,"actual":{k:str(v) for k,v in actual.items()},"local":record["status"]})
print(Counter(r["verdict"] for r in verdicts))
assert all(x["verdict"] in {"PASS","REVIEW"} for x in verdicts)
Path(".dsia/qualification_v5/caseeval5-oracle-comparison.json").write_text(json.dumps(verdicts,indent=2))
