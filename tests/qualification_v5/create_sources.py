"""Source-only fixtures for an independent CaseEval 5 qualification."""
from pathlib import Path
import csv,json,sqlite3,struct,zlib,wave
root=Path(".dsia/qualification_v5/caseeval5-new-source")
def problem(folder,lines):
    folder.mkdir(parents=True,exist_ok=True)
    (folder/"problem.md").write_text("# Requirements\n"+"\n".join(f"{i}. {text}" for i,text in enumerate(lines,1)),encoding="utf-8")
d=root/"observatory"
problem(d,["From exposures.csv, calculate median of brightness grouped by instrument.","From exposures.csv, calculate distinct count of target where quality = valid.","From exposures.csv, calculate sum of brightness * seconds where seconds >= 10 and quality = valid.","From exposures.csv, calculate weighted mean of brightness weighted by seconds grouped by instrument.","From exposures.csv, count records where brightness > 2.5.","Explain which galaxy is most scientifically interesting."])
with (d/"exposures.csv").open("w",newline="") as f:
    w=csv.writer(f);w.writerow(["target","instrument","brightness","seconds","quality"]);w.writerows([["g1","A","2.5",10,"valid"],["g2","A",4,15,"valid"],["g2","B",1,5,"valid"],["g3","B",7,20,"invalid"],["g4","B",3,10,"valid"]])
d=root/"archaeology"
problem(d,["From artifacts.json, calculate median of age grouped by material.","From artifacts.json, calculate distinct count of site where confidence >= 0.8.","From artifacts.json, calculate sum of mass * confidence where material = stone.","From artifacts.json, calculate sum of age - revised_age.","From artifacts.json, count records where confidence < 0.8.","Determine the precise maker of every artifact from absent historical documentation."])
rows=[("stone","a",100,90,"2.5","0.9"),("stone","b",120,100,3,"0.7"),("wood","b",80,75,1,"0.8"),("wood","c",90,80,2,"0.95")]
(d/"artifacts.json").write_text(json.dumps([dict(zip(["material","site","age","revised_age","mass","confidence"],r)) for r in rows]),encoding="utf-8")
d=root/"aquaculture"
problem(d,["From monitoring.sqlite::samples, calculate weighted mean of oxygen weighted by litres grouped by pond.","From monitoring.sqlite::samples, calculate sum of oxygen * litres where litres > 5.","From monitoring.sqlite::samples, calculate median of oxygen.","From monitoring.sqlite::samples, calculate distinct count of pond where oxygen >= 4.","From monitoring.sqlite::samples, count records where oxygen != 4.","Predict every future oxygen measurement without a forecasting model."])
with sqlite3.connect(d/"monitoring.sqlite") as db:
    db.execute("CREATE TABLE samples(pond TEXT, oxygen TEXT, litres INTEGER)")
    db.executemany("INSERT INTO samples VALUES(?,?,?)",[("p1","4",5),("p1","6",15),("p2","3.5",10),("p2","5",10)])
d=root/"audio_visual_archive"
problem(d,["From scan.png, report image dimensions.","From recording.wav, calculate audio duration in seconds.","From recording.wav, report audio sample rate.","From recording.wav, report audio channels.","Identify the speaker identity from recording.wav.","Infer the emotional content of scan.png."])
def chunk(kind,data):return struct.pack(">I",len(data))+kind+data+struct.pack(">I",zlib.crc32(kind+data))
w,h=19,11
(d/"scan.png").write_bytes(b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",w,h,8,2,0,0,0))+chunk(b"IDAT",zlib.compress((b"\0"+b"\0"*(w*3))*h))+chunk(b"IEND",b""))
with wave.open(str(d/"recording.wav"),"wb") as f:
    f.setparams((2,2,8000,0,"NONE","not compressed"));f.writeframes(b"\0"*(12000*4))
